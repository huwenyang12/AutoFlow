#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

cd /opt/autoflow

REPO="/var/lib/autoflow-restic/repository"
PASSWORD_FILE="/etc/autoflow/restic-password"
STAGING="/var/lib/autoflow-restic/staging"
DUMP="$STAGING/database.sql"
DB_NAME="autoflow_cloud_test"
RUNNING_SERVICES=""

dc() {
    docker compose -f compose.yml -f compose.prod.yml "$@"
}

r() {
    restic -r "$REPO" -p "$PASSWORD_FILE" --no-cache "$@"
}

log() {
    echo "[$(date '+%F %T')] $*"
}

was_running() {
    grep -Fxq "$1" <<< "$RUNNING_SERVICES"
}

cleanup() {
    local rc=$?
    trap - EXIT
    set +e
    rm -f -- "$DUMP" || rc=1
    log "恢复原有业务服务"
    for service in api web worker; do
        if was_running "$service"; then
            dc start --wait --wait-timeout 120 "$service" || rc=1
        fi
    done
    if [[ "$rc" -eq 0 ]]; then
        log "Restic备份执行成功"
    else
        log "备份或服务恢复失败，退出码：$rc"
    fi
    exit "$rc"
}

estimate_storage() {
    du -sc --apparent-size -B1 \
        storage/emails storage/reports | tail -n 1 | cut -f1
}

# 备份与部署互斥
exec 9>/run/lock/autoflow-backup.lock
flock -n 9 || {
    log "备份或部署任务正在执行"
    exit 1
}

[[ -f "$PASSWORD_FILE" && -f "$REPO/config" ]]
[[ -d "$STAGING" ]]

log "开始AutoFlow Restic增量备份"

# 保守估算首次备份所需容量
SIZE=$(estimate_storage)
REQUIRED=$((SIZE + SIZE / 10 + 768 * 1024 * 1024))
/usr/local/sbin/autoflow-disk-guard check "$STAGING" "$REQUIRED"
/usr/local/sbin/autoflow-disk-guard check "$REPO" "$REQUIRED"

log "检查Restic仓库访问"
r snapshots --tag autoflow

RUNNING_SERVICES=$(dc ps --status running --services)
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# 暂停业务写入
for service in web worker api; do
    if was_running "$service"; then
        log "停止服务：$service"
        dc stop "$service"
        if [[ "$service" == "worker" ]]; then
            worker_id=$(dc ps -a -q worker)
            worker_exit=$(docker inspect -f '{{.State.ExitCode}}' "$worker_id")
            [[ "$worker_exit" == "0" ]] || {
                log "Worker未正常退出，取消备份"
                exit 1
            }
        fi
    fi
done

# 数据库逻辑备份
log "导出MySQL数据库"
(
    ulimit -f 262144
    dc run --rm --no-deps -T dbtools mysqldump \
        --defaults-extra-file=/run/db-client/backup.cnf \
        --single-transaction \
        --quick \
        --no-tablespaces \
        --set-gtid-purged=OFF \
        "$DB_NAME" > "$DUMP"
)

test -s "$DUMP"

# 再次检查磁盘容量
SIZE=$(estimate_storage)
SQL_SIZE=$(stat -c %s "$DUMP")
REQUIRED=$((SIZE + SQL_SIZE + SIZE / 10 + 256 * 1024 * 1024))
/usr/local/sbin/autoflow-disk-guard check "$REPO" "$REQUIRED"

# 创建增量快照
log "执行Restic增量备份"
r backup \
    /opt/autoflow/storage/emails \
    /opt/autoflow/storage/reports \
    "$DUMP" \
    --exclude '*.tmp' \
    --tag autoflow

log "查看备份快照"
r snapshots --tag autoflow

log "检查仓库完整性"
r check

log "当前仓库占用"
du -sh "$REPO"
