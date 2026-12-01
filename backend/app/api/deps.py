
from datetime import datetime
from typing import Annotated
from fastapi import Depends
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.services.inspection_service import CN_TZ

from datetime import date
from fastapi import HTTPException

def now_cn():
    return datetime.now(CN_TZ).replace(tzinfo=None, microsecond=0)

DBSession = Annotated[Session, Depends(get_db)]
CurrentTime = Annotated[datetime, Depends(now_cn)]


def resolve_date_range(start_date, end_date, today):
    """校验并补充日期范围"""
    start = start_date or end_date or today
    end = end_date or start
    if start > end:
        raise HTTPException(
            status_code=422,
            detail="开始日期不能晚于结束日期"
        )
    if (end - start).days >= 366:
        raise HTTPException(
            status_code=422,
            detail="单次查询日期范围不能超过366天"
        )
    if end == date.max:
        raise HTTPException(status_code=422, detail="结束日期超出支持范围")
    return start, end
