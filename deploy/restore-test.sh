#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
SNAPSHOT="${1:?请指定Restic快照ID}"
exec 9>/run/lock/autoflow-backup.lock
flock -n 9 || { echo "备份或部署正在执行"; exit 1; }

/usr/local/sbin/autoflow-disk-guard check /var/lib/autoflow-restic 9663676416
docker image inspect mysql:8.0 >/dev/null

MEM_AVAILABLE=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
if (( MEM_AVAILABLE < 1048576 )); then
    echo "可用内存不足1GiB，暂不启动恢复测试容器"
    exit 1
fi

LAB=$(mktemp -d /var/lib/autoflow-restic/restore-test.XXXXXX)
CID=""

cleanup() {
    local rc=$?
    trap - EXIT
    if [[ -n "$CID" ]]; then
        docker rm -fv "$CID" >/dev/null || rc=1
    fi
    rm -rf -- "$LAB" || rc=1
    echo "恢复演练临时资源清理结束，退出码：$rc"
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

r() {
    restic \
        -r /var/lib/autoflow-restic/repository \
        -p /etc/autoflow/restic-password \
        --no-cache "$@"
}

echo "========== 1. 校验备份数据 =========="
r check --read-data

echo "========== 2. 恢复指定快照 =========="
r restore "$SNAPSHOT" --target "$LAB/restore"

ROOT="$LAB/restore/opt/autoflow"
DUMP="$LAB/restore/var/lib/autoflow-restic/staging/database.sql"

test -s "$DUMP"
test -d "$ROOT/storage/emails"
test -d "$ROOT/storage/reports"

echo "========== 3. 恢复文件统计 =========="
du -sh "$ROOT/storage/emails"
du -sh "$ROOT/storage/reports"
du -sh "$DUMP"

echo "========== 4. 创建隔离MySQL容器 =========="
printf 'MYSQL_ROOT_PASSWORD=%s\n' "$(openssl rand -hex 32)" > "$LAB/mysql.env"
CID=$(docker create \
    --name "autoflow-restore-$(basename "$LAB")" \
    --network none \
    --pull never \
    --memory=768m \
    --memory-swap=768m \
    --log-opt max-size=10m \
    --log-opt max-file=2 \
    --env-file "$LAB/mysql.env" \
    -e MYSQL_DATABASE=autoflow_cloud_test \
    mysql:8.0 \
    --innodb-buffer-pool-size=64M \
    --performance-schema=OFF \
    --max-connections=10 \
    --skip-log-bin)

docker start "$CID" >/dev/null

mysql_test() {
    docker exec -i "$CID" sh -c '
        export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"
        exec mysql --protocol=socket -uroot "$@"
    ' sh "$@"
}

echo "========== 5. 等待MySQL初始化 =========="
READY=0
for i in $(seq 1 60); do
    if docker exec "$CID" sh -c 'test "$(cat /proc/1/comm)" = mysqld' \
        && mysql_test -Nse "SELECT 1" </dev/null >/dev/null 2>&1; then
        READY=1
        break
    fi
    sleep 3
done
if [[ "$READY" != "1" ]]; then
    echo "临时MySQL启动失败"
    docker logs --tail 20 "$CID"
    exit 1
fi

echo "========== 6. 导入数据库备份 =========="
mysql_test autoflow_cloud_test < "$DUMP"
echo "数据库恢复成功"

echo "========== 7. 检查业务表记录 =========="
mysql_test autoflow_cloud_test -e "
SELECT 'inspection_tasks' AS table_name, COUNT(*) AS total FROM inspection_tasks
UNION ALL
SELECT 'task_schedules', COUNT(*) FROM task_schedules
UNION ALL
SELECT 'inspection_runs', COUNT(*) FROM inspection_runs
UNION ALL
SELECT 'mail_records', COUNT(*) FROM mail_records;
"

echo "========== 8. 导出附件校验清单 =========="
mysql_test --batch --raw --skip-column-names autoflow_cloud_test -e "
SELECT JSON_OBJECT(
    'mail_key', mail_key,
    'raw_path', raw_path,
    'attachments', attachments
) FROM mail_records;
" > "$LAB/mail_records.jsonl"

echo "========== 9. 校验恢复后的EML及PDF =========="
python3 - "$ROOT" "$LAB/mail_records.jsonl" <<'PY'
import sys
import json
import hashlib
import re
from pathlib import Path
from collections import Counter

root = Path(sys.argv[1]).resolve()
counts = Counter()

def sha256(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def locate(relative, folder):
    path = (root / relative).resolve()
    base = root / "storage" / folder
    if not path.is_relative_to(base):
        raise ValueError("invalid path")
    return path

with open(sys.argv[2], encoding="utf-8") as f:
    for line in f:
        record = json.loads(line)
        counts["mail_records"] += 1
        try:
            eml = locate(record["raw_path"], "emails")
            if not eml.is_file():
                counts["eml_missing"] += 1
            elif sha256(eml) != record["mail_key"]:
                counts["eml_corrupted"] += 1
            else:
                counts["eml_verified"] += 1
        except Exception:
            counts["eml_errors"] += 1

        for attachment in record["attachments"] or []:
            if attachment.get("storage", "local") == "cos":
                counts["cos_not_checked"] += 1
                continue
            try:
                pdf = locate(attachment["path"], "reports")
                if not pdf.is_file():
                    counts["pdf_missing"] += 1
                    continue
                with pdf.open("rb") as stream:
                    valid_header = stream.read(5) == b"%PDF-"
                if (
                    pdf.stat().st_size != attachment["size"]
                    or not valid_header
                ):
                    counts["pdf_corrupted"] += 1
                elif re.fullmatch(r"[a-f0-9]{64}", pdf.stem):
                    if sha256(pdf) == pdf.stem:
                        counts["pdf_verified"] += 1
                    else:
                        counts["pdf_corrupted"] += 1
                else:
                    counts["pdf_without_hash"] += 1
            except Exception:
                counts["pdf_errors"] += 1

for key, value in sorted(counts.items()):
    print(f"{key}: {value}")

errors = sum(counts[k] for k in (
    "eml_missing", "eml_corrupted", "eml_errors",
    "pdf_missing", "pdf_corrupted", "pdf_errors"
))
print("文件完整性异常数量：", errors)
if errors:
    sys.exit(1)
PY

echo "========== 10. 恢复演练完成 =========="
echo "AutoFlow数据库及本地业务文件恢复测试通过"
