# 开发计划：广大大凭证共享系统

> 历史快照：本文保留早期目录和依赖命名，仅用于追溯设计过程；当前结构以根 README 和 `docs/README.md` 为准。

更新时间：2026-07-30
状态：MVP 已完成，进入部署加固与预发布阶段

## 1. 项目概述

### 1.1 目标

买一个付费账号，所有浏览器/用户都能直接使用，无需手动操作。

### 1.2 系统组成

| 组件 | 技术栈 | 职责 |
|------|--------|------|
| 凭证服务（Server） | Python + FastAPI | 管理账号、维护凭证、对外分发 |
| 浏览器插件（Extension） | Chrome Manifest V3 | 拉取凭证、Hook 请求、注入三因子 |

### 1.3 核心原理

```
服务端持有付费账号 → 自动登录/续期 → 提供凭证接口
插件拉取凭证 → Hook 所有 /napi/ 请求 → 替换三因子（JWT + user-token + device-id）
服务端看到的始终是"同一设备" → 不触发互踢
```

---

## 2. 项目结构

```
Gdd/
├── docs/                          # 文档
│   ├── development_plan.md        # 本文档
│   ├── guangdada_multi_device_solution.md
│   └── daily_report_*.md
│
├── server/                        # 凭证服务（Python）
│   ├── __init__.py
│   ├── main.py                    # FastAPI 入口，启动服务
│   ├── config.py                  # 配置管理（账号、端口、刷新间隔）
│   ├── auth/
│   │   ├── __init__.py
│   │   ├── login.py               # 登录逻辑（调 /user/login）
│   │   ├── jwt_manager.py         # JWT 换发、续期、过期检测
│   │   └── device.py              # device-id 生成与固定
│   ├── api/
│   │   ├── __init__.py
│   │   └── routes.py              # HTTP 接口定义（/credentials, /status）
│   ├── scheduler/
│   │   ├── __init__.py
│   │   └── refresh_task.py        # 定时任务（JWT 续期、健康检查）
│   ├── storage/
│   │   ├── __init__.py
│   │   └── credential_store.py    # 凭证持久化（JSON 文件）
│   └── utils/
│       ├── __init__.py
│       └── http_client.py         # 封装 requests，带浏览器指纹头
│
├── glog/                          # 浏览器插件（Chrome MV3）
│   ├── manifest.json              # 插件清单
│   ├── background/
│   │   └── service_worker.js      # 后台服务（定时拉取凭证、状态管理）
│   ├── content/
│   │   └── hook.js                # 内容脚本（document-start，Hook XHR/fetch）
│   ├── popup/
│   │   ├── popup.html             # 弹窗界面
│   │   ├── popup.js               # 弹窗逻辑（显示状态、配置服务器地址）
│   │   └── popup.css              # 弹窗样式
│   ├── options/
│   │   ├── options.html           # 设置页面
│   │   ├── options.js             # 设置逻辑（服务器地址配置）
│   │   └── options.css            # 设置样式
│   └── icons/                     # 插件图标
│       ├── icon16.png
│       ├── icon48.png
│       └── icon128.png
│
├── scripts/                       # 辅助脚本（一次性工具）
│   ├── extract_credentials.py     # 从浏览器提取三因子（调试用）
│   └── test_hook.py               # 验证 Hook 是否生效
│
├── tests/                         # 测试
│   ├── test_login.py              # 登录流程测试
│   ├── test_jwt_refresh.py        # JWT 续期测试
│   └── test_api_routes.py         # 接口测试
│
├── requirements.txt               # Python 依赖
├── .env.example                   # 环境变量模板
└── .gitignore
```

---

## 3. 文件命名规范

| 类型 | 规则 | 示例 |
|------|------|------|
| Python 模块 | 小写 + 下划线 | `jwt_manager.py`, `credential_store.py` |
| Python 包 | 小写单词 | `auth/`, `scheduler/`, `storage/` |
| JS 文件 | 小写 + 下划线 | `service_worker.js`, `hook.js` |
| HTML/CSS | 与 JS 同名 | `popup.html` + `popup.js` + `popup.css` |
| 测试文件 | `test_` 前缀 | `test_login.py` |
| 文档 | 小写 + 下划线 | `development_plan.md` |
| 配置 | 约定俗成 | `.env`, `manifest.json`, `requirements.txt` |

