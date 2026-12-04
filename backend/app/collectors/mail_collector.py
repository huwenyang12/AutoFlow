
import hashlib
import imaplib
import logging
import os
import ssl
from datetime import datetime, timedelta
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr
from dotenv import load_dotenv
from app.collectors.mail_parser import ROOT_DIR, EMAIL_DIR, CN_TZ
from app.services.storage_service import ensure_disk_space

load_dotenv(ROOT_DIR / "backend" / ".env")
logger = logging.getLogger(__name__)

def imap_date(value):
    """生成与系统语言无关的IMAP日期格式"""
    months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
              "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
    return f"{value.day:02d}-{months[value.month - 1]}-{value.year}"

def quote(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'

def get_mail_folders():
    """获取采集目录，兼容旧版单目录配置"""
    folders = os.getenv("MAIL_FOLDERS", "").strip()
    if not folders:
        folders = os.getenv("MAIL_FOLDER", "INBOX")
    result = list(dict.fromkeys(
        folder.strip() for folder in folders.split(",") if folder.strip()
    ))
    if not result:
        raise ValueError("邮件文件夹配置不能为空")
    return result


def collect_folder(client, host, port, user, folder, sender, since, result, known_paths=None):
    """采集指定邮件文件夹"""
    if known_paths is None:
        known_paths = set()
    status, _ = client.select(quote(folder), readonly=True)
    if status != "OK":
        raise RuntimeError(f"打开邮件文件夹失败：{folder}")
    _, validity_data = client.response("UIDVALIDITY")
    validity = validity_data[0] if validity_data else None
    if not validity or not validity.isdigit():
        raise RuntimeError("无法获取有效的UIDVALIDITY")
    scope = f"{host}:{port}|{user}|{folder}|{validity.decode()}"
    scope_key = hashlib.sha256(scope.encode()).hexdigest()[:24]
    status, data = client.uid(
        "search", None, "SINCE", since, "FROM", quote(sender)
    )
    if status != "OK":
        raise RuntimeError(f"搜索巡检邮件失败：{folder}")
    uids = (data[0] or b"").split() if data else []
    logger.info("文件夹 %s 搜索到 %s 封巡检邮件", folder, len(uids))
    for uid in uids:
        if not uid.isdigit():
            result["errors"] += 1
            continue
        path = EMAIL_DIR / f"imap_{scope_key}_{uid.decode()}.eml"
        raw_path = path.relative_to(ROOT_DIR).as_posix()
        if path.exists() or raw_path in known_paths:
            result["skipped"] += 1
            continue
        ensure_disk_space(EMAIL_DIR)
        status, response = client.uid("fetch", uid, "(BODY.PEEK[])")
        if status != "OK":
            result["errors"] += 1
            logger.warning("邮件获取失败，UID=%s", uid.decode())
            continue
        raw = next((
            item[1] for item in response
            if isinstance(item, tuple) and len(item) > 1
            and isinstance(item[1], bytes)
        ), None)
        if not raw:
            result["errors"] += 1
            continue
        msg = BytesParser(policy=policy.default).parsebytes(raw, headersonly=True)
        actual_sender = parseaddr(str(msg.get("From", "")))[1]
        if actual_sender.lower() != sender.lower():
            result["skipped"] += 1
            continue
        ensure_disk_space(EMAIL_DIR, len(raw))
        temp_path = path.with_suffix(".eml.tmp")
        temp_path.write_bytes(raw)
        temp_path.replace(path)
        result["downloaded"] += 1


def collect_emails():
    """增量采集多个文件夹中的巡检邮件"""
    host = os.getenv("IMAP_HOST")
    port = int(os.getenv("IMAP_PORT", "993"))
    user = os.getenv("IMAP_USER")
    password = os.getenv("IMAP_PASSWORD")
    sender = os.getenv("MAIL_SENDER")
    days = int(os.getenv("MAIL_LOOKBACK_DAYS", "2"))
    folders = get_mail_folders()
    if not all([host, user, password, sender]):
        raise ValueError("邮箱配置不完整")
    if days < 1:
        raise ValueError("MAIL_LOOKBACK_DAYS必须大于0")
    EMAIL_DIR.mkdir(parents=True, exist_ok=True)
    since = imap_date(datetime.now(CN_TZ) - timedelta(days=days))
    result = {"downloaded": 0, "skipped": 0, "errors": 0}
    context = ssl.create_default_context()
    known_paths = get_imported_paths()
    logger.info("数据库已入库邮件路径：%s 条", len(known_paths))
    for folder in folders:
        folder_result = {"downloaded": 0, "skipped": 0, "errors": 0}
        try:
            with imaplib.IMAP4_SSL(
                host, port, ssl_context=context, timeout=60
            ) as client:
                client.login(user, password)
                collect_folder(
                    client, host, port, user, folder,
                    sender, since, folder_result, known_paths
                )
        except Exception:
            folder_result["errors"] += 1
            logger.exception("文件夹采集失败：%s", folder)
        for key in result:
            result[key] += folder_result[key]
        logger.info("文件夹 %s 采集结果：%s", folder, folder_result)
    logger.info("邮件采集汇总结果：%s", result)
    return result


def get_imported_paths():
    """查询数据库中已经成功入库的邮件路径"""
    from sqlalchemy import select
    from app.db.session import SessionLocal
    from app.models.inspection import MailRecord

    with SessionLocal() as db:
        return set(db.scalars(select(MailRecord.raw_path)).all())
    


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s"
    )
    result = collect_emails()
    raise SystemExit(1 if result["errors"] else 0)
