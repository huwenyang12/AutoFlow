
import unittest
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker
from app.collectors.mail_parser import parse_eml
from mail_samples import write_mail_samples
from app.models.inspection import (
    Base, InspectionTask, TaskSchedule, InspectionRun, MailRecord
)
from app.services.inspection_service import (
    seed_tasks, generate_runs, ingest_mail, match_run, display_status
)


class TestPersistence(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.temp = TemporaryDirectory()
        self.email_dir = write_mail_samples(Path(self.temp.name) / "emails")
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.engine.dispose)
        with self.Session.begin() as session:
            seed_tasks(session)

    def load_mail(self, day):
        path = next(self.email_dir.glob(f"*{day}*.eml"))
        return parse_eml(path, Path(self.temp.name) / "reports")

    def test_seed(self):
        with self.Session.begin() as session:
            seed_tasks(session)
            self.assertEqual(session.scalar(
                select(func.count()).select_from(InspectionTask)
            ), 11)
            self.assertEqual(session.scalar(
                select(func.count()).select_from(TaskSchedule)
            ), 30)

    def test_generate(self):
        with self.Session.begin() as session:
            day = date(2026, 12, 1)
            self.assertEqual(generate_runs(session, day), 30)
            self.assertEqual(generate_runs(session, day), 0)

    def test_import_and_duplicate(self):
        with self.Session.begin() as session:
            for day in ("2026-11-30", "2026-12-01"):
                data = self.load_mail(day)
                self.assertEqual(ingest_mail(session, data, "test.eml"), "matched")
                self.assertEqual(ingest_mail(session, data, "test.eml"), "duplicate")
            self.assertEqual(session.scalar(
                select(func.count()).select_from(MailRecord)
            ), 2)
            self.assertEqual(session.scalar(
                select(func.count()).select_from(InspectionRun)
            ), 60)

    def test_retry(self):
        data = self.load_mail("2026-11-30")
        with self.Session.begin() as session:
            ingest_mail(session, data, "failed.eml")
            success = dict(
                data,
                mail_key="a" * 64,
                status="success",
                mail_time="2026-11-30 08:45:00+08:00",
                error_message=None
            )
            self.assertEqual(
                ingest_mail(session, success, "retry.eml"), "matched"
            )
            older = dict(
                data,
                mail_key="b" * 64,
                mail_time="2026-11-30 08:34:00+08:00"
            )
            ingest_mail(session, older, "older.eml")
            run, _ = match_run(
                session, data["task_name"], datetime(2026, 11, 30, 8, 45)
            )
            self.assertEqual(run.status, "success")
            self.assertEqual(session.scalar(
                select(func.count()).select_from(MailRecord)
            ), 3)

    def test_unmatched(self):
        data = self.load_mail("2026-11-30")
        data["task_name"] = "未知巡检任务"
        with self.Session.begin() as session:
            result = ingest_mail(session, data, "unknown.eml")
            self.assertEqual(result, "no_candidate")
            record = session.scalar(select(MailRecord))
            self.assertIsNone(record.run_id)

    def test_display_status(self):
        run = InspectionRun(
            planned_at=datetime(2026, 12, 1, 7, 30),
            timeout_minutes=15,
            status="no_result"
        )
        self.assertEqual(display_status(
            run, datetime(2026, 12, 1, 7, 29)
        ), "pending")
        self.assertEqual(display_status(
            run, datetime(2026, 12, 1, 7, 30)
        ), "waiting")
        self.assertEqual(display_status(
            run, datetime(2026, 12, 1, 7, 45)
        ), "timeout")


if __name__ == "__main__":
    unittest.main()
