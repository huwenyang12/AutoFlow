
from fastapi import APIRouter
from app.api.deps import DBSession
from app.schemas.inspection import TaskResponse
from app.services import query_service

router = APIRouter(prefix="/tasks", tags=["任务管理"])

@router.get("", response_model=list[TaskResponse], summary="获取巡检任务列表")
def list_tasks(db: DBSession, enabled: bool | None = None):
    return query_service.get_tasks(db, enabled)
