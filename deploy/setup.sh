#!/usr/bin/env bash
# GDD Credential Service - Debian/Ubuntu + systemd + Nginx 部署脚本
#
# 首次部署：
#   sudo DOMAIN=gdd.example.com \
#     LETSENCRYPT_EMAIL=ops@example.com \
#     ENV_FILE=/root/gdd.env \
#     bash deploy/setup.sh
#
# 无域名时仅部署本机后端（不安装/修改 Nginx 与 Certbot）：
#   sudo SKIP_NGINX=true \
#     ENV_FILE=/root/gdd.env \
#     bash deploy/setup.sh
#
# 后续升级可省略 ENV_FILE，脚本会复用 shared/.env。

set -Eeuo pipefail

APP_ROOT="${APP_ROOT:-/opt/gdd-credential}"
APP_USER="${APP_USER:-gdd}"
SERVICE_NAME="gdd-credential"
DOMAIN="${DOMAIN:-${1:-}}"
LETSENCRYPT_EMAIL="${LETSENCRYPT_EMAIL:-}"
ENV_FILE="${ENV_FILE:-}"
SKIP_NGINX="${SKIP_NGINX:-false}"
HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-120}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
SHARED_DIR="$APP_ROOT/shared"
RELEASES_DIR="$APP_ROOT/releases"
CURRENT_LINK="$APP_ROOT/current"
NGINX_SITE="/etc/nginx/sites-available/$SERVICE_NAME"
NGINX_ENABLED="/etc/nginx/sites-enabled/$SERVICE_NAME"

fail() {
    echo "ERROR: $*" >&2
    exit 1
}

if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
    fail "请使用 sudo/root 运行"
fi

case "$SKIP_NGINX" in
    true|false) ;;
    *) fail "SKIP_NGINX 必须是 true 或 false" ;;
esac
[[ "$HEALTH_TIMEOUT" =~ ^[0-9]+$ ]] || fail "HEALTH_TIMEOUT 必须是秒数"
(( HEALTH_TIMEOUT >= 10 && HEALTH_TIMEOUT <= 600 )) || \
    fail "HEALTH_TIMEOUT 必须在 10-600 秒之间"
if [[ "$SKIP_NGINX" == "false" ]]; then
    [[ "$DOMAIN" =~ ^[A-Za-z0-9.-]+$ ]] || fail "请通过 DOMAIN 指定合法域名"
    [[ -n "$LETSENCRYPT_EMAIL" ]] || fail "请通过 LETSENCRYPT_EMAIL 指定证书通知邮箱"
fi
[[ -f "$PROJECT_DIR/requirements-server.txt" ]] || fail "请从项目根目录执行部署"

echo "[1/8] 安装系统依赖"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
SYSTEM_PACKAGES=(python3 python3-venv python3-pip curl iproute2)
if [[ "$SKIP_NGINX" == "false" ]]; then
    SYSTEM_PACKAGES+=(nginx certbot)
fi
apt-get install -y -qq "${SYSTEM_PACKAGES[@]}"

echo "[2/8] 创建隔离用户与共享目录"
if ! id "$APP_USER" >/dev/null 2>&1; then
    useradd --system --home "$APP_ROOT" --shell /usr/sbin/nologin "$APP_USER"
fi
install -d -m 0750 -o "$APP_USER" -g "$APP_USER" \
    "$APP_ROOT" "$SHARED_DIR" "$RELEASES_DIR"
install -d -m 0700 -o "$APP_USER" -g "$APP_USER" \
    "$SHARED_DIR/data" "$SHARED_DIR/logs"

if [[ -n "$ENV_FILE" ]]; then
    [[ -f "$ENV_FILE" ]] || fail "ENV_FILE 不存在: $ENV_FILE"
    install -m 0600 -o "$APP_USER" -g "$APP_USER" \
        "$ENV_FILE" "$SHARED_DIR/.env"
elif [[ ! -f "$SHARED_DIR/.env" ]]; then
    fail "首次部署必须通过 ENV_FILE 提供生产环境配置"
fi
chmod 0600 "$SHARED_DIR/.env"
chown "$APP_USER:$APP_USER" "$SHARED_DIR/.env"

APP_PORT="$(
    sed -n 's/^[[:space:]]*SERVER_PORT[[:space:]]*=[[:space:]]*//p' \
        "$SHARED_DIR/.env" | tail -n 1 | tr -d "\"'"
)"
APP_PORT="${APP_PORT:-8900}"
[[ "$APP_PORT" =~ ^[0-9]+$ ]] || fail "SERVER_PORT 必须是数字"
(( APP_PORT >= 1 && APP_PORT <= 65535 )) || fail "SERVER_PORT 超出范围"

if ! systemctl is-active --quiet "$SERVICE_NAME" 2>/dev/null; then
    if ss -ltnH "sport = :$APP_PORT" 2>/dev/null | grep -q .; then
        fail "端口 $APP_PORT 已被其他服务占用"
    fi
fi

