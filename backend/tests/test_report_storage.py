import hashlib
import pytest
from app.services.report_storage import (
    LocalReportStorage,
    ReportNotFoundError,
    ReportIntegrityError
)
from app.services.storage_service import StorageCapacityError

MAIL_KEY = "a" * 64
PDF_DATA = b"%PDF-1.4\nTest report\n%%EOF"

@pytest.fixture
def storage(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "app.services.report_storage.ensure_disk_space",
        lambda *args: None
    )
    return LocalReportStorage(tmp_path / "storage" / "reports")

def test_save_pdf(storage):
    path = storage.save_pdf(MAIL_KEY, PDF_DATA)
    assert path.exists()
    assert path.read_bytes() == PDF_DATA
    assert path.stem == hashlib.sha256(PDF_DATA).hexdigest()

def test_save_duplicate(storage):
    first = storage.save_pdf(MAIL_KEY, PDF_DATA)
    second = storage.save_pdf(MAIL_KEY, PDF_DATA)
    assert first == second
    assert len(list(storage.report_dir.rglob("*.pdf"))) == 1

def test_invalid_pdf(storage):
    with pytest.raises(ValueError):
        storage.save_pdf(MAIL_KEY, b"invalid file")

def test_invalid_mail_key(storage):
    with pytest.raises(ValueError):
        storage.save_pdf("../private", PDF_DATA)

def test_disk_capacity_protection(storage, monkeypatch):
    def reject(*args):
        raise StorageCapacityError("磁盘容量不足")
    monkeypatch.setattr(
        "app.services.report_storage.ensure_disk_space", reject
    )
    with pytest.raises(StorageCapacityError):
        storage.save_pdf(MAIL_KEY, PDF_DATA)
    assert not list(storage.report_dir.rglob("*.pdf"))

def test_resolve_pdf(storage, tmp_path):
    path = storage.save_pdf(MAIL_KEY, PDF_DATA)
    attachment = {
        "path": path.relative_to(tmp_path).as_posix(),
        "size": len(PDF_DATA)
    }
    assert storage.resolve_pdf(attachment, tmp_path) == path

def test_report_missing(storage, tmp_path):
    with pytest.raises(ReportNotFoundError):
        storage.resolve_pdf({
            "path": "storage/reports/missing.pdf",
            "size": 100
        }, tmp_path)

def test_path_traversal(storage, tmp_path):
    storage.report_dir.mkdir(parents=True)
    (tmp_path / "private.pdf").write_bytes(PDF_DATA)
    with pytest.raises(ReportNotFoundError):
        storage.resolve_pdf({
            "path": "storage/reports/../../private.pdf",
            "size": len(PDF_DATA)
        }, tmp_path)

def test_size_mismatch(storage, tmp_path):
    path = storage.save_pdf(MAIL_KEY, PDF_DATA)
    with pytest.raises(ReportIntegrityError):
        storage.resolve_pdf({
            "path": path.relative_to(tmp_path).as_posix(),
            "size": 1
        }, tmp_path)

def test_hash_mismatch(storage, tmp_path):
    path = storage.save_pdf(MAIL_KEY, PDF_DATA)
    corrupted = b"%PDF-" + b"X" * (len(PDF_DATA) - 5)
    path.write_bytes(corrupted)
    with pytest.raises(ReportIntegrityError):
        storage.resolve_pdf({
            "path": path.relative_to(tmp_path).as_posix(),
            "size": len(PDF_DATA)
        }, tmp_path)