import io
import hashlib
import pytest
from unittest.mock import Mock
from app.services import cos_storage
from app.services.cos_storage import CosReportStorage
from app.services.report_storage import (
    ReportStorageError,
    ReportNotFoundError,
    ReportIntegrityError,
    LocalReportStorage,
    get_report_storage
)

MAIL_KEY = "a" * 64
PDF_DATA = b"%PDF-1.4\nAutoFlow test report\n%%EOF"

class FakeServiceError(Exception):
    def __init__(self, status, code):
        self.status = status
        self.code = code

    def get_status_code(self):
        return self.status

    def get_error_code(self):
        return self.code

@pytest.fixture
def storage(monkeypatch):
    monkeypatch.setattr(
        cos_storage, "CosServiceError", FakeServiceError
    )
    client = Mock()
    objects = {}

    def put_object(**kwargs):
        objects[kwargs["Key"]] = kwargs["Body"]
        return {}

    def get_object(**kwargs):
        key = kwargs["Key"]
        if key not in objects:
            raise FakeServiceError(404, "NoSuchKey")
        body = Mock()
        body.get_raw_stream.return_value = io.BytesIO(objects[key])
        return {"Body": body}

    client.put_object.side_effect = put_object
    client.get_object.side_effect = get_object
    return CosReportStorage(client, "test-bucket"), objects

def test_upload_pdf(storage):
    backend, objects = storage
    result = backend.save_pdf(MAIL_KEY, PDF_DATA)
    assert result["storage"] == "cos"
    assert result["sha256"] == hashlib.sha256(PDF_DATA).hexdigest()
    assert result["size"] == len(PDF_DATA)
    assert objects[result["key"]] == PDF_DATA

def test_read_pdf(storage):
    backend, _ = storage
    result = backend.save_pdf(MAIL_KEY, PDF_DATA)
    assert backend.read_pdf(result) == PDF_DATA

def test_duplicate_upload(storage):
    backend, _ = storage
    first = backend.save_pdf(MAIL_KEY, PDF_DATA)
    second = backend.save_pdf(MAIL_KEY, PDF_DATA)
    assert first == second
    assert backend.client.put_object.call_count == 1

def test_invalid_pdf(storage):
    backend, _ = storage
    with pytest.raises(ValueError):
        backend.save_pdf(MAIL_KEY, b"invalid")

def test_invalid_mail_key(storage):
    backend, _ = storage
    with pytest.raises(ValueError):
        backend.save_pdf("../private", PDF_DATA)

def test_missing_object(storage):
    backend, objects = storage
    result = backend.save_pdf(MAIL_KEY, PDF_DATA)
    objects.clear()
    with pytest.raises(ReportNotFoundError):
        backend.read_pdf(result)

def test_corrupted_object(storage):
    backend, objects = storage
    result = backend.save_pdf(MAIL_KEY, PDF_DATA)
    objects[result["key"]] = b"%PDF-" + b"X" * (len(PDF_DATA) - 5)
    with pytest.raises(ReportIntegrityError):
        backend.read_pdf(result)

def test_permission_denied(storage):
    backend, _ = storage
    backend.client.get_object.side_effect = FakeServiceError(
        403, "AccessDenied"
    )
    with pytest.raises(ReportStorageError):
        backend.save_pdf(MAIL_KEY, PDF_DATA)
    backend.client.put_object.assert_not_called()

def test_local_backend(monkeypatch, tmp_path):
    monkeypatch.setenv("REPORT_STORAGE_BACKEND", "local")
    assert isinstance(
        get_report_storage(tmp_path), LocalReportStorage
    )

def test_invalid_backend(monkeypatch, tmp_path):
    monkeypatch.setenv("REPORT_STORAGE_BACKEND", "unknown")
    with pytest.raises(ValueError):
        get_report_storage(tmp_path)

def test_parse_email_with_cos(storage, tmp_path):
    from email.message import EmailMessage
    from app.collectors.mail_parser import parse_email
    backend, objects = storage
    msg = EmailMessage()
    msg["Subject"] = "网管中心-网络安全巡检报告"
    msg["From"] = "test@example.invalid"
    msg["Date"] = "Fri, 04 Dec 2026 09:00:00 +0800"
    msg.set_content("模拟巡检报告")
    msg.add_attachment(
        PDF_DATA,
        maintype="application",
        subtype="pdf",
        filename="模拟报告.pdf"
    )
    result = parse_email(
        msg.as_bytes(),
        tmp_path,
        storage=backend
    )
    attachment = result["attachments"][0]
    assert attachment["storage"] == "cos"
    assert attachment["filename"] == "模拟报告.pdf"
    assert attachment["key"] in objects
    assert "path" not in attachment
    assert not list(tmp_path.rglob("*.pdf"))