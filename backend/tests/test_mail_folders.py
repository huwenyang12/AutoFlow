from app.collectors.mail_collector import get_mail_folders

def test_multiple_folders(monkeypatch):
    monkeypatch.setenv("MAIL_FOLDERS", "Success,Failed")
    assert get_mail_folders() == ["Success", "Failed"]

def test_legacy_folder(monkeypatch):
    monkeypatch.delenv("MAIL_FOLDERS", raising=False)
    monkeypatch.setenv("MAIL_FOLDER", "INBOX")
    assert get_mail_folders() == ["INBOX"]

def test_duplicate_folders(monkeypatch):
    monkeypatch.setenv("MAIL_FOLDERS", "Success,Failed,Success")
    assert get_mail_folders() == ["Success", "Failed"]

def test_folder_whitespace(monkeypatch):
    monkeypatch.setenv("MAIL_FOLDERS", " Success , Failed , ")
    assert get_mail_folders() == ["Success", "Failed"]

def test_skip_imported_mail_without_local_file(monkeypatch, tmp_path):
    import hashlib
    from unittest.mock import MagicMock
    from app.collectors import mail_collector as collector

    email_dir = tmp_path / "storage" / "emails"
    email_dir.mkdir(parents=True)
    monkeypatch.setattr(collector, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(collector, "EMAIL_DIR", email_dir)
    client = MagicMock()
    client.select.return_value = ("OK", [b"1"])
    client.response.return_value = ("UIDVALIDITY", [b"123"])
    client.uid.return_value = ("OK", [b"100"])

    scope = "imap.example.com:993|test|INBOX|123"
    scope_key = hashlib.sha256(scope.encode()).hexdigest()[:24]
    filename = f"imap_{scope_key}_100.eml"
    raw_path = f"storage/emails/{filename}"
    result = {"downloaded": 0, "skipped": 0, "errors": 0}

    assert not (email_dir / filename).exists()
    collector.collect_folder(
        client, "imap.example.com", 993, "test", "INBOX",
        "sender@example.com", "01-Dec-2026", result, {raw_path}
    )
    assert result == {"downloaded": 0, "skipped": 1, "errors": 0}
    assert client.uid.call_count == 1