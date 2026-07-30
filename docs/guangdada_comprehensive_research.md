# 广大大（SocialPeta 中文站）综合研究报告

更新时间：2026-07-28  
研究范围：广告数据来源、采集与加工链路、网页 Fetch 链路、第三方平台、认证体系、设备绑定、JWT 换发及多窗口行为

## 1. 执行摘要

现有证据最支持以下总体判断：

1. 广大大不是简单地从某一个网站或某一个第三方 API 获取全部广告信息，而是运行一套多源广告情报管线。
2. 上游来源包括广告平台公开库、广告网络与社交媒体采样、公开原始广告帖、网页广告位、落地页、应用商店，以及合作方的浏览器、Cookie、Pixel、SDK 和设备观察信号。
3. 后端会对广告素材进行下载归档、哈希与相似度去重、落地页解析、App/广告主/剧目实体关联、OCR/ASR 等内容识别，并形成自己的搜索与聚合数据库。
4. 网页前端只调用广大大自己的 `/napi/v1/...` 接口。即使后台使用了外部平台 API 或商业数据服务，浏览器 Fetch 链路也不会直接暴露这些上游调用。
5. 当前没有证据证明广大大依赖 Similarweb、Sensor Tower、data.ai、AppMagic、RapidAPI、Bright Data、Oxylabs 等某一家商业 API 作为核心广告素材来源。
6. 广大大的登录验证至少分为主登录凭证、设备身份、业务 JWT、产品权限、设备绑定、并发会话和风控七层。核心限制由服务器执行，不只是前端弹窗。
7. 已观察到多个浏览器可在已有 JWT 尚有效时暂时并存；当某个浏览器重新换取 JWT 或访问严格校验接口时，旧会话可能被服务器拒绝，因此下线表现具有延迟性。

## 2. 证据等级

| 等级 | 定义 |
|---|---|
| 已确认 | 当前前端脚本、实际网络请求、页面提示、官方政策或官方产品材料直接出现 |
| 强推断 | 多项直接证据一致支持，但后台实现不可见 |
| 可能 | 技术上合理并存在间接线索，仍缺少直接证据 |
| 未确认 | 无法从现有公开资料、前端代码或实测请求中证明 |

## 3. 广告数据获取方式

### 3.1 广告平台公开库与公开透明数据库

已确认广大大会使用或展示来自 Facebook、Google 等公开透明数据库的素材。当前产品详情页曾出现“素材来源于 Facebook/Google 等公开透明的数据库”的说明。

覆盖或可检索的平台包括：

- Meta 系：Facebook、Instagram、Messenger、Meta Audience Network；
- Google 系：Google Ads、YouTube、AdMob、AdSense；
- TikTok 系：TikTok、Pangle/穿山甲；
- 移动广告网络：Unity Ads、AppLovin、ironSource、Vungle/Liftoff、Mintegral、InMobi、Moloco 等；
- 其他媒体：X/Twitter、Reddit、Yahoo、Pinterest、Snapchat、Apple Search Ads 等；
- 国内渠道：腾讯广告、微信、QQ、QQ 浏览器、巨量引擎、抖音、今日头条、西瓜视频、百度、快手、小米浏览器等。

“覆盖某个平台”不等于“该平台正式向广大大提供 API”。具体渠道可能分别采用公开广告库、公开页面抓取、平台接口、媒体采样或设备观察。

### 3.2 全球分布式采样与观察点

官方资料将其方法描述为全球广告采样、持续抓取和索引。最合理的观察点形态包括：

- 多国家和地区的浏览器节点；
- 移动设备、模拟设备或 App 流量样本；
- 广告网络和发布商页面中的展示广告位；
- 社交平台信息流和公开原始帖；
- 公开广告透明度页面；
- 持续轮询的采集任务。

观察点记录的是“该时间、国家、设备和渠道实际看到了什么”，而不是直接读取广告主后台。

### 3.3 公开原始广告帖

“原始广告帖”不等于平台广告库。它通常指 Facebook、Instagram、TikTok、YouTube、X 等平台中仍可访问的广告原帖或推广帖。

识别广告帖的依据可能包括：

- 页面中的 Sponsored、广告、Promoted 等标识；
- CTA 按钮和跳转链接；
- 广告参数、广告 ID、帖子 ID；
- 落地页或应用商店链接；
- 平台广告库与原始帖之间的关联；
- 同一素材在广告观察节点中的重复出现；
- 点赞、评论、分享和播放量等互动字段。

原始帖能够补充真实互动数据、评论内容和原始页面链接，但并非每条广告都一定保留可访问的原始帖。

