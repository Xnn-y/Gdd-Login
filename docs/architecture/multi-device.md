# 广大大多设备共用方案

更新时间：2026-07-28  
状态：**手动多浏览器方案已验证成功**  
范围：**第一期仅做主业务（nbs）**，子产品（ASO/FindNiche/电商选品等）后续拓展

## 1. 核心发现（实测证实）

### 1.1 认证架构

```
登录（/user/login）
  → user-token（长期有效，直到被新登录替代）
      → 换发（GET /user/jwt）
          → JWT（12h 有效，签发后不可撤销）
              → 所有业务 API（Authorization 头）
```

### 1.2 实测结论

| # | 结论 | 证据 |
|---|------|------|
| 1 | user-token 在新设备登录时**立刻**失效 | 内置浏览器调 /user/jwt 返回 401 MULTI DEVICE LOGIN |
| 2 | 已签发的 JWT **不受影响**，12h 内持续有效 | 旧 JWT 调 nbs-info、creative/count 均返回 200 |
| 3 | 服务端**无 JWT 黑名单**，不可撤销 | 连续换发 6 次后，初始 JWT 仍能调通 API |
| 4 | /user/jwt **无频率限制**（短期 6 次） | 5 次连续换发全部 200 SUCCESS |
| 5 | 换发新 JWT **不作废**旧 JWT | 初始/中间/最新 JWT 同时可用 |
| 6 | user-token **不被换发消耗** | 6 次换发后仍可继续换发 |
| 7 | JWT 过期时间 = 换发时刻 + 12h | 每次换发返回的 expire 均为当前时间+43200s |
| 8 | 业务 API 验 JWT + user-token + device-id 三者绑定 | 三者必须来自同一会话 |
| 9 | device-id **参与每个请求的校验** | 不同 device-id 使用同一 user-token 会触发互踢 |
| 10 | 伪装 device-id 后多浏览器可同时使用 | Edge/Chrome 同时成功访问 display-ads |
| 11 | FingerprintJS 生成 device-id（运行时） | 值为 32 位 hex，不同浏览器生成不同值 |

### 1.3 JWT 有效期

- 算法：HS256
- 有效期：12 小时（43200 秒）
- 过期时间写在 JWT payload 的 `expire` 字段
- 前端在页面加载时和 JWT 过期时触发换发

### 1.4 三因子绑定机制（关键发现）

每个 API 请求携带以下三个认证因子，服务端校验其绑定关系：

```
请求头：
  Authorization: JWT
  x-device-id: FingerprintJS 生成的 32 位 hex
  x-nbs-user-token: user-token
  x-timezone: +0800
  x-product-id: 2
```

**规则：三者必须来自同一合法会话。若 user-token 在不同 device-id 间使用，触发互踢。**

### 1.5 触发踢人的操作

| 操作 | 是否触发踢人 | 原因 |
|------|-------------|------|
| 新设备登录（输入账号密码） | ✅ | 生成新 user-token，作废旧的 |
| 同一 user-token 从不同 device-id 请求 | ✅ | 服务端检测到设备不匹配 |
| 同一 device-id + 同一 user-token 多处使用 | ❌ | 服务端认为是同一设备 |
| JWT 过期后换发（device-id 不变） | ❌ | 正常换发不踢 |
| SPA 内导航（不刷新） | ❌ | 不触发重新认证 |

### 1.6 错误码

| 错误码 | 触发条件 | 前端行为 |
|--------|----------|----------|
| MULTI DEVICE LOGIN | /user/jwt 换发时 user-token 已失效 | 弹窗 → 清理 → 跳登录页 |
| DEVICE BINDING EXCEEDED | 绑定设备数超限 | 打开安全管理页 |
| ILLEGAL REQUEST | 服务端拒绝（含义较宽） | 不直接触发弹窗 |
| NO LOGIN | 登录失效 | 清理本地状态 |

## 2. 多浏览器共用方案（已验证成功）

### 2.0 方案概述

通过 Hook 浏览器请求，将认证三因子（JWT + user-token + device-id）统一替换为付费账号的值，实现多浏览器共享一个付费账号。

