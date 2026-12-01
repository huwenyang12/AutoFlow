
import argparse
from collections import Counter
from datetime import datetime, date
from pathlib import Path
from sqlalchemy import select, func
from app.db.session import SessionLocal
from app.collectors.mail_parser import ROOT_DIR, EMAIL_DIR, parse_eml
from app.models.inspection import InspectionTask, TaskSchedule, InspectionRun
from app.services.inspection_service import (
    CN_TZ, seed_tasks, generate_runs,
    ingest_mail, day_bounds, display_status
)


def import_emails():
    """批量导入本地巡检邮件"""
    counts = Counter()
    for file_path in sorted(EMAIL_DIR.glob("*.eml")):
        try:
            data = parse_eml(file_path)
            for attachment in data["attachments"]:
                attachment["path"] = Path(
                    attachment["path"]
                ).relative_to(ROOT_DIR).as_posix()

            raw_path = file_path.relative_to(ROOT_DIR).as_posix()
            with SessionLocal.begin() as session:
                result = ingest_mail(session, data, raw_path)
            counts[result] += 1
            print(f"{result}: {data['task_name']} - {data['status']}")
        except Exception as exc:
            counts["error"] += 1
            print(f"导入失败：{file_path.name}，原因：{exc}")

    print(f"导入结果：{dict(counts)}")
    return counts


def show_runs(session, day):
    """查询指定日期的巡检执行记录"""
    start, end = day_bounds(day)
    rows = session.execute(
        select(InspectionTask.task_name, InspectionRun)
        .join(TaskSchedule, TaskSchedule.task_id == InspectionTask.id)
        .join(InspectionRun, InspectionRun.schedule_id == TaskSchedule.id)
        .where(
            InspectionRun.planned_at >= start,
            InspectionRun.planned_at < end
        )
        .order_by(InspectionRun.planned_at)
    ).all()

    now = datetime.now(CN_TZ).replace(tzinfo=None)
    counts = Counter()
    for name, run in rows:
        status = display_status(run, now)
        counts[status] += 1
        print(f"{run.planned_at:%H:%M} | {name} | {status}")

    print(f"计划总数：{len(rows)}")
    print(f"状态统计：{dict(counts)}")


def main():
    parser = argparse.ArgumentParser(description="AutoFlow项目管理工具")
    parser.add_argument("action", choices=["seed", "generate", "import", "show"])
    parser.add_argument(
        "--date",
        type=date.fromisoformat,
        default=datetime.now(CN_TZ).date()
    )
    args = parser.parse_args()

    if args.action == "seed":
        with SessionLocal.begin() as session:
            seed_tasks(session)
            tasks = session.scalar(select(func.count()).select_from(InspectionTask))
            schedules = session.scalar(select(func.count()).select_from(TaskSchedule))
        print(f"初始化完成：{tasks}项任务，{schedules}个执行计划")
        return 0

    with SessionLocal() as session:
        if session.scalar(select(TaskSchedule.id).limit(1)) is None:
            raise RuntimeError("请先执行seed初始化巡检计划")

    if args.action == "generate":
        with SessionLocal.begin() as session:
            count = generate_runs(session, args.date)
        print(f"{args.date} 新增巡检执行记录：{count}条")
    elif args.action == "import":
        counts = import_emails()
        return 1 if counts["error"] else 0
    elif args.action == "show":
        with SessionLocal() as session:
            show_runs(session, args.date)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
