import json
from pathlib import Path
from datetime import datetime, timezone
from pydantic import BaseModel, Field, ValidationError

STALE_SECONDS = 900
MAX_STATUS_BYTES = 64 * 1024

class SnapshotStatus(BaseModel):
    id: str = Field(pattern=r"^[a-f0-9]{8}$")
    time: datetime

class BackupStatus(BaseModel):
    schema_version: int
    checked_at: datetime
    snapshot_count: int = Field(ge=0)
    latest_snapshot: SnapshotStatus | None
    repository_bytes: int = Field(ge=0)
    service_state: str
    service_result: str
    last_exit_code: int
    last_finished_at: str | None
    timer_state: str
    timer_enabled: bool
    next_run: str | None

def get_backup_status(path, now=None):
    """读取宿主机发布的备份监控数据"""
    path = Path(path)
    now = now or datetime.now(timezone.utc)
    try:
        with path.open("rb") as file:
            raw = file.read(MAX_STATUS_BYTES + 1)
        if len(raw) > MAX_STATUS_BYTES:
            raise ValueError("状态文件大小异常")
        status = BackupStatus.model_validate_json(raw)
        if status.schema_version != 1:
            raise ValueError("不支持的状态文件版本")
        if status.checked_at.tzinfo is None:
            raise ValueError("状态时间缺少时区")
        age = (now - status.checked_at).total_seconds()
        if age < -60:
            raise ValueError("状态时间异常")
        if (status.snapshot_count == 0) != (status.latest_snapshot is None):
            raise ValueError("快照统计不一致")
    except FileNotFoundError:
        return {
            "state": "unavailable",
            "message": "尚未配置宿主机备份监控",
            "data": None
        }
    except (OSError, ValueError, ValidationError):
        return {
            "state": "unavailable",
            "message": "备份状态文件无法读取或格式异常",
            "data": None
        }
    stale = age > STALE_SECONDS
    return {
        "state": "stale" if stale else "available",
        "message": "备份监控数据已过期" if stale else "备份监控数据正常",
        "age_seconds": max(0, int(age)),
        "data": status.model_dump(mode="json")
    }