### 3.4 落地页、重定向链与应用商店

已确认前端和后端数据结构包含：

- `has_source_url`、`has_store_url`、`has_page_id`；
- `/napi/v1/creative/page-existence`；
- `/napi/v1/landing-page/*`；
- `/napi/v1/page_analysis/*`；
- App Store、Google Play、商品页和站点信息。

因此后端会沿广告点击链接解析：

```text
广告素材
→ 点击/重定向链
→ 最终落地页
→ 网站域名、App 商店页或电商商品页
→ 关联广告主、App、短剧平台或具体剧目
```

### 3.5 Cookie、Pixel、移动 SDK 与合作方数据

广大大/SocialPeta 隐私政策明确披露：

- 可与收集并提供浏览器或设备信息的业务合作伙伴合作；
- 可在客户网站和 App 中部署分析技术；
- 可使用 Cookie、Pixel 标签和移动 SDK；
- 可收集 IP、时间戳、设备类型、IDFA、Android Advertising ID、App 交互和广告查看信息；
- 可把这些信息与 Viewing Data 结合，用于受众、广告可见性和广告效果分析。

这证明其体系不只有网页爬虫，还存在合作方遥测数据通道。不过官方没有公布完整合作方名单，也没有证明全部广告创意二进制素材都来自 SDK。

### 3.6 用户或内部采集工具

服务条款提到 SocialPeta 等分析系统包含“公开网络信息抓取工具”，并涉及使用者抓取文字、图片和视频素材。这至少确认公开网络抓取是产品设计的一部分，但无法仅凭条款判断每项任务由客户触发、内部人员触发还是后台定时调度。

## 4. 后端加工与数据关联

### 4.1 素材归档

当前页面大量广告图片、Logo 和其他资源由 ZingFront 自有域名提供，例如：

- `sp2cdn-idea-global.zingfront.com`；
- `sp2cdn-logo-global.zingfront.com`；
- `nbs-bj-global.zingfront.com`；
- `static-global.zingfront.com`。

这表明广大大通常会把发现的素材下载、转存或代理到自有存储，而不是长期依赖原平台的热链接。

### 4.2 去重与相似素材识别

实测数据和前端接口暴露了以下线索：

- `image_ahash_md5`：图像感知哈希；
- `text_md5`：文本指纹；
- `ad_key`：内部广告实体键；
- 相似广告、相关广告和严格/智能去重；
- 视频切片、图片抽帧和素材分析。

合理的数据加工过程是：

```text
原始图片/视频/文案
→ 文件哈希与感知哈希
→ OCR、ASR、视频抽帧
→ 相似度聚类
→ 合并同素材的不同广告记录
→ 保留渠道、地区、设备和时间观察事件
```

### 4.3 广告主、App 与短剧实体关联

可能使用以下信号：

- App 包名、商店 ID、开发者名称；
- 落地页域名和重定向目标；
- 广告主名称、主页 ID、Page ID；
- 视频字幕、文案、Logo、人物和剧名；
- 多语言标题与翻译结果；
- IMDb、网文或其他公开实体信息；
- 人工复核接口 `/napi/v1/playlet/manual-review`。

短剧 App 通常是被监测的广告主或商店实体，不等于它们直接向广大大提供后台数据库。

### 4.4 首次发现与最后发现

广大大的投放日期通常应理解为观察窗口：

- `first_seen`：广大大第一次采样或收录到该广告的时间；
- `last_seen`：广大大最后一次再次观察到该广告的时间；
- `days_count`：观察到的持续天数或估算投放天数。

它们不一定等于广告平台后台中的精确上线和停止时间。若数据来自公开广告库，可能获得平台公开的开始日期；若来自采样，则由首次/最后观察事件生成。

### 4.5 曝光、热度、受众与概览

这些字段通常是多源融合，而不是全部来自广告主后台：

- 平台公开字段：开始日期、广告主、素材、落地页、部分地区或受众范围；
- 原始帖互动：点赞、评论、分享、播放量；
- 观察网络：发现次数、发现频率、国家、设备、渠道和版位；
- SDK/Pixel/合作方：匿名浏览、设备和可见性信号；
- 估算模型：曝光、热度、持续时间、市场效果；
- App/商店和电商模块：下载、收入、榜单、商品与店铺信息。

因此 `impression`、热度、受众画像、CPC/CPM/CTR 等不应默认理解为广告主账户中的真实报表值，其中可能包含抽样外推和模型估算。

## 5. 第三方平台和外部服务

### 5.1 可确认的数据平台

