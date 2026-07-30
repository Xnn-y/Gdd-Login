"""HTTP 客户端封装：带完整浏览器指纹头，防止人机验证拦截。"""

from __future__ import annotations

from typing import Any

import requests

from server import config


# 完整浏览器指纹头（模拟 Edge/Chrome on Windows）
_BROWSER_HEADERS: dict[str, str] = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Content-Type": "application/json",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36 Edg/138.0.0.0"
    ),
    "Origin": config.BASE_URL,
    "Referer": f"{config.BASE_URL}/modules/ecom/creative/display-ads",
    "sec-ch-ua": '"Chromium";v="138", "Not)A;Brand";v="99"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-origin",
}


class GddHttpClient:
    """封装 requests.Session，自动携带浏览器指纹头和广大大业务头。"""

    def __init__(
        self,
        *,
        device_id: str = "",
        user_token: str = "",
        authorization: str = "",
        timeout: float = 30.0,
    ) -> None:
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(_BROWSER_HEADERS)
        self.session.headers.update(
            {
                "x-device-id": device_id or config.DEVICE_ID,
                "x-timezone": config.TIMEZONE,
                "x-product-id": config.PRODUCT_ID,
            }
        )
        if user_token:
            self.session.headers["x-nbs-user-token"] = user_token
        if authorization:
            self.session.headers["Authorization"] = authorization

    # ─── 便捷方法 ────────────────────────────────────────

    def set_user_token(self, token: str) -> None:
        self.session.headers["x-nbs-user-token"] = token

    def set_authorization(self, jwt: str) -> None:
        self.session.headers["Authorization"] = jwt

    def close(self) -> None:
        """释放底层连接池。"""
        self.session.close()

    def get(self, path: str, **kwargs: Any) -> requests.Response:
        return self._request("GET", path, **kwargs)

    def post(self, path: str, **kwargs: Any) -> requests.Response:
        return self._request("POST", path, **kwargs)

    def _request(self, method: str, path: str, **kwargs: Any) -> requests.Response:
        url = f"{config.BASE_URL}{path}"
        kwargs.setdefault("timeout", self.timeout)
        resp = self.session.request(method, url, **kwargs)
        return resp

    def get_json(self, path: str, **kwargs: Any) -> dict[str, Any]:
        resp = self.get(path, **kwargs)
        resp.raise_for_status()
        return resp.json()

    def post_json(self, path: str, **kwargs: Any) -> dict[str, Any]:
        resp = self.post(path, **kwargs)
        resp.raise_for_status()
        return resp.json()
