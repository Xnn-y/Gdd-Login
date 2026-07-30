"""手动验证 JWT 是否能调用广大大业务 API。

此脚本不会保存任何凭证。运行前通过环境变量提供测试数据：

    GDD_TEST_JWT=... GDD_TEST_DEVICE_ID=... \
        python tools/jwt_dispatch_check.py

可选变量：
    GDD_TEST_USER_TOKEN
    GDD_TEST_COOKIE_UAB
    GDD_TEST_COOKIE_WBKFRO
    GDD_TEST_COOKIE_SBOX_GUID
"""

from __future__ import annotations

import os
import sys
from typing import Any

import requests


BASE_URL = os.getenv("GDD_BASE_URL", "https://guangdada.net")


def required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"缺少环境变量: {name}")
    return value


def build_headers() -> dict[str, str]:
    headers = {
        "Authorization": required_env("GDD_TEST_JWT"),
        "x-device-id": required_env("GDD_TEST_DEVICE_ID"),
        "x-timezone": "+0800",
        "x-product-id": "2",
        "Accept": "application/json, text/plain, */*",
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/138.0.0.0 Safari/537.36"
        ),
        "Referer": f"{BASE_URL}/modules/ecom/creative/display-ads",
        "Origin": BASE_URL,
    }
    user_token = os.getenv("GDD_TEST_USER_TOKEN", "").strip()
    if user_token:
        headers["x-nbs-user-token"] = user_token
    return headers


def build_cookies() -> dict[str, str]:
    mapping = {
        "_uab_collina": "GDD_TEST_COOKIE_UAB",
        "_c_WBKFRo": "GDD_TEST_COOKIE_WBKFRO",
        "sbox-guid": "GDD_TEST_COOKIE_SBOX_GUID",
    }
    return {
        cookie_name: value
        for cookie_name, env_name in mapping.items()
        if (value := os.getenv(env_name, "").strip())
    }


def check_endpoint(
    session: requests.Session,
    method: str,
    path: str,
    *,
    json_body: dict[str, Any] | None = None,
) -> bool:
    response = session.request(
        method,
        f"{BASE_URL}{path}",
        json=json_body,
        timeout=30,
    )
    try:
        data = response.json()
    except ValueError:
        print(f"[FAIL] {path}: HTTP {response.status_code}, 非 JSON 响应")
        return False

    ok = response.ok and data.get("id") == "SUCCESS"
    marker = "PASS" if ok else "FAIL"
    print(
        f"[{marker}] {path}: HTTP {response.status_code}, "
        f"id={data.get('id')}, message={data.get('message', '')}"
    )
    return ok


def main() -> int:
    try:
        headers = build_headers()
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 2

    session = requests.Session()
    session.headers.update(headers)
    session.cookies.update(build_cookies())

    checks = [
        check_endpoint(session, "GET", "/napi/v1/user/nbs-info"),
        check_endpoint(
            session,
            "POST",
            "/napi/v1/creative/count",
            json_body={
                "page": 1,
                "page_size": 1,
                "sort_field": "-first_seen",
                "search_type": "1",
            },
        ),
    ]
    return 0 if all(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
