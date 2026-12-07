import hashlib
import pytest
from datetime import date
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.models.inspection import Base
from app.services.inspection_service import seed_tasks, ingest_mail
from app.services.retry_service import reconcile_pending_retries
from app.services.quality_service import get_quality_overview
from datetime import datetime

DAY = date(2026, 12, 7)
TASK = "网管中心-网络安全"

@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    with Session.begin() as session:
        seed_tasks(session)
        yield session
    engine.dispose()

def add_mail(db, clock, status, day=DAY):
    key = hashlib.sha256(
        f"{day}-{clock}-{status}".encode()
    ).hexdigest()
    data = {
        "mail_key": key,
        "message_id": f"<{key}@example.invalid>",
        "sender": "test@example.invalid",
        "subject": "质量统计测试",
        "task_name": TASK,
        "status": status,
        "mail_time": f"{day}T{clock}+08:00",
        "error_message": "模拟异常" if status == "failed" else None,
        "body_text": "测试邮件",
        "attachments": [
            {"filename": "test.pdf", "size": 100}
        ] if status == "success" else []
    }
    return ingest_mail(db, data, f"{key}.eml")

def test_empty_quality(db):
    result = get_quality_overview(db, DAY, DAY)
    assert result["total_runs"] == 0
    assert result["first_success_rate"] is None
    assert result["final_success_rate"] is None
    assert result["avg_recovery_seconds"] is None

def test_first_success(db):
    add_mail(db, "08:35:00", "success")
    result = get_quality_overview(db, DAY, DAY)
    assert result["total_runs"] == 30
    assert result["first_success"] == 1
    assert result["first_failed"] == 0
    assert result["first_success_rate"] == 100
    assert result["final_success_rate"] == 3.33
    assert result["no_feedback"] == 29

def test_unrecovered_failure(db):
    add_mail(db, "08:36:09", "failed")
    result = get_quality_overview(db, DAY, DAY)
    assert result["first_failed"] == 1
    assert result["final_failed"] == 1
    assert result["recovered"] == 0
    assert result["recovery_rate"] == 0
    assert result["avg_recovery_seconds"] is None

def test_normal_window_recovery(db):
    add_mail(db, "08:35:00", "failed")
    add_mail(db, "09:00:00", "success")
    result = get_quality_overview(db, DAY, DAY)
    assert result["first_failed"] == 1
    assert result["final_success"] == 1
    assert result["recovered"] == 1
    assert result["retry_matched"] == 0
    assert result["avg_recovery_seconds"] == 1500

def test_retry_recovery(db):
    add_mail(db, "08:36:09", "failed")
    add_mail(db, "10:01:00", "success")
    reconcile_pending_retries(
        db, DAY, datetime(2026, 12, 7, 11, 40)
    )
    result = get_quality_overview(db, DAY, DAY)
    assert result["first_failed"] == 1
    assert result["final_success"] == 1
    assert result["recovered"] == 1
    assert result["retry_matched"] == 1
    assert result["avg_recovery_seconds"] == 5091

def test_repeated_success(db):
    add_mail(db, "08:35:00", "success")
    add_mail(db, "08:40:00", "success")
    result = get_quality_overview(db, DAY, DAY)
    assert result["first_success"] == 1
    assert result["final_success"] == 1
    assert result["recovered"] == 0

def test_unmatched_mail_excluded(db):
    add_mail(db, "10:01:00", "success")
    result = get_quality_overview(db, DAY, DAY)
    assert result["first_success"] == 0
    assert result["final_success"] == 0
    assert result["no_feedback"] == 30

def test_date_range(db):
    add_mail(db, "08:35:00", "success", date(2026, 12, 6))
    add_mail(db, "08:35:00", "failed")
    result = get_quality_overview(
        db, date(2026, 12, 6), DAY
    )
    assert result["total_runs"] == 60
    assert result["first_success"] == 1
    assert result["first_failed"] == 1
    assert result["first_success_rate"] == 50

def test_ambiguous_first_result(db):
    add_mail(db, "08:35:00", "success")
    add_mail(db, "08:35:00", "failed")
    result = get_quality_overview(db, DAY, DAY)
    assert result["first_ambiguous"] == 1
    assert result["first_result_count"] == 0
    assert result["first_success_rate"] is None
