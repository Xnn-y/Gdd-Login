# 广大大展示广告 Fetch 链路（简洁版）

目标页面：

`https://guangdada.net/modules/ecom/creative/display-ads`

实测日期：2026-07-24  
实测结果：9 个 `/napi/` 请求，全部 HTTP 200、业务 `id=SUCCESS`。

## 一图看懂

```mermaid
flowchart LR
    A["GET /user/jwt<br/>换 Authorization"]
    B["GET /user/nbs-info"]
    C["初始化<br/>AI 标签 / 配置 / 筛选条件"]
    D["POST /creative/list"]
    E["POST /creative/count"]
    F["POST /creative/page-existence"]
    G["POST /advertiser/list"]

    A --> B --> C
    C --> D
    C --> E
    D --> F --> G
```

`/creative/list` 和 `/creative/count` 同时发起。

## 实际请求顺序

| # | 请求 | 作用 | 实测耗时 |
|---:|---|---|---:|
| 1 | `GET /napi/v1/user/jwt` | 用 user token 换 JWT | 282 ms |
| 2 | `GET /napi/v1/user/nbs-info` | 获取账号和权限状态 | 226 ms |
| 3 | `GET /napi/v1/creative/ai-tags-v2?app_type=3` | AI 标签 | 278 ms |
| 4 | `POST /napi/v1/config/simple` | 页面配置 | 166 ms |
| 5 | `POST /napi/v1/creative/list-condition` | 筛选条件 | 309 ms |
| 6 | `POST /napi/v1/creative/list` | 当前页 60 条广告 | 4659 ms |
| 7 | `POST /napi/v1/creative/count` | 总量统计，与 list 并行 | 1884 ms |
| 8 | `POST /napi/v1/creative/page-existence` | 检查广告落地页状态 | 4014 ms |
| 9 | `POST /napi/v1/advertiser/list` | 加载一页广告主 | 479 ms |

## 认证

第一次请求：

```text
x-nbs-user-token: <redacted>
x-device-id: <redacted>
Authorization: 不存在
```

`/user/jwt` 返回 `data.nbs` 后，后续请求同时携带：

```text
Authorization: <redacted>
x-nbs-user-token: <redacted>
x-device-id: <redacted>
```

## list / count 核心请求体

```json
{
  "page": 1,
  "page_size": 60,
  "app_type": 3,
  "sort_field": "-first_seen",
  "search_type": "1",
  "seen_begin": 1753286400,
  "seen_end": 1784908799,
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

`/creative/count` 强制使用：

```json
{
  "page": 1,
  "sort_field": "-first_seen"
}
```

其余筛选参数与 `/creative/list` 相同。

## 返回结构

```text
/creative/list
  data.creative_list            60 项
  data.ads_archived_read_remain
  remain_req_count

/creative/count
  data.all_total
  data.default_total
  data.result_total

/creative/page-existence
  data.<广告键>.is_page_analysis

/advertiser/list
  data.list                     20 项
  data.total_count
  data.max_updated_day
```

广告键、账号信息、Token 和设备标识均未写入本文。

