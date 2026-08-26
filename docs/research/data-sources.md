# 广大大 / SocialPeta 短剧数据来源与采集链路研判

更新时间：2026-07-27

## 一句话结论

现有证据最支持的不是“广大大直接爬 ReelShort、DramaBox 等短剧 App 的完整内容库”，而是一个混合型广告情报管线：

1. 在全球广告网络、社交平台和网页广告位上进行长期、分布式抽样观测；
2. 抓取公开广告帖、创意资源、跳转链、落地页和应用商店信息；
3. 用 Cookie、像素、移动 SDK 或合作方遥测补充部分浏览、设备和广告效果信号；
4. 通过哈希去重、OCR/ASR、相似素材识别、实体关联、人工复核和估算模型，把广告归并到短剧 App、广告主和具体剧目；
5. 再由内部 `/napi/v1/...` 查询服务提供给前端。

其中 1、2、4 有很强的直接证据；3 是官方隐私政策明确披露的另一条数据通道，但没有证据表明全部短剧创意都由 SDK 提供。

## 证据等级

| 等级 | 含义 |
|---|---|
| 已证实 | 官网、FAQ、隐私政策、当前前端 bundle 或实抓 API 直接出现 |
| 强推断 | 多项独立证据一致，能较可靠地解释现有字段和产品行为 |
| 可能 | 技术上合理且有间接线索，但缺少公司公开确认 |
| 未证实 | 目前不能从公开资料或前端产物推出 |

## 1. 它真正采集的“第一层数据源”

### 1.1 广告网络与社交平台：核心来源，已证实

当前公开前端 bundle 的渠道注册表包含 48 个渠道项或别名，覆盖：

- Meta 系：Facebook News Feed、Instagram、Audience Network、Messenger、WhatsApp、Threads；
- Google 系：YouTube、AdMob、AdSense、Google；
- 短视频/社交：TikTok、Pangle、X、Reddit、Pinterest、Snapchat、Kwai；
- 移动广告网络：Unity Ads、Liftoff/Vungle、AppLovin、AdColony、Chartboost、ironSource、Mintegral、Tapjoy、InMobi、Moloco、DT Exchange、BIGO Ads；
- 日韩区域网络：NAVER、Daum、Nate、Ameba、Yahoo! Japan、Gunosy、Zucks、SmartNews、i-mobile、AkaNe、Nend、AMoAd；
- 其他：Yahoo、TopBuzz、Apple Search Ads、Yandex、VKontakte、NewsBreak 等。

这份枚举证明“产品能按这些渠道归类和检索”，但不能单独证明每个渠道都使用官方 API。结合官网 FAQ 的“24 小时数据抓取系统”“无差别抓取”“首次看见/最后看见”，最符合的是跨渠道抽样观测与公开面抓取。

### 1.2 公开原始广告帖：已证实

SocialPeta 自己的文章明确区分 Facebook Ad Library 与“原始帖广告”，并称原始帖广告来自自建爬虫系统。它还描述：

- 每天持续获得原始帖广告；
- 支持 Facebook、YouTube、Instagram、Twitter、TikTok；
- 同一广告被再次发现时记录为“discovered”；
- 对收藏的原始帖继续跟踪互动值变化。

这可以解释实抓记录里的 `has_post_id`、`like_count`、`comment_count`、`share_count`、`view_count`、`first_seen`、`last_seen`。

广大大当前服务条款第 3.2 条也直接把相关能力称为“公开网络信息抓取工具”。条款的“由使用者抓取”带有许可与责任划分语境，不能据此判断采集任务究竟由客户触发还是由平台定时调度，但它确认了公开网络抓取是产品设计的一部分。

### 1.3 广告落地页、重定向链和公开网站：已证实

当前前端和抓包同时暴露：

