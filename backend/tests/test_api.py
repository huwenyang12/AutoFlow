
import unittest
from datetime import datetime
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.main import app
from app.db.session import get_db
from app.api.deps import now_cn
from app.models.inspection import Base
from app.services.inspection_service import seed_tasks, ingest_mail
from app.core.security import require_user
from app.models.user import User

class TestAPI(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool
        )
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        with self.Session.begin() as db:
            seed_tasks(db)
            ingest_mail(db, self.make_mail(
                "a" * 64,
                "网管中心-网络安全",
                "failed",
                "2026-11-30 08:35:36+08:00"
            ), "test_failed.eml")
            ingest_mail(db, self.make_mail(
                "b" * 64,
                "权益平台（政务外网）-网络安全",
                "success",
                "2026-12-01 09:17:07+08:00"
            ), "test_success.eml")
        def override_db():
            with self.Session() as db:
                yield db
        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[now_cn] = lambda: datetime(2026, 12, 1, 10, 0)
        app.dependency_overrides[require_user] = lambda: User(
            id=1,
            username="test_user",
            enabled=True
        )
        self.addCleanup(app.dependency_overrides.clear)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    @staticmethod
    def make_mail(key, task_name, status, mail_time):
        return {
            "mail_key": key,
            "message_id": f"<{key}@example.invalid>",
            "sender": "test@example.invalid",
            "subject": task_name + ("巡检报告" if status == "success" else "运行失败通知"),
            "task_name": task_name,
            "status": status,
            "mail_time": mail_time,
            "error_message": "查找控件超时" if status == "failed" else None,
            "body_text": "测试巡检邮件",
            "attachments": []
        }

    def test_health(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["database"], "connected")

    def test_overview(self):
        response = self.client.get("/api/dashboard/overview")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["total_tasks"], 11)
        self.assertEqual(data["total"], 30)
        self.assertEqual(data["success"], 1)
        self.assertEqual(data["failed"], 0)
        self.assertEqual(sum(data[k] for k in (
            "success", "failed", "timeout", "pending", "waiting"
        )), 30)
        empty = self.client.get(
            "/api/dashboard/overview?date=2026-12-02"
        ).json()
        self.assertEqual(empty["total"], 0)
        self.assertIsNone(empty["success_rate"])

    def test_matrix(self):
        response = self.client.get("/api/dashboard/matrix")
        self.assertEqual(response.status_code, 200)
        items = response.json()["items"]
        self.assertEqual(len(items), 11)
        self.assertEqual(sum(len(x["runs"]) for x in items), 30)

    def test_trend(self):
        response = self.client.get("/api/dashboard/trend?days=7")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 7)
        self.assertEqual(data[-1]["success"], 1)
        self.assertEqual(data[-2]["failed"], 1)

    def test_tasks(self):
        response = self.client.get("/api/tasks")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 11)
        self.assertEqual(sum(len(x["schedules"]) for x in data), 30)

    def test_pagination(self):
        first = self.client.get(
            "/api/runs?page=1&page_size=10"
        ).json()
        second = self.client.get(
            "/api/runs?page=2&page_size=10"
        ).json()
        self.assertEqual(first["total"], 30)
        self.assertEqual(first["total_pages"], 3)
        self.assertEqual(len(first["items"]), 10)
        self.assertEqual(len(second["items"]), 10)
        first_ids = {x["id"] for x in first["items"]}
        second_ids = {x["id"] for x in second["items"]}
        self.assertFalse(first_ids & second_ids)

    def test_status_filter(self):
        response = self.client.get(
            "/api/runs?start_date=2026-11-30&status=failed"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)
        timeout = self.client.get("/api/runs?status=timeout").json()
        self.assertGreater(timeout["total"], 0)
        self.assertTrue(all(
            item["status"] == "timeout" for item in timeout["items"]
        ))

    def test_run_detail(self):
        data = self.client.get("/api/runs?status=success").json()
        run_id = data["items"][0]["id"]
        response = self.client.get(f"/api/runs/{run_id}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "success")
        self.assertEqual(len(response.json()["mails"]), 1)

    def test_mails(self):
        response = self.client.get(
            "/api/mails?start_date=2026-11-30&end_date=2026-12-01&matched=true"
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["total"], 2)
        mail_id = data["items"][0]["id"]
        detail = self.client.get(f"/api/mails/{mail_id}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["body_text"], "测试巡检邮件")
        self.assertNotIn("raw_path", detail.json())

    def test_invalid_request(self):
        self.assertEqual(self.client.get("/api/runs?page=0").status_code, 422)
        self.assertEqual(self.client.get("/api/runs?status=unknown").status_code, 422)
        self.assertEqual(self.client.get("/api/runs/999999").status_code, 404)
        self.assertEqual(self.client.get("/api/mails/999999").status_code, 404)
        self.assertEqual(self.client.get(
            "/api/runs?start_date=2026-12-02&end_date=2026-12-01"
        ).status_code, 422)

    
    def test_quality_overview(self):
        response = self.client.get(
            "/api/dashboard/quality"
            "?start_date=2026-11-30&end_date=2026-12-01"
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["total_runs"], 60)
        self.assertEqual(data["first_success"], 1)
        self.assertEqual(data["first_failed"], 1)
        self.assertEqual(data["first_success_rate"], 50)
        self.assertEqual(data["recovered"], 0)

    def test_quality_invalid_range(self):
        response = self.client.get(
            "/api/dashboard/quality"
            "?start_date=2026-12-02&end_date=2026-12-01"
        )
        self.assertEqual(response.status_code, 422)

if __name__ == "__main__":
    unittest.main()
