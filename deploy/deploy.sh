#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
cd /opt/autoflow
VERSION="${1:-}"
CHANGED=0
unset AUTOFLOW_VERSION

dc() {
    docker compose -f compose.yml -f compose.prod.yml "$@"
}

log() {
    echo "[$(date '+%F %T')] $*"
}

set_version() {
    sed -i "s/^AUTOFLOW_VERSION=.*/AUTOFLOW_VERSION=$1/" .env
}

start_services() {
    dc up -d --no-build --pull never --wait --wait-timeout 120 api web worker
}

check_health() {
    local response
    response=$(curl -fsS --connect-timeout 5 --max-time 15 \
        --cacert certs/tls/fullchain.pem \
        --resolve autoflow.example.internal:443:127.0.0.1 \
        https://autoflow.example.internal/api/health) || return 1

    echo "$response"
    python3 -c '
import json, sys
data = json.load(sys.stdin)
sys.exit(0 if data.get("status") == "healthy"
         and data.get("database") == "connected" else 1)
' <<< "$response" || return 1
}

rollback() {
    local rc=$?
    trap - EXIT
    if [[ "$rc" -ne 0 && "$CHANGED" -eq 1 ]]; then
        set +e
        log "部署失败，开始回滚至 $OLD_VERSION"
        if dc stop worker && set_version "$OLD_VERSION" && start_services && check_health; then
            log "旧版本恢复成功"
        else
            log "自动回滚失败，需要人工检查"
        fi
    fi
    exit "$rc"
}

if [[ ! "$VERSION" =~ ^([a-f0-9]{40}|cloud-test)$ ]]; then
    echo "用法：deploy.sh <40位Commit SHA或cloud-test>"
    exit 1
fi

exec 9>/run/lock/autoflow-backup.lock
if ! flock -n 9; then
    log "备份或部署任务正在执行，本次部署取消"
    exit 1
fi

[[ "$(grep -c '^AUTOFLOW_VERSION=' .env)" -eq 1 ]]
OLD_VERSION=$(sed -n 's/^AUTOFLOW_VERSION=//p' .env)
[[ "$OLD_VERSION" =~ ^([a-f0-9]{40}|cloud-test)$ ]]

log "当前版本：$OLD_VERSION"
log "目标版本：$VERSION"

for image in autoflow-backend autoflow-web; do
    docker image inspect "$image:$OLD_VERSION" >/dev/null
    if ! docker image inspect "$image:$VERSION" >/dev/null 2>&1; then
        log "创建镜像标签：$image:$VERSION"
        docker tag "ghcr.io/huwenyang12/$image:$VERSION" "$image:$VERSION"
    fi
done

trap rollback EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [[ "$OLD_VERSION" != "$VERSION" ]]; then
    CHANGED=1
    log "停止后台采集服务"
    dc stop worker
    log "更新部署版本"
    set_version "$VERSION"
fi

log "启动业务容器"
start_services
log "执行健康检查"
check_health
dc ps -a
CHANGED=0
log "部署成功：$VERSION"