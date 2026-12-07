from collections import defaultdict
from sqlalchemy import select, and_
from app.models.inspection import InspectionRun, MailRecord
from app.services.inspection_service import day_bounds

def calculate_rate(numerator, denominator):
    if denominator == 0:
        return None
    return round(numerator / denominator * 100, 2)

def get_quality_overview(db, start_date, end_date):
    """根据巡检计划和关联邮件统计运维质量"""
    start, _ = day_bounds(start_date)
    _, end = day_bounds(end_date)
    rows = db.execute(
        select(
            InspectionRun.id.label("run_id"),
            InspectionRun.status.label("run_status"),
            MailRecord.id.label("mail_id"),
            MailRecord.status.label("mail_status"),
            MailRecord.mail_time,
            MailRecord.match_reason
        )
        .outerjoin(
            MailRecord,
            and_(
                MailRecord.run_id == InspectionRun.id,
                MailRecord.status.in_(("success", "failed"))
            )
        )
        .where(
            InspectionRun.planned_at >= start,
            InspectionRun.planned_at < end
        )
        .order_by(
            InspectionRun.id,
            MailRecord.mail_time,
            MailRecord.id
        )
    ).all()

    runs = {}
    mail_groups = defaultdict(list)
    for row in rows:
        runs[row.run_id] = row.run_status
        if row.mail_id is not None:
            mail_groups[row.run_id].append(row)

    first_success = 0
    first_failed = 0
    first_ambiguous = 0
    no_feedback = 0
    recovered = 0
    retry_matched = 0
    recovery_seconds = []

    for run_id, status in runs.items():
        mails = mail_groups[run_id]
        if not mails:
            no_feedback += 1
            continue

        if any(
            mail.match_reason == "retry_matched"
            for mail in mails
        ):
            retry_matched += 1

        first_time = mails[0].mail_time
        first_statuses = {
            mail.mail_status for mail in mails
            if mail.mail_time == first_time
        }

        if len(first_statuses) != 1:
            first_ambiguous += 1
            continue

        if "success" in first_statuses:
            first_success += 1
            continue

        first_failed += 1
        success = next(
            (
                mail for mail in mails
                if mail.mail_status == "success"
                and mail.mail_time > first_time
            ),
            None
        )

        if success is not None and status == "success":
            recovered += 1
            recovery_seconds.append(
                (success.mail_time - first_time).total_seconds()
            )

    total = len(runs)
    final_success = sum(
        status == "success" for status in runs.values()
    )
    final_failed = sum(
        status == "failed" for status in runs.values()
    )
    known_first = first_success + first_failed

    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "total_runs": total,
        "first_success": first_success,
        "first_failed": first_failed,
        "first_ambiguous": first_ambiguous,
        "no_feedback": no_feedback,
        "first_result_count": known_first,
        "first_success_rate": calculate_rate(
            first_success, known_first
        ),
        "final_success": final_success,
        "final_failed": final_failed,
        "final_success_rate": calculate_rate(
            final_success, total
        ),
        "recovered": recovered,
        "retry_matched": retry_matched,
        "recovery_rate": calculate_rate(
            recovered, first_failed
        ),
        "avg_recovery_seconds": round(
            sum(recovery_seconds) / len(recovery_seconds), 2
        ) if recovery_seconds else None
    }
