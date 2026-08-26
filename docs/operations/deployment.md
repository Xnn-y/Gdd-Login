# GDD 凭证服务部署指南

更新时间：2026-07-30
适用范围：Debian/Ubuntu、systemd、已有 Nginx 且同机运行多个后端项目

## 1. 部署结论

项目采用“独立 Linux 用户 + 独立 systemd unit + 独立内部端口 + 独立子域名”的方式部署，不占用其他项目目录，不删除任何已有 Nginx 站点，也不直接向公网暴露 Uvicorn。

推荐拓扑：

```text
Chrome 扩展
    │ HTTPS + X-API-Key
    ▼
gdd.example.com:443
    │ Nginx 反向代理
    ▼
127.0.0.1:8900
    │ systemd: gdd-credential.service
    ▼
/opt/gdd-credential/current
    ├── server/
    ├── venv/
    └── data/logs/.env -> /opt/gdd-credential/shared/
```

部署脚本使用版本化 release：

```text
/opt/gdd-credential/
├── current -> releases/20260730120000-abcdef0
├── releases/
│   ├── 20260730120000-abcdef0/
│   └── 20260731100000-bcdef12/
└── shared/
    ├── .env
    ├── data/
    └── logs/
```

这样升级只切换 `current` 软链接，旧版本保留，可快速回滚。

## 2. 在执行部署前需要确认的服务器信息

请提供以下信息即可，不要发送密码、JWT、Cookie、API Key、SSH 私钥或 `.env` 内容。

1. Linux 发行版、版本和 CPU 架构。
2. 当前反向代理是 Nginx、Caddy、Traefik、宝塔还是 Docker 网关。
3. 其他项目使用 systemd、Docker Compose、宝塔进程管理器或其他方式。
4. 准备给本项目使用的子域名，以及 DNS 是否可以新增 A/AAAA 记录。
5. 当前已占用的本机监听端口，建议为本项目预留一个仅监听回环地址的端口。
6. 云厂商安全组与服务器防火墙是否已开放 80/443。
7. 是否已有统一的 Let's Encrypt/SSL 证书管理方式。
8. 服务器 CPU、内存和剩余磁盘空间。
9. 希望通过 Git 拉取、压缩包上传，还是 CI/CD 发布。

可以把以下命令的输出发来：

```bash
cat /etc/os-release
uname -m
sudo ss -lntp
systemctl is-active nginx caddy docker
nginx -v 2>&1 || true
docker --version 2>/dev/null || true
free -h
df -h /
```

如果 Nginx 由宝塔、1Panel、Docker 或其他平台管理，先不要执行 `deploy/setup.sh`，需要按现有管理方式调整配置路径。

## 3. 域名、端口和资源规划

建议：

- 子域名：`gdd.<你的域名>`
- 内部端口：从未占用端口中选择，例如 `18900`
- 公网端口：只使用现有 Nginx 的 `80/443`
- 应用目录：`/opt/gdd-credential`
- Linux 用户：`gdd`
- systemd unit：`gdd-credential.service`
- Nginx site：`gdd-credential`

不要让 Uvicorn 监听公网 IP。标准部署使用 `SERVER_HOST=127.0.0.1`；如果未来放入 Docker 网络，才应在隔离网络和显式 `ALLOW_PUBLIC_BIND=true` 的前提下监听所有网卡。

## 4. 生产环境配置

先在本地或服务器安全目录创建 `gdd.env`。权限应为 `0600`：

```env
APP_ENV=production
SERVER_HOST=127.0.0.1
SERVER_PORT=18900
ALLOW_PUBLIC_BIND=false

# 单账号模式
GDD_EMAIL=account@example.com
GDD_PASSWORD=replace-with-real-password
DEVICE_ID=replace-with-stable-32-char-device-id

# 多账号模式使用 GDD_ACCOUNTS，并删除上面的单账号项
# GDD_ACCOUNTS=[{"email":"a@example.com","password":"...","deviceId":"..."}]

# 至少 24 字符；建议每个客户端分配独立随机 key
API_KEYS=replace-with-long-random-api-key
ALLOW_UNAUTHENTICATED=false

JWT_REFRESH_BEFORE_EXPIRE=3600
HEALTH_CHECK_INTERVAL=1800
```

生成随机 API Key：

```bash
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
```

注意：

