"""JWT 管理：换发、续期、过期检测。"""

from __future__ import annotations

import base64
import json
import logging
import time
from typing import Any

from server import config
from server.utils.http_client import GddHttpClient

logger = logging.getLogger(__name__)


class JWTError(RuntimeError):
    """JWT 相关错误。"""


class JWTManager:
    """管理广大大 JWT 的获取与续期。

    JWT 有效期 12 小时，提前 JWT_REFRESH_BEFORE_EXPIRE 秒（默认 1h）换发。
    """

    def __init__(self, client: GddHttpClient) -> None:
        self._client = client
        self._jwt: str = ""
        self._expire_at: int = 0  # unix timestamp
        self._last_refresh: float = 0.0

    @property
    def jwt(self) -> str:
        return self._jwt

    @property
    def expire_at(self) -> int:
        return self._expire_at

    @property
    def last_refresh(self) -> float:
        return self._last_refresh

    @property
    def remain_seconds(self) -> int:
        """JWT 剩余有效秒数。"""
        if not self._expire_at:
            return 0
        return max(0, self._expire_at - int(time.time()))

    def get_valid_jwt(self) -> str:
        """获取有效 JWT，即将过期时自动换发。"""
        if self._is_expiring_soon() or not self._jwt:
            self.refresh()
        return self._jwt

    def refresh(self) -> str:
        """调用 /napi/v1/user/jwt 换发新 JWT。

        需要 header 中已有 x-nbs-user-token 和 x-device-id。
        """
        logger.info("正在换发 JWT...")
        try:
            data = self._client.get_json("/napi/v1/user/jwt")
        except Exception as exc:
            raise JWTError(f"JWT 换发请求失败: {exc}") from exc

        resp_id = data.get("id")
        if resp_id != "SUCCESS":
            raise JWTError(f"JWT 换发失败: id={resp_id}, message={data.get('message')}")

        jwt = data.get("data", {}).get("nbs", "")
        if not jwt:
            raise JWTError("JWT 换发成功但 data.nbs 为空")

        self._jwt = jwt
        self._client.set_authorization(jwt)
        self._expire_at = self._parse_expire(jwt)
        self._last_refresh = time.time()
        logger.info(
            "JWT 换发成功, 过期时间: %s, 剩余 %ds",
            time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self._expire_at)),
            self.remain_seconds,
        )
        return jwt

    def _is_expiring_soon(self) -> bool:
        """JWT 是否即将过期（剩余 < JWT_REFRESH_BEFORE_EXPIRE）。"""
        if not self._jwt or not self._expire_at:
            return True
        return self.remain_seconds < config.JWT_REFRESH_BEFORE_EXPIRE

    @staticmethod
    def _parse_expire(jwt: str) -> int:
        """从 JWT payload 中解析 expire 字段。"""
        try:
            parts = jwt.split(".")
            if len(parts) < 2:
                return 0
            # base64url 解码 payload
            payload_b64 = parts[1]
            # 补齐 padding
            padding = 4 - len(payload_b64) % 4
            if padding != 4:
                payload_b64 += "=" * padding
            payload_bytes = base64.urlsafe_b64decode(payload_b64)
            payload: dict[str, Any] = json.loads(payload_bytes)
            return int(payload.get("expire", 0))
        except Exception as exc:
            logger.warning("解析 JWT expire 失败: %s", exc)
            return 0

    def is_valid(self) -> bool:
        """JWT 当前是否有效（未过期）。"""
        if not self._jwt or not self._expire_at:
            return False
        return self.remain_seconds > 0