可确认覆盖 Meta、Google、TikTok、Unity Ads、AppLovin、ironSource、Vungle、Mintegral、Apple Search Ads、X、Reddit、Yahoo、Pinterest 等平台。

这些名称代表广告来源或观察渠道，不自动代表正式的数据供应合作。

### 5.2 未公开名称的数据合作伙伴

隐私政策确认存在以下合作方类型，但没有披露具体公司：

- 广告主；
- 网站经营者；
- App 开发商；
- 第三方广告平台；
- 发布商和发布商技术平台；
- App 开发者平台；
- 收集匿名设备标识符的公司。

### 5.3 前端发现的嵌入式分析产品

当前前端代码包含向不同产品传递专用 Token 的 iframe：

- AdCostly：广告成本、受众和行为洞察；
- AdTargeting：Facebook/Google 兴趣词；
- ASOTools：App 排名、关键词、下载和收入估算；
- FindNiche：Shopify、AliExpress、TikTok Shop 商品与店铺；
- eHunt：Etsy 分析；
- SellerCenter：Shopify、Amazon 等电商模块；
- `bba.ttads.net`：国内广告主和企业分析。

这些产品更可能提供成本、受众、App 和电商数据补充。前端嵌入关系不能证明它们是核心广告素材供应商。

### 5.4 不是广告数据源的第三方

- Crisp：客服和聊天；
- 阿里 CDN/验证码：安全验证；
- Google Analytics 等：站点统计；
- ZingFront CDN：自有素材存储和分发。

它们不应被误判为广告情报供应商。

## 6. 展示广告页面 Fetch 链路

目标页面：

`https://guangdada.net/modules/ecom/creative/display-ads`

2026-07-24 的一次成功动态实测记录到以下主要顺序：

| 顺序 | 方法 | 路径 | 作用 |
|---:|---|---|---|
| 1 | GET | `/napi/v1/user/jwt` | 用主登录凭证换取 NBS JWT |
| 2 | GET | `/napi/v1/user/nbs-info` | 获取账号、套餐和权限状态 |
| 3 | GET | `/napi/v1/creative/ai-tags-v2` | 加载 AI 标签 |
| 4 | POST | `/napi/v1/config/simple` | 加载页面配置 |
| 5 | POST | `/napi/v1/creative/list-condition` | 加载筛选条件 |
| 6 | POST | `/napi/v1/creative/list` | 获取广告列表 |
| 7 | POST | `/napi/v1/creative/count` | 获取广告数量，与列表并行 |
| 8 | POST | `/napi/v1/creative/page-existence` | 检查落地页分析状态 |
| 9 | POST | `/napi/v1/advertiser/list` | 加载广告主列表 |

核心调用关系：

```mermaid
sequenceDiagram
    participant UI as 页面
    participant Auth as 认证服务
    participant Creative as 广告查询
    participant Page as 落地页服务
    participant Advertiser as 广告主查询

    UI->>Auth: GET /user/jwt
    Auth-->>UI: NBS JWT
    UI->>Auth: GET /user/nbs-info
    par 初始化
        UI->>Creative: GET /creative/ai-tags-v2
    and
        UI->>Creative: POST /creative/list-condition
    end
    par 核心查询
        UI->>Creative: POST /creative/list
    and
        UI->>Creative: POST /creative/count
    end
    UI->>Page: POST /creative/page-existence
    UI->>Advertiser: POST /advertiser/list
```

前端还定义了：

- `/napi/v1/creative/detail`、`detail-v2`；
- `/napi/v1/creative/audience-analysis`；
- `/napi/v1/creative/history-data`；
- `/napi/v1/creative/daily-popularity`；
- `/napi/v1/material-analysis/related-ads`；
- `/napi/v1/material-analysis/similar-ads`；
- `/napi/v1/landing-page/*`；
- `/napi/v1/playlet/*`。

这些是面向网页的内部查询 API，不等于后台采集器访问上游平台的接口。

## 7. 登录、JWT 和设备验证架构

### 7.1 主凭证与请求头

前端认证上下文至少包括：

| 字段 | 作用 |
|---|---|
| `user-token` | 主登录会话凭证，保存在 Cookie 和本地存储中 |
| `x-nbs-user-token` | 每次请求携带的主会话凭证 |
| `Authorization` | `/user/jwt` 返回的业务 JWT |
| `x-device-id` | 浏览器/设备身份标识 |
| `x-product-id` | 产品线标识，电商版实测为 `2` |
| `x-timezone` | 客户端时区 |

所有实际值均为敏感凭证，不应写入文档、日志或版本库。

### 7.2 JWT 换发

当前脚本逻辑：