- 不要把生产 `.env` 提交到 Git。
- 不要复用其他项目的 API Key。
- 生产和预发布环境禁止 `ALLOW_UNAUTHENTICATED=true`。
- 当前 Git 历史曾出现测试凭证，正式部署前应轮换对应账号密码、Cookie 和所有会话凭证；若仓库曾共享，还应单独安排历史清理。

## 5. 标准部署流程

### 5.1 上传代码

将项目上传到服务器临时目录，例如：

```bash
/srv/releases/gdd-source/
```

确认以下文件存在：

```bash
test -f requirements.txt
test -f deploy/setup.sh
test -f deploy/gdd-credential.service
```

### 5.2 首次部署

确保子域名已经解析到服务器，然后执行：

```bash
cd /srv/releases/gdd-source

sudo DOMAIN=gdd.example.com \
  LETSENCRYPT_EMAIL=ops@example.com \
  ENV_FILE=/root/gdd.env \
  bash deploy/setup.sh
```

脚本会：

1. 安装 Python、Nginx、Certbot 等依赖。
2. 创建 `gdd` 隔离用户和私有数据目录。
3. 创建版本化 release 和独立虚拟环境。
4. 在切流前验证 `.env`。
5. 安装并校验 systemd unit。
6. 先启用 HTTP ACME 配置，再申请证书。
7. 切换到 HTTPS 反向代理。
8. 检查本地和公网存活探针。

脚本不会删除默认站点，也不会修改其他项目的 systemd unit。

### 5.3 后续升级

将新版本源码上传到新的临时目录，执行：

```bash
cd /srv/releases/gdd-source-new

sudo DOMAIN=gdd.example.com \
  LETSENCRYPT_EMAIL=ops@example.com \
  bash deploy/setup.sh
```

不提供 `ENV_FILE` 时会复用 `/opt/gdd-credential/shared/.env`。

### 5.4 无域名时仅部署本机后端

如果暂时没有域名，可以先只部署 systemd 后端，不安装或修改 Nginx、Certbot：

```bash
cd /srv/releases/gdd-source

sudo SKIP_NGINX=true \
  ENV_FILE=/root/gdd.env \
  bash deploy/setup.sh
```

此模式只监听 `.env` 中配置的 `127.0.0.1:SERVER_PORT`。部署完成后通过
`http://127.0.0.1:SERVER_PORT/health/live` 验证；在配置可信 HTTPS 前，
浏览器扩展不能从远程设备直接连接该服务。

## 6. 如果服务器已有统一 Nginx

如果不希望脚本安装或管理 Nginx，可以只参考模板：

- 首次签证书：[nginx-gdd-http.conf](../../deploy/nginx-gdd-http.conf)
- 正式 HTTPS：[nginx-gdd.conf](../../deploy/nginx-gdd.conf)

需要替换：

```text
__DOMAIN__   -> 实际子域名
__APP_PORT__ -> 实际内部端口
```

`limit_req_zone` 必须位于 Nginx `http` 上下文。标准 Debian/Ubuntu 的 `sites-enabled/*` 在 `http` 中被 include，因此模板可直接使用；如果现有 Nginx 目录结构不同，需要把该指令放到主配置的 `http {}` 内。

修改后始终先执行：

```bash
sudo nginx -t
sudo systemctl reload nginx
```

不要直接重启 Nginx，否则配置错误可能同时影响服务器上的其他项目。

## 7. 部署验证

### 7.1 服务与日志

```bash
sudo systemctl status gdd-credential --no-pager
sudo journalctl -u gdd-credential -n 100 --no-pager
```

### 7.2 健康探针

```bash
curl -fsS https://gdd.example.com/health/live
curl -fsS https://gdd.example.com/health/ready
```

预期：

- `/health/live` 返回 `status=ok`。
- `/health/ready` 至少有一个可用账号时返回 `status=ready`。
- 没有可用账号时 readiness 返回 HTTP 503，但进程仍可保持运行并由定时任务重试登录。

### 7.3 API 鉴权

```bash
# 必须返回 401
curl -i https://gdd.example.com/credentials

# 必须返回 403
curl -i -H 'X-API-Key: wrong' \
  https://gdd.example.com/credentials

# 必须返回 200；不要把输出粘贴到聊天或日志
curl -fsS -H 'X-API-Key: <real-key>' \
  https://gdd.example.com/status
```

`/credentials` 会返回敏感三因子，不要在共享终端、工单或 CI 日志中打印响应体。

### 7.4 证书续期

