
from datetime import datetime, time, timedelta, timezone
from sqlalchemy import select
from app.models.inspection import InspectionTask, TaskSchedule, InspectionRun, MailRecord

CN_TZ = timezone(timedelta(hours=8))

# 任务名称、执行机器、超时分钟数、计划执行时间
TASKS = [
    ("网管中心-基础资源", "网管中心1", 15, ["07:30", "11:30", "16:30"]),
    ("网管中心-网络安全", "网管中心1", 20, ["08:30", "11:30", "15:30"]),
    ("网管中心-北京通业务系统", "网管中心2", 10, ["07:45", "16:45"]),
    ("权益平台（政务外网）-基础资源", "网管中心2", 90, ["08:00", "12:00", "14:30"]),
    ("权益平台（政务外网）-网络安全", "网管中心2", 10, ["09:15", "11:15", "16:00"]),
    ("权益平台（政务外网）-系统负载", "网管中心2", 20, ["09:30"]),
    ("权益平台（互联网）-网络安全", "腾讯云1", 10, ["08:00", "11:00", "15:30"]),
    ("权益平台（互联网）-基础资源", "腾讯云1", 45, ["08:10", "12:10", "16:00"]),
    ("综合系统（腾讯云）-网络安全", "腾讯云2", 15, ["08:00", "12:00", "16:00"]),
    ("民生卡业务网络专线", "腾讯云2", 10, ["08:10", "12:10", "16:10"]),
    ("综合系统（腾讯云）-基础资源", "腾讯云2", 65, ["08:30", "12:30", "15:00"])
]


def seed_tasks(session):
    """初始化巡检任务及执行计划"""
    for name, machine, timeout, times in TASKS:
        task = session.scalar(
            select(InspectionTask).where(InspectionTask.task_name == name)
        )
        if task is None:
            task = InspectionTask(
                task_name=name,
                machine_name=machine,
                enabled=True
            )
            session.add(task)
            session.flush()

        for value in times:
            clock = time.fromisoformat(value)
            schedule = session.scalar(
                select(TaskSchedule).where(
                    TaskSchedule.task_id == task.id,
                    TaskSchedule.scheduled_time == clock
                )
            )
            if schedule is None:
                session.add(TaskSchedule(
                    task_id=task.id,
                    scheduled_time=clock,
                    timeout_minutes=timeout
                ))
    session.flush()


def day_bounds(day):
    """获取指定日期的起止时间"""
    start = datetime.combine(day, time.min)
    return start, start + timedelta(days=1)


def generate_runs(session, day):
    """生成指定日期的巡检执行记录"""
    start, end = day_bounds(day)
    existing = set(session.scalars(
        select(InspectionRun.schedule_id).where(
            InspectionRun.planned_at >= start,
            InspectionRun.planned_at < end
        )
    ))

    schedules = session.scalars(
        select(TaskSchedule)
        .join(InspectionTask)
        .where(InspectionTask.enabled.is_(True))
    ).all()

    count = 0
    for schedule in schedules:
        if schedule.id in existing:
            continue
        session.add(InspectionRun(
            schedule_id=schedule.id,
            planned_at=datetime.combine(day, schedule.scheduled_time),
            timeout_minutes=schedule.timeout_minutes,
            status="no_result"
        ))
        count += 1
    session.flush()
    return count


def match_run(session, task_name, mail_time):
    """根据任务名称和邮件时间匹配执行记录"""
    start, _ = day_bounds(mail_time.date())
    rows = session.scalars(
        select(InspectionRun)
        .join(TaskSchedule)
        .join(InspectionTask)
        .where(
            InspectionTask.task_name == task_name,
            InspectionRun.planned_at >= start,
            InspectionRun.planned_at <= mail_time
        )
    ).all()

    candidates = [
        run for run in rows
        if mail_time < run.planned_at + timedelta(
            minutes=run.timeout_minutes + 30
        )
    ]

    if len(candidates) == 1:
        return candidates[0], "matched"
    return None, "ambiguous" if candidates else "no_candidate"


def ingest_mail(session, data, raw_path):
    """邮件入库并更新巡检执行状态"""
    exists = session.scalar(
        select(MailRecord.id).where(
            MailRecord.mail_key == data["mail_key"]
        )
    )
    if exists is not None:
        return "duplicate"

    mail_time = datetime.fromisoformat(data["mail_time"])
    if mail_time.tzinfo is None:
        raise ValueError("邮件时间缺少时区")
    mail_time = mail_time.astimezone(CN_TZ).replace(tzinfo=None)

    if data["status"] not in ("success", "failed"):
        raise ValueError("未知邮件状态")

    generate_runs(session, mail_time.date())
    run, reason = match_run(session, data["task_name"], mail_time)

    record = MailRecord(
        run_id=run.id if run else None,
        mail_key=data["mail_key"],
        message_id=data["message_id"],
        sender=data["sender"],
        subject=data["subject"],
        task_name=data["task_name"],
        status=data["status"],
        mail_time=mail_time,
        error_message=data["error_message"],
        body_text=data["body_text"],
        attachments=data["attachments"],
        raw_path=raw_path,
        match_reason=reason
    )
    session.add(record)

    if run and (run.result_at is None or mail_time > run.result_at):
        run.status = data["status"]
        run.result_at = mail_time
        run.error_message = data["error_message"]

    session.flush()
    return reason


def display_status(run, now):
    """根据当前时间计算看板展示状态"""
    if run.status != "no_result":
        return run.status
    if now < run.planned_at:
        return "pending"
    if now < run.planned_at + timedelta(minutes=run.timeout_minutes):
        return "waiting"
    return "timeout"