```text
读取本地主user-token
→ 如果缺少nbs业务JWT
→ GET /napi/v1/user/jwt
→ 保存返回的一组产品JWT
→ 后续请求把nbs JWT写入Authorization
```

同一页面环境会复用正在进行的 `/user/jwt` Promise，避免初始化时多个并发请求重复换发 JWT。但不同浏览器或不同页面环境仍拥有独立状态。

### 7.3 跨产品无感登录

JWT 返回对象包含不同产品的 Token，例如：

- `nbs`：广大大主业务；
- `ac`：AdCostly；
- `at`：AdTargeting；
- `aso`：ASOTools；
- `fn`：FindNiche；
- `sc`：SellerCenter；
- `cn`：国内广告分析。

进入相关 iframe 模块时，前端将专用 Token 传给对应产品。这是一种私有 Token Broker/单点登录实现，不足以证明使用了标准 SAML 或 OIDC。

## 8. 已确认的错误码和验证层

| 错误码 | 含义或前端行为 |
|---|---|
| `MULTI DEVICE LOGIN` | 显示“已在其他设备登录”，关闭后删除主 Token 和 JWT，并跳转登录页 |
| `DEVICE BINDING EXCEEDED` | 打开账号安全管理，提示继续使用原设备或绑定当前设备 |
| `ILLEGAL REQUEST` | 服务端拒绝请求，含义较宽，当前前端未把它直接映射为多设备弹窗 |
| `NO LOGIN` | 登录失效或长期无操作，清理本地登录状态 |
| `ACCOUNT INVALID` | 无效用户 |
| `NO PERMISSION` | 当前产品或功能无权限 |
| `COUNT EXHAUSTED` | 查询次数或试用次数耗尽 |
| `IP IS BANNED` | IP/账号风控封禁 |
| `need_human_machine_verification` | 触发人机验证 |
| `ADVERTISER NOT SUBSCRIBE` | 未订阅广告主功能 |

设备绑定与并发会话是两套不同机制：

```text
设备绑定数量
→ DEVICE BINDING EXCEEDED

当前会话被其他设备替代
→ MULTI DEVICE LOGIN
```

## 9. 多浏览器实验与当前结论

### 9.1 已观察到的现象

- 同一个浏览器开两个窗口通常可以同时使用；
- Edge 和 Chrome 等不同浏览器有时可以暂时同时使用；
- 某些时候在创意灵感或广告主分析页面会弹出“已在其他设备登录”；
- 弹窗不是登录后必然立即出现；
- 多次请求有时仍能正常工作，说明“并发请求”本身不是稳定触发条件；
- 出错时观察到 `/napi/v1/user/jwt` 和 `/napi/v1/user/nbs-info` 返回 HTTP 401；
- 两个接口的响应体均曾观察到：

```json
{
  "id": "ILLEGAL REQUEST",
  "message": "illegal request",
  "data": null
}
```

### 9.2 当前前端版本核对

2026-07-28 直接核对的当前主脚本：

`https://nbs-bj-global.zingfront.com/app/v1/static/js/main.54b37ee5.js`

结果：

- 脚本中没有把 `ILLEGAL REQUEST` 直接映射成“其他设备登录”；
- 只有响应 `id === "MULTI DEVICE LOGIN"` 才显示该弹窗；
- 因此弹窗出现时，除已看到的两个 `ILLEGAL REQUEST` 之外，至少还有一个并发请求返回了 `MULTI DEVICE LOGIN`；
- 如果网络面板只过滤 `jwt`，会隐藏创意、广告主和其他业务接口，因此容易漏掉真正触发弹窗的请求。

### 9.3 请求结构核对

在关闭移动设备模拟后，失败请求正确报告为 Windows 桌面 Edge：

- `sec-ch-ua-mobile: ?0`；
- `sec-ch-ua-platform: "Windows"`；
- Cookie 与 `x-nbs-user-token` 中的主 Token 一致；
- `/jwt` 与 `/nbs-info` 的 `x-device-id` 一致；
- `x-product-id` 和时区存在。

即使请求结构完整，服务器仍返回 401。这说明问题位于服务器会话、设备绑定或权限状态，而不是第三方 Cookie、CORS、UA 格式或请求头遗漏。

不同浏览器产生不同的主 Token 和不同的设备 ID，说明它们是独立会话。

### 9.4 最符合现象的模型

```text
浏览器A登录并获得主Token A、设备A和业务JWT A
→ 浏览器B登录并获得主Token B、设备B和业务JWT B
→ 已缓存的业务JWT可能暂时都能工作
→ 某个浏览器需要重新换取JWT或访问严格业务接口
→ 后端重新检查当前会话、设备、产品和席位
→ 认证接口可能返回ILLEGAL REQUEST
→ 某个业务接口返回MULTI DEVICE LOGIN
→ 前端清理旧浏览器登录状态
```

