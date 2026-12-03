
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from app.collectors.mail_parser import parse_eml, parse_subject
from mail_samples import write_mail_samples


class TestMailParser(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.email_dir = write_mail_samples(Path(self.temp.name) / "emails")
        self.report_dir = Path(self.temp.name) / "reports"
        
    def test_success(self):
        path = next(self.email_dir.glob("*2026-12-01*.eml"))
        result = parse_eml(path, self.report_dir)
        self.assertEqual(result["task_name"], "权益平台（政务外网）-网络安全")
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["mail_time"], "2026-12-01 09:17:07+08:00")
        self.assertIsNone(result["error_message"])
        self.assertIn("容器安全", result["body_text"])
        self.assertEqual(len(result["attachments"]), 1)
        self.assertTrue(Path(result["attachments"][0]["path"]).read_bytes().startswith(b"%PDF-"))

    def test_failure(self):
        path = next(self.email_dir.glob("*2026-11-30*.eml"))
        result = parse_eml(path, self.report_dir)
        self.assertEqual(result["task_name"], "网管中心-网络安全")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error_message"], "查找控件超时！执行动作_全选")
        self.assertEqual(result["attachments"], [])

    def test_duplicate(self):
        path = next(self.email_dir.glob("*2026-12-01*.eml"))
        first = parse_eml(path, self.report_dir)
        second = parse_eml(path, self.report_dir)
        self.assertEqual(first["mail_key"], second["mail_key"])
        self.assertEqual(len(list(self.report_dir.rglob("*.pdf"))), 1)

    def test_unknown_subject(self):
        with self.assertRaises(ValueError):
            parse_subject("普通邮件")


if __name__ == "__main__":
    unittest.main()
