
from datetime import date
from typing import Annotated
from fastapi import APIRouter, Query
from app.api.deps import DBSession, CurrentTime
from app.schemas.inspection import OverviewResponse, MatrixResponse
from app.services import query_service
from app.api.deps import resolve_date_range
from app.services.quality_service import get_quality_overview

router = APIRouter(prefix="/dashboard", tags=["巡检看板"])

@router.get("/overview", response_model=OverviewResponse, summary="获取巡检概览")
def overview(
    db: DBSession,
    now: CurrentTime,
    day: Annotated[date | None, Query(alias="date")] = None
):
    return query_service.get_overview(db, day or now.date(), now)

@router.get("/matrix", response_model=MatrixResponse, summary="获取巡检状态矩阵")
def matrix(
    db: DBSession,
    now: CurrentTime,
    day: Annotated[date | None, Query(alias="date")] = None
):
    return query_service.get_matrix(db, day or now.date(), now)

@router.get("/trend", response_model=list[OverviewResponse], summary="获取巡检趋势")
def trend(
    db: DBSession,
    now: CurrentTime,
    days: Annotated[int, Query(ge=1, le=90)] = 7,
    end_date: date | None = None
):
    return query_service.get_trend(db, end_date or now.date(), days, now)


@router.get("/quality", summary="获取巡检运维质量统计")
def quality(
    db: DBSession,
    now: CurrentTime,
    start_date: date | None = None,
    end_date: date | None = None
):
    start, end = resolve_date_range(
        start_date, end_date, now.date()
    )
    return get_quality_overview(db, start, end)
