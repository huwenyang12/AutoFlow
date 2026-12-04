
import hashlib
import json
import re
from datetime import timedelta, timezone
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path
from bs4 import BeautifulSoup
from app.services.storage_service import ensure_disk_space
from app.services.report_storage import LocalReportStorage

ROOT_DIR = Path(__file__).resolve().parents[3]
EMAIL_DIR = ROOT_DIR / "storage" / "emails"
REPORT_DIR = ROOT_DIR / "storage" / "reports"
CN_TZ = timezone(timedelta(hours=8))


def parse_subject(subject):
    """解析邮件标题，提取巡检任务和执行状态"""
    failure = re.fullmatch(r"(.+?)(?:运行失败通知|登录失败通知)", subject)
    if failure:
        return failure.group(1).strip(), "failed"
    success = re.fullmatch(r"(.+?)巡检报告(?:\d{4}-\d{2}-\d{2})?", subject)
    if success:
        return success.group(1).strip(), "success"
    raise ValueError(f"无法识别的巡检邮件标题：{subject}")


def extract_body(msg, status):
    """提取邮件正文"""
    preference = ("plain", "html") if status == "failed" else ("html", "plain")
    part = msg.get_body(preferencelist=preference)
    if part is None:
        return ""
    content = part.get_content()
    if part.get_content_type() == "text/html":
        return BeautifulSoup(content, "html.parser").get_text("\n", strip=True)
    return content.strip()


def save_attachments(msg, mail_key, report_dir, storage=None):
    """提取并保存PDF附件"""
    attachments = []
    if storage is None:
        storage = LocalReportStorage(report_dir)
    for part in msg.walk():
        filename = part.get_filename()
        if not filename or not filename.lower().endswith(".pdf"):
            continue
        data = part.get_payload(decode=True)
        if not data or not data.startswith(b"%PDF-"):
            raise ValueError(f"无效的PDF附件：{filename}")
        saved = storage.save_pdf(mail_key, data)
        if isinstance(saved, dict):
            attachment = {**saved, "filename": filename}
        else:
            attachment = {
                "filename": filename,
                "storage": "local",
                "path": str(saved),
                "size": len(data)
            }
        attachments.append(attachment)
    return attachments

def build_mail_key(raw: bytes) -> str:
    """根据原始邮件内容生成唯一标识"""
    return hashlib.sha256(raw).hexdigest()

def parse_email(raw, report_dir=REPORT_DIR, storage=None):
    """解析邮件二进制数据，返回结构化巡检记录"""
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    subject = str(msg.get("Subject", "")).strip()
    task_name, status = parse_subject(subject)
    message_id = str(msg.get("Message-ID", "")).strip()
    mail_key = build_mail_key(raw)
    raw_date = next((value for name, value in msg.raw_items() if name.lower() == "date"), "")
    mail_time = parsedate_to_datetime(raw_date)
    if mail_time.tzinfo is None:
        if re.search(r"\s-0000(?:\s*\([^)]*\))*\s*$", raw_date):
            mail_time = mail_time.replace(tzinfo=timezone.utc)
        else:
            raise ValueError("邮件时间缺少时区")
    body = extract_body(msg, status)
    error = re.search(r"异常信息[：:]\s*(.+)", body, re.S) if status == "failed" else None
    return {
        "mail_key": mail_key,
        "message_id": message_id,
        "sender": parseaddr(str(msg.get("From", "")))[1],
        "subject": subject,
        "task_name": task_name,
        "status": status,
        "mail_time": mail_time.astimezone(CN_TZ).isoformat(sep=" ", timespec="seconds"),
        "error_message": error.group(1).strip() if error else None,
        "body_text": body,
        "attachments": save_attachments(msg, mail_key, Path(report_dir), storage)
    }


def parse_eml(file_path, report_dir=REPORT_DIR):
    """读取本地EML文件"""
    return parse_email(Path(file_path).read_bytes(), report_dir)


if __name__ == "__main__":
    for file_path in sorted(EMAIL_DIR.glob("*.eml")):
        try:
            result = parse_eml(file_path)
            print(json.dumps({k: v for k, v in result.items() if k != "body_text"}, ensure_ascii=False, indent=2))
        except Exception as exc:
            print(f"解析失败：{file_path.name}，原因：{exc}")
