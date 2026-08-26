# 广大大电商展示广告 Fetch 链路

目标页面：

`https://guangdada.net/modules/ecom/creative/display-ads`

分析日期：2026-07-24

## 1. 结论

该页面不是通过单个接口一次性返回全部数据。它包含三层链路：

1. **认证层**：页面请求缺少 `Authorization` 时，先携带
   `x-nbs-user-token` 请求 `/napi/v1/user/jwt`，取响应中的
   `data.nbs` 作为后续 `Authorization`。
2. **初始化层**：并行取得用户状态、筛选条件、配置和 AI 标签等数据。
3. **列表层**：筛选表单稳定 500 ms 后生成最终请求体，同时请求广告列表和
   总数；列表返回后，部分广告还会触发落地页存在性检查，最后自动加载一页
   广告主数据。

核心链路如下：

```mermaid
sequenceDiagram
    participant UI as 展示广告页面
    participant HTTP as Axios 请求封装
    participant Auth as /user/jwt
    participant Init as 初始化接口
    participant List as /creative/list
    participant Count as /creative/count
    participant Page as /creative/page-existence
    participant Advertiser as /advertiser/list

    UI->>HTTP: 页面初始化请求
    alt 没有 Authorization 且存在 x-nbs-user-token
        HTTP->>Auth: GET /napi/v1/user/jwt
        Auth-->>HTTP: data.nbs
        Note over HTTP: 写入 Authorization<br/>并复用同一个刷新 Promise
    end
    par 初始化数据
        HTTP->>Init: GET /user/nbs-info
    and
        HTTP->>Init: POST /creative/list-condition
    and
        HTTP->>Init: GET /creative/ai-tags-v2
    and
        HTTP->>Init: POST /config/simple
    end
    UI->>UI: 表单值转换并防抖 500 ms
    par 核心查询
        UI->>List: POST JSON /creative/list
    and
        UI->>Count: POST JSON /creative/count
    end
    List-->>UI: 广告数组 + remain_req_count
    Count-->>UI: 命中数量
    opt 存在 has_page_id 且尚未完成页面分析的广告
        UI->>Page: POST /creative/page-existence
        Page-->>UI: 落地页存在/分析状态
    end
    UI->>Advertiser: POST /advertiser/list
    Advertiser-->>UI: 广告主列表
```

## 2. 证据等级

本文使用两类证据，并严格区分：

| 标记 | 含义 |
|---|---|
| **静态确认** | 从页面当前线上 JavaScript 包的请求封装、接口模块和页面模块直接还原 |
| **动态确认** | 通过 Codex 内置浏览器完整 CDP 实际记录请求、状态、耗时及脱敏响应结构 |

2026-07-24 已完成一次内置浏览器动态抓取。共记录 51 个网络请求，其中
9 个同源 `/napi/` 请求；9 个接口均返回 HTTP 200、业务 `id=SUCCESS`，
未记录到 `Network.loadingFailed`。脱敏摘要见
`artifacts/gdd-fetch-chain-summary.json`。

静态分析时的线上主包：

`https://nbs-bj-global.zingfront.com/app/v1/static/js/main.012324d9.js`

动态抓取实际发起请求的当前主包：

`/app/v1/static/js/main.170cb7df.js`

CDP 事件环报告 `truncated=true`，表示更早或未筛选的环形缓冲事件曾被淘汰；
9 个 `/napi/` 请求各自仍保留了 request、response 和 loading-finished 证据。

### 2.1 动态实测顺序

| 顺序 | 方法 | 路径 | HTTP | 单请求耗时 |
|---:|---|---|---:|---:|
| 1 | GET | `/napi/v1/user/jwt` | 200 | 282 ms |
| 2 | GET | `/napi/v1/user/nbs-info` | 200 | 226 ms |
| 3 | GET | `/napi/v1/creative/ai-tags-v2?app_type=3` | 200 | 278 ms |
| 4 | POST | `/napi/v1/config/simple` | 200 | 166 ms |
| 5 | POST | `/napi/v1/creative/list-condition` | 200 | 309 ms |
| 6 | POST | `/napi/v1/creative/list` | 200 | 4659 ms |
| 7 | POST | `/napi/v1/creative/count` | 200 | 1884 ms |
| 8 | POST | `/napi/v1/creative/page-existence` | 200 | 4014 ms |
| 9 | POST | `/napi/v1/advertiser/list` | 200 | 479 ms |

