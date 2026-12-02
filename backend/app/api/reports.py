
import re
from pathlib import Path
from typing import Annotated
from fastapi import APIRouter, HTTPException, Path as ApiPath
from fastapi.responses import FileResponse
from app.api.deps import DBSession
from app.collectors.mail_parser import ROOT_DIR, REPORT_DIR
from app.models.inspection import MailRecord

router = APIRouter(prefix="/mails", tags=["巡检报告"])

def resolve_report(attachment):
    """验证报告路径及文件基本完整性"""
    stored_path = attachment.get("path")
    if not isinstance(stored_path, str):
        raise HTTPException(status_code=404, detail="报告文件不存在")

    relative = Path(stored_path)
    if relative.is_absolute():
        raise HTTPException(status_code=404, detail="报告路径无效")

    try:
        root = REPORT_DIR.resolve()
        file_path = (ROOT_DIR / relative).resolve(strict=True)

        if not file_path.is_relative_to(root):
            raise HTTPException(status_code=404, detail="报告路径无效")
        if not file_path.is_file() or file_path.suffix.lower() != ".pdf":
            raise HTTPException(status_code=404, detail="报告文件不存在")
        if file_path.stat().st_size != attachment.get("size"):
            raise HTTPException(status_code=409, detail="报告文件大小异常")

        with file_path.open("rb") as file:
            if file.read(5) != b"%PDF-":
                raise HTTPException(status_code=409, detail="报告文件格式异常")
    except (OSError, RuntimeError):
        raise HTTPException(status_code=404, detail="报告文件无法读取")

    return file_path

@router.get(
    "/{mail_id}/attachments/{attachment_index}",
    summary="预览或下载巡检报告"
)
def get_report(
    db: DBSession,
    mail_id: Annotated[int, ApiPath(gt=0)],
    attachment_index: Annotated[int, ApiPath(ge=0)],
    download: bool = False
):
    record = db.get(MailRecord, mail_id)
    if record is None:
        raise HTTPException(status_code=404, detail="邮件记录不存在")

    attachments = record.attachments or []
    if attachment_index >= len(attachments):
        raise HTTPException(status_code=404, detail="附件不存在")

    attachment = attachments[attachment_index]
    file_path = resolve_report(attachment)

    filename = str(attachment.get("filename") or "report.pdf")
    filename = filename.replace("\\", "/").split("/")[-1]
    filename = re.sub(r'[\x00-\x1f\x7f"]', "_", filename)
    if not filename.lower().endswith(".pdf"):
        filename = "report.pdf"

    return FileResponse(
        path=file_path,
        filename=filename,
        media_type="application/pdf",
        content_disposition_type="attachment" if download else "inline",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff"
        }
    )
