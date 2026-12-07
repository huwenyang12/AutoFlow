#!/usr/bin/env python3
import os
import json
import fcntl
import tempfile
import subprocess
from pathlib import Path
from datetime import datetime, timezone

REPO = Path("/var/lib/autoflow-restic/repository")
PASSWORD_FILE = Path("/etc/autoflow/restic-password")
STATUS_DIR = Path("/var/lib/autoflow-ops")
STATUS_FILE = STATUS_DIR / "backup-status.json"
LOCK_FILE = "/run/lock/autoflow-backup.lock"

def run_command(*args):
    result = subprocess.run(
        args, capture_output=True, text=True,
        check=True, timeout=60,
        env={**os.environ, "LC_ALL": "C"}
    )
    return result.stdout.strip()

def systemd_status(unit, *properties):
    output = run_command(
        "systemctl", "show", unit,
        *[f"--property={name}" for name in properties]
    )
    return dict(line.split("=", 1) for line in output.splitlines() if "=" in line)

def collect_backup_status():
    output = run_command(
        "restic", "-r", str(REPO),
        "-p", str(PASSWORD_FILE),
        "--no-cache", "snapshots", "--tag", "autoflow", "--json"
    )
    snapshots = json.loads(output)
    snapshots.sort(key=lambda item: datetime.fromisoformat(item["time"]), reverse=True)
    latest = snapshots[0] if snapshots else None
    size = int(run_command("du", "-s", "-B1", str(REPO)).split()[0])
    service = systemd_status(
        "autoflow-backup.service",
        "ActiveState", "Result", "ExecMainStatus", "ExecMainExitTimestamp"
    )
    timer = systemd_status(
        "autoflow-backup.timer",
        "ActiveState", "UnitFileState", "NextElapseUSecRealtime"
    )
    return {
        "schema_version": 1,
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "snapshot_count": len(snapshots),
        "latest_snapshot": {
            "id": latest["id"][:8],
            "time": latest["time"]
        } if latest else None,
        "repository_bytes": size,
        "service_state": service["ActiveState"],
        "service_result": service["Result"],
        "last_exit_code": int(service["ExecMainStatus"]),
        "last_finished_at": service.get("ExecMainExitTimestamp") or None,
        "timer_state": timer["ActiveState"],
        "timer_enabled": timer["UnitFileState"] == "enabled",
        "next_run": timer.get("NextElapseUSecRealtime") or None
    }

def write_status(data):
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8",
            dir=STATUS_DIR, suffix=".tmp", delete=False
        ) as file:
            temp_path = Path(file.name)
            json.dump(data, file, ensure_ascii=False, indent=2)
            file.flush()
            os.fsync(file.fileno())
        temp_path.chmod(0o644)
        os.replace(temp_path, STATUS_FILE)
    finally:
        if temp_path and temp_path.exists():
            temp_path.unlink()

def main():
    with open(LOCK_FILE, "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("备份或部署正在执行，跳过本次状态采集")
            return
        data = collect_backup_status()
        write_status(data)
        print("备份状态采集成功")

if __name__ == "__main__":
    main()
