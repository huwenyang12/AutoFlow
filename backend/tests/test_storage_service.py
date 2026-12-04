import pytest
from collections import namedtuple
from app.services.storage_service import (
    GIB, get_disk_status, ensure_disk_space, StorageCapacityError
)

DiskUsage = namedtuple("DiskUsage", "total used free")

@pytest.fixture(autouse=True)
def storage_config(monkeypatch):
    monkeypatch.setenv("STORAGE_MIN_FREE_GIB", "6")
    monkeypatch.setenv("STORAGE_MAX_USAGE_PERCENT", "85")

@pytest.mark.parametrize(
    "used, expected",
    [(10, "normal"), (25, "warning"), (32, "danger"), (35, "critical")]
)
def test_disk_level(monkeypatch, tmp_path, used, expected):
    monkeypatch.setattr(
        "app.services.storage_service.shutil.disk_usage",
        lambda path: DiskUsage(40 * GIB, used * GIB, (40 - used) * GIB)
    )
    assert get_disk_status(tmp_path)["level"] == expected

def test_allow_write(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "app.services.storage_service.shutil.disk_usage",
        lambda path: DiskUsage(40 * GIB, 10 * GIB, 30 * GIB)
    )
    ensure_disk_space(tmp_path, 1 * GIB)

def test_block_write(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "app.services.storage_service.shutil.disk_usage",
        lambda path: DiskUsage(40 * GIB, 33 * GIB, 7 * GIB)
    )
    with pytest.raises(StorageCapacityError):
        ensure_disk_space(tmp_path, 2 * GIB)

def test_minimum_free_space(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "app.services.storage_service.shutil.disk_usage",
        lambda path: DiskUsage(20 * GIB, 15 * GIB, 5 * GIB)
    )
    with pytest.raises(StorageCapacityError):
        ensure_disk_space(tmp_path)

def test_usage_limit(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "app.services.storage_service.shutil.disk_usage",
        lambda path: DiskUsage(100 * GIB, 84 * GIB, 16 * GIB)
    )
    with pytest.raises(StorageCapacityError):
        ensure_disk_space(tmp_path, 1 * GIB)