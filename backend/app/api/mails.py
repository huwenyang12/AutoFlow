
from datetime import date
from typing import Annotated, Literal
from fastapi import APIRouter, Query, Path, HTTPException
from app.api.deps import DBSession, CurrentTime, resolve_date_range
from app.schemas.inspection import PageResult, MailResponse, MailDetailResponse
from app.services import query_service

router = APIRouter(prefix="/mails", tags=["邮件管理"])

@router.get("", response_model=PageResult[MailResponse], summary="分页查询邮件记录")
def list_mails(
    db: DBSession,
    now: CurrentTime,
    start_date: date | None = None,
    end_date: date | None = None,
    matched: bool | None = None,
    status: Literal["success", "failed"] | None = None,
    keyword: Annotated[str | None, Query(max_length=150)] = None,
    page: Annotated[int, Query(ge=1, le=100000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20
):
    start, end = resolve_date_range(start_date, end_date, now.date())
    return query_service.get_mails(
        db, start, end, page, page_size, matched, status, keyword
    )

@router.get("/{mail_id}", response_model=MailDetailResponse, summary="获取邮件详情")
def mail_detail(
    db: DBSession,
    mail_id: Annotated[int, Path(gt=0)]
):
    record = query_service.get_mail_detail(db, mail_id)
    if record is None:
        raise HTTPException(status_code=404, detail="邮件记录不存在")
    return record
