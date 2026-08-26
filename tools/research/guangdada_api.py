"""广大大（guangdada.net）电商展示广告 API 复现客户端。

页面：
    https://guangdada.net/modules/ecom/creative/display-ads

安全约束：
    - 不在源码中保存账号、密码、Cookie、JWT 或 user-token。
    - 只使用你有权访问的账号和数据。
    - 默认按页面正常分页速度请求；不要并发扫库或绕过站点限额。

环境变量：
    GDD_USER_TOKEN       必填，浏览器请求头中的 x-nbs-user-token
    GDD_AUTHORIZATION    可选，现有 Authorization JWT；缺省时由 /user/jwt 换取
    GDD_DEVICE_ID        必填，当前浏览器会话使用的 x-device-id
    GDD_PRODUCT_ID       可选，电商版通常为 2
    GDD_TIMEZONE         可选，默认 +0800

示例：
    python tools/research/guangdada_api.py --page-size 10 --output artifacts/creative-page-1.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, MutableMapping, Sequence

import requests


BASE_URL = "https://guangdada.net"
ECOM_APP_TYPE = 3
DEFAULT_PAGE_SIZE = 60
SHANGHAI_TZ = timezone(timedelta(hours=8))


class GuangdadaError(RuntimeError):
    """HTTP 或业务层错误。"""


def _env(name: str, *, required: bool = False, default: str | None = None) -> str:
    value = os.getenv(name, default)
    if required and not value:
        raise GuangdadaError(f"缺少环境变量 {name}")
    return value or ""


def _compact(data: Mapping[str, Any]) -> dict[str, Any]:
    """递归前的顶层清理：移除 None 和空字符串，保留 0、False 与空数组。"""
    return {key: value for key, value in data.items() if value is not None and value != ""}


def _day_range(days: int) -> tuple[int, int]:
    """复现页面的“近 N 天”：起点为 N 天前零点，终点为今天 23:59:59。"""
    now = datetime.now(SHANGHAI_TZ)
    start = (now - timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)
    end = now.replace(hour=23, minute=59, second=59, microsecond=0)
    return int(start.timestamp()), int(end.timestamp())


@dataclass(slots=True)
class CreativeQuery:
    """展示广告列表/计数接口的最终请求体。

    字段名称采用前端转换后的 API 名称，而不是 UI 组件名称：
    - 国家/地区 -> geo
    - 渠道 -> platform
    - 网站类型 -> independent_website / ecommerce_platform / social_account
    """

    page: int = 1
    page_size: int = DEFAULT_PAGE_SIZE
    app_type: int = ECOM_APP_TYPE
    sort_field: str = "-first_seen"
    seen_begin: int | None = None
    seen_end: int | None = None
    search_type: int | str = "1"
    duplicate_removal: int = 0
    new_ads_flag: int = 0
    landing_page: int = 0

    keyword: Sequence[str] = field(default_factory=tuple)
    exclude_keyword: Sequence[str] = field(default_factory=tuple)
    position: str | None = None
    platform: Sequence[str] = field(default_factory=tuple)
    geo: Sequence[str] = field(default_factory=tuple)
    language: Sequence[str] = field(default_factory=tuple)
    ads_type: Sequence[str] = field(default_factory=tuple)

    independent_website: Sequence[str] = field(default_factory=tuple)
    ecommerce_platform: Sequence[str] = field(default_factory=tuple)
    social_account: Sequence[str] = field(default_factory=tuple)

    advertiser_key: Sequence[str] = field(default_factory=tuple)
    exclude_advertiser_key: Sequence[str] = field(default_factory=tuple)
    tag_ids: Sequence[int] = field(default_factory=tuple)
    popularity_tag: Sequence[str] = field(default_factory=tuple)

    complete_country_match: bool = False
    fb_merge: bool = False
    has_custom_store_page: bool = False
    is_web: int = 0
    original_flag: int = 0
    is_dynamic: int = 0

    # 允许传入前端新增但尚未封装的最终 API 字段。
    extra: MutableMapping[str, Any] = field(default_factory=dict)

    def payload(self) -> dict[str, Any]:
        if self.page < 1:
            raise ValueError("page 必须 >= 1")
        if not 1 <= self.page_size <= 60:
            raise ValueError("page_size 必须在 1..60")

        seen_begin, seen_end = self.seen_begin, self.seen_end
        if seen_begin is None or seen_end is None:
            default_begin, default_end = _day_range(365)
            seen_begin = seen_begin if seen_begin is not None else default_begin
            seen_end = seen_end if seen_end is not None else default_end

        data: dict[str, Any] = {
            "page": self.page,
            "page_size": self.page_size,
            "app_type": self.app_type,
            "sort_field": self.sort_field,
            "seen_begin": seen_begin,
            "seen_end": seen_end,
            "search_type": self.search_type,
            "duplicate_removal": self.duplicate_removal,
            "new_ads_flag": self.new_ads_flag,
            "landing_page": self.landing_page,
            "complete_country_match": self.complete_country_match,
            "fb_merge": self.fb_merge,
            "has_custom_store_page": self.has_custom_store_page,
            "is_web": self.is_web,
            "original_flag": self.original_flag,
            "is_dynamic": self.is_dynamic,
            "keyword": list(self.keyword) or None,
            "exclude_keyword": list(self.exclude_keyword) or None,
            "position": self.position,
            "platform": list(self.platform),
            "geo": list(self.geo),
            "language": list(self.language),
            "ads_type": list(self.ads_type),
            "independent_website": list(self.independent_website),
            "ecommerce_platform": list(self.ecommerce_platform),
            "social_account": list(self.social_account),
            "advertiser_key": list(self.advertiser_key),
            "exclude_advertiser_key": list(self.exclude_advertiser_key),
            "tag_ids": list(self.tag_ids),
            "popularity_tag": list(self.popularity_tag),
        }
        data.update(self.extra)
        return _compact(data)

    def count_payload(self) -> dict[str, Any]:
        """计数请求强制 page=1、sort_field=-first_seen，与前端一致。"""
        return {
            **self.payload(),
            "page": 1,
            "sort_field": "-first_seen",
        }


class GuangdadaAPI:
    """保留站点双 Token 认证逻辑的最小客户端。"""

    def __init__(
        self,
        *,
        user_token: str,
        device_id: str,
        authorization: str = "",
        product_id: str = "2",
        timezone_header: str = "+0800",
        base_url: str = BASE_URL,
        timeout: float = 90.0,
        session: requests.Session | None = None,
    ) -> None:
        if not user_token:
            raise ValueError("user_token 不能为空")
        if not device_id:
            raise ValueError("device_id 不能为空")

        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = session or requests.Session()
        self.session.headers.update(
            {
                "Accept": "application/json, text/plain, */*",
                "Content-Type": "application/json",
                "x-device-id": device_id,
                "x-timezone": timezone_header,
                "x-product-id": product_id,
                "x-nbs-user-token": user_token,
            }
        )
        if authorization:
            self.session.headers["Authorization"] = authorization

    @classmethod
    def from_env(cls) -> "GuangdadaAPI":
        return cls(
            user_token=_env("GDD_USER_TOKEN", required=True),
            authorization=_env("GDD_AUTHORIZATION"),
            device_id=_env("GDD_DEVICE_ID", required=True),
            product_id=_env("GDD_PRODUCT_ID", default="2"),
            timezone_header=_env("GDD_TIMEZONE", default="+0800"),
        )

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        json_body: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        response = self.session.request(
            method,
            f"{self.base_url}{path}",
            params=params,
            json=json_body,
            timeout=self.timeout,
        )
        try:
            payload = response.json()
        except ValueError as exc:
            raise GuangdadaError(
                f"{method} {path} 返回非 JSON，HTTP {response.status_code}"
            ) from exc

        if not response.ok:
            error_id = payload.get("id") if isinstance(payload, dict) else None
            raise GuangdadaError(
                f"{method} {path} 失败：HTTP {response.status_code}, id={error_id!r}"
            )
        if isinstance(payload, dict) and payload.get("id") not in (None, "SUCCESS"):
            raise GuangdadaError(
                f"{method} {path} 业务失败："
                f"id={payload.get('id')!r}, message={payload.get('message')!r}"
            )
        return payload

    # 认证链
    def refresh_authorization(self) -> dict[str, Any]:
        payload = self._request("GET", "/napi/v1/user/jwt")
        jwt = payload.get("data", {}).get("nbs")
        if not jwt:
            raise GuangdadaError("/user/jwt 成功但没有 data.nbs")
        self.session.headers["Authorization"] = jwt
        return payload

    def ensure_authorization(self) -> None:
        if not self.session.headers.get("Authorization"):
            self.refresh_authorization()

    def get_user_info(self) -> dict[str, Any]:
        self.ensure_authorization()
        return self._request("GET", "/napi/v1/user/nbs-info")

    # 页面初始化
    def get_config(self, keys: Iterable[str]) -> dict[str, Any]:
        self.ensure_authorization()
        return self._request(
            "POST",
            "/napi/v1/config/simple",
            json_body={"keys": list(keys)},
        )

    def get_ai_tags(self, app_type: int = ECOM_APP_TYPE) -> dict[str, Any]:
        self.ensure_authorization()
        return self._request(
            "GET",
            "/napi/v1/creative/ai-tags-v2",
            params={"app_type": app_type},
        )

    def get_list_conditions(
        self,
        *,
        app_type: int = ECOM_APP_TYPE,
        condition_id: str | None = None,
        domain: str | None = None,
    ) -> dict[str, Any]:
        self.ensure_authorization()
        return self._request(
            "POST",
            "/napi/v1/creative/list-condition",
            json_body={
                "app_type": app_type,
                "condition_id": condition_id,
                "industry": "vip",
                "source": "creative",
                "domain": domain,
            },
        )

    # 核心并行请求
    def get_creative_list(self, query: CreativeQuery) -> dict[str, Any]:
        self.ensure_authorization()
        return self._request(
            "POST",
            "/napi/v1/creative/list",
            json_body=query.payload(),
        )

    def get_creative_count(self, query: CreativeQuery) -> dict[str, Any]:
        self.ensure_authorization()
        return self._request(
            "POST",
            "/napi/v1/creative/count",
            json_body=query.count_payload(),
        )

    def get_page_advertisers(self, query: CreativeQuery) -> dict[str, Any]:
        """复现首屏末尾自动加载的广告主列表请求。"""
        self.ensure_authorization()
        return self._request(
            "POST",
            "/napi/v1/advertiser/list",
            json_body={
                "keyword_type": "0",
                "sort": 14,
                "app_type": str(query.app_type),
                "complete_country_match": query.complete_country_match,
                "complete_main_country_match": False,
                "accurate_search_flag": True,
                "new_ads_flag": bool(query.new_ads_flag),
                "seen_begin": 1451577600,
                "seen_end": query.payload()["seen_end"],
                "page": 1,
                "page_size": 20,
            },
        )

    # 列表返回后的补充请求
    def check_page_existence(
        self,
        *,
        creative_keys: Sequence[str],
        app_type: int = ECOM_APP_TYPE,
        created_at: int = 0,
    ) -> dict[str, Any]:
        self.ensure_authorization()
        return self._request(
            "POST",
            "/napi/v1/creative/page-existence",
            json_body={
                "creative_keys": list(creative_keys),
                "app_type": app_type,
                "created_at": created_at,
            },
        )

    def get_creative_detail(
        self,
        *,
        ad_key: str,
        app_type: int = ECOM_APP_TYPE,
        created_at: int | None = None,
        search_flag: bool = False,
    ) -> dict[str, Any]:
        self.ensure_authorization()
        path = "/napi/v1/creative/detail-v2" if search_flag else "/napi/v1/creative/detail"
        body = (
            {"ad_key": ad_key, "app_type": app_type, "search_flag": search_flag}
            if search_flag
            else {"ad_key": ad_key, "app_type": app_type, "created_at": created_at}
        )
        return self._request("GET", path, params=_compact(body))

    def run_page_chain(self, query: CreativeQuery) -> dict[str, Any]:
        """串行复现便于排错；真实页面的 list 与 count 是并行发起的。"""
        result: dict[str, Any] = {
            "captured_at": int(time.time()),
            "query": query.payload(),
        }
        self.refresh_authorization()
        result["auth"] = {"refreshed": True}
        result["user_info"] = self.get_user_info()
        result["ai_tags"] = self.get_ai_tags(query.app_type)
        result["config"] = self.get_config(["collect_device_info"])
        result["list_conditions"] = self.get_list_conditions(app_type=query.app_type)
        result["creative_list"] = self.get_creative_list(query)
        result["creative_count"] = self.get_creative_count(query)

        creative_list = result["creative_list"].get("data", {}).get("creative_list", [])
        keys = [
            item["ad_key"]
            for item in creative_list
            if item.get("ad_key") and item.get("has_page_id") and not item.get("is_page_analysis")
        ]
        if keys:
            result["page_existence"] = self.check_page_existence(
                creative_keys=keys,
                app_type=query.app_type,
                created_at=query.payload()["seen_begin"],
            )
        result["advertisers"] = self.get_page_advertisers(query)
        return result


def _parse_csv(value: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in value.split(",") if item.strip())


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="复现广大大电商展示广告核心 API 链路")
    parser.add_argument("--page", type=int, default=1)
    parser.add_argument("--page-size", type=int, default=10)
    parser.add_argument("--days", type=int, default=365)
    parser.add_argument("--keyword", default="")
    parser.add_argument("--platform", default="", help="逗号分隔，例如 facebook,google")
    parser.add_argument("--geo", default="", help="逗号分隔的国家/地区代码")
    parser.add_argument("--language", default="", help="逗号分隔的文案语言")
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--full-chain",
        action="store_true",
        help="额外获取用户信息、配置、筛选条件、AI 标签、落地页状态和广告主列表",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    begin, end = _day_range(args.days)
    query = CreativeQuery(
        page=args.page,
        page_size=args.page_size,
        seen_begin=begin,
        seen_end=end,
        keyword=(args.keyword,) if args.keyword else (),
        position="0" if args.keyword else None,
        platform=_parse_csv(args.platform),
        geo=_parse_csv(args.geo),
        language=_parse_csv(args.language),
    )

    try:
        client = GuangdadaAPI.from_env()
        if args.full_chain:
            result = client.run_page_chain(query)
        else:
            client.ensure_authorization()
            result = {
                "query": query.payload(),
                "creative_count": client.get_creative_count(query),
                "creative_list": client.get_creative_list(query),
            }
    except (GuangdadaError, requests.RequestException, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
        print(f"结果已写入 {args.output}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
