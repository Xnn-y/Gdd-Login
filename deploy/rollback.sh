#!/usr/bin/env bash
# 用法：sudo bash deploy/rollback.sh 20260730120000-abcdef0

set -Eeuo pipefail

APP_ROOT="${APP_ROOT:-/opt/gdd-credential}"
SERVICE_NAME="gdd-credential"
RELEASE_ID="${1:-}"
RELEASES_DIR="$APP_ROOT/releases"
TARGET="$RELEASES_DIR/$RELEASE_ID"
CURRENT_LINK="$APP_ROOT/current"

if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
    echo "ERROR: 请使用 sudo/root 运行" >&2
    exit 1
fi

if [[ ! "$RELEASE_ID" =~ ^[A-Za-z0-9._-]+$ ]] || [[ ! -d "$TARGET" ]]; then
    echo "ERROR: release 不存在: $RELEASE_ID" >&2
    echo "可用版本：" >&2
    find "$RELEASES_DIR" -mindepth 1 -maxdepth 1 -type d -printf '  %f\n' \
        | sort -r >&2
    exit 1
fi

ln -sfn "$TARGET" "$CURRENT_LINK"
systemctl restart "$SERVICE_NAME"
sleep 2
systemctl is-active --quiet "$SERVICE_NAME" || {
    systemctl --no-pager --full status "$SERVICE_NAME" || true
    exit 1
}

echo "已回滚到: $RELEASE_ID"