`/creative/list` 与 `/creative/count` 的请求时间戳相同，动态证实它们是并行发起。
上述耗时是该次账号、网络和筛选条件下的样本，不应当视为固定性能指标。

## 3. 公共请求封装

### 3.1 Base URL 与内容类型

- API 路径使用当前站点同源地址，接口前缀为 `/napi/v1/`。
- GET 参数放在 query string。
- POST、PUT、PATCH 的业务参数放在 JSON body。
- 调用具体接口时会将 `Content-Type` 覆盖为 `application/json`。
- `/napi` 响应除 HTTP 状态外还检查业务字段 `id`；正常值为
  `SUCCESS`，其他值会进入业务错误分支。

### 3.2 默认请求头

| 请求头 | 用途 | 是否敏感 |
|---|---|---|
| `Authorization` | `/user/jwt` 返回的 NBS JWT | 是 |
| `x-nbs-user-token` | 当前登录态的用户 token | 是 |
| `x-device-id` | 当前浏览器/设备标识 | 是 |
| `x-token` | 兼容的另一层 token | 是 |
| `x-timezone` | 时区，例如 `+0800` | 否 |
| `x-product-id` | 产品线标识，电商版常见为 `2` | 否 |
| `Content-Type` | JSON 接口为 `application/json` | 否 |

本文和抓包脚本不会保存上述敏感字段的原值。

### 3.3 JWT 刷新

伪代码：

```text
每次请求前：
  刷新 x-nbs-user-token 和 x-device-id
  如果请求没有 Authorization 且有 x-nbs-user-token：
      如果已经有正在执行的 /user/jwt Promise：
          等待并复用它
      否则：
          GET /napi/v1/user/jwt
          读取 response.data.nbs
      将结果写入 Authorization
  发出原请求
```

复用同一个 Promise 的目的是防止页面初始化时多个并发请求各自刷新一次 JWT。

## 4. 页面初始化链路

| 阶段 | 方法 | 路径 | 关键参数 | 作用 | 证据 |
|---|---|---|---|---|---|
| 认证 | GET | `/napi/v1/user/jwt` | 无业务参数 | 换取 `data.nbs` | 动态确认 |
| 用户状态 | GET | `/napi/v1/user/nbs-info` | 无 | 账号/套餐/权限状态 | 动态确认 |
| 筛选条件 | POST | `/napi/v1/creative/list-condition` | 见下方 | 读取该产品的筛选选项 | 动态确认 |
| AI 标签 | GET | `/napi/v1/creative/ai-tags-v2` | `app_type=3` | 读取广告 AI 标签 | 动态确认 |
| 简单配置 | POST | `/napi/v1/config/simple` | `{"keys":["collect_device_info"]}` | 页面设备信息采集配置 | 动态确认 |

筛选条件请求体：

```json
{
  "app_type": 3,
  "condition_id": null,
  "industry": "vip",
  "source": "creative",
  "domain": null
}
```

动态请求证实 `condition_id` 和 `domain` 为空时仍以 JSON `null` 发送。

## 5. 筛选表单到 API 请求体

页面的初始状态：

| 字段 | 初始值 |
|---|---:|
| `tab` | `"keyword"` |
| `app_type` | `3` |
| `position` | `"0"` |
| `time_range` | `"365"` |
| `search_type` | `"1"` |
| `duplicate_removal` | `0` |
| `new_ads_flag` | `0` |
| `sort_field` | `"-first_seen"` |
| `page` | `1` |
| `page_size` | `60` |

表单变化后先等待 500 ms，再执行以下转换：

