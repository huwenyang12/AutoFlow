
from datetime import date
from typing import Annotated
from fastapi import APIRouter, Query, Path, HTTPException
from app.api.deps import DBSession, CurrentTime, resolve_date_range
from app.schemas.inspection import PageResult, RunResponse, RunDetailResponse, RunStatus
from app.services import query_service

router = APIRouter(prefix="/runs", tags=["巡检记录"])

@router.get("", response_model=PageResult[RunResponse], summary="分页查询巡检记录")
def list_runs(
    db: DBSession,
    now: CurrentTime,
    start_date: date | None = None,
    end_date: date | None = None,
    task_id: Annotated[int | None, Query(gt=0)] = None,
    status: RunStatus | None = None,
    keyword: Annotated[str | None, Query(max_length=150)] = None,
    page: Annotated[int, Query(ge=1, le=100000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20
):
    start, end = resolve_date_range(start_date, end_date, now.date())
    return query_service.get_runs(
        db, start, end, now, page, page_size,
        task_id, status, keyword
    )

@router.get("/{run_id}", response_model=RunDetailResponse, summary="获取巡检执行详情")
def run_detail(
    db: DBSession,
    now: CurrentTime,
    run_id: Annotated[int, Path(gt=0)]
):
    result = query_service.get_run_detail(db, run_id, now)
    if result is None:
        raise HTTPException(status_code=404, detail="巡检记录不存在")
    return result
