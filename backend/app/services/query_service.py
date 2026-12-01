
from collections import Counter, defaultdict
from datetime import date, timedelta
from sqlalchemy import select, func, case, literal_column
from sqlalchemy.orm import defer
from app.models.inspection import InspectionTask, TaskSchedule, InspectionRun, MailRecord
from app.services.inspection_service import day_bounds, display_status

def run_query():
    """巡检执行记录基础关联查询"""
    return (
        select(
            InspectionRun,
            InspectionTask.id.label("task_id"),
            InspectionTask.task_name,
            InspectionTask.machine_name
        )
        .select_from(InspectionRun)
        .join(TaskSchedule, InspectionRun.schedule_id == TaskSchedule.id)
        .join(InspectionTask, TaskSchedule.task_id == InspectionTask.id)
    )

def filter_by_date(stmt, column, start_date, end_date):
    """按日期范围筛选，包含开始和结束日期"""
    start, _ = day_bounds(start_date)
    _, end = day_bounds(end_date)
    return stmt.where(column >= start, column < end)

def serialize_run(row, now):
    """将数据库查询结果转换成接口响应"""
    run = row[0]
    return {
        "id": run.id,
        "task_id": row.task_id,
        "schedule_id": run.schedule_id,
        "task_name": row.task_name,
        "machine_name": row.machine_name,
        "planned_at": run.planned_at,
        "result_at": run.result_at,
        "timeout_minutes": run.timeout_minutes,
        "status": display_status(run, now),
        "error_message": run.error_message
    }

def summarize(day, rows, now):
    """计算指定日期的巡检统计"""
    counts = Counter(display_status(row[0], now) for row in rows)
    total = len(rows)
    success = counts["success"]
    failed = counts["failed"]
    reported = success + failed
    return {
        "date": day,
        "total_tasks": len({row.task_id for row in rows}),
        "total": total,
        "success": success,
        "failed": failed,
        "pending": counts["pending"],
        "waiting": counts["waiting"],
        "timeout": counts["timeout"],
        "success_rate": round(success / reported * 100, 2) if reported else None,
        "completion_rate": round(reported / total * 100, 2) if total else None
    }

def get_overview(db, day, now):
    """获取每日巡检概览"""
    stmt = filter_by_date(run_query(), InspectionRun.planned_at, day, day)
    rows = db.execute(stmt).all()
    return summarize(day, rows, now)

def get_matrix(db, day, now):
    """获取每日巡检任务状态矩阵"""
    stmt = filter_by_date(run_query(), InspectionRun.planned_at, day, day)
    stmt = stmt.order_by(InspectionTask.id, InspectionRun.planned_at)
    groups = {}
    for row in db.execute(stmt):
        item = serialize_run(row, now)
        if row.task_id not in groups:
            groups[row.task_id] = {
                "task_id": row.task_id,
                "task_name": row.task_name,
                "machine_name": row.machine_name,
                "runs": []
            }
        groups[row.task_id]["runs"].append(item)
    return {"date": day, "items": list(groups.values())}

def get_trend(db, end_date, days, now):
    """获取最近N天巡检趋势"""
    start_date = end_date - timedelta(days=days - 1)
    stmt = filter_by_date(
        run_query(), InspectionRun.planned_at, start_date, end_date
    )
    groups = defaultdict(list)
    for row in db.execute(stmt):
        groups[row[0].planned_at.date()].append(row)
    result = []
    for i in range(days):
        day = start_date + timedelta(days=i)
        result.append(summarize(day, groups[day], now))
    return result

def get_tasks(db, enabled=None):
    """查询任务及执行计划"""
    stmt = select(InspectionTask).order_by(InspectionTask.id)
    if enabled is not None:
        stmt = stmt.where(InspectionTask.enabled == enabled)
    tasks = db.scalars(stmt).all()
    schedules = db.scalars(
        select(TaskSchedule).order_by(TaskSchedule.scheduled_time)
    ).all()
    groups = defaultdict(list)
    for schedule in schedules:
        groups[schedule.task_id].append(schedule)
    return [{
        "id": task.id,
        "task_name": task.task_name,
        "machine_name": task.machine_name,
        "enabled": task.enabled,
        "schedules": groups[task.id]
    } for task in tasks]