| UI 字段/行为 | 最终 API 字段 |
|---|---|
| 时间范围 | `seen_begin`、`seen_end`，Unix 秒 |
| 国家/地区 | `geo` 数组 |
| 投放平台 | `platform` 数组 |
| 平台中的特殊聚合项 | `fb_merge` |
| 文案语言 | `language` 数组 |
| 独立站类型 | `independent_website` 数组 |
| 电商平台类型 | `ecommerce_platform` 数组 |
| 社交账号类型 | `social_account` 数组 |
| 用分号输入的关键词 | `keyword` 数组 |
| 广告主筛选 | `advertiser_key` 数组 |
| 排除广告主 | `exclude_advertiser_key` 数组 |

`time_range`、网站类型组合字段等只服务于表单，转换完成后不会原样发送。

本次动态抓取的默认核心请求体为：

```json
{
  "page": 1,
  "page_size": 60,
  "app_type": 3,
  "sort_field": "-first_seen",
  "seen_begin": 1753286400,
  "seen_end": 1784908799,
  "search_type": "1",
  "duplicate_removal": 0,
  "new_ads_flag": 0,
  "complete_country_match": false,
  "fb_merge": false,
  "has_custom_store_page": false,
  "is_web": 0,
  "original_flag": 0,
  "is_dynamic": 0,
  "landing_page": 0
}
```

空数组和仅服务于表单的字段没有出现在这次请求体中。时间戳对应本次选择的
近一年区间；代码运行时按上海时区重新计算。

## 6. 核心列表链路

### 6.1 广告列表

```http
POST /napi/v1/creative/list
Content-Type: application/json
```

请求体为第 5 节转换后的完整 payload。前端消费响应时会读取广告数组以及
`remain_req_count`；后者用于更新页面显示的剩余查询次数。实测响应结构为：

```text
data.creative_list            array，当前页 60 项
data.ads_archived_read_remain number
remain_req_count              number
```

### 6.2 广告数量

```http
POST /napi/v1/creative/count
Content-Type: application/json
```

大部分请求体与列表接口相同，但前端强制覆盖：

```json
{
  "page": 1,
  "sort_field": "-first_seen"
}
```

列表和数量接口在 payload 生成后由两个独立 React Query 同时启用，因此浏览器
中通常并行出现，而不是严格“先 count 后 list”。

### 6.3 落地页存在性

列表返回后，页面筛出：

```text
has_page_id == true
并且
is_page_analysis != true
```

再发送：

```http
POST /napi/v1/creative/page-existence
Content-Type: application/json
```

```json
{
  "creative_keys": ["<ad_key-1>", "<ad_key-2>"],
  "app_type": 3,
  "created_at": 1721836800
}
```

`created_at` 优先使用防抖后的 `seen_begin`，否则使用当前筛选的 `seen_begin`，
仍不存在时为 `0`。本次响应的 `data` 是以 60 个广告键为动态 key 的对象，
每项结构为 `{"is_page_analysis": ...}`；广告键已在抓包摘要中脱敏。

### 6.4 首屏广告主列表

落地页存在性检查完成后，实测自动发出：

```http
POST /napi/v1/advertiser/list
Content-Type: application/json
```

```json
{
  "keyword_type": "0",
  "sort": 14,
  "app_type": "3",
  "complete_country_match": false,
  "complete_main_country_match": false,
  "accurate_search_flag": true,
  "new_ads_flag": false,
  "seen_begin": 1451577600,
  "seen_end": 1784908799,
  "page": 1,
  "page_size": 20
}
```

响应 `data` 包含 `list`、`total_count`、`max_updated_day`；本次 `list` 为 20 项。

## 7. 用户操作触发的支链

### 7.1 关键词联想

输入关键词稳定约 1 秒后：

```http
GET /napi/v1/advertiser/association
```

Query 参数：

```text
association_kwd=<输入内容>
app_type=3
is_parse=<布尔/解析标志>
```

### 7.2 翻页