这是一项强推断，不是已确认的后台源码事实。尚未确认的核心变量包括：

- 是否总是“最后登录者存活”；
- 旧 JWT 的自然有效期；
- 哪个具体业务接口返回 `MULTI DEVICE LOGIN`；
- 同一账号允许绑定多少设备、同时在线多少设备；
- 不同产品是否分别计算在线席位；
- IP、网络位置和设备指纹在规则中的权重。

## 10. 建议的合规验证流程

### 10.1 基线

1. 关闭手机模拟、UA 覆盖和修改指纹的扩展；
2. 使用 Windows 桌面 UA；
3. 单浏览器依次验证工作台、创意灵感、广告主分析和刷新；
4. 确认单会话下 `/user/jwt` 为 200。

### 10.2 同配置多窗口

同一浏览器配置中：

- 窗口 A：创意灵感；
- 窗口 B：广告主分析；
- 依次查询、翻页和刷新；
- 判断是否允许同一设备多窗口。

### 10.3 独立浏览器

按顺序测试：

```text
A登录并成功查询
→ B登录并成功查询
→ A不刷新继续查询
→ A刷新并观察JWT换发
→ 反向重复一次
```

每轮只记录：

- 时间；
- 浏览器角色；
- 操作；
- 请求路径；
- HTTP 状态；
- 响应 `id`、`message`；
- `x-trace-id`；
- 是否出现弹窗。

不得记录或分享 Cookie、主 Token、JWT、Authorization 或完整设备 ID。

### 10.4 功能矩阵

| A | B | 目的 |
|---|---|---|
| 工作台 | 工作台 | 基础登录并发 |
| 创意灵感 | 工作台 | 创意模块是否严格校验 |
| 广告主分析 | 工作台 | 广告主模块是否严格校验 |
| 创意灵感 | 广告主分析 | 两模块是否共享席位 |
| 创意灵感 | 创意灵感 | 同功能并发 |
| 广告主分析 | 广告主分析 | 同功能并发 |

出现验证码、`IP IS BANNED`、`DEVICE BINDING EXCEEDED` 或频率限制时应停止重复测试，避免账号被风控。

## 11. 安全与授权边界

- 普通订阅不自动等于多用户、多设备或安全测试授权；
- 不应提取、复制、重放 Token，或伪造设备 ID 绕过设备/席位限制；
- 团队使用应优先选择官方团队席位、子账号、API 或数据导出；
- 如果套餐明确允许多设备但系统仍异常，可使用响应错误码和 `x-trace-id` 向客服提交技术证据；
- 若为自有系统开发，可参考本文架构实现合规的多设备、子账号、JWT 轮换和设备管理，但不应复用第三方浏览器凭证。

## 12. 目前不能确认的事项

- 广大大与 Meta、Google、TikTok 或某家短剧 App 是否存在直接数据供给协议；
- 是否购买某一家商业广告情报或代理采集 API；
- 每个渠道的采集账号数、设备数、代理 IP 池和调度策略；
- SDK/Pixel 合作网络的具体公司名单和覆盖规模；
- 每条受众、成本、曝光或收入数据的具体供应商；
- 后台并发会话表、设备绑定表和 JWT 签发算法；
- `ILLEGAL REQUEST` 在所有服务端场景中的精确定义；
- 哪个业务接口在已观察实验中返回了 `MULTI DEVICE LOGIN`。

## 13. 相关文件

- `docs/guangdada_fetch_chain.md`：展示广告 Fetch 链路详细版；
- `docs/guangdada_fetch_chain_brief.md`：Fetch 链路简版；
- `docs/guangdada_data_source_osint.md`：数据来源和采集链路 OSINT；
- `artifacts/gdd-fetch-chain-summary.json`：脱敏动态请求摘要；
- `artifacts/gdd-source-clues.json`：前端脚本静态线索。

## 14. 公开参考来源

- 广大大 FAQ：<https://guangdada.net/faq>
- 广大大公司介绍：<https://guangdada.net/gdd-company>
- 广大大服务条款：<https://guangdada.net/terms-of-service>
- 广大大隐私政策：<https://aso.dev.guangdada.net/privacy-policy>
- SocialPeta Ad Intelligence：<https://socialpeta.com/en/product/ad-intelligence>
- SocialPeta 隐私政策：<https://socialpeta.com/en/privacy-policy>
- ZingFront 公司介绍：<https://zingfront.com/about/>

