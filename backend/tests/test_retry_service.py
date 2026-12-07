import hashlib
import pytest
from datetime import date, datetime
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from app.models.inspection import Base, MailRecord, InspectionRun
from app.services.inspection_service import seed_tasks, ingest_mail
from app.services.retry_service import reconcile_pending_retries
from app.services.worker_service import import_pending
from app.services.worker_service import run_cycle

DAY = date(2026, 12, 7)
NOW = datetime(2026, 12, 8)
TASK = "网管中心-网络安全"

@pytest.fixture
def session_factory():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory.begin() as db:
        seed_tasks(db)
    yield factory
    engine.dispose()

@pytest.fixture
def db(session_factory):
    with session_factory.begin() as session:
        yield session

def add_mail(db, clock, status, day="2026-12-07"):
    value = f"{day}-{clock}-{status}"
    key = hashlib.sha256(value.encode()).hexdigest()
    data = {
        "mail_key": key,
        "message_id": f"<{key}@example.invalid>",
        "sender": "test@example.invalid",
        "subject": "测试巡检邮件",
        "task_name": TASK,
        "status": status,
        "mail_time": f"{day}T{clock}+08:00",
        "error_message": "测试异常" if status == "failed" else None,
        "body_text": "测试邮件",
        "attachments": [
            {"filename": "test.pdf", "size": 100}
        ] if status == "success" else []
    }
    return ingest_mail(db, data, f"storage/emails/{key}.eml")

def get_mail(db, status):
    return db.scalar(
        select(MailRecord).where(MailRecord.status == status)
    )

@pytest.mark.parametrize("reverse", [False, True])
def test_retry_match(db, reverse):
    items = [
        ("08:36:09", "failed"),
        ("10:01:00", "success")
    ]
    if reverse:
        items.reverse()
    for clock, status in items:
        add_mail(db, clock, status)

    result = reconcile_pending_retries(db, DAY, NOW)
    assert len(result) == 1
    failed = get_mail(db, "failed")
    success = get_mail(db, "success")
    assert failed.status == "failed"
    assert failed.match_reason == "matched"
    assert success.match_reason == "retry_matched"
    assert success.run_id == failed.run_id
    run = db.get(InspectionRun, success.run_id)
    assert run.status == "success"
    assert run.error_message is None
    assert run.result_at == success.mail_time

    # 重复执行不会再次关联
    assert not reconcile_pending_retries(db, DAY, NOW)

def test_retry_without_failure(db):
    add_mail(db, "10:01:00", "success")
    assert not reconcile_pending_retries(db, DAY, NOW)
    assert get_mail(db, "success").run_id is None

def test_retry_after_next_schedule(db):
    add_mail(db, "08:36:09", "failed")
    add_mail(db, "12:30:00", "success")
    assert not reconcile_pending_retries(db, DAY, NOW)

def test_retry_cross_day(db):
    add_mail(db, "08:36:09", "failed", "2026-12-06")
    add_mail(db, "10:01:00", "success")
    assert not reconcile_pending_retries(db, date(2026, 12, 6), NOW)

def test_retry_before_start_date(db):
    add_mail(db, "08:36:09", "failed")
    add_mail(db, "10:01:00", "success")
    assert not reconcile_pending_retries(db, date(2026, 12, 8), NOW)

def test_multiple_retry_candidates(db):
    add_mail(db, "08:36:09", "failed")
    add_mail(db, "10:01:00", "success")
    add_mail(db, "10:02:00", "success")
    assert not reconcile_pending_retries(db, DAY, NOW)

def test_previous_success(db):
    add_mail(db, "08:35:00", "success")
    add_mail(db, "08:36:09", "failed")
    add_mail(db, "10:01:00", "success")
    assert not reconcile_pending_retries(db, DAY, NOW)

def test_normal_match_priority(db):
    add_mail(db, "08:36:09", "failed")
    assert add_mail(db, "09:00:00", "success") == "matched"
    assert not reconcile_pending_retries(db, DAY, NOW)
    assert get_mail(db, "success").match_reason == "matched"

@pytest.mark.parametrize(
    "collect_error,import_error,expected",
    [(0, 0, True), (1, 0, False), (0, 1, False)]
)
def test_worker_reconciliation(
    session_factory, tmp_path, monkeypatch,
    collect_error, import_error, expected
):
    with session_factory.begin() as db:
        add_mail(db, "10:01:00", "success")
        add_mail(db, "08:36:09", "failed")

    monkeypatch.setenv("RETRY_MATCH_START_DATE", DAY.isoformat())
    monkeypatch.setenv("REPORT_STORAGE_BACKEND", "local")

    def collector():
        return {"errors": collect_error}

    def importer(factory):
        result = import_pending(
            factory, tmp_path / "emails",
            tmp_path / "reports", tmp_path
        )
        result["errors"] += import_error
        return result

    result = run_cycle(
        session_factory,
        DAY,
        clock=lambda: NOW,
        collector=collector,
        importer=importer
    )
    assert result["status"] == ("ok" if expected else "degraded")
    with session_factory() as db:
        mail = get_mail(db, "success")
        assert (mail.match_reason == "retry_matched") == expected


def test_retry_settle_window(db):
    add_mail(db, "08:36:09", "failed")
    add_mail(db, "10:01:00", "success")
    assert not reconcile_pending_retries(
        db, DAY, datetime(2026, 12, 7, 10, 5)
    )
    assert get_mail(db, "success").run_id is None
    assert len(reconcile_pending_retries(
        db, DAY, datetime(2026, 12, 7, 11, 40)
    )) == 1