echo "[3/8] 创建版本化发布目录"
GIT_SHA="$(git -C "$PROJECT_DIR" rev-parse --short HEAD 2>/dev/null || echo nogit)"
RELEASE_ID="$(date -u +%Y%m%d%H%M%S)-$GIT_SHA"
RELEASE_DIR="$RELEASES_DIR/$RELEASE_ID"
install -d -m 0750 -o "$APP_USER" -g "$APP_USER" "$RELEASE_DIR"
cp -a "$PROJECT_DIR/server" "$RELEASE_DIR/server"
cp "$PROJECT_DIR/requirements-server.txt" "$RELEASE_DIR/"
ln -s "$SHARED_DIR/.env" "$RELEASE_DIR/.env"
ln -s "$SHARED_DIR/data" "$RELEASE_DIR/data"
ln -s "$SHARED_DIR/logs" "$RELEASE_DIR/logs"
chown -R "$APP_USER:$APP_USER" "$RELEASE_DIR"

python3 -m venv "$RELEASE_DIR/venv"
"$RELEASE_DIR/venv/bin/pip" install --upgrade pip -q
"$RELEASE_DIR/venv/bin/pip" install \
    -r "$RELEASE_DIR/requirements-server.txt" -q
chown -R "$APP_USER:$APP_USER" "$RELEASE_DIR/venv"

echo "[4/8] 验证应用配置"
(
    cd "$RELEASE_DIR"
    runuser -u "$APP_USER" -- \
        "$RELEASE_DIR/venv/bin/python" -c \
        "from server.config import validate_runtime_config; validate_runtime_config()"
) 2>/dev/null || {
        echo "应用配置验证失败，请检查 $SHARED_DIR/.env" >&2
        exit 1
    }

echo "[5/8] 切换 current 并启动 systemd"
PREVIOUS_RELEASE=""
if [[ -L "$CURRENT_LINK" ]]; then
    PREVIOUS_RELEASE="$(readlink -f "$CURRENT_LINK" 2>/dev/null || true)"
fi

rollback_application() {
    echo "应用启动检查失败，正在恢复上一个 release..." >&2
    set +e
    systemctl stop "$SERVICE_NAME" >/dev/null 2>&1 || true
    if [[ -n "$PREVIOUS_RELEASE" && "$PREVIOUS_RELEASE" != "$CURRENT_LINK" \
        && -d "$PREVIOUS_RELEASE" ]]; then
        ln -sfnT "$PREVIOUS_RELEASE" "$CURRENT_LINK"
        systemctl start "$SERVICE_NAME"
    else
        rm -f "$CURRENT_LINK"
    fi
    set -e
}

ln -sfnT "$RELEASE_DIR" "$CURRENT_LINK"
cp "$PROJECT_DIR/deploy/gdd-credential.service" \
    "/etc/systemd/system/$SERVICE_NAME.service"
systemctl daemon-reload
systemd-analyze verify "/etc/systemd/system/$SERVICE_NAME.service"
systemctl enable "$SERVICE_NAME" >/dev/null
if ! systemctl restart "$SERVICE_NAME"; then
    rollback_application
    fail "服务启动命令失败"
fi

HEALTH_URL_LOCAL="http://127.0.0.1:$APP_PORT/health/live"
HEALTH_DEADLINE=$((SECONDS + HEALTH_TIMEOUT))
until curl --fail --silent "$HEALTH_URL_LOCAL" >/dev/null 2>&1; do
    if ! systemctl is-active --quiet "$SERVICE_NAME"; then
        systemctl --no-pager --full status "$SERVICE_NAME" || true
        rollback_application
        fail "服务启动失败"
    fi
    if (( SECONDS >= HEALTH_DEADLINE )); then
        systemctl --no-pager --full status "$SERVICE_NAME" || true
        rollback_application
        fail "本地健康检查在 ${HEALTH_TIMEOUT} 秒内未通过"
    fi
    sleep 2
done

if [[ "$SKIP_NGINX" == "true" ]]; then
    echo "[6/8] 已跳过 Nginx 与证书配置"
    echo "[7/8] 已跳过 HTTPS 反向代理"
    HEALTH_URL="$HEALTH_URL_LOCAL"
else
    echo "[6/8] 配置 Nginx HTTP 与证书"
    install -d -m 0755 /var/www/certbot
    sed "s/__DOMAIN__/$DOMAIN/g" \
        "$PROJECT_DIR/deploy/nginx-gdd-http.conf" >"$NGINX_SITE"
    ln -sfn "$NGINX_SITE" "$NGINX_ENABLED"
    nginx -t
    systemctl reload nginx

    if [[ ! -f "/etc/letsencrypt/live/$DOMAIN/fullchain.pem" ]]; then
        certbot certonly --webroot \
            --webroot-path /var/www/certbot \
            --domain "$DOMAIN" \
            --email "$LETSENCRYPT_EMAIL" \
            --agree-tos --non-interactive
    fi

    echo "[7/8] 启用 HTTPS 反向代理"
    sed \
        -e "s/__DOMAIN__/$DOMAIN/g" \
        -e "s/__APP_PORT__/$APP_PORT/g" \
        "$PROJECT_DIR/deploy/nginx-gdd.conf" >"$NGINX_SITE"
    nginx -t
    systemctl reload nginx
    HEALTH_URL="https://$DOMAIN/health/live"
fi

echo "[8/8] 最终检查"
curl --fail --silent --show-error "$HEALTH_URL" >/dev/null

echo
echo "部署完成"
echo "  release: $RELEASE_ID"
echo "  service: systemctl status $SERVICE_NAME"
echo "  logs:    journalctl -u $SERVICE_NAME -f"
echo "  health:  $HEALTH_URL"
echo
echo "保留了历史 release；需要回滚时运行："
echo "  sudo bash deploy/rollback.sh <release-id>"