翻到第 N 页会以同一筛选 payload 重发 `/creative/list`，其中 `page=N`。
计数请求的 key 固定使用 `page=1`，单纯翻页通常不会重复计数。

### 7.3 广告详情

普通详情：

```http
GET /napi/v1/creative/detail
```

参数：

```text
ad_key=<广告键>
app_type=3
created_at=<时间戳，可选>
```

搜索态详情使用：

```http
GET /napi/v1/creative/detail-v2
```

参数包括 `ad_key`、`app_type` 和 `search_flag`。

### 7.4 预估结果数

前端接口模块还定义了：

```http
POST /napi/v1/creative/get-result-count
```

它用于部分筛选/交互中的预估结果，不是默认首屏必然执行的核心请求。

## 8. 动态抓包

### 8.1 安装

```powershell
python -m pip install -r requirements-dev.txt
python -m playwright install chrome
```

如果本机已经安装 Chrome，第二条一般不是必需的；脚本使用
`channel="chrome"`。

### 8.2 运行

```powershell
python tools/research/capture_fetch_chain.py
```

脚本会：

1. 用 `.gdd-browser-profile` 打开一个隔离的 Chrome 配置；
2. 等待你手动登录并进入目标页；
3. 你在终端按 Enter 后，脚本才开始正式记录并刷新页面；
4. 记录 CDP 的请求、响应、initiator、timing、失败原因；
5. 只读取 `guangdada.net/napi/` 的 JSON 响应体；
6. 将敏感请求头、账号字段、广告键和动态哈希 key 脱敏；
7. 默认只保存 `/napi/` 链路，写入 `artifacts/gdd-fetch-chain.json`；
8. 只有传入 `--include-all-requests` 才额外保存其他请求元数据。

自定义输出：

```powershell
python tools/research/capture_fetch_chain.py `
  --output artifacts/gdd-fetch-chain.json `
  --settle-ms 8000 `
  --max-body-bytes 512000
```

输出顶层结构：

```json
{
  "meta": {
    "captured_at_unix": 0,
    "duration_ms": 0,
    "request_count": 0,
    "api_request_count": 0,
    "redacted": true
  },
  "api_chain": []
}
```

需要全部请求元数据时：

```powershell
python tools/research/capture_fetch_chain.py --include-all-requests
```

如在 Codex 内置浏览器中直接抓取，需要在 Codex 设置的 Browser 部分开启
Developer mode 和完整 CDP 权限。2026-07-24 的动态结果已经通过该方式取得；
权限生效后标签页能力列表同时出现 `pageAssets` 和 `cdp`。

## 9. API 回放客户端

`tools/research/guangdada_api.py` 用于在你自己的有权账号下复现核心请求。它不内置任何 token。

PowerShell 示例：

```powershell
$env:GDD_USER_TOKEN = "<当前会话的 x-nbs-user-token>"
$env:GDD_DEVICE_ID = "<当前会话的 x-device-id>"
$env:GDD_PRODUCT_ID = "2"

python tools/research/guangdada_api.py `
  --page 1 `
  --page-size 10 `
  --days 30 `
  --keyword "shoes" `
  --geo "US,GB" `
  --output artifacts/creative-page-1.json
```

如果已有仍有效的 JWT，可以额外设置：

```powershell
$env:GDD_AUTHORIZATION = "<当前 Authorization>"
```

不设置时，客户端会使用 user token 请求 `/napi/v1/user/jwt`。

完整初始化和列表链：

```powershell
python tools/research/guangdada_api.py --page-size 10 --full-chain
```

## 10. 安全和边界

- 只请求你拥有合法访问权限的数据。
- 不绕过登录、验证码、套餐权限、频率限制或剩余查询次数。
- 不把 `.gdd-browser-profile`、`artifacts`、Cookie、JWT 或 token 提交到版本库。
- 抓包结果分享前仍应人工检查；脱敏规则不能保证识别所有业务自定义敏感字段。
- 页面接口是内部接口，可能随前端发布变化。自动化应把业务 `id`、HTTP 状态和
  返回字段缺失都视为可诊断错误。
