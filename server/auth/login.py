"""登录模块：调用广大大 /user/login 获取 user-token。"""

from __future__ import annotations

import logging
from typing import Any

from server import config
from server.utils.http_client import GddHttpClient

logger = logging.getLogger(__name__)


class LoginError(RuntimeError):
    """登录失败。"""


class Authenticator:
    """管理广大大账号登录状态。"""

    def __init__(self, client: GddHttpClient) -> None:
        self._client = client
        self._user_token: str = ""
        # 实例级账号配置（由 AccountPool 设置，回退到 config）
        self._email: str = ""
        self._password: str = ""

    @property
    def user_token(self) -> str:
        return self._user_token

    def login(self) -> str:
        """执行登录，返回 user-token。

        POST /napi/v1/user/login
        body: {email, password, remember_me: true}
        header: x-device-id (固定值)
        """
        email = self._email or config.GDD_EMAIL
        password = self._password or config.GDD_PASSWORD

        if not email or not password:
            raise LoginError("缺少账号配置")

        logger.info("正在登录: %s", email)

        resp = self._client.post(
            "/napi/v1/user/login",
            json={
                "email": email,
                "password": password,
                "remember_me": True,
            },
        )

        try:
            data: dict[str, Any] = resp.json()
        except ValueError as exc:
            raise LoginError(f"登录响应非 JSON, HTTP {resp.status_code}") from exc

        # 检查业务状态
        resp_id = data.get("id")
        if resp_id != "SUCCESS":
            msg = data.get("message", "未知错误")
            raise LoginError(f"登录失败: id={resp_id}, message={msg}")

        # 提取 user-token（实际响应字段为 data.token）
        resp_data = data.get("data", {})
        user_token = (
            resp_data.get("token", "")
            or resp_data.get("user_token", "")
            or data.get("user_token", "")
        )
        if not user_token:
            raise LoginError("登录成功但响应中没有可识别的 token 字段")

        self._user_token = user_token
        self._client.set_user_token(user_token)
        logger.info("登录成功")
        return user_token

    def ensure_login(self) -> str:
        """确保已登录，未登录则执行登录。"""
        if not self._user_token:
            return self.login()
        return self._user_token

    def relogin(self) -> str:
        """强制重新登录（user-token 被踢时调用）。"""
        logger.warning("执行重新登录...")
        self._user_token = ""
        return self.login()
