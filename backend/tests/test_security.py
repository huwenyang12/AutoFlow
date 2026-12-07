
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.main import app
from app.db.session import get_db
from app.models.inspection import Base, MailRecord
from app.models.user import User, UserSession
from app.core.security import (
    COOKIE_NAME, LoginLimiter, hash_password,
    token_digest, utc_now
)

class TestSecurity(unittest.TestCase):
    PASSWORD = "test-only-password-2026"
    HEADERS = {"X-AutoFlow-CSRF": "1"}
    PDF_DATA = b"%PDF-1.4\nTest attachment\n%%EOF"

    @classmethod
    def setUpClass(cls):
        cls.password_hash = hash_password(cls.PASSWORD)

    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool
        )
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)

        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.report_dir = self.root / "storage" / "reports"
        self.report_dir.mkdir(parents=True)
        self.report = self.report_dir / "test.pdf"
        self.report.write_bytes(self.PDF_DATA)

        with self.Session.begin() as db:
            db.add(User(
                username="admin",
                password_hash=self.password_hash,
                enabled=True,
                created_at=utc_now()
            ))
            record = MailRecord(
                mail_key="a" * 64,
                message_id="<security-test@example.invalid>",
                sender="test@example.invalid",
                subject="测试巡检报告",
                task_name="测试巡检任务",
                status="success",
                mail_time=datetime(2026, 12, 1, 9, 0),
                body_text="测试邮件正文",
                attachments=[{
                    "filename": "测试报告.pdf",
                    "path": "storage/reports/test.pdf",
                    "size": len(self.PDF_DATA)
                }],
                raw_path="storage/emails/test.eml",
                match_reason="no_candidate"
            )
            db.add(record)
            db.flush()
            self.mail_id = record.id

        def override_db():
            with self.Session() as db:
                yield db

        app.dependency_overrides[get_db] = override_db
        self.addCleanup(app.dependency_overrides.clear)

        patches = [
            patch.dict("os.environ", {
                "COOKIE_SECURE": "true",
                "SESSION_HOURS": "8"
            }),
            patch("app.api.auth.login_limiter", LoginLimiter()),
            patch("app.api.reports.ROOT_DIR", self.root),
            patch("app.api.reports.REPORT_DIR", self.report_dir)
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)

        self.client = TestClient(app, base_url="https://testserver")
        self.addCleanup(self.client.close)
        self.report_url = f"/api/mails/{self.mail_id}/attachments/0"

    def login(self, password=None):
        return self.client.post(
            "/api/auth/login",
            json={
                "username": "admin",
                "password": password if password is not None else self.PASSWORD
            },
            headers=self.HEADERS
        )

    def test_unauthorized(self):
        paths = [
            "/api/dashboard/overview",
            "/api/dashboard/matrix",
            "/api/dashboard/trend",
            "/api/tasks",
            "/api/runs",
            "/api/runs/1",
            "/api/mails",
            f"/api/mails/{self.mail_id}",
            "/api/alerts",
            "/api/worker/status",
            self.report_url,
            "/api/auth/me"
        ]
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.client.get("/api/health").status_code, 200)

    def test_login_success(self):
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["username"], "admin")
        self.assertNotIn("password_hash", response.json())

        cookie = response.headers["set-cookie"].lower()
        self.assertIn("httponly", cookie)
        self.assertIn("secure", cookie)
        self.assertIn("samesite=strict", cookie)

        token = self.client.cookies.get(COOKIE_NAME)
        with self.Session() as db:
            session = db.get(UserSession, token_digest(token))
            self.assertIsNotNone(session)
            self.assertGreater(session.expires_at, utc_now())

        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)
        self.assertEqual(self.client.get("/api/tasks").status_code, 200)

    def test_wrong_password(self):
        response = self.login("incorrect-password")
        self.assertEqual(response.status_code, 401)
        self.assertIsNone(self.client.cookies.get(COOKIE_NAME))

    def test_logout(self):
        self.login()
        token = self.client.cookies.get(COOKIE_NAME)
        response = self.client.post(
            "/api/auth/logout", headers=self.HEADERS
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

        with self.Session() as db:
            self.assertIsNone(db.get(UserSession, token_digest(token)))

        response = self.client.get(
            "/api/auth/me",
            headers={"Cookie": f"{COOKIE_NAME}={token}"}
        )
        self.assertEqual(response.status_code, 401)

    def test_expired_session(self):
        self.login()
        with self.Session.begin() as db:
            session = db.scalar(select(UserSession))
            session.expires_at = utc_now() - timedelta(seconds=1)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

    def test_disabled_user(self):
        self.login()
        with self.Session.begin() as db:
            user = db.scalar(select(User))
            user.enabled = False
        self.assertEqual(self.client.get("/api/tasks").status_code, 401)
        self.assertEqual(self.login().status_code, 401)

    def test_csrf_protection(self):
        response = self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": self.PASSWORD}
        )
        self.assertEqual(response.status_code, 403)

        self.login()
        self.assertEqual(
            self.client.post("/api/auth/logout").status_code, 403
        )
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)

    def test_report_preview(self):
        self.login()
        response = self.client.get(self.report_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "application/pdf")
        self.assertTrue(response.headers["content-disposition"].startswith("inline"))
        self.assertEqual(response.content, self.PDF_DATA)

    def test_report_download(self):
        self.login()
        response = self.client.get(self.report_url + "?download=true")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-disposition"].startswith("attachment"))
        self.assertEqual(response.content, self.PDF_DATA)

    def test_report_not_found(self):
        self.login()
        response = self.client.get(
            f"/api/mails/{self.mail_id}/attachments/99"
        )
        self.assertEqual(response.status_code, 404)
        self.report.unlink()
        self.assertEqual(self.client.get(self.report_url).status_code, 404)

    def test_report_path_traversal(self):
        self.login()
        outside = self.root / "private.pdf"
        outside.write_bytes(self.PDF_DATA)

        with self.Session.begin() as db:
            record = db.get(MailRecord, self.mail_id)
            record.attachments = [{
                "filename": "private.pdf",
                "path": "storage/reports/../../private.pdf",
                "size": len(self.PDF_DATA)
            }]

        response = self.client.get(self.report_url)
        self.assertEqual(response.status_code, 404)
        self.assertNotEqual(response.content, self.PDF_DATA)

    def test_login_rate_limit(self):
        with patch("app.api.auth.login_limiter", LoginLimiter(limit=2)):
            self.assertEqual(self.login("wrong").status_code, 401)
            self.assertEqual(self.login("wrong").status_code, 401)
            self.assertEqual(self.login().status_code, 429)

    
    def set_cos_attachment(self):
        import hashlib
        digest = hashlib.sha256(self.PDF_DATA).hexdigest()
        with self.Session.begin() as db:
            record = db.get(MailRecord, self.mail_id)
            record.attachments = [{
                "filename": "模拟报告.pdf",
                "storage": "cos",
                "key": f"reports/{record.mail_key}/{digest}.pdf",
                "sha256": digest,
                "size": len(self.PDF_DATA)
            }]

    def test_cos_report_preview(self):
        self.set_cos_attachment()
        self.login()
        with patch(
            "app.api.reports.read_cos_report",
            return_value=self.PDF_DATA
        ):
            response = self.client.get(self.report_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, self.PDF_DATA)
        self.assertTrue(
            response.headers["content-disposition"].startswith("inline")
        )

    def test_cos_report_download(self):
        self.set_cos_attachment()
        self.login()
        with patch(
            "app.api.reports.read_cos_report",
            return_value=self.PDF_DATA
        ):
            response = self.client.get(self.report_url + "?download=true")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, self.PDF_DATA)
        self.assertTrue(
            response.headers["content-disposition"].startswith("attachment")
        )

    def test_cos_report_unauthorized(self):
        self.set_cos_attachment()
        with patch("app.api.reports.read_cos_report") as reader:
            response = self.client.get(self.report_url)
            self.assertEqual(response.status_code, 401)
            reader.assert_not_called()

    def test_storage_unauthorized(self):
        response = self.client.get("/api/ops/storage")
        self.assertEqual(response.status_code, 401)

    def test_storage_authorized(self):
        self.login()
        with patch("app.api.ops.STORAGE_DIR", self.root / "storage"):
            response = self.client.get("/api/ops/storage")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("disk", data)
        self.assertIn("folders", data)
        self.assertEqual(data["folders"]["reports"]["file_count"], 1)
        self.assertEqual(
            data["folders"]["reports"]["size_bytes"],
            len(self.PDF_DATA)
        )
    
    def test_backup_unauthorized(self):
        response = self.client.get("/api/ops/backup")
        self.assertEqual(response.status_code, 401)

    def test_backup_authorized(self):
        self.login()
        path = self.root / "missing-backup-status.json"
        with patch("app.api.ops.BACKUP_STATUS_FILE", path):
            response = self.client.get("/api/ops/backup")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["state"], "unavailable")

    def test_quality_unauthorized(self):
        response = self.client.get("/api/dashboard/quality")
        self.assertEqual(response.status_code, 401)

if __name__ == "__main__":
    unittest.main()
