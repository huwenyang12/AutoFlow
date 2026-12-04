import os
import shutil
from pathlib import Path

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