- `has_source_url`、`has_store_url`、`has_page_id`；
- `/napi/v1/creative/page-existence`；
- `/napi/v1/landing-page/list`、`detail`、`date-line`；
- `/napi/v1/page_analysis/*`；
- 产品更新记录中的“重定向链接”“流量平台链接”“落地页快照”“落地页洞察”。

因此后端会沿广告点击链解析目标域名、跟踪重定向参数、保存或分析落地页，并将其与广告主、App 或 W2A 短剧站点关联。

### 1.4 App Store、Google Play 与其他商店信号：已证实

前端包含：

- `/napi/v1/app-detail/app-store-info`；
- `/napi/v1/store-event/list` 与 `/detail`；
- App Store / Google Play 榜单、评价、版本和上架事件；
- Apple Search Ads 渠道；
- PC/Steam、PWA、PlayStation、Xbox 等设备/平台枚举。

短剧方案页也明确把 iOS、Android、ASA、排名、落地页、评论、订阅信息称为同一分析链上的“store signals”。这些数据更像公开商店抓取、榜单快照和外部估算的组合，而不是短剧 App 内部数据库直连。

### 1.5 浏览器、Cookie、像素、移动 SDK 与合作方：已证实存在，但用途要谨慎解释

SocialPeta 隐私政策明确披露：

- 其分析技术可部署在客户网站和移动应用中；
- 可与提供浏览器或设备数据的业务伙伴合作；
- 可收集日志、浏览器交互、设备类型、IDFA、Android Advertising ID、应用交互列表；
- 可使用 Cookie、像素标签和移动 SDK；
- 可与 Viewing Data 组合，用于分析广告是否被看到、受众和广告效果。

这证明其体系不只有公开网页爬虫，还存在遥测/合作方数据通道。较稳妥的判断是：这条通道更适合补充浏览、受众、可见性和效果信号；没有足够证据把整个创意素材库归因于该通道。

## 2. “短剧平台/App/网站”在链路里扮演什么角色

### 2.1 被监测对象，不等于上游数据供应商

官网和当前内容可见的短剧或内容 App 包括 My Drama、FreeBits、Kuku TV、FreeDrama、Kuku FM、NetShort、VibeShort、PineDrama、iDrama 等。这些名称说明广大大在追踪哪些短剧产品或广告主，不说明这些 App 向广大大提供后台数据。

更合理的链路是：

`短剧 App/网站投放广告` → `广告出现在 Meta/TikTok/AdMob/Unity 等渠道` → `广大大采样发现广告` → `解析落地页或商店链接` → `归并到 App/广告主/剧目`

因此，短剧 App 通常是“广告主实体”和“商店实体”；真正的第一手采集面是广告网络、社交原帖、网页广告位、落地页和应用商店。

### 2.2 剧目级数据如何形成：强推断

当前 bundle 暴露的短剧接口包括：

- `/napi/v1/playlet/list`、`detail`、`realtime-rank`；
- `/napi/v1/playlet/playlet-association`；
- `/napi/v1/playlet/same_playlet_in_list`；
- `/napi/v1/playlet/same_playlet_creative_analysis`；
- `/napi/v1/playlet/imdb_info`；
- `/napi/v1/playlet/manual-review`；
- `/napi/v1/novel/novel-association`；
- `/napi/v1/material-analysis/similar-ads`；
- `/napi/v1/creative/voice-recognition`、`video-slice`。

结合产品更新中的视频文案识别、14 种语言 OCR/翻译、素材元素识别和智能去重，最可能的剧目加工链是：

1. 从广告网络取得视频、图片、文案、原帖和跳转地址；
2. 从落地页或商店页解析 App 名称、包名、开发者和标题；
3. 对视频抽帧、OCR、语音识别，提取剧名、人物、字幕和文案；
4. 以图像感知哈希、文本 MD5、视频相似度和元数据做去重；
5. 把同一剧目的多语言、多 App、多广告主版本关联起来；
6. 用 IMDb、网文库或公开页面补充实体信息；
7. 对低置信度关联进入 `manual-review` 人工复核；
8. 生成剧目榜、实时剧目榜、创意趋势和多语言版本等聚合结果。