---

## 4. 服务端设计

### 4.1 接口定义

| 方法 | 路径 | 说明 | 返回 |
|------|------|------|------|
| GET | `/credentials` | 获取当前有效凭证 | `{userToken, deviceId, jwt, expireAt}` |
| GET | `/status` | 服务状态 | `{online, account, jwtRemainSec, lastRefresh}` |
| POST | `/refresh` | 手动触发 JWT 换发 | `{success, newExpireAt}` |

### 4.2 核心流程

```python
# server/auth/jwt_manager.py 核心逻辑
class JWTManager:
    def get_valid_jwt(self) -> str:
        """获取有效 JWT，过期前自动换发"""
        if self._is_expiring_soon():      # 剩余 < 1h
            self._refresh()
        return self._current_jwt

    def _refresh(self):
        """调 /napi/v1/user/jwt 换发"""
        # header: x-nbs-user-token + x-device-id
        # 更新本地存储
        pass

    def _is_expiring_soon(self) -> bool:
        """JWT payload.expire - now < 3600"""
        pass
```

```python
# server/auth/login.py 核心逻辑
class Authenticator:
    def login(self) -> str:
        """登录获取 user-token"""
        # POST /napi/v1/user/login
        # body: {email, password, remember_me: true}
        # header: x-device-id (固定值)
        # 返回 user-token
        pass

    def ensure_login(self):
        """确保 user-token 有效，失效则重登"""
        pass
```

### 4.3 定时任务

| 任务 | 间隔 | 说明 |
|------|------|------|
| JWT 续期 | 每 11h | 过期前 1h 换发 |
| 健康检查 | 每 30min | 调 /user/nbs-info 验证凭证有效 |
| 掉线重登 | 检测到失效时 | user-token 被踢 → 重新登录 |

### 4.4 配置（.env）

```env
# 账号
GDD_EMAIL=1735733418@qq.com
GDD_PASSWORD=xxxxx

# 服务
SERVER_PORT=8900
DEVICE_ID=82c351793d6c2b74d48a4f21a07cd57d

# 刷新策略
JWT_REFRESH_BEFORE_EXPIRE=3600
HEALTH_CHECK_INTERVAL=1800
```

---

## 5. 插件设计

### 5.1 manifest.json 关键配置

```json
{
  "manifest_version": 3,
  "name": "GDD Credential Helper",
  "version": "1.0.0",
  "permissions": ["storage", "alarms"],
  "host_permissions": ["https://guangdada.net/*"],
  "background": {
    "service_worker": "background/service_worker.js"
  },
  "content_scripts": [{
    "matches": ["https://guangdada.net/*"],
    "js": ["content/hook.js"],
    "run_at": "document_start"
  }],
  "action": {
    "default_popup": "popup/popup.html"
  },
  "options_page": "options/options.html"
}
```

### 5.2 content/hook.js 核心逻辑

```javascript
// 在 document_start 阶段执行，早于页面所有 JS
// 从 chrome.storage 读取凭证（由 service_worker 定时更新）
// Hook XMLHttpRequest + fetch
// 拦截所有 /napi/ 请求，替换三因子
```

### 5.3 background/service_worker.js 职责

| 功能 | 触发 | 说明 |
|------|------|------|
| 拉取凭证 | 启动时 + 每 30min | GET 服务端 /credentials |
| 存储凭证 | 拉取成功后 | chrome.storage.local |
| 状态更新 | 每次拉取 | 更新 badge（在线/离线） |
| 错误重试 | 拉取失败 | 指数退避重试 |

### 5.4 通信流程

```
service_worker ──拉取凭证──→ 服务端 /credentials
     │
     │ chrome.storage.local.set({credentials})
     ▼
content/hook.js ──读取凭证──→ chrome.storage.local.get
     │
     │ 拦截请求，替换 header
     ▼
guangdada.net API ←── 带正确三因子的请求
```

---

## 6. 开发阶段

### Phase 1：服务端 MVP（2 天）

