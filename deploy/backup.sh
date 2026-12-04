#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

cd /opt/autoflow
BACKUP_ROOT="/opt/autoflow/backups"
DB_NAME="autoflow_cloud_test"
RETENTION_DAYS=14
TEMP_DIR=""
RUNNING_SERVICES=""

dc() {
    docker compose -f compose.yml -f compose.prod.yml "$@"
}

log() {
    echo "[$(date '+%F %T')] $*"
}

estimate_storage_size() {
    local size
    size=$(du -s --apparent-size -B1 storage | cut -f1)
    echo $((size + size / 10 + 256 * 1024 * 1024))
}
check_backup_capacity() {
    local required
    required=$(estimate_storage_size)
    log "检查备份所需磁盘空间"
    /usr/local/sbin/autoflow-disk-guard check "$BACKUP_ROOT" "$required"
}

was_running() {
    grep -Fxq "$1" <<< "$RUNNING_SERVICES"
}

cleanup() {
    local rc=$?
    trap - EXIT
    set +e
    if [[ -n "$TEMP_DIR" && -d "$TEMP_DIR" ]]; then
        rm -rf -- "$TEMP_DIR"
    fi
    log "恢复原有业务服务"
    for service in api web worker; do
        if was_running "$service"; then
            dc start --wait --wait-timeout 120 "$service" || rc=1
        fi
    done
    if [[ "$rc" -eq 0 ]]; then
        log "备份任务执行成功"
    else
        log "备份或服务恢复失败，退出码：$rc"
    fi
    exit "$rc"
}

mkdir -p "$BACKUP_ROOT"
exec 9>/run/lock/autoflow-backup.lock
if ! flock -n 9; then
    log "已有备份任务正在运行"
    exit 1
fi

log "开始 AutoFlow 自动备份"
check_backup_capacity
RUNNING_SERVICES=$(dc ps --status running --services)
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# 暂停业务服务
for service in web worker api; do
    if was_running "$service"; then
        log "停止服务：$service"
        dc stop "$service"
        if [[ "$service" == "worker" ]]; then
            worker_id=$(dc ps -a -q worker)
            worker_exit=$(docker inspect -f '{{.State.ExitCode}}' "$worker_id")
            if [[ "$worker_exit" != "0" ]]; then
                log "Worker 未正常退出，取消备份"
                exit 1
            fi
        fi
    fi
done

STAMP=$(date '+%Y%m%d_%H%M%S')
TEMP_DIR=$(mktemp -d "$BACKUP_ROOT/.partial-${STAMP}-XXXXXX")
FINAL_DIR="$BACKUP_ROOT/auto-${STAMP}"

# 备份 MySQL
log "开始备份 MySQL 数据库"
dc run --rm --no-deps -T dbtools mysqldump \
    --defaults-extra-file=/run/db-client/backup.cnf \
    --single-transaction \
    --quick \
    --no-tablespaces \
    --set-gtid-purged=OFF \
    "$DB_NAME" | gzip > "$TEMP_DIR/database.sql.gz"

# 备份附件及日志
check_backup_capacity
log "开始备份 Storage 目录"
tar -czf "$TEMP_DIR/storage.tar.gz" storage

# 校验备份
log "校验备份文件"
(
    cd "$TEMP_DIR"
    gzip -t database.sql.gz storage.tar.gz
    sha256sum database.sql.gz storage.tar.gz > SHA256SUMS
    sha256sum -c SHA256SUMS
)

# 发布完整备份
mv -T -- "$TEMP_DIR" "$FINAL_DIR"
TEMP_DIR=""
log "备份保存至：$FINAL_DIR"

# 清理超过14天的自动备份
log "清理过期备份"
find "$BACKUP_ROOT" -mindepth 1 -maxdepth 1 \
    -type d -name 'auto-20??????_??????' \
    -mtime +"$((RETENTION_DAYS - 1))" \
    -exec rm -rf -- {} +