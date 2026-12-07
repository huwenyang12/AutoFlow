from collections import defaultdict
from datetime import datetime, time
from sqlalchemy import select
from app.models.inspection import (
    InspectionTask, TaskSchedule, InspectionRun, MailRecord
)
from app.services.inspection_service import day_bounds, match_run
from datetime import datetime, time, timedelta

def find_retry_run(db, mail):
    """寻找具备明确失败证据的补跑计划"""
    if (
        mail.status != "success"
        or mail.run_id is not None
        or mail.match_reason != "no_candidate"
        or not mail.attachments
    ):
        return None

    # 正常匹配规则优先，存在歧义时也不自动补跑关联
    _, reason = match_run(db, mail.task_name, mail.mail_time)
    if reason != "no_candidate":
        return None

    start, _ = day_bounds(mail.mail_time.date())

    # 仅检查最近一次计划，禁止跨越下一次计划关联
    run = db.scalar(
        select(InspectionRun)
        .join(TaskSchedule)
        .join(InspectionTask)
        .where(
            InspectionTask.task_name == mail.task_name,
            InspectionRun.planned_at >= start,
            InspectionRun.planned_at <= mail.mail_time
        )
        .order_by(InspectionRun.planned_at.desc())
        .limit(1)
    )
    if run is None or run.status != "failed":
        return None
    if run.result_at is None or not (
        run.planned_at <= run.result_at < mail.mail_time
    ):
        return None

    # 必须存在实际失败邮件，不能仅凭执行记录判断
    failed_mail = db.scalar(
        select(MailRecord.id).where(
            MailRecord.run_id == run.id,
            MailRecord.task_name == mail.task_name,
            MailRecord.status == "failed",
            MailRecord.match_reason == "matched",
            MailRecord.mail_time == run.result_at
        ).limit(1)
    )
    if failed_mail is None:
        return None

    # 已经收到过成功结果的计划，不再推断为首次失败后的补跑
    success_mail = db.scalar(
        select(MailRecord.id).where(
            MailRecord.run_id == run.id,
            MailRecord.status == "success"
        ).limit(1)
    )
    if success_mail is not None:
        return None
    return run

RETRY_SETTLE_MINUTES = 10

def retry_ready_at(db, run):
    """计算补跑候选的最早自动确认时间"""
    _, day_end = day_bounds(run.planned_at.date())
    schedule = db.get(TaskSchedule, run.schedule_id)
    next_planned = db.scalar(
        select(InspectionRun.planned_at)
        .join(TaskSchedule)
        .where(
            TaskSchedule.task_id == schedule.task_id,
            InspectionRun.planned_at > run.planned_at,
            InspectionRun.planned_at < day_end
        )
        .order_by(InspectionRun.planned_at)
        .limit(1)
    )
    return (next_planned or day_end) + timedelta(
        minutes=RETRY_SETTLE_MINUTES
    )


def reconcile_pending_retries(db, start_date, now):
    """重新检查未匹配成功邮件，保守关联补跑记录"""
    start = datetime.combine(start_date, time.min)
    pending = db.scalars(
        select(MailRecord)
        .where(
            MailRecord.run_id.is_(None),
            MailRecord.status == "success",
            MailRecord.match_reason == "no_candidate",
            MailRecord.mail_time >= start,
            MailRecord.mail_time <= now
        )
        .order_by(MailRecord.mail_time, MailRecord.id)
    ).all()

    candidates = defaultdict(list)
    for mail in pending:
        run = find_retry_run(db, mail)
        if run is not None:
            candidates[run.id].append(mail)

    matched_keys = set()
    for run_id, mails in candidates.items():
        if len(mails) != 1:
            continue
        mail = mails[0]
        run = find_retry_run(db, mail)
        if run is None or run.id != run_id:
            continue
        if now < retry_ready_at(db, run):
            continue
        mail.run_id = run.id
        mail.match_reason = "retry_matched"
        run.status = "success"
        run.result_at = mail.mail_time
        run.error_message = None
        matched_keys.add(mail.mail_key)

    db.flush()
    return matched_keys