`manual-review` 是非常重要的线索：它说明剧目归并并非完全自动化。

## 3. 后端采集和加工链路

```mermaid
flowchart LR
    A["广告网络/社交平台\nMeta、TikTok、Google、Unity 等"] --> C["分布式抽样采集\n24×7 发现广告"]
    B["公开网页与原始帖\n广告库、帖子、广告位"] --> C
    D["Cookie/像素/SDK/合作方\n浏览与设备遥测"] --> E["观察与效果信号"]
    C --> F["原始事件\n国家、设备、渠道、时间、互动"]
    F --> G["素材抓取\n图片、视频、文案、CTA"]
    G --> H["重定向/落地页解析"]
    H --> I["App Store / Google Play / 网站实体"]
    G --> J["OCR、ASR、视频抽帧、元素识别"]
    I --> K["广告主/App/剧目实体关联"]
    J --> K
    K --> L["哈希与相似度去重\nimage_ahash_md5、text_md5"]
    L --> M["人工复核与外部实体补充\nmanual-review、IMDb、网文关联"]
    E --> N["估算模型"]
    F --> N
    M --> N
    N --> O["搜索索引/聚合库"]
    O --> P["/napi/v1/creative/list\n/playlet/* 等查询 API"]
```

### 3.1 采集层：已证实 + 强推断

- 已证实：24×7 抓取，每天抓取量 500 万以上；
- 已证实：当前 FAQ 称“无差别抓取”，不是只抓热门素材；
- 已证实：官方旧方法论称全球抽样采集；
- 强推断：为覆盖国家、设备、媒体和广告位，需要分布式浏览器/设备或 App 流量样本；
- 辅助证据：公司当前爬虫岗位要求 Python、Scrapy、Gerapy、Scrapyd、scrapy-redis、动态数据抓取、防屏蔽，并把 Android/Web/iOS 逆向经验列为加分项。

招聘信息只能证明团队能力栈和岗位需求，不能证明其对某一具体平台采取了某种逆向方式。

### 3.2 标准化、去重和实体关联层：已证实

实抓的广告记录包含：

- `image_ahash_md5`：图片感知哈希/指纹线索；
- `text_md5`：文本指纹；
- `ad_key`：内部广告实体键；
- `first_seen`、`last_seen`、`days_count`：观察窗口；
- `platform`、`os`、`geo`、`advertiser_name`、`app_developer`；
- `source_url`/商店/页面存在性相关字段；
- `resource_urls`、`video_duration`、`video2pic`。

官网 FAQ 也公开了默认去重、媒体去重、广告主去重三套规则。前端另有“严格去重”“智能去重”和相似广告接口。

### 3.3 估算层：已证实

FAQ 明确说：

- 依据广告被发现次数、发现频次和真实互动值估算展现、持续天数、转化；
- 热度主要由投放天数、发现次数和市场互动构成；
- 市场效应存在估算成分；
- 任何第三方工具都无法保证 100% 全量和精准。

因此 `impression`、`all_exposure_value`、`heat` 等不能理解为广告平台官方账户里的真实报表值，更接近样本外推或模型估算。

## 4. 旧方法论与当前隐私政策是否矛盾

2017、2018、2020 年官方报告曾写明：

> 全球范围内通过抽样采集广告数据；未与任何渠道、第三方平台有数据交换合作；所有广告数据来自采样。

当前隐私政策又明确存在合作方浏览器/设备数据、Cookie、像素和 SDK。

两者不一定直接矛盾：

- 旧报告讨论的是“广告创意数据库”的方法论；
- 隐私政策覆盖更广的分析、受众、可见性和广告效果服务；
- 产品在多年间也可能发生变化。

