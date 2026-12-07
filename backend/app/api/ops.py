import logging
from fastapi import APIRouter, HTTPException
from app.collectors.mail_parser import ROOT_DIR
from app.services.storage_service import get_storage_overview
import os
from pathlib import Path
from app.services.backup_status_service import get_backup_status

router = APIRouter(prefix="/ops", tags=["系统运维"])
logger = logging.getLogger(__name__)
STORAGE_DIR = ROOT_DIR / "storage"

BACKUP_STATUS_FILE = Path(os.getenv(
    "BACKUP_STATUS_FILE",
    "/run/autoflow-ops/backup-status.json"
))

@router.get("/storage", summary="获取系统存储容量")
def storage_overview():
    try:
        return get_storage_overview(STORAGE_DIR)
    except (OSError, RuntimeError) as exc:
        logger.exception("获取存储容量失败")
        raise HTTPException(
            status_code=503,
            detail="暂时无法获取存储容量信息"
        ) from exc
    
@router.get("/backup", summary="获取系统备份状态")
def backup_overview():
    return get_backup_status(BACKUP_STATUS_FILE)