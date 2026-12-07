
import logging
from collections import Counter
from datetime import datetime, time
from pathlib import Path
from sqlalchemy import select
from app.collectors.mail_parser import (
    ROOT_DIR, EMAIL_DIR, REPORT_DIR, parse_email, build_mail_key
)
from app.collectors.mail_collector import collect_emails
from app.models.inspection import (
    TaskSchedule, InspectionRun, MailRecord
)
from app.models.monitor import WorkerStatus, InspectionAlert
from app.services.inspection_service import (
    CN_TZ, generate_runs, ingest_mail, display_status
)
from app.services.storage_service import StorageCapacityError
from app.services.report_storage import get_report_storage
import os
from datetime import date, datetime, time
from app.services.retry_service import reconcile_pending_retries

logger = logging.getLogger(__name__)

def now_cn():
    return datetime.now(CN_TZ).replace(tzinfo=None, microsecond=0)

def import_pending(session_factory, email_dir=EMAIL_DIR,
                   report_dir=REPORT_DIR, root_dir=ROOT_DIR):
    """自动导入尚未入库的邮件"""
    email_dir = Path(email_dir)
    root_dir = Path(root_dir)
    email_dir.mkdir(parents=True, exist_ok=True)
    counts = Counter(imported=0, skipped=0, unmatched=0, errors=0, retry_matched=0)
    retry_start = os.getenv("RETRY_MATCH_START_DATE", "").strip()
    retry_start_date = date.fromisoformat(retry_start) if retry_start else None
    pending_keys = set()
    storage = get_report_storage(report_dir)

    with session_factory() as db:
        rows = db.execute(
            select(MailRecord.raw_path, MailRecord.mail_key)
        ).all()
        known_paths = {row[0] for row in rows}
        known_keys = {row[1] for row in rows}

    for path in sorted(email_dir.glob("*.eml")):
        try:
            raw_path = path.relative_to(root_dir).as_posix()
            if raw_path in known_paths:
                counts["skipped"] += 1
                continue

            raw = path.read_bytes()
            mail_key = build_mail_key(raw)

            if mail_key in known_keys:
                counts["skipped"] += 1
                continue

            data = parse_email(raw, report_dir, storage=storage)
            for attachment in data["attachments"]:
                backend = attachment.get("storage", "local")
                if backend == "local":
                    attachment["path"] = Path(
                        attachment["path"]
                    ).relative_to(root_dir).as_posix()
                elif backend != "cos":
                    raise ValueError(f"未知附件存储类型：{backend}")

            with session_factory.begin() as db:
                result = ingest_mail(db, data, raw_path)

            known_paths.add(raw_path)
            known_keys.add(mail_key)

            if result == "duplicate":
                counts["skipped"] += 1
            else:
                counts["imported"] += 1
                if result != "matched":
                    counts["unmatched"] += 1
                    pending_keys.add(mail_key)
                    logger.warning(
                        "存在未匹配邮件：%s，原因：%s",
                        data["task_name"], result
                    )
        except StorageCapacityError as exc:
            counts["errors"] += 1
            logger.warning("暂停邮件入库：%s", exc)
            break
        except Exception:
            counts["errors"] += 1
            logger.exception("邮件入库失败：%s", path.name)

    if retry_start_date is not None:
        try:
            with session_factory.begin() as db:
                matched_keys = reconcile_pending_retries(
                    db, retry_start_date, now_cn()
                )
            counts["retry_matched"] = len(matched_keys)
            counts["unmatched"] -= len(
                pending_keys.intersection(matched_keys)
            )
            if matched_keys:
                logger.info(
                    "人工补跑自动匹配成功：%s 条",
                    len(matched_keys)
                )
        except Exception:
            counts["errors"] += 1
            logger.exception("人工补跑自动匹配失败")

    return dict(counts)

def monitor_alerts(db, start_date, now, allow_timeout=True):
    """检测异常、创建告警及恢复已有告警"""
    start = datetime.combine(start_date, time.min)
    runs = db.scalars(
        select(InspectionRun).where(
            InspectionRun.planned_at >= start,
            InspectionRun.planned_at <= now
        )
    ).all()

    alerts = db.scalars(
        select(InspectionAlert)
        .join(InspectionRun, InspectionAlert.run_id == InspectionRun.id)
        .where(InspectionRun.planned_at >= start)
    ).all()

    alert_map = {(a.run_id, a.kind): a for a in alerts}
    counts = {"opened": 0, "resolved": 0}

    for run in runs:
        status = display_status(run, now)

        for kind in ("failed", "timeout"):
            alert = alert_map.get((run.id, kind))

            if status == kind:
                if kind == "timeout" and not allow_timeout:
                    continue

                if alert is None:
                    db.add(InspectionAlert(
                        run_id=run.id,
                        kind=kind,
                        detected_at=now,
                        last_opened_at=now,
                        resolved_at=None
                    ))
                    counts["opened"] += 1
                elif alert.resolved_at is not None:
                    alert.last_opened_at = now
                    alert.resolved_at = None
                    counts["opened"] += 1

            elif alert is not None and alert.resolved_at is None:
                alert.resolved_at = now
                counts["resolved"] += 1

    db.flush()
    return counts

def run_cycle(session_factory, start_date, local_only=False,
              clock=now_cn, collector=collect_emails,
              importer=import_pending):
    """执行一次完整的后台调度周期"""
    started = clock()
    errors = []
    sync_at = None
    plans_ok = False
    import_ok = False

    with session_factory.begin() as db:
        state = db.get(WorkerStatus, 1)
        if state is None:
            state = WorkerStatus(id=1)
            db.add(state)
        state.status = "running"
        state.last_started_at = started

    try:
        with session_factory.begin() as db:
            if db.scalar(select(TaskSchedule.id).limit(1)) is None:
                raise RuntimeError("请先初始化巡检计划")
            count = generate_runs(db, started.date())
        plans_ok = True
        logger.info("新增巡检计划：%s 条", count)
    except Exception:
        errors.append("generate_runs")
        logger.exception("生成巡检计划失败")

    if not local_only:
        try:
            result = collector()
            if result["errors"]:
                errors.append("collect_emails")
            else:
                sync_at = clock()
        except Exception:
            errors.append("collect_emails")
            logger.exception("邮件采集失败")

    if plans_ok:
        try:
            result = importer(session_factory)
            logger.info("邮件入库结果：%s", result)
            import_ok = result["errors"] == 0
            if not import_ok:
                errors.append("import_pending")
        except Exception:
            errors.append("import_pending")
            logger.exception("邮件入库任务失败")

        try:
            with session_factory.begin() as db:
                alerts = monitor_alerts(
                    db, start_date, clock(),
                    allow_timeout=sync_at is not None and import_ok
                )
            if alerts["opened"] or alerts["resolved"]:
                logger.warning("告警变化：%s", alerts)
        except Exception:
            errors.append("monitor_alerts")
            logger.exception("异常监控失败")

    finished = clock()
    status = "degraded" if errors else (
        "local_only" if local_only else "ok"
    )

    with session_factory.begin() as db:
        state = db.get(WorkerStatus, 1)
        state.status = status
        state.last_finished_at = finished
        if sync_at is not None:
            state.last_sync_at = sync_at
        state.last_error = ", ".join(errors) if errors else None

    logger.info(
        "周期执行结束：%s，耗时 %.2f 秒",
        status, (finished - started).total_seconds()
    )
    return {"status": status, "errors": errors}