```bash
sudo certbot renew --dry-run
systemctl list-timers | grep certbot
```

## 8. Chrome 扩展部署

扩展版本为 `1.1.1`，使用 Manifest V3 `declarativeNetRequest` 动态规则修改广大大 `/napi/` 请求头，不再通过页面 DOM 事件传递凭证。

打包前：

```powershell
python -m json.tool extension/manifest.json
node --check extension/background/service_worker.js
node --check extension/options/options.js
```

在 Chrome 中先使用“加载已解压的扩展程序”进行预发布验证。设置页面填写：

- `https://glin.v-ma.com`
- 分配给该客户端的 API Key

保存时 Chrome 会请求该服务器域名的最小访问权限。生产服务器必须使用 HTTPS；只有 `localhost`/`127.0.0.1` 允许 HTTP。

验证项目：

1. 扩展 badge 显示 `ON`。
2. 打开广大大页面，业务请求正常。
3. DevTools 页面上下文无法读取扩展保存的三因子。
4. 断开凭证服务后 badge 进入降级状态，未过期缓存继续工作。
5. 缓存过期后动态请求头规则自动移除。

确认预发布无误后，再从 `extension/` 重新生成分发 ZIP，不要复用本地旧压缩包。ZIP 属于发布产物，不提交到源码仓库。

## 9. 回滚

### 9.1 更换生产账号

当前账号 VIP 到期或凭证失效时，在服务器拉取包含脚本的最新代码后运行：

```bash
cd /root/gdd-source
sudo bash deploy/update_account.sh
```

脚本只要求交互输入新账号和密码，并会自动：

1. 保留现有 API Key、端口及其他生产配置；
2. 沿用当前稳定 `DEVICE_ID`，缺失时自动生成；
3. 删除 `credentials*.json` 旧凭证，不删除 `stats.json`；
4. 重启 `gdd-credential` 并等待 `/health/ready`；
5. 登录或启动失败时恢复原 `.env` 并重新启动服务；
6. 如果 `/root/gdd.env` 已存在，同步更新该配置，防止以后部署覆盖新账号。

脚本会把账号池切换为一个新账号。密码使用隐藏输入，不会显示在终端或脚本日志中。

验证：

```bash
systemctl is-active gdd-credential
curl -fsS https://glin.v-ma.com/health/ready
journalctl -u gdd-credential -n 30 --no-pager
```

预期服务为 `active`，就绪接口返回 `status=ready`。

### 9.2 回滚应用版本

查看可用版本：

```bash
ls -1 /opt/gdd-credential/releases
readlink -f /opt/gdd-credential/current
```

回滚：

```bash
cd /srv/releases/gdd-source
sudo bash deploy/rollback.sh <release-id>
```

回滚只切换代码和虚拟环境，继续使用同一份 `.env`、凭证数据和日志。

如果新版本修改了数据格式，必须在发布说明中注明向后兼容性；当前 JSON 凭证和统计格式没有迁移步骤。

## 10. 监控和日常运维

建议至少监控：

- `https://gdd.example.com/health/live`：进程存活。
- `https://gdd.example.com/health/ready`：账号可用。
- systemd restart 次数。
- Nginx 5xx 数量。
- 日志中的登录失败、JWT 续期失败和连续重登。
- 磁盘空间及 `/opt/gdd-credential/shared/logs` 大小。
- 证书到期时间。

常用命令：

```bash
sudo journalctl -u gdd-credential -f
sudo systemctl restart gdd-credential
sudo nginx -t
sudo certbot certificates
```

应用日志有轮转，但 journal 日志保留策略由服务器统一配置。不要通过公开监控接口暴露账号邮箱、错误详情或原始凭证。

## 11. 上线门槛

正式放量前应全部满足：

- [ ] 旧测试凭证已经轮换。
- [ ] 生产 `API_KEYS` 已配置，匿名请求被拒绝。
- [ ] 内部端口未对公网开放。
- [ ] Nginx `nginx -t` 通过且未影响其他站点。
- [ ] HTTPS 和 Certbot dry-run 通过。
- [ ] systemd unit 验证和启动通过。
- [ ] `/health/live` 与 `/health/ready` 正常。
- [ ] Chrome 扩展使用新版本并完成权限验证。
- [ ] 自动 JWT 续期至少观察一个完整周期。
- [ ] 服务重启、断网降级和回滚均已演练。
- [ ] 已确认账号许可和供应商条款允许当前使用方式。
