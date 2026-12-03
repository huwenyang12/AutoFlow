#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
cd /opt/autoflow
REGISTRY="127.0.0.1:5000"
fail() {
    echo "[ERROR] $*" >&2
    exit 1
}
if [[ $# -eq 0 ]]; then
    echo "正在读取部署参数..."
    IFS= read -r -t 15 LINE || fail "读取部署参数失败"
    LINE="${LINE%$'\r'}"
    read -r VERSION BACKEND_DIGEST WEB_DIGEST EXTRA <<< "$LINE"
    [[ -z "${EXTRA:-}" ]] || fail "存在多余参数"
elif [[ $# -eq 3 ]]; then
    VERSION="$1"
    BACKEND_DIGEST="$2"
    WEB_DIGEST="$3"
else
    fail "部署参数数量错误"
fi
[[ "$VERSION" =~ ^[a-f0-9]{40}$ ]] || fail "版本号格式错误"
[[ "$BACKEND_DIGEST" =~ ^sha256:[a-f0-9]{64}$ ]] || fail "Backend Digest 格式错误"
[[ "$WEB_DIGEST" =~ ^sha256:[a-f0-9]{64}$ ]] || fail "Web Digest 格式错误"
echo "部署参数校验通过：$VERSION"
exec 8>/run/lock/autoflow-registry-deploy.lock
flock -n 8 || fail "已有部署任务正在执行"
pull_image() {
    local image="$1" digest="$2"
    local ref="$REGISTRY/$image@$digest"
    local source_id target_id
    echo "拉取镜像：$ref"
    docker pull "$ref"
    source_id=$(docker image inspect -f '{{.Id}}' "$ref")
    if target_id=$(docker image inspect -f '{{.Id}}' "$image:$VERSION" 2>/dev/null); then
        if [[ "$source_id" != "$target_id" ]]; then
            echo "版本标签冲突：$image:$VERSION" >&2
            exit 1
        fi
    else
        docker tag "$ref" "$image:$VERSION"
    fi
}
pull_image autoflow-backend "$BACKEND_DIGEST"
pull_image autoflow-web "$WEB_DIGEST"
echo "开始部署版本：$VERSION"
bash /usr/local/sbin/autoflow-deploy "$VERSION"