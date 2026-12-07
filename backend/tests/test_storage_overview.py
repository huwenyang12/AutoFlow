from app.services.storage_service import (
    get_folder_status, get_storage_overview
)

def test_folder_status(tmp_path):
    folder = tmp_path / "emails"
    history = folder / "history-staging" / "2026-11-04"
    history.mkdir(parents=True)
    (folder / "test.eml").write_bytes(b"12345")
    (history / "history.eml").write_bytes(b"1234567890")
    (folder / "temp.tmp").write_bytes(b"123")
    result = get_folder_status(folder, ".eml")
    assert result["exists"] is True
    assert result["file_count"] == 2
    assert result["size_bytes"] == 15

def test_missing_folder(tmp_path):
    result = get_folder_status(tmp_path / "missing")
    assert result["exists"] is False
    assert result["file_count"] == 0
    assert result["size_bytes"] == 0

def test_storage_overview(tmp_path):
    for name in ("emails", "reports", "logs"):
        (tmp_path / name).mkdir()
    (tmp_path / "emails" / "test.eml").write_bytes(b"12345")
    (tmp_path / "reports" / "test.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "logs" / "worker.log").write_bytes(b"test")
    result = get_storage_overview(tmp_path)
    assert "disk" in result
    assert "checked_at" in result
    assert result["folders"]["emails"]["file_count"] == 1
    assert result["folders"]["reports"]["file_count"] == 1
    assert result["folders"]["logs"]["file_count"] == 1
    assert result["total_file_bytes"] == 17