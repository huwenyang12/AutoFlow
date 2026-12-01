
import os
from typing import Annotated, Literal
from fastapi import APIRouter, Query
from sqlalchemy import select
from app.api.deps import DBSession, CurrentTime
from app.models.inspection import (
    InspectionRun, InspectionTask, TaskSchedule
)
from app.models.monitor import WorkerStatus, InspectionAlert
from app.schemas.inspection import (
    WorkerResponse, AlertResponse, PageResult
)
from app.services.query_service import paginate

router = APIRouter(tags=["异常监控"])

@router.get(
    "/worker/status",
    response_model=WorkerResponse,
    summary="获取后台采集服务状态"
)
def worker_status(db: DBSession, now: CurrentTime):
    state = db.get(WorkerStatus, 1)
    if state is None:
        return {"status": "not_started", "stale": True}

    threshold = int(os.getenv("WORKER_STALE_SECONDS", "180"))
    heartbeat = (
        state.last_started_at if state.status == "running"
        else state.last_finished_at
    )
    stale = heartbeat is None or (
        now - heartbeat
    ).total_seconds() > threshold

    return {
        "status": state.status,
        "stale": stale,
        "last_started_at": state.last_started_at,
        "last_finished_at": state.last_finished_at,
        "last_sync_at": state.last_sync_at,
        "last_error": state.last_error
    }

@router.get(
    "/alerts",
    response_model=PageResult[AlertResponse],
    summary="分页查询巡检异常告警"
)
def list_alerts(
    db: DBSession,
    active: bool | None = True,
    kind: Literal["failed", "timeout"] | None = None,
    page: Annotated[int, Query(ge=1, le=100000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20
):
    stmt = (
        select(
            InspectionAlert,
            InspectionTask.task_name,
            InspectionRun.planned_at
        )
        .select_from(InspectionAlert)
        .join(InspectionRun, InspectionAlert.run_id == InspectionRun.id)
        .join(TaskSchedule, InspectionRun.schedule_id == TaskSchedule.id)
        .join(InspectionTask, TaskSchedule.task_id == InspectionTask.id)
    )

    if active is True:
        stmt = stmt.where(InspectionAlert.resolved_at.is_(None))
    elif active is False:
        stmt = stmt.where(InspectionAlert.resolved_at.is_not(None))

    if kind:
        stmt = stmt.where(InspectionAlert.kind == kind)

    stmt = stmt.order_by(
        InspectionAlert.last_opened_at.desc(),
        InspectionAlert.id.desc()
    )

    result = paginate(db, stmt, page, page_size)
    result["items"] = [{
        "id": row[0].id,
        "run_id": row[0].run_id,
        "task_name": row.task_name,
        "planned_at": row.planned_at,
        "kind": row[0].kind,
        "detected_at": row[0].detected_at,
        "last_opened_at": row[0].last_opened_at,
        "resolved_at": row[0].resolved_at
    } for row in result["items"]]

    return result