**已在 Edge 和 Chrome 上验证成功。**

### 2.1 原理

```
正常流程：
  浏览器 → FingerprintJS 生成 device-id → 登录 → user-token → JWT → API
  （每个浏览器的 device-id 不同 → 不能共享 user-token）

Hook 流程：
  浏览器 → 加载页面 → 注入 Hook 脚本 → 拦截所有 /napi/ 请求
  → 替换 x-device-id 为固定值
  → 替换 Authorization 为付费 JWT
  → 替换 x-nbs-user-token 为付费 user-token
  → 服务端看到「同一设备」→ 放行
```

### 2.2 操作步骤

**前提：从已登录的浏览器（内置浏览器）提取三因子**

```javascript
// 在已登录浏览器的控制台执行，提取凭证
const cookies = document.cookie;
console.log({
  userToken: cookies.match(/user-token=([^;]+)/)?.[1],
  jwt: JSON.parse(localStorage.getItem('jwt')).nbs,
  // device-id 需要拦截请求获取（见下方）
});
```

获取 device-id 的方法：Hook XHR 后触发一次页面导航，从捕获的请求头中读取 `x-device-id`。

**在新浏览器上执行（Edge/Chrome/Firefox 通用）：**

1. 用免费账号登录 `https://guangdada.net`（让 SPA 加载起来）
2. F12 → 控制台 → 粘贴以下脚本：

```javascript
const PAID = {
  userToken: "<付费账号的user-token>",
  deviceId: "<内置浏览器的device-id>",
  jwt: "<付费账号的nbs JWT>"
};

// 设置 Cookie
document.cookie = "user-token=" + PAID.userToken + "; path=/; domain=guangdada.net";

// 设置 localStorage
localStorage.setItem('jwt', JSON.stringify({nbs: PAID.jwt}));

// Hook XHR
const origOpen = XMLHttpRequest.prototype.open;
const origSet = XMLHttpRequest.prototype.setRequestHeader;
XMLHttpRequest.prototype.open = function(m, u) { this.__u = u; return origOpen.apply(this, arguments); };
XMLHttpRequest.prototype.setRequestHeader = function(n, v) {
  if (this.__u && this.__u.includes('/napi/')) {
    if (n === 'x-device-id') v = PAID.deviceId;
    if (n === 'Authorization') v = PAID.jwt;
    if (n === 'x-nbs-user-token') v = PAID.userToken;
  }
  return origSet.call(this, n, v);
};

// Hook fetch
const origFetch = window.fetch;
window.fetch = function(...args) {
  const [url, opts] = args;
  if (typeof url === 'string' && url.includes('/napi/') && opts?.headers) {
    const h = opts.headers;
    if (h['x-device-id']) h['x-device-id'] = PAID.deviceId;
    if (h['Authorization']) h['Authorization'] = PAID.jwt;
    if (h['x-nbs-user-token']) h['x-nbs-user-token'] = PAID.userToken;
  }
  return origFetch.apply(this, args);
};

console.log("OK - hooks active");
```

3. 通过页面菜单导航到目标功能（不要刷新页面）
4. 完成，正常使用

### 2.3 注意事项

| 要点 | 说明 |
|------|------|
| 必须先登录免费账号 | 让 SPA 路由初始化，否则导航无效 |
| 不要刷新页面 | 刷新 = Hook 丢失 = 需重新执行脚本 |
| 不要登录付费账号 | 登录 = 新 device-id 绑定 = 踢掉内置浏览器 |
| 所有浏览器用同一套凭证 | JWT + user-token + device-id 完全相同 |
| JWT 12h 过期后需更新 | 从内置浏览器重新提取 |
| 建议保存为 Snippet | F12 → 源代码 → 代码片段，一键执行 |

### 2.4 当前有效凭证（2026-07-28）

```
user-token: da483a4270024414af6b45270dd72f38
device-id:  82c351793d6c2b74d48a4f21a07cd57d
JWT expire: 1785272938 (约 12h 后过期)
账号:       1735733418@qq.com
```

