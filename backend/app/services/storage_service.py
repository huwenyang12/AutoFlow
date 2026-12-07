import os
import stat
import shutil
from pathlib import Path
from datetime import datetime, timezone, timedelta

GIB = 1024 ** 3

class StorageCapacityError(RuntimeError):
    """磁盘容量不足异常"""

def get_disk_status(path):
    """获取指定路径所在磁盘的容量及风险等级"""
    path = Path(path).resolve()
    while not path.exists() and path != path.parent:
        path = path.parent
    total, used, free = shutil.disk_usage(path)
    percent = used / (used + free) * 100
    if percent >= 85 or free < 6 * GIB:
        level = "critical"
    elif percent >= 75:
        level = "danger"
    elif percent >= 60:
        level = "warning"
    else:
        level = "normal"
    return {
        "total_bytes": total,
        "used_bytes": used,
        "free_bytes": free,
        "total_gib": round(total / GIB, 2),
        "used_gib": round(used / GIB, 2),
        "free_gib": round(free / GIB, 2),
        "usage_percent": round(percent, 2),
        "level": level
    }

def ensure_disk_space(path, required_bytes=0):
    """检查预计写入后的剩余容量，不满足要求时拒绝写入"""
    if required_bytes < 0:
        raise ValueError("写入大小不能为负数")
    min_free = int(os.getenv("STORAGE_MIN_FREE_GIB", "6")) * GIB
    max_usage = int(os.getenv("STORAGE_MAX_USAGE_PERCENT", "85"))
    if min_free < 1 * GIB or not 1 <= max_usage <= 95:
        raise ValueError("磁盘保护配置不合法")
    status = get_disk_status(path)
    projected_free = status["free_bytes"] - required_bytes
    projected_used = status["used_bytes"] + required_bytes
    projected_percent = projected_used / (
        status["used_bytes"] + status["free_bytes"]
    ) * 100
    if projected_free < min_free or projected_percent >= max_usage:
        raise StorageCapacityError(
            f"磁盘容量不足，已暂停写入："
            f"预计使用率={projected_percent:.2f}%，"
            f"预计剩余={projected_free / GIB:.2f} GiB"
        )
    return status


def get_folder_status(folder, suffix=None):
    """递归统计目录中的普通文件数量及逻辑大小"""
    folder = Path(folder)
    result = {
        "exists": folder.is_dir(),
        "file_count": 0,
        "size_bytes": 0,
        "size_mib": 0
    }
    if not result["exists"]:
        return result
    def raise_error(exc):
        raise exc
    for root, dirs, files in os.walk(
        folder, followlinks=False, onerror=raise_error
    ):
        for filename in files:
            path = Path(root) / filename
            if suffix and path.suffix.lower() != suffix:
                continue
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(info.st_mode):
                continue
            result["file_count"] += 1
            result["size_bytes"] += info.st_size
    result["size_mib"] = round(result["size_bytes"] / 1024 ** 2, 2)
    return result


def get_storage_overview(storage_dir):
    """获取系统存储容量总览"""
    storage_dir = Path(storage_dir)
    folders = {
        "emails": get_folder_status(storage_dir / "emails", ".eml"),
        "reports": get_folder_status(storage_dir / "reports", ".pdf"),
        "logs": get_folder_status(storage_dir / "logs")
    }
    return {
        "disk": get_disk_status(storage_dir),
        "folders": folders,
        "total_file_bytes": sum(
            item["size_bytes"] for item in folders.values()
        ),
        "checked_at": datetime.now(
            timezone(timedelta(hours=8))
        ).isoformat(timespec="seconds")
    }