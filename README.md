# GDD Login

GDD Login 是一套供内部使用的浏览器扩展与凭证服务。浏览器扩展在需要访问广大大数据接口时，从受控的 FastAPI 服务获取短期可用凭证；服务端负责账号登录、凭证刷新、API Key 鉴权、健康检查和使用统计。

项目已经部署并有人实际使用。维护重点是保证凭证可用、服务端鉴权有效，并避免账号密码和会话凭证进入扩展包、日志或仓库。

## 架构

```text
Edge / Chrome 扩展
  -> HTTPS + X-API-Key
  -> FastAPI 凭证服务
  -> 账号池登录与定时刷新
  -> 广大大数据接口
```

- 扩展源码位于 `extension/`。
- FastAPI 入口是 `server.main:app`，默认端口由环境变量配置。
- `/health/live` 检查进程存活，`/health/ready` 检查是否至少有一个可用账号。
- `/credentials`、`/refresh` 等业务接口要求 `X-API-Key`。
- 生产环境不允许空 API Key；只有显式开启本地开发开关时才能无鉴权运行。

## 仓库结构

```text
extension/                  # 浏览器扩展源码
server/                     # FastAPI 凭证服务
tests/                      # Python 与扩展回归测试
deploy/                     # systemd、Nginx、发布与运维脚本
tools/research/             # 上游链路研究与脱敏分析工具
docs/                       # 分层后的使用、架构、运维、研究和历史文档
.env.example                # 脱敏配置模板
requirements.txt            # 生产服务依赖
requirements-dev.txt        # 开发、测试与研究依赖
```

`data/`、`logs/`、`.env`、浏览器 profile 和抓取分析产物只属于本地或服务器运行环境，不应提交。

## 本地运行

创建虚拟环境并安装服务依赖：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

按 `.env.example` 填入本地测试配置后启动：

```powershell
python -m uvicorn server.main:app --host 127.0.0.1 --port 8900
```

不要把生产账号、密码、API Key 或凭证文件复制到仓库。

## 测试

```powershell
python -m pytest -q
node tests\test_extension_worker.js
```

修改运维脚本时还应运行：

```bash
bash -n deploy/update_account.sh
```

## 扩展使用

1. 在 Edge 或 Chrome 的扩展管理页打开开发人员模式。
2. 选择“加载解压缩的扩展”，加载 `extension/`。
3. 在扩展设置中填写服务地址和 API Key。
4. 先验证服务健康状态，再在目标页面验证数据获取。

正式分发 ZIP 是构建产物，不纳入 Git。每次都应从当前 `extension/` 重新生成并附带版本说明，不能用本地旧压缩包代替源码记录。

## 文档

- [文档导航](./docs/README.md)
- [维护与接手说明](./docs/HANDOFF.md)
- [用户说明](./docs/user/README.md)
- [生产部署指南](./docs/operations/deployment.md)
- [数据获取链路](./docs/research/fetch-chain.md)

## 安全边界

- 服务必须部署在 HTTPS 后，并使用足够长、随机的 API Key。
- 账号密码只放在权限为 `0600` 的服务器环境文件中。
- 浏览器扩展只能持有调用服务所需的 API Key，不能包含广大大账号密码或可复用会话凭证。
- 日志、诊断输出和文档不得记录密码、完整 Token、Cookie 或凭证 JSON。
- 账号切换、部署和重启前要确认影响范围，并在操作后检查 live、ready 和业务接口。
