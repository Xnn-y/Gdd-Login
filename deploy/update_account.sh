#!/usr/bin/env bash
# 交互式更换 GDD 单账号，并在失败时恢复原配置。
#
# 用法：
#   sudo bash deploy/update_account.sh
#
# 可选环境变量：
#   APP_ROOT=/opt/gdd-credential
#   APP_USER=gdd
#   SERVICE_NAME=gdd-credential
#   HEALTH_TIMEOUT=120
#   MIRROR_ENV_FILE=/root/gdd.env

set -Eeuo pipefail

APP_ROOT="${APP_ROOT:-/opt/gdd-credential}"
APP_USER="${APP_USER:-gdd}"
SERVICE_NAME="${SERVICE_NAME:-gdd-credential}"
HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-120}"
MIRROR_ENV_FILE="${MIRROR_ENV_FILE:-/root/gdd.env}"

SHARED_DIR="$APP_ROOT/shared"
ENV_FILE="$SHARED_DIR/.env"
DATA_DIR="$SHARED_DIR/data"
CURRENT_LINK="$APP_ROOT/current"
PYTHON_BIN="$CURRENT_LINK/venv/bin/python"

WORK_DIR=""
NEW_ENV_FILE=""
CONFIG_CHANGED=false

fail() {
    echo "ERROR: $*" >&2
    exit 1
}

cleanup() {
    [[ -n "$NEW_ENV_FILE" ]] && rm -f -- "$NEW_ENV_FILE"
    [[ -n "$WORK_DIR" ]] && rm -rf -- "$WORK_DIR"
}
trap cleanup EXIT

restore_previous_config() {
    local backup_file="$WORK_DIR/previous.env"
    local restore_file

    [[ "$CONFIG_CHANGED" == "true" ]] || return 0
    [[ -f "$backup_file" ]] || return 0

    restore_file="$(mktemp "$SHARED_DIR/.env.restore.XXXXXX")"
    install -m 0600 -o "$APP_USER" -g "$APP_USER" \
        "$backup_file" "$restore_file"
    mv -f -- "$restore_file" "$ENV_FILE"
    CONFIG_CHANGED=false
}

rollback_service() {
    echo "新账号未就绪，正在恢复原配置..." >&2
    set +e
    systemctl stop "$SERVICE_NAME" >/dev/null 2>&1
    restore_previous_config
    systemctl start "$SERVICE_NAME" >/dev/null 2>&1
    set -e
}

if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
    fail "请使用 sudo/root 运行"
fi

[[ "$HEALTH_TIMEOUT" =~ ^[0-9]+$ ]] || fail "HEALTH_TIMEOUT 必须是秒数"
(( HEALTH_TIMEOUT >= 10 && HEALTH_TIMEOUT <= 600 )) || \
    fail "HEALTH_TIMEOUT 必须在 10-600 秒之间"

id "$APP_USER" >/dev/null 2>&1 || fail "系统用户不存在: $APP_USER"
[[ -f "$ENV_FILE" ]] || fail "生产配置不存在: $ENV_FILE"
[[ -d "$CURRENT_LINK" ]] || fail "当前 release 不存在: $CURRENT_LINK"
[[ -x "$PYTHON_BIN" ]] || fail "Python 不存在: $PYTHON_BIN"
[[ -d "$DATA_DIR" ]] || fail "共享数据目录不存在: $DATA_DIR"
systemctl cat "$SERVICE_NAME" >/dev/null 2>&1 || \
    fail "systemd 服务不存在: $SERVICE_NAME"

echo "GDD 单账号切换"
echo "  配置: $ENV_FILE"
echo "  服务: $SERVICE_NAME"
echo

read -r -p "新账号（邮箱）: " NEW_EMAIL
[[ -n "$NEW_EMAIL" ]] || fail "账号不能为空"
[[ "$NEW_EMAIL" != *[[:space:]]* ]] || fail "账号不能包含空白字符"

read -r -s -p "新账号密码: " NEW_PASSWORD
echo
[[ -n "$NEW_PASSWORD" ]] || fail "密码不能为空"
[[ "$NEW_PASSWORD" != *$'\n'* && "$NEW_PASSWORD" != *$'\r'* ]] || \
    fail "密码不能包含换行"

read -r -p "确认替换当前账号并重启 GDD？[y/N]: " CONFIRM
case "$CONFIRM" in
    y|Y|yes|YES) ;;
    *) echo "已取消，未修改任何配置"; exit 0 ;;
esac

umask 077
WORK_DIR="$(mktemp -d /run/gdd-account-update.XXXXXX)"
INPUT_FILE="$WORK_DIR/account.input"
cp -a -- "$ENV_FILE" "$WORK_DIR/previous.env"
printf '%s\0%s\0' "$NEW_EMAIL" "$NEW_PASSWORD" >"$INPUT_FILE"
unset NEW_PASSWORD

