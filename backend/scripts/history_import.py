import os
import re
import shutil
import argparse
import hashlib
from datetime import date, datetime, timezone, timedelta
from collections import Counter
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr, parsedate_to_datetime
from sqlalchemy import select
from app.db.session import SessionLocal
from app.collectors.mail_parser import (
    ROOT_DIR, EMAIL_DIR, REPORT_DIR, CN_TZ,
    parse_subject, parse_email
)
from app.models.inspection import (
    MailRecord, InspectionTask, TaskSchedule, InspectionRun
)
from app.services.inspection_service import ingest_mail
from pathlib import Path

STAGING_DIR = EMAIL_DIR / "history-staging"
GIB = 1024 ** 3
MIB = 1024 ** 2
# 已审核的人工补跑记录
RETRY_RULES = {
    ("2026-11-11", "权益平台（政务外网）-网络安全", "10:02:54"): ("09:15:00", "09:25:02"),
    ("2026-11-21", "权益平台（政务外网）-系统负载", "11:54:13"): ("09:30:00", "10:03:45"),
    ("2026-11-23", "网管中心-网络安全", "10:01:00"): ("08:30:00", "08:36:09"),
    ("2026-11-24", "综合系统（腾讯云）-基础资源", "17:11:01"): ("15:00:00", "15:03:42")
}

# 已审核但暂时无法确定归属的邮件
REVIEWED_UNMATCHED = {
    ("2026-11-11", "权益平台（政务外网）-系统负载", "11:10:12")
}

# 已审核日期的异常数量：未匹配、缺失计划、重复匹配
REVIEWED_DAYS = {
    "2026-11-11": (2, 1, 0),
    "2026-11-21": (1, 1, 0),
    "2026-11-23": (1, 0, 0),
    "2026-11-24": (1, 0, 0),
    "2026-11-26": (0, 0, 1)
}

def check_disk(required=0):
    usage = shutil.disk_usage(EMAIL_DIR)
    projected = (usage.used + required) / (usage.used + usage.free) * 100
    if usage.free - required < 6 * GIB or projected >= 85:
        raise RuntimeError("磁盘容量不足，停止历史入库")

def read_header(raw):
    msg = BytesParser(policy=policy.default).parsebytes(raw, headersonly=True)
    sender = parseaddr(str(msg.get("From", "")))[1]
    if sender.lower() != os.environ["MAIL_SENDER"].lower():
        raise ValueError("邮件发件人不符合配置")
    raw_date = next(
        (v for k, v in msg.raw_items() if k.lower() == "date"), ""
    )
    dt = parsedate_to_datetime(raw_date)
    if dt.tzinfo is None:
        if re.search(r"\s-0000(?:\s*\([^)]*\))*\s*$", raw_date):
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            raise ValueError("邮件时间缺少时区")
    task, status = parse_subject(str(msg.get("Subject", "")).strip())
    return task, status, dt.astimezone(CN_TZ).replace(tzinfo=None)

def get_schedules(db, day):
    """读取当前巡检计划及已有历史执行记录"""
    start = datetime.combine(day, datetime.min.time())
    end = start + timedelta(days=1)
    existing = {
        run.schedule_id: run
        for run in db.scalars(
            select(InspectionRun).where(
                InspectionRun.planned_at >= start,
                InspectionRun.planned_at < end
            )
        )
    }
    rows = db.execute(
        select(TaskSchedule, InspectionTask)
        .join(InspectionTask, TaskSchedule.task_id == InspectionTask.id)
        .where(InspectionTask.enabled.is_(True))
    ).all()
    schedules = []
    for schedule, task in rows:
        run = existing.get(schedule.id)
        schedules.append((
            schedule.id,
            task.task_name,
            run.planned_at if run else datetime.combine(day, schedule.scheduled_time),
            run.timeout_minutes if run else schedule.timeout_minutes
        ))
    return schedules

def predict_match(schedules, task, mail_time):
    """只读模拟现有任务匹配逻辑"""
    candidates = [
        sid for sid, name, planned_at, timeout in schedules
        if name == task
        and planned_at <= mail_time
        and mail_time < planned_at + timedelta(minutes=timeout + 30)
    ]
    if len(candidates) == 1:
        return candidates[0], "matched"
    return None, "ambiguous" if candidates else "no_candidate"

def match_retry(db, data, rule):
    """将已审核的补跑邮件关联至原失败巡检"""
    planned_clock, failed_clock = rule
    mail_time = datetime.fromisoformat(data["mail_time"]).astimezone(
        CN_TZ
    ).replace(tzinfo=None)
    day = mail_time.date()
    planned_at = datetime.fromisoformat(f"{day} {planned_clock}")
    failed_at = datetime.fromisoformat(f"{day} {failed_clock}")
    if data["status"] != "success" or not planned_at <= failed_at < mail_time:
        raise RuntimeError("补跑邮件状态或时间异常")
    failures = db.scalars(
        select(MailRecord).where(
            MailRecord.task_name == data["task_name"],
            MailRecord.status == "failed",
            MailRecord.mail_time == failed_at,
            MailRecord.run_id.is_not(None)
        )
    ).all()
    if len(failures) != 1:
        raise RuntimeError("无法唯一确定原失败邮件")
    run = db.get(InspectionRun, failures[0].run_id)
    if run is None or run.planned_at != planned_at:
        raise RuntimeError("补跑任务计划不一致")
    if run.status != "failed" or run.result_at != failed_at:
        raise RuntimeError("原巡检状态已发生变化")
    record = db.scalar(
        select(MailRecord).where(
            MailRecord.mail_key == data["mail_key"]
        )
    )
    if record is None or record.run_id is not None:
        raise RuntimeError("补跑邮件记录异常")
    record.run_id = run.id
    record.match_reason = "retry_matched"
    run.status = "success"
    run.result_at = mail_time
    run.error_message = None
    db.flush()
    return "retry_matched"