最稳妥的表述是：历史上广告素材主体明确来自采样；现在另有遥测和合作方数据通道，但公开资料没有披露各通道占比，也没有证明现有每条短剧素材来自哪条通道。

## 5. 哪些结论现在不能下

目前不能证明：

- 广大大与 Meta、TikTok、Google 或某个短剧 App 存在当前的数据直供协议；
- 使用了某个平台的私有广告主账号、内部 API 或泄露接口；
- 每个渠道的采样设备数量、代理 IP 池、账号池、国家分布和刷新策略；
- 下载量、收入、CPC、转化率分别来自哪家第三方供应商；
- SDK 遥测覆盖了多少 App，以及它是否直接提供创意二进制；
- ReelShort、DramaBox 等具体 App 的剧集内容是否被直接爬取。

前端 fetch 链只证明查询服务如何给网页供数，不能直接看到离线采集器、消息队列、抓取调度器和原始数据仓库。

## 6. 置信度汇总

| 判断 | 置信度 | 主要依据 |
|---|---:|---|
| 主体是广告网络/社交平台抽样采集 | 95% | 官方方法论、FAQ、首次/最后发现字段 |
| 24×7 分布式爬虫长期运行 | 95% | FAQ、招聘技术栈、渠道规模 |
| 会抓原始社交帖子并持续更新互动值 | 95% | 官方原始帖文章、互动字段 |
| 会解析落地页、重定向链和商店页 | 95% | 前端接口、字段、产品更新 |
| 通过 OCR/ASR/哈希/相似度做素材加工 | 90% | 前端接口和产品更新 |
| 剧目实体关联包含人工复核 | 90% | `/playlet/manual-review` |
| SDK/像素/合作方遥测补充部分效果信号 | 80% | 当前隐私政策 |
| 直接爬取短剧 App 内完整剧集库 | 25% | 只有关联接口，缺少直接采集证据 |
| 使用官方广告平台 API 作为主要来源 | 20% | 无公开证明；历史报告反而称非数据交换 |

## 7. 可复现实验

仓库中的 `tools/research/analyze_gdd_sources.py` 可对公开 `main.*.js` 做静态分析：

```powershell
python tools/research/analyze_gdd_sources.py .codex-fetch-analysis\main.170cb7df.js `
  -o artifacts\gdd-source-clues.json
```

它会输出：

- 前端渠道注册表；
- bundle 中的 `/napi/v1/` 接口；
- 与短剧、商店、落地页、素材识别和去重有关的接口；
- 关键证据字段出现次数；
- bundle SHA-256，便于以后版本对比。

该脚本不会登录、不会调用私有 API，也不会绕过权限。

## 8. 公开来源

- 广大大 FAQ：<https://guangdada.net/faq>
- 广大大产品更新：<https://guangdada.net/release-note>
- 广大大服务条款：<https://guangdada.net/terms-of-service>
- SocialPeta Ad Intelligence：<https://socialpeta.com/en/product/ad-intelligence>
- SocialPeta 短剧解决方案：<https://socialpeta.com/en/solutions/short-drama-marketing>
- SocialPeta 隐私政策：<https://socialpeta.com/en/privacy-policy>
- SocialPeta 原始帖广告说明：<https://socialpeta.com/en/blog/why-i-recommend-to-you-the-featured-ads>
- 2020 官方方法论报告：<https://zingfront.cn/wp-content/uploads/2020/08/%E8%BF%9190%E5%A4%A9%E4%BF%84%E7%BD%97%E6%96%AF%E7%A7%BB%E5%8A%A8%E6%B8%B8%E6%88%8F%E4%B9%B0%E9%87%8F%E5%88%86%E6%9E%90%E6%8A%A5%E5%91%8A.pdf>
- 智线云科技招聘页：<https://m.zhipin.com/companys/134c41602fc6dc3b0HVz3tu5.html>
- 爬虫岗位详情（第三方招聘平台，低于官网证据等级）：<https://m.yupao.com/zhaogong/378095822.html>