> JWT 过期后需从内置浏览器重新提取。user-token 和 device-id 在重新登录前不变。

### 2.5 后续自动化方向（Playwright）

```
Playwright 启动浏览器
  → 设置 Cookie (user-token)
  → 设置 localStorage (jwt)
  → 注入 Hook 脚本（override device-id）
  → 导航到目标页面
  → 自动通过人机验证
  → 正常调用所有 API
```

## 3. 方案设计：JWT 分发服务（第一期：主业务）

### 3.0 第一期范围

| 包含 | 不包含（后续拓展） |
|------|-------------------|
| 主业务 JWT（nbs）分发 | ASOTools（aso） |
| /napi/v1/* 全部主业务 API | AdCostly（ac）/ AdTargeting（at） |
| 创意灵感、广告主分析、展示广告 | FindNiche（fn）/ eHunt（etsy） |
| 自动登录 + JWT 换发 + 健康检查 | SellerCenter（sc）/ 亚马逊（amz）/ 国内（cn） |

> 已确认：nbs JWT 可调用所有 /napi/v1/* 接口；子产品 JWT 也能调主业务 API（共享签名密钥）。
> 第一期只需分发 nbs 一个 JWT 即可满足全部主业务需求。

### 3.1 架构

```
┌─────────────────────────────────────────────┐
│        Token 分发服务（一台机器/一个脚本）      │
│                                              │
│  持有: user-token + 账号密码                  │
│  定时: 每 11h 调 GET /user/jwt               │
│  提取: response.data.nbs（主业务 JWT）        │
│  存储: JWT → 文件 / Redis / 内存             │
│  告警: 换发失败时通知（user-token 被踢）       │
│  恢复: 检测到失效 → 自动重新登录              │
│                                              │
└──────────────────┬──────────────────────────┘
                   │ 提供 nbs JWT
      ┌────────────┼────────────┐
      ▼            ▼            ▼
   脚本 A       脚本 B       浏览器 C
   (Python)     (Python)     (人工使用)
   用 JWT 调API  用 JWT 调API  用 JWT 调API
   12h 有效      12h 有效      12h 有效
```

### 3.2 核心逻辑

```python
# 伪代码 — 第一期仅关注 nbs
class TokenDistributor:
    def __init__(self, email, password):
        self.email = email
        self.password = password
        self.user_token = None
        self.current_jwt = None   # nbs JWT
        self.jwt_expire = None

    def login(self):
        """登录获取 user-token"""
        # POST /napi/v1/user/login
        # body: {email, password, remember_me: true}
        # header: x-device-id (任意32位hex)
        pass

    def refresh_jwt(self):
        """用 user-token 换发 JWT，只取 nbs"""
        # GET /napi/v1/user/jwt
        # header: x-nbs-user-token
        # 提取: response.data.nbs
        pass

    def get_jwt(self):
        """对外提供 JWT，过期前自动换发"""
        if self.jwt_expire - now() < 3600:  # 剩余不足1h
            self.refresh_jwt()
        return self.current_jwt

    def health_check(self):
        """检测 user-token 是否还活着"""
        # 尝试换发，如果返回 MULTI DEVICE LOGIN → 重新登录
        pass
```

### 3.3 客户端使用

```python
# 客户端只需要 nbs JWT，不需要 user-token
headers = {
    "Authorization": nbs_jwt,  # 从分发服务获取
    "x-device-id": "任意32位hex",
    "x-timezone": "+0800",
    "x-product-id": "2",
    "Content-Type": "application/json",
}
# 直接调主业务 API
resp = requests.post("https://guangdada.net/napi/v1/creative/list", headers=headers, json=body)
```

### 3.4 请求头说明

| 头字段 | 值 | 是否必须 | 说明 |
|--------|---|---------|------|
| Authorization | nbs JWT | ✅ | 业务 API 鉴权凭证 |
| x-device-id | 固定 32 位 hex | ✅ | **必须与 user-token 绑定的设备一致** |
| x-nbs-user-token | user-token | ✅ | 每个请求都携带，服务端校验绑定 |
| x-timezone | +0800 | 建议 | 可能影响时间相关查询 |
| x-product-id | 2 | ✅ | 产品线标识（电商版） |
| Content-Type | application/json | POST 必须 | — |

### 3.5 后续拓展（第二期）

如需使用子产品功能，分发服务只需扩展存储字段：

```python
# 第二期：一次换发获取全部，按需分发
tokens = response.data  # {nbs, aso, ac, at, amz, fn, etsy, sc, cn}
# 各子产品 JWT 与 nbs 结构相同、有效期相同、签名密钥相同
# 已确认：子产品 JWT 也能调主业务 API（但 user_plan 字段为空）
```

## 4. 风控限制（实测确认）

### 4.1 接口分级防护

| 接口类型 | 示例 | 纯 HTTP 可调？ | 说明 |
|----------|------|-------------|------|
| 用户/认证类 | /user/nbs-info, /user/jwt | ✅ | 只需 JWT + 浏览器头 |
| 核心业务类 | /creative/list, /creative/count | ❌ | 需先通过人机验证 |

### 4.2 人机验证流程

```
页面加载
  → 加载阿里云验证码 JS（FeiLin + AliyunCaptcha）
  → 生成设备指纹 + 行为数据
  → POST /napi/v1/user/verification（提交验证结果）
  → 服务端标记“该会话已通过人机验证”
  → 之后 creative/* 接口才放行
```

未通过验证时，creative/* 接口返回：
```json
{"id": "need_human_machine_verification", "message": "need_human_machine_verification", "data": null}
```

### 4.3 已排除的因素

| 尝试 | 结果 |
|------|------|
| 加完整浏览器头（UA/Referer/sec-ch-ua） | 仍触发验证 |
| 加阿里云风控 Cookie（_uab_collina/_c_WBKFRo） | 仍触发验证 |
| 用 curl_cffi 模拟 Chrome TLS 指纹 | 仍触发验证 |

**结论：风控不是基于请求头或 TLS，而是基于 /user/verification 验证状态。**

### 4.4 客户端调用方式确认

> **核心业务 API 必须通过浏览器环境调用（Playwright / 内置浏览器）。**
> 纯 HTTP 请求（requests/curl）只能调用非核心接口。

## 5. 风险与对策

| 风险 | 概率 | 影响 | 对策 |
|------|------|------|------|
| 有人在浏览器重新登录 → user-token 失效 | 中 | 12h 后全部客户端过期 | 分发服务自动重新登录 |
| 重新登录时触发阿里云验证码 | 中 | 自动登录失败 | 告警 + 人工介入 |
| JWT 过期（12h） | 必然 | 客户端无法调 API | 分发服务提前 1h 换发 |
| 服务端升级增加 JWT 黑名单 | 低 | 方案失效 | 监控 API 响应，发现 401 立刻告警 |
| 请求频率过高触发风控 | 低 | IP/账号封禁 | 控制 QPS，加随机延迟 |
| 套餐搜索次数耗尽（200次） | 高 | 查询返回 COUNT EXHAUSTED | 监控剩余次数，合理分配 |

## 6. 使用约束

- **不要**在分发服务运行期间用浏览器登录同一账号（会踢 user-token）
- **不要**多个客户端同时高频请求（共享 200 次搜索限制）
- **建议**分发服务部署在固定 IP 上（避免异地登录触发风控）
- **建议**客户端每 11h 主动向分发服务请求新 JWT（不要等到过期）
- **必须**使用浏览器环境（Playwright）调用 creative/* 等核心接口

## 7. 待确认事项

### 第一期相关（需优先确认）

- [ ] 登录接口是否需要阿里云验证码（headless 环境下）
- [ ] 长时间（>24h）不活跃 user-token 是否自然过期
- [ ] 搜索次数限制的重置周期（每日/每月）
- [ ] 是否存在单 JWT 的请求频率上限

### 已确认（无需再测）

- [x] 不同产品 JWT 是否共享签名 → **是，全部互通，第一期只需 nbs**
- [x] 换发是否作废旧 JWT → **不作废，全部共存**
- [x] 换发是否有频率限制 → **短期 6 次无限制**
- [x] user-token 是否被换发消耗 → **不消耗**

### 第二期相关（后续拓展时确认）

- [ ] 子产品 API 的域名和路径格式
- [ ] 子产品是否有独立的搜索次数限制

## 8. 实验记录

### 实验 1：新登录是否踢旧端

- 时间：2026-07-28 06:08-06:09 UTC
- 操作：内置浏览器已登录 → Edge 登录同一账号 → 内置浏览器调 /user/jwt
- 结果：/user/jwt 返回 401 MULTI DEVICE LOGIN；旧 JWT 调业务 API 仍返回 200

### 实验 2：连续换发是否有限制

- 时间：2026-07-28 06:36 UTC
- 操作：同一 user-token 连续调 5 次 /user/jwt
- 结果：全部 200 SUCCESS，每次返回新 JWT（expire = 当前+12h）

### 实验 3：旧 JWT 是否被新换发作废

- 时间：2026-07-28 06:36 UTC
- 操作：用初始 JWT、第 3 次 JWT、第 5 次 JWT 分别调 creative/count
- 结果：全部 200 SUCCESS，所有 JWT 共存有效

### 实验 4：user-token 是否被换发消耗

- 时间：2026-07-28 06:36 UTC
- 操作：6 次换发后再次调 /user/jwt
- 结果：200 SUCCESS，user-token 仍有效

### 实验 5：不同产品 JWT 能否互调主业务 API

- 时间：2026-07-28 06:37 UTC
- 操作：分别用 nbs/aso/ac/fn/cn 的 JWT 调 /napi/v1/creative/count
- 结果：全部 200 SUCCESS，所有产品 JWT 均可调主业务 API
- 补充：解码对比发现唯一区别为 nbs 的 user_plan="trial"，其他为 ""

### 实验 6：纯 HTTP 请求能否调用核心业务 API

- 时间：2026-07-28 07:12-07:16 UTC
- 操作：用 Python requests / curl_cffi 携带完整浏览器头 + Cookie + TLS 指纹调用
- 结果：
  - /user/nbs-info → 200 SUCCESS（非核心接口无需验证）
  - /creative/count → need_human_machine_verification
  - /creative/list → need_human_machine_verification
- 结论：核心业务接口需要先通过 /user/verification 人机验证，纯 HTTP 无法绕过

### 实验 7：device-id 绑定校验

- 时间：2026-07-28 08:30-09:00 UTC
- 操作：在 Edge 设置付费账号的 user-token Cookie（不改 device-id）→ 刷新页面
- 结果：内置浏览器被踢（显示"您已在其他设备登录"）
- 结论：user-token 在不同 device-id 间使用会触发互踢，不仅限于登录时

### 实验 8：伪装 device-id 多浏览器共用

- 时间：2026-07-28 09:05-09:20 UTC
- 操作：
  1. 从内置浏览器提取三因子（user-token + device-id + JWT）
  2. 在 Edge 登录免费账号 → 执行 Hook 脚本（替换三因子）→ 菜单导航到 display-ads
  3. 在 Chrome 登录免费账号 → 执行同一 Hook 脚本 → 菜单导航到 display-ads
- 结果：
  - Edge → 成功显示广告数据 ✅
  - Chrome → 成功显示广告数据 ✅
  - 内置浏览器 → 未被踢，仍正常 ✅
- 结论：只要伪装 device-id 为同一值，多浏览器可同时使用同一账号

### 实验 9：实际请求头结构确认

- 时间：2026-07-28 09:10 UTC
- 操作：Hook 内置浏览器的 XHR，捕获 /napi/v1/creative/list 请求头
- 结果：每个请求携带 Authorization + x-device-id + x-nbs-user-token + x-timezone + x-product-id
- 关键发现：x-nbs-user-token 在每个请求中都发送（不仅仅是 /user/jwt）
