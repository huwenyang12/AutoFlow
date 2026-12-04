import re
from typing import Annotated
from urllib.parse import quote
from fastapi import APIRouter, HTTPException, Path as ApiPath
from fastapi.responses import FileResponse, Response
from app.api.deps import DBSession
from app.collectors.mail_parser import ROOT_DIR, REPORT_DIR
from app.models.inspection import MailRecord
from app.services.cos_storage import CosReportStorage
from app.services.report_storage import (
    LocalReportStorage,
    ReportStorageError,
    ReportNotFoundError,
    ReportIntegrityError
)

router = APIRouter(prefix="/mails", tags=["巡检报告"])

def resolve_report(attachment):
    """验证本地报告路径及文件完整性"""
    storage = LocalReportStorage(REPORT_DIR)
    try:
        return storage.resolve_pdf(attachment, ROOT_DIR)
    except ReportNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ReportIntegrityError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

def read_cos_report(attachment):
    """读取并校验COS报告"""
    try:
        storage = CosReportStorage.from_env()
        return storage.read_pdf(attachment)
    except ReportNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ReportIntegrityError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (ReportStorageError, ValueError) as exc:
        raise HTTPException(
            status_code=503,
            detail="远程报告存储暂时不可用"
        ) from exc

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
    if not isinstance(attachment, dict):
        raise HTTPException(status_code=404, detail="附件记录无效")
    filename = str(attachment.get("filename") or "report.pdf")
    filename = filename.replace("\\", "/").split("/")[-1]
    filename = re.sub(r'[\x00-\x1f\x7f"]', "_", filename)
    if not filename.lower().endswith(".pdf"):
        filename = "report.pdf"
    disposition = "attachment" if download else "inline"
    headers = {
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff"
    }
    backend = attachment.get("storage", "local")
    if backend == "cos":
        key = attachment.get("key", "")
        if not isinstance(key, str) or not key.startswith(
            f"reports/{record.mail_key}/"
        ):
            raise HTTPException(status_code=404, detail="报告路径无效")
        data = read_cos_report(attachment)
        headers["Content-Disposition"] = (
            f"{disposition}; filename*=UTF-8''{quote(filename, safe='')}"
        )
        return Response(
            content=data,
            media_type="application/pdf",
            headers=headers
        )
    if backend != "local":
        raise HTTPException(status_code=409, detail="未知报告存储类型")
    return FileResponse(
        path=resolve_report(attachment),
        filename=filename,
        media_type="application/pdf",
        content_disposition_type=disposition,
        headers=headers
    )
