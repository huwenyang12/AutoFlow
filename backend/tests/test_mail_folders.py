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