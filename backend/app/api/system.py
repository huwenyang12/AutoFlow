
import logging
from fastapi import APIRouter, Request, Response
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from app.api.deps import DBSession, CurrentTime
from app.schemas.inspection import HealthResponse

router = APIRouter(tags=["系统管理"])
logger = logging.getLogger(__name__)

@router.get("/health", response_model=HealthResponse, summary="系统健康检查")
def health_check(
    request: Request,
    response: Response,
    db: DBSession,
    now: CurrentTime
):
    database = "connected"
    status = "healthy"
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.exception("数据库连接检查失败")
        database = "disconnected"
        status = "unhealthy"
        response.status_code = 503
    return {
        "project": "AutoFlow",
        "version": request.app.version,
        "status": status,
        "database": database,
        "time": now
    }
