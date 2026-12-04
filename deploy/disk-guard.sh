#!/usr/bin/env bash
set -Eeuo pipefail
MODE="${1:-status}"
TARGET="${2:-/opt/autoflow}"
REQUIRED="${3:-0}"
MIN_FREE=$((6 * 1024 * 1024 * 1024))
MAX_USAGE=85

if [[ ! "$MODE" =~ ^(status|check)$ ]]; then
    echo "无效的检测模式" >&2
    exit 2
fi
if [[ ! "$REQUIRED" =~ ^(0|[1-9][0-9]{0,14})$ ]]; then
    echo "无效的写入容量" >&2
    exit 2
fi
read -r USED FREE < <(df -B1 --output=used,avail "$TARGET" | tail -n 1)
TOTAL=$((USED + FREE))
USAGE=$((USED * 100 / TOTAL))
PROJECTED_USED=$((USED + REQUIRED))
PROJECTED_FREE=$((FREE - REQUIRED))
PROJECTED_USAGE=$((PROJECTED_USED * 100 / TOTAL))

if (( USAGE >= MAX_USAGE || FREE < MIN_FREE )); then
    LEVEL="critical"
elif (( USAGE >= 75 )); then
    LEVEL="danger"
elif (( USAGE >= 60 )); then
    LEVEL="warning"
else
    LEVEL="normal"
fi

echo "[$(date '+%F %T')] 磁盘检测"
echo "检测路径：$TARGET"
echo "当前使用率：${USAGE}%"
echo "当前剩余容量：$(numfmt --to=iec-i --suffix=B "$FREE")"
echo "风险等级：$LEVEL"

if [[ "$MODE" == "check" ]]; then
    echo "预计写入容量：$(numfmt --to=iec-i --suffix=B "$REQUIRED")"
    echo "预计使用率：${PROJECTED_USAGE}%"
    if (( PROJECTED_FREE < MIN_FREE || PROJECTED_USED * 100 >= TOTAL * MAX_USAGE )); then
        echo "[ERROR] 磁盘容量不足，拒绝写入" >&2
        exit 1
    fi
    echo "容量检查通过，允许写入"
fi