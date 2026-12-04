import os
import hashlib
from getpass import getpass
from pathlib import Path
from datetime import datetime
from email.message import EmailMessage
from tempfile import TemporaryDirectory
from unittest.mock import patch
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.main import app
from app.db.session import get_db
from app.models.inspection import Base, MailRecord
from app.models.user import User
from app.core.security import hash_password, utc_now
from app.services.inspection_service import seed_tasks
from app.services.worker_service import import_pending

def create_test_pdf():
    """生成包含测试文字的有效PDF文件"""
    stream = b"BT /F1 18 Tf 50 750 Td (AutoFlow Storage Test) Tj ET\n"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"endstream"
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n".encode())
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode())
    pdf.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(pdf)

def create_test_mail(email_dir, pdf, backend):
    """生成模拟巡检邮件"""
    msg = EmailMessage()
    msg["From"] = "test@example.invalid"
    msg["Subject"] = "网管中心-网络安全巡检报告"
    msg["Date"] = (
        "Fri, 04 Dec 2026 08:40:00 +0800"
        if backend == "local"
        else "Fri, 04 Dec 2026 11:40:00 +0800"
    )
    msg["Message-ID"] = f"<autoflow-e2e-{backend}@example.invalid>"
    msg.set_content("AutoFlow存储集成测试，非真实业务数据")
    msg.add_attachment(
        pdf,
        maintype="application",
        subtype="pdf",
        filename="模拟巡检报告.pdf"
    )
    msg.set_boundary(f"autoflow-e2e-{backend}")
    path = email_dir / f"{backend}.eml"
    path.write_bytes(msg.as_bytes())
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    config = {
        "COS_REGION": "ap-shanghai",
        "COS_BUCKET": "autoflow-reports-1362298007",
        "COS_SECRET_ID": getpass("请输入SecretId：").strip(),
        "COS_SECRET_KEY": getpass("请输入SecretKey：").strip(),
        "COOKIE_SECURE": "true",
        "SESSION_HOURS": "8",
        "REPORT_STORAGE_BACKEND": "local"
    }
    with patch.dict(os.environ, config), TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        emails = root / "storage" / "emails"
        reports = root / "storage" / "reports"
        emails.mkdir(parents=True)
        reports.mkdir(parents=True)
        pdf = create_test_pdf()
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool
        )
        Session = sessionmaker(bind=engine)
        try:
            Base.metadata.create_all(engine)
            with Session.begin() as db:
                seed_tasks(db)
                db.add(User(
                    username="test_admin",
                    password_hash=hash_password("test-only-password-2026"),
                    enabled=True,
                    created_at=utc_now()
                ))
            print("1. 隔离测试数据库初始化成功")
            local_key = create_test_mail(emails, pdf, "local")
            result = import_pending(Session, emails, reports, root)
            print("2. 本地邮件入库：", result)
            assert result["imported"] == 1 and result["errors"] == 0
            os.environ["REPORT_STORAGE_BACKEND"] = "cos"
            cos_key = create_test_mail(emails, pdf, "cos")
            result = import_pending(Session, emails, reports, root)
            print("3. COS邮件入库：", result)
            assert result["imported"] == 1 and result["errors"] == 0
            with Session() as db:
                local_record = db.scalar(
                    select(MailRecord).where(MailRecord.mail_key == local_key)
                )
                cos_record = db.scalar(
                    select(MailRecord).where(MailRecord.mail_key == cos_key)
                )
                assert local_record.attachments[0]["storage"] == "local"
                assert cos_record.attachments[0]["storage"] == "cos"
                assert local_record.match_reason == "matched"
                assert cos_record.match_reason == "matched"
                local_id = local_record.id
                cos_id = cos_record.id
                print("4. 附件元数据及任务匹配校验成功")
                print("COS对象路径：", cos_record.attachments[0]["key"])
            assert len(list(reports.rglob("*.pdf"))) == 1
            print("5. COS附件未重复占用本地PDF存储空间")

            def override_db():
                with Session() as db:
                    yield db

            with patch.dict(app.dependency_overrides, {get_db: override_db}):
                with patch("app.api.reports.ROOT_DIR", root), patch(
                    "app.api.reports.REPORT_DIR", reports
                ), TestClient(app, base_url="https://testserver") as client:
                    cos_url = f"/api/mails/{cos_id}/attachments/0"
                    assert client.get(cos_url).status_code == 401
                    print("6. 未登录访问拦截成功")
                    response = client.post(
                        "/api/auth/login",
                        json={
                            "username": "test_admin",
                            "password": "test-only-password-2026"
                        },
                        headers={"X-AutoFlow-CSRF": "1"}
                    )
                    assert response.status_code == 200
                    print("7. 登录认证成功")
                    for name, mail_id in (("本地", local_id), ("COS", cos_id)):
                        url = f"/api/mails/{mail_id}/attachments/0"
                        response = client.get(url)
                        assert response.status_code == 200
                        assert response.content == pdf
                        assert response.headers["content-disposition"].startswith("inline")
                        response = client.get(url + "?download=true")
                        assert response.status_code == 200
                        assert response.content == pdf
                        assert response.headers["content-disposition"].startswith("attachment")
                        print(f"8. {name}PDF预览及下载验证成功")
            result = import_pending(Session, emails, reports, root)
            print("9. 重复执行验证：", result)
            assert result["imported"] == 0
            assert result["skipped"] == 2
            assert result["errors"] == 0
            with Session() as db:
                assert len(db.scalars(select(MailRecord)).all()) == 2
            print("10. 数据库去重验证成功")
            print("AutoFlow COS端到端测试全部通过")
        finally:
            engine.dispose()

if __name__ == "__main__":
    main()
