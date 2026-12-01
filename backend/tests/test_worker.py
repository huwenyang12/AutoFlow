
import unittest
from datetime import date, datetime
from email.message import EmailMessage
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker
from app.models.inspection import Base, InspectionRun, MailRecord
from app.models.monitor import WorkerStatus, InspectionAlert
from app.services.inspection_service import seed_tasks, generate_runs
from app.services.worker_service import (
    import_pending, monitor_alerts, run_cycle
)

class TestWorker(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.day = date(2026, 12, 1)
        self.now = datetime(2026, 12, 1, 8, 36)

        with self.Session.begin() as db:
            seed_tasks(db)

    def empty_importer(self, session_factory):
        return {
            "imported": 0,
            "skipped": 0,
            "unmatched": 0,
            "errors": 0
        }

    def test_cycle_idempotent(self):
        collector = Mock()

        for _ in range(2):
            result = run_cycle(
                self.Session,
                self.day,
                local_only=True,
                clock=lambda: self.now,
                collector=collector,
                importer=self.empty_importer
            )
            self.assertEqual(result["status"], "local_only")

        collector.assert_not_called()

        with self.Session() as db:
            count = db.scalar(
                select(func.count()).select_from(InspectionRun)
            )
            self.assertEqual(count, 30)
            state = db.get(WorkerStatus, 1)
            self.assertEqual(state.status, "local_only")
            self.assertEqual(state.last_finished_at, self.now)
            self.assertIsNone(state.last_sync_at)

    def test_alert_lifecycle(self):
        with self.Session.begin() as db:
            generate_runs(db, self.day)
            run = db.scalar(select(InspectionRun).where(
                InspectionRun.planned_at == datetime(2026, 12, 1, 7, 30)
            ))
            self.assertIsNotNone(run)

            monitor_alerts(db, self.day, self.now)
            alert = db.scalar(select(InspectionAlert).where(
                InspectionAlert.run_id == run.id,
                InspectionAlert.kind == "timeout"
            ))
            self.assertIsNotNone(alert)
            self.assertIsNone(alert.resolved_at)

            result = monitor_alerts(db, self.day, self.now)
            self.assertEqual(result["opened"], 0)

            run.status = "success"
            result = monitor_alerts(db, self.day, self.now)
            self.assertEqual(result["resolved"], 1)
            self.assertEqual(alert.resolved_at, self.now)

    def test_failed_alert(self):
        with self.Session.begin() as db:
            generate_runs(db, self.day)
            run = db.scalar(select(InspectionRun).where(
                InspectionRun.planned_at == datetime(2026, 12, 1, 7, 30)
            ))
            run.status = "failed"

            monitor_alerts(db, self.day, self.now, allow_timeout=False)
            alert = db.scalar(select(InspectionAlert))
            self.assertEqual(alert.kind, "failed")
            self.assertIsNone(alert.resolved_at)

    def test_collect_failure(self):
        collector = Mock(side_effect=[
            OSError("模拟邮箱连接失败"),
            {"downloaded": 0, "skipped": 0, "errors": 0}
        ])

        result = run_cycle(
            self.Session,
            self.day,
            clock=lambda: self.now,
            collector=collector,
            importer=self.empty_importer
        )
        self.assertEqual(result["status"], "degraded")

        with self.Session() as db:
            state = db.get(WorkerStatus, 1)
            self.assertIn("collect_emails", state.last_error)
            self.assertIsNone(state.last_sync_at)
            self.assertEqual(db.scalar(
                select(func.count()).select_from(InspectionAlert)
            ), 0)

        result = run_cycle(
            self.Session,
            self.day,
            clock=lambda: self.now,
            collector=collector,
            importer=self.empty_importer
        )
        self.assertEqual(result["status"], "ok")

        with self.Session() as db:
            state = db.get(WorkerStatus, 1)
            self.assertEqual(state.last_sync_at, self.now)
            self.assertIsNone(state.last_error)
            self.assertGreater(db.scalar(
                select(func.count()).select_from(InspectionAlert)
            ), 0)

    def test_import_retry(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            emails = root / "emails"
            reports = root / "reports"
            emails.mkdir()

            msg = EmailMessage()
            msg["From"] = "test@example.invalid"
            msg["Subject"] = "网管中心-网络安全运行失败通知"
            msg["Date"] = "Tue, 01 Dec 2026 08:35:36 +0800"
            msg["Message-ID"] = "<test-worker@example.invalid>"
            msg.set_content("异常信息：查找控件超时")

            path = emails / "test.eml"
            path.write_bytes(msg.as_bytes())

            with patch(
                "app.services.worker_service.ingest_mail",
                side_effect=RuntimeError("模拟入库失败")
            ):
                result = import_pending(
                    self.Session, emails, reports, root
                )
                self.assertEqual(result["errors"], 1)

            self.assertTrue(path.exists())

            result = import_pending(
                self.Session, emails, reports, root
            )
            self.assertEqual(result["imported"], 1)

            (emails / "duplicate.eml").write_bytes(path.read_bytes())
            result = import_pending(
                self.Session, emails, reports, root
            )
            self.assertEqual(result["imported"], 0)
            self.assertEqual(result["skipped"], 2)

            with self.Session() as db:
                self.assertEqual(db.scalar(
                    select(func.count()).select_from(MailRecord)
                ), 1)

if __name__ == "__main__":
    unittest.main()