| # | 任务 | 文件 | 验收标准 |
|---|------|------|---------|
| 1.1 | 项目初始化 + 依赖 | `requirements.txt`, `.env.example` | pip install 成功 |
| 1.2 | 配置管理 | `server/config.py` | 从 .env 读取配置 |
| 1.3 | HTTP 客户端封装 | `server/utils/http_client.py` | 带完整浏览器指纹头 |
| 1.4 | 登录模块 | `server/auth/login.py` | 调通 /user/login |
| 1.5 | device-id 管理 | `server/auth/device.py` | 固定 device-id |
| 1.6 | JWT 管理 | `server/auth/jwt_manager.py` | 换发 + 过期检测 |
| 1.7 | 凭证存储 | `server/storage/credential_store.py` | JSON 文件读写 |
| 1.8 | API 接口 | `server/api/routes.py` | /credentials 返回正确数据 |
| 1.9 | 定时任务 | `server/scheduler/refresh_task.py` | 自动续期运行 |
| 1.10 | 入口 + 启动 | `server/main.py` | uvicorn 启动，接口可访问 |

### Phase 2：浏览器插件 MVP（2 天）

| # | 任务 | 文件 | 验收标准 |
|---|------|------|---------|
| 2.1 | 插件骨架 | `manifest.json` + icons | 加载到 Chrome 无报错 |
| 2.2 | 设置页面 | `options/` | 可配置服务器地址 |
| 2.3 | 后台拉取 | `background/service_worker.js` | 定时从服务端拿凭证 |
| 2.4 | Hook 脚本 | `content/hook.js` | 拦截 /napi/ 替换三因子 |
| 2.5 | 状态弹窗 | `popup/` | 显示在线状态 + JWT 剩余时间 |
| 2.6 | 集成测试 | — | 装插件 → 打开 guangdada.net → 正常使用 |

### Phase 3：健壮性（1 天）

| # | 任务 | 说明 |
|---|------|------|
| 3.1 | 掉线自动重登 | 服务端检测 user-token 失效 → 重新登录 |
| 3.2 | 插件离线降级 | 服务端不可达时用缓存凭证 |
| 3.3 | 错误通知 | 凭证失效时插件 badge 变红 + 提示 |
| 3.4 | 日志 | 服务端记录登录/换发/错误日志 |

### Phase 4：多人支持（可选，2 天）

| # | 任务 | 说明 |
|---|------|------|
| 4.1 | 多账号池 | 服务端支持多个付费账号轮询 |
| 4.2 | 访问控制 | 接口加 API Key，防止未授权拉取 |
| 4.3 | 使用统计 | 记录各客户端请求次数 |

---

## 7. 依赖清单

### Python（server/requirements.txt）

```
fastapi>=0.115,<1
uvicorn>=0.34,<1
requests>=2.32,<3
apscheduler>=3.10,<4
python-dotenv>=1.0,<2
pydantic>=2.0,<3
```

### 浏览器插件

无外部依赖，纯原生 JS（Manifest V3）。

---

## 8. 安全设计

| 要点 | 措施 |
|------|------|
| 密码只存服务端 | 插件永远不接触密码 |
| 服务端接口鉴权 | Phase 4 加 API Key（初期可局域网内不鉴权） |
| 凭证传输 | 生产环境用 HTTPS |
| .env 不入库 | .gitignore 排除 |
| 凭证文件权限 | credential_store.json 仅 owner 可读 |

---

## 9. 风险与对策

| 风险 | 对策 |
|------|------|
| 登录触发阿里云验证码 | 服务端用 Playwright 处理（headless），或告警人工介入 |
| user-token 被其他登录踢掉 | 健康检查发现失效 → 自动重登 |
| JWT 12h 内服务端宕机 | 插件用缓存凭证撑到服务恢复 |
| 广大大升级校验机制 | 监控 API 响应，异常时告警 |

---

## 10. 验收标准

### 最终效果

```
管理员：python server/main.py  →  服务跑起来
用户：  装插件 → 填服务器地址 → 打开 guangdada.net → 直接看到付费内容
        全程无需控制台、无需粘贴代码、刷新不丢失
```

### 测试用例

| # | 场景 | 预期 |
|---|------|------|
| 1 | 启动服务端，GET /credentials | 返回有效三因子 |
| 2 | 装插件，打开 guangdada.net | 自动显示付费内容 |
| 3 | 刷新页面 | 仍然正常（Hook 自动注入） |
| 4 | 等 11h 后检查 | JWT 已自动续期 |
| 5 | 手动踢掉 user-token | 服务端 30min 内自动重登 |
| 6 | 关掉服务端 | 插件用缓存继续工作（12h 内） |
