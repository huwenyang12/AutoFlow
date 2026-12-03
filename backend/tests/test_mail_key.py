from app.collectors.mail_parser import build_mail_key

def test_same_message_id_different_content():
    raw1 = b"Message-ID: <test@example.com>\r\n\r\nMorning report"
    raw2 = b"Message-ID: <test@example.com>\r\n\r\nAfternoon report"
    assert build_mail_key(raw1) != build_mail_key(raw2)

def test_same_content_is_duplicate():
    raw = b"Message-ID: <test@example.com>\r\n\r\nTest report"
    assert build_mail_key(raw) == build_mail_key(raw)