NEW_ENV_FILE="$(mktemp "$SHARED_DIR/.env.new.XXXXXX")"

"$PYTHON_BIN" - "$ENV_FILE" "$NEW_ENV_FILE" "$INPUT_FILE" <<'PY'
from __future__ import annotations

import json
import re
import secrets
import sys
from pathlib import Path

from dotenv import dotenv_values

source = Path(sys.argv[1])
target = Path(sys.argv[2])
input_file = Path(sys.argv[3])

parts = input_file.read_bytes().split(b"\0")
if len(parts) < 3:
    raise SystemExit("账号输入读取失败")
email = parts[0].decode("utf-8")
password = parts[1].decode("utf-8")

values = dotenv_values(source, interpolate=False)
device_id = str(values.get("DEVICE_ID") or "").strip()

if not device_id:
    raw_accounts = values.get("GDD_ACCOUNTS")
    if raw_accounts:
        try:
            accounts = json.loads(str(raw_accounts))
            if accounts and isinstance(accounts[0], dict):
                device_id = str(accounts[0].get("deviceId") or "").strip()
        except (json.JSONDecodeError, TypeError):
            pass

if len(device_id) < 16:
    device_id = secrets.token_hex(16)

managed = {"GDD_ACCOUNTS", "GDD_EMAIL", "GDD_PASSWORD", "DEVICE_ID"}
assignment = re.compile(
    r"^\s*(?:export\s+)?(" + "|".join(sorted(managed)) + r")\s*="
)
lines = [
    line
    for line in source.read_text(encoding="utf-8").splitlines()
    if not assignment.match(line)
]

while lines and not lines[-1].strip():
    lines.pop()

def quote(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"

lines.extend(
    [
        "",
        "# 当前单账号（由 deploy/update_account.sh 更新）",
        f"GDD_EMAIL={quote(email)}",
        f"GDD_PASSWORD={quote(password)}",
        f"DEVICE_ID={quote(device_id)}",
    ]
)
target.write_text("\n".join(lines) + "\n", encoding="utf-8")
PY

chown "$APP_USER:$APP_USER" "$NEW_ENV_FILE"
chmod 0600 "$NEW_ENV_FILE"
mv -f -- "$NEW_ENV_FILE" "$ENV_FILE"
NEW_ENV_FILE=""
CONFIG_CHANGED=true

echo "[1/4] 校验新配置"
if ! APP_PORT="$(
    cd "$CURRENT_LINK"
    runuser -u "$APP_USER" -- "$PYTHON_BIN" -c \
        "from server import config; config.validate_runtime_config(); print(config.SERVER_PORT)"
)"; then
    restore_previous_config
    fail "新配置校验失败，已恢复原配置"
fi

[[ "$APP_PORT" =~ ^[0-9]+$ ]] || {
    restore_previous_config
    fail "无法读取 SERVER_PORT，已恢复原配置"
}

echo "[2/4] 停止服务并清除旧凭证"
systemctl stop "$SERVICE_NAME"
find "$DATA_DIR" -maxdepth 1 -type f -name 'credentials*.json' -delete

echo "[3/4] 启动服务并登录新账号"
if ! systemctl start "$SERVICE_NAME"; then
    rollback_service
    fail "服务启动失败，已恢复原配置"
fi

READY_URL="http://127.0.0.1:$APP_PORT/health/ready"
HEALTH_DEADLINE=$((SECONDS + HEALTH_TIMEOUT))
until curl --fail --silent "$READY_URL" >/dev/null 2>&1; do
    if ! systemctl is-active --quiet "$SERVICE_NAME"; then
        journalctl -u "$SERVICE_NAME" -n 20 --no-pager >&2 || true
        rollback_service
        fail "服务异常退出，已恢复原配置"
    fi
    if (( SECONDS >= HEALTH_DEADLINE )); then
        journalctl -u "$SERVICE_NAME" -n 20 --no-pager >&2 || true
        rollback_service
        fail "新账号在 ${HEALTH_TIMEOUT} 秒内未就绪，已恢复原配置"
    fi
    sleep 2
done

echo "[4/4] 保存配置并完成检查"
if [[ -n "$MIRROR_ENV_FILE" && "$MIRROR_ENV_FILE" != "$ENV_FILE" \
    && -f "$MIRROR_ENV_FILE" ]]; then
    install -m 0600 -o root -g root "$ENV_FILE" "$MIRROR_ENV_FILE"
    echo "  已同步: $MIRROR_ENV_FILE"
fi

CONFIG_CHANGED=false
rm -f -- "$WORK_DIR/previous.env"

echo
echo "账号切换完成"
echo "  account: $NEW_EMAIL"
echo "  service: $(systemctl is-active "$SERVICE_NAME")"
echo "  ready:   $READY_URL"
echo "  logs:    journalctl -u $SERVICE_NAME -n 50 --no-pager"
