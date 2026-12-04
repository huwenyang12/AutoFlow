import hashlib
import os
import re
import time
from pathlib import Path
from collections import Counter
from sqlalchemy import select
from app.collectors.mail_parser import ROOT_DIR
from app.models.inspection import MailRecord

def file_sha256(path):
    """计算文件SHA256，不一次性读取整个文件"""
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def check_cleanup_candidate(path, record, root_dir, cutoff):
    """判断原始邮件是否满足安全清理的基础条件"""
    path = Path(path)
    root_dir = Path(root_dir).resolve()
    if path.is_symlink() or not path.is_file():
        return "invalid_file"
    path = path.resolve()
    if path.parent != root_dir / "storage" / "emails":
        return "invalid_file"
    if path.stat().st_mtime >= cutoff:
        return "recent"
    if record is None:
        return "not_imported"
    if record.raw_path != path.relative_to(root_dir).as_posix():
        return "path_mismatch"
    if file_sha256(path) != record.mail_key:
        return "mail_hash_mismatch"
    if record.run_id is None or record.match_reason != "matched":
        return "unmatched"
    if record.status not in ("success", "failed"):
        return "invalid_status"
    attachments = record.attachments
    if not isinstance(attachments, list):
        return "invalid_attachments"
    if record.status == "success" and not attachments:
        return "missing_attachment"
    for attachment in attachments:
        if not isinstance(attachment, dict):
            return "invalid_attachments"
        if attachment.get("storage", "local") != "local":
            return "remote_attachment_pending_verification"
        pdf = root_dir / attachment.get("path", "")
        expected_dir = root_dir / "storage" / "reports" / record.mail_key
        if (
            pdf.parent != expected_dir
            or not re.fullmatch(r"[a-f0-9]{64}\.pdf", pdf.name)
            or pdf.resolve() != pdf
        ):
            return "invalid_attachment_path"
        if not pdf.is_file():
            return "missing_attachment"
        if pdf.stat().st_size != attachment.get("size"):
            return "attachment_size_mismatch"
        if file_sha256(pdf) != pdf.stem:
            return "attachment_hash_mismatch"
    return "eligible"

def preview_cleanup(session_factory, root_dir=ROOT_DIR,
                    retention_days=7, now=None):
    """预览可清理邮件，不执行删除"""
    if retention_days < 7:
        raise ValueError("原始邮件保留时间不能小于7天")
    root_dir = Path(root_dir).resolve()
    email_dir = root_dir / "storage" / "emails"
    if email_dir.resolve() != email_dir:
        raise ValueError("邮件目录不能指向其他路径")
    cutoff = (time.time() if now is None else now) - retention_days * 86400
    counts = Counter()
    candidates = []
    reclaimable_bytes = 0
    with session_factory() as db:
        records = {
            row.raw_path: row
            for row in db.scalars(select(MailRecord)).all()
        }
        for path in sorted(email_dir.glob("*.eml")):
            try:
                raw_path = path.relative_to(root_dir).as_posix()
                reason = check_cleanup_candidate(
                    path, records.get(raw_path), root_dir, cutoff
                )
                size = path.stat().st_size if reason == "eligible" else 0
                counts[reason] += 1
                if reason == "eligible":
                    reclaimable_bytes += size
                    candidates.append(raw_path)
            except Exception:
                counts["errors"] += 1
    return {
        "scanned": sum(counts.values()),
        "eligible": len(candidates),
        "reclaimable_bytes": reclaimable_bytes,
        "reclaimable_mb": round(reclaimable_bytes / 1024**2, 2),
        "reasons": dict(counts),
        "candidates": candidates
    }

if __name__ == "__main__":
    import json
    from app.db.session import SessionLocal
    days = int(os.getenv("EMAIL_RETENTION_DAYS", "7"))
    result = preview_cleanup(SessionLocal, retention_days=days)
    print(json.dumps(result, ensure_ascii=False, indent=2))