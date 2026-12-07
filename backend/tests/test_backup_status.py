import json
from datetime import datetime, timezone, timedelta
from app.services.backup_status_service import get_backup_status

NOW = datetime(2026, 12, 7, 3, 0, tzinfo=timezone.utc)

def sample_status():
    return {
        "schema_version": 1,
        "checked_at": NOW.isoformat(),
        "snapshot_count": 4,
        "latest_snapshot": {
            "id": "3831c1ef",
            "time": NOW.isoformat()
        },
        "repository_bytes": 2 * 1024 ** 3,
        "service_state": "inactive",
        "service_result": "success",
        "last_exit_code": 0,
        "last_finished_at": "2026-12-07 02:00:30 CST",
        "timer_state": "active",
        "timer_enabled": True,
        "next_run": "2026-12-08 02:00:00 CST"
    }

def test_backup_status_available(tmp_path):
    path = tmp_path / "backup-status.json"
    path.write_text(json.dumps(sample_status()), encoding="utf-8")
    result = get_backup_status(path, NOW)
    assert result["state"] == "available"
    assert result["data"]["snapshot_count"] == 4
    assert result["data"]["latest_snapshot"]["id"] == "3831c1ef"

def test_backup_status_missing(tmp_path):
    result = get_backup_status(tmp_path / "missing.json", NOW)
    assert result["state"] == "unavailable"
    assert result["data"] is None

def test_backup_status_invalid(tmp_path):
    path = tmp_path / "backup-status.json"
    path.write_text("{invalid", encoding="utf-8")
    assert get_backup_status(path, NOW)["state"] == "unavailable"

def test_backup_status_stale(tmp_path):
    path = tmp_path / "backup-status.json"
    path.write_text(json.dumps(sample_status()), encoding="utf-8")
    result = get_backup_status(path, NOW + timedelta(minutes=16))
    assert result["state"] == "stale"
    assert result["data"]["snapshot_count"] == 4

def test_backup_status_failed_service(tmp_path):
    path = tmp_path / "backup-status.json"
    data = sample_status()
    data["service_result"] = "exit-code"
    data["last_exit_code"] = 1
    path.write_text(json.dumps(data), encoding="utf-8")
    result = get_backup_status(path, NOW)
    assert result["state"] == "available"
    assert result["data"]["service_result"] == "exit-code"
    assert result["data"]["last_exit_code"] == 1
