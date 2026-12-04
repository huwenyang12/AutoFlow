#!/usr/bin/env bash
set -Eeuo pipefail

cd /opt/autoflow

echo "========== 磁盘容量 =========="
df -h /

echo "========== 当前运行版本 =========="
grep '^AUTOFLOW_VERSION=' .env

echo "========== Docker 存储统计 =========="
docker system df

echo "========== AutoFlow 本地镜像 =========="
docker image ls --format '{{.Repository}}:{{.Tag}} | {{.ID}} | {{.Size}} | {{.CreatedAt}}' \
    | awk '/^autoflow-(backend|web):|^ghcr.io\/huwenyang12\/autoflow-|^127.0.0.1:5000\/autoflow-/'

echo "========== 容器及关联镜像 =========="
docker ps -a --format '{{.Names}} | {{.Image}} | {{.Status}}'

echo "========== Registry 存储容量 =========="
REGISTRY_PATH=$(docker volume inspect autoflow-registry-data --format '{{.Mountpoint}}')
du -sh "$REGISTRY_PATH"

echo "========== Registry 镜像版本 =========="
for image in autoflow-backend autoflow-web; do
    curl -fsS --max-time 10 "http://127.0.0.1:5000/v2/$image/tags/list"
    echo
done

echo "========== 容器日志配置 =========="
for container in autoflow-api-1 autoflow-web-1 autoflow-worker-1 autoflow-registry; do
    docker inspect --format '{{.Name}} {{json .HostConfig.LogConfig}}' "$container"
done

echo "========== 磁盘风险等级 =========="
/usr/local/sbin/autoflow-disk-guard status /opt/autoflow