def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="AutoFlow历史邮件入库")
    parser.add_argument("--date", required=True, type=date.fromisoformat)
    parser.add_argument("--expected", required=True, type=int)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--reviewed", action="store_true")
    args = parser.parse_args()
    day = args.date
    if day >= datetime.now(CN_TZ).date():
        raise ValueError("只允许补录历史日期")
    paths = sorted((STAGING_DIR / str(day)).glob("*.eml"))
    if not paths or len(paths) != args.expected:
        raise RuntimeError(f"文件数量异常：实际{len(paths)}，预期{args.expected}")
    counts = Counter()
    matched_schedules = Counter()
    items = []
    seen = set()
    unmatched_keys = set()

    with SessionLocal() as db:
        schedules = get_schedules(db, day)
        known = dict(db.execute(
            select(MailRecord.mail_key, MailRecord.raw_path)
        ).all())
    known_paths = set(known.values())

    print("========== 历史邮件入库预检 ==========")
    print("补录日期：", day)
    print("EML文件数量：", len(paths))
    print("现有巡检计划数量：", len(schedules))

    for path in paths:
        if path.is_symlink() or not path.is_file():
            raise RuntimeError("邮件文件类型异常")
        raw = path.read_bytes()
        key = hashlib.sha256(raw).hexdigest()
        raw_path = path.relative_to(ROOT_DIR).as_posix()
        task, status, mail_time = read_header(raw)
        if mail_time.date() != day:
            raise ValueError(f"邮件日期与目录不一致：{path.name}")
        if raw_path in known_paths and key not in known:
            raise RuntimeError("已有入库路径的邮件内容发生变化")
        if key in seen:
            counts["content_duplicates"] += 1
            continue
        seen.add(key)
        sid, reason = predict_match(schedules, task, mail_time)
        if reason == "no_candidate":
            unmatched_keys.add((
                str(day), task, mail_time.strftime("%H:%M:%S")
            ))
        counts[status] += 1
        counts[reason] += 1
        if sid is not None:
            matched_schedules[sid] += 1
        if key in known:
            counts["already_imported"] += 1
        else:
            items.append((path, key, raw_path, mail_time))
    counts["pending"] = len(items)
    counts["matched_slots"] = len(matched_schedules)
    counts["repeated_slots"] = sum(
        n > 1 for n in matched_schedules.values()
    )
    counts["missing_slots"] = len(schedules) - len(matched_schedules)

    for name in (
        "success", "failed", "matched", "ambiguous",
        "no_candidate", "matched_slots", "repeated_slots",
        "missing_slots", "content_duplicates",
        "already_imported", "pending"
    ):
        print(f"{name}: {counts[name]}")

    required = sum(path.stat().st_size for path, _, _, _ in items)
    check_disk(required + 128 * MIB)
    if not args.apply:
        print("预检完成，未修改数据库及PDF文件")
        return

    if args.reviewed:
        expected = REVIEWED_DAYS.get(str(day))
        actual = (
            counts["no_candidate"],
            counts["missing_slots"],
            counts["repeated_slots"]
        )
        expected_unmatched = {
            key for key in set(RETRY_RULES) | REVIEWED_UNMATCHED
            if key[0] == str(day)
        }
        if (
            expected is None
            or actual != expected
            or unmatched_keys != expected_unmatched
            or counts["ambiguous"]
            or counts["content_duplicates"]
        ):
            raise RuntimeError("实际异常与已审核规则不一致")
    else:
        if (
            counts["ambiguous"]
            or counts["no_candidate"]
            or counts["repeated_slots"]
            or counts["missing_slots"]
            or counts["content_duplicates"]
        ):
            raise RuntimeError("历史计划匹配存在异常，禁止自动入库")

    print("========== 开始历史邮件入库 ==========")
    result = Counter()
    for path, key, raw_path, mail_time in sorted(
        items, key=lambda item: item[3]
    ):
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != key:
            raise RuntimeError("邮件内容在预检后发生变化")
        check_disk(len(raw) + 32 * MIB)
        data = parse_email(raw, REPORT_DIR)
        if data["status"] == "success" and not data["attachments"]:
            raise RuntimeError("成功巡检邮件缺少PDF附件")
        for attachment in data["attachments"]:
            attachment["path"] = Path(attachment["path"]).relative_to(
                ROOT_DIR
            ).as_posix()
        with SessionLocal.begin() as db:
            reason = ingest_mail(db, data, raw_path)
            if reason == "no_candidate" and args.reviewed:
                retry_key = (
                    str(day),
                    data["task_name"],
                    mail_time.strftime("%H:%M:%S")
                )
                if retry_key in RETRY_RULES:
                    reason = match_retry(db, data, RETRY_RULES[retry_key])
                elif retry_key not in REVIEWED_UNMATCHED:
                    raise RuntimeError("存在未经审核的未匹配邮件")
            elif reason not in ("matched", "duplicate"):
                raise RuntimeError(f"实际入库匹配异常：{reason}")
        result[reason] += 1
        if sum(result.values()) % 10 == 0:
            print(f"入库进度：{sum(result.values())}/{len(items)}", flush=True)

    print("========== 历史邮件入库完成 ==========")
    print("新增入库：", result["matched"] + result["retry_matched"] + result["no_candidate"])
    print("正常匹配：", result["matched"])
    print("补跑匹配：", result["retry_matched"])
    print("未匹配入库：", result["no_candidate"])
    print("重复跳过：", result["duplicate"] + counts["already_imported"])
    print("入库异常：0")

if __name__ == "__main__":
    main()
