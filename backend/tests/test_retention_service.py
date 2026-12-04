import os
import time
import pytest
from types import SimpleNamespace
from app.services.retention_service import (
    file_sha256, check_cleanup_candidate
)

@pytest.fixture
def mail_data(tmp_path):
    email_dir = tmp_path / "storage" / "emails"
    email_dir.mkdir(parents=True)
    eml = email_dir / "test.eml"
    eml.write_bytes(b"test mail content")
    old_time = time.time() - 8 * 86400
    os.utime(eml, (old_time, old_time))
    mail_key = file_sha256(eml)
    report_dir = tmp_path / "storage" / "reports" / mail_key
    report_dir.mkdir(parents=True)
    pdf = report_dir / "test.pdf"
    pdf.write_bytes(b"%PDF-test-content")
    pdf = pdf.rename(report_dir / f"{file_sha256(pdf)}.pdf")
    record = SimpleNamespace(
        run_id=1,
        match_reason="matched",
        status="success",
        mail_key=mail_key,
        raw_path=eml.relative_to(tmp_path).as_posix(),
        attachments=[{
            "path": pdf.relative_to(tmp_path).as_posix(),
            "size": pdf.stat().st_size
        }]
    )
    return eml, pdf, record, tmp_path

@pytest.mark.parametrize("scenario,expected", [
    ("normal", "eligible"),
    ("recent", "recent"),
    ("not_imported", "not_imported"),
    ("unmatched", "unmatched"),
    ("mail_corrupted", "mail_hash_mismatch"),
    ("pdf_missing", "missing_attachment"),
    ("pdf_size_changed", "attachment_size_mismatch"),
    ("pdf_hash_changed", "attachment_hash_mismatch"),
    ("empty_attachments", "missing_attachment"),
    ("failed_without_pdf", "eligible")
])
def test_cleanup_candidate(mail_data, scenario, expected):
    eml, pdf, record, root = mail_data
    cutoff = time.time() - 7 * 86400
    if scenario == "recent":
        os.utime(eml, None)
    elif scenario == "not_imported":
        record = None
    elif scenario == "unmatched":
        record.run_id = None
    elif scenario == "mail_corrupted":
        eml.write_bytes(b"corrupted")
        old_time = time.time() - 8 * 86400
        os.utime(eml, (old_time, old_time))
    elif scenario == "pdf_missing":
        pdf.unlink()
    elif scenario == "pdf_size_changed":
        pdf.write_bytes(b"changed")
    elif scenario == "pdf_hash_changed":
        pdf.write_bytes(b"X" * pdf.stat().st_size)
    elif scenario == "empty_attachments":
        record.attachments = []
    elif scenario == "failed_without_pdf":
        record.status = "failed"
        record.attachments = []
    assert check_cleanup_candidate(
        eml, record, root, cutoff
    ) == expected
    assert eml.exists()