def status_expression(db, now):
    """生成与display_status一致的SQL状态表达式"""
    dialect = db.get_bind().dialect.name
    if dialect == "sqlite":
        deadline = func.datetime(
            InspectionRun.planned_at,
            func.printf("+%d minutes", InspectionRun.timeout_minutes)
        )
        waiting_condition = deadline > now.strftime("%Y-%m-%d %H:%M:%S")
    else:
        deadline = func.timestampadd(
            literal_column("MINUTE"),
            InspectionRun.timeout_minutes,
            InspectionRun.planned_at
        )
        waiting_condition = deadline > now
    return case(
        (InspectionRun.status != "no_result", InspectionRun.status),
        (InspectionRun.planned_at > now, "pending"),
        (waiting_condition, "waiting"),
        else_="timeout"
    )

def paginate(db, stmt, page, page_size):
    """通用数据库分页查询"""
    count_stmt = select(func.count()).select_from(
        stmt.order_by(None).subquery()
    )
    total = db.scalar(count_stmt) or 0
    offset = (page - 1) * page_size
    rows = db.execute(
        stmt.offset(offset).limit(page_size)
    ).all()
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size,
        "items": rows
    }

def get_runs(db, start_date, end_date, now, page, page_size,
             task_id=None, status=None, keyword=None):
    """巡检记录筛选及分页"""
    stmt = filter_by_date(
        run_query(), InspectionRun.planned_at, start_date, end_date
    )
    if task_id is not None:
        stmt = stmt.where(InspectionTask.id == task_id)
    if status:
        stmt = stmt.where(status_expression(db, now) == status)
    if keyword:
        stmt = stmt.where(
            InspectionTask.task_name.contains(keyword, autoescape=True)
        )
    stmt = stmt.order_by(
        InspectionRun.planned_at.desc(),
        InspectionRun.id.desc()
    )
    result = paginate(db, stmt, page, page_size)
    result["items"] = [
        serialize_run(row, now) for row in result["items"]
    ]
    return result

def get_run_detail(db, run_id, now):
    """查询单次执行详情及全部关联邮件"""
    row = db.execute(
        run_query().where(InspectionRun.id == run_id)
    ).first()
    if row is None:
        return None
    result = serialize_run(row, now)
    result["mails"] = db.scalars(
        select(MailRecord)
        .options(defer(MailRecord.body_text))
        .where(MailRecord.run_id == run_id)
        .order_by(MailRecord.mail_time, MailRecord.id)
    ).all()
    return result

def get_mails(db, start_date, end_date, page, page_size,
              matched=None, status=None, keyword=None):
    """邮件记录筛选及分页"""
    stmt = select(MailRecord).options(
        defer(MailRecord.body_text),
        defer(MailRecord.attachments)
    )
    stmt = filter_by_date(stmt, MailRecord.mail_time, start_date, end_date)
    if matched is True:
        stmt = stmt.where(MailRecord.run_id.is_not(None))
    elif matched is False:
        stmt = stmt.where(MailRecord.run_id.is_(None))
    if status:
        stmt = stmt.where(MailRecord.status == status)
    if keyword:
        stmt = stmt.where(
            MailRecord.task_name.contains(keyword, autoescape=True)
        )
    stmt = stmt.order_by(MailRecord.mail_time.desc(), MailRecord.id.desc())
    result = paginate(db, stmt, page, page_size)
    result["items"] = [row[0] for row in result["items"]]
    return result

def get_mail_detail(db, mail_id):
    """查询单封邮件详情"""
    return db.get(MailRecord, mail_id)
