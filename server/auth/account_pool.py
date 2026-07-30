"""账号池管理器：管理多个账号会话，轮询分发凭证。"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from server import config
from server.auth.device import get_device_id
from server.auth.jwt_manager import JWTManager
from server.auth.login import Authenticator
from server.storage.credential_store import CredentialStore
from server.utils.http_client import GddHttpClient

logger = logging.getLogger(__name__)


@dataclass
class AccountSession:
    """单个账号的完整会话。"""

    email: str
    password: str
    device_id: str
    http_client: GddHttpClient = field(default=None)  # type: ignore
    authenticator: Authenticator = field(default=None)  # type: ignore
    jwt_manager: JWTManager = field(default=None)  # type: ignore

    # 就绪状态（登录失败时为 False，服务降级运行）
    ready: bool = False

    # 故障追踪
    consecutive_failures: int = 0
    last_error: str = ""
    last_error_time: float = 0.0
    last_relogin_time: float = 0.0
    total_relogins: int = 0

    def initialize(self) -> None:
        """初始化组件并执行登录。"""
        self.http_client = GddHttpClient(device_id=self.device_id)
        self.authenticator = Authenticator(self.http_client)
        self.jwt_manager = JWTManager(self.http_client)

        # 覆盖 Authenticator 的配置（使用本账号的邮箱密码）
        self.authenticator._email = self.email
        self.authenticator._password = self.password

    def login_and_refresh(self) -> None:
        """登录 + 换发 JWT。"""
        self.authenticator.login()
        self.jwt_manager.refresh()

    def get_credentials(self) -> dict[str, Any]:
        """获取当前凭证（只读，不触发续期）。"""
        return {
            "userToken": self.authenticator.user_token,
            "deviceId": self.device_id,
            "jwt": self.jwt_manager.jwt,
            "expireAt": self.jwt_manager.expire_at,
            "account": self.email,
        }

    def is_healthy(self) -> bool:
        """检查凭证是否有效。"""
        return self.jwt_manager.is_valid()

    def save_credentials(self) -> None:
        """持久化凭证。"""
        store = CredentialStore(suffix=self.email.replace("@", "_at_"))
        store.save(
            user_token=self.authenticator.user_token,
            device_id=self.device_id,
            jwt=self.jwt_manager.jwt,
            expire_at=self.jwt_manager.expire_at,
        )

    def try_restore(self) -> bool:
        """尝试从文件恢复凭证，恢复后立即验证有效性。"""
        store = CredentialStore(suffix=self.email.replace("@", "_at_"))
        data = store.load()
        if not data:
            return False
        expire_at = data.get("expire_at", 0)
        if expire_at and expire_at > int(time.time()) + 60:
            self.authenticator._user_token = data["user_token"]
            self.http_client.set_user_token(data["user_token"])
            self.jwt_manager._jwt = data["jwt"]
            self.jwt_manager._expire_at = expire_at
            self.http_client.set_authorization(data["jwt"])
            logger.info(
                "[%s] 从文件恢复凭证, JWT 剩余 %ds",
                self.email,
                expire_at - int(time.time()),
            )
            # 立即验证凭证有效性（防止 user-token 已被踢）
            if not self._verify_credentials():
                logger.warning("[%s] 恢复的凭证已失效，需重新登录", self.email)
                return False
            return True
        return False

    def _verify_credentials(self) -> bool:
        """轻量验证：调用 nbs-info 确认凭证仍有效。"""
        try:
            data = self.http_client.get_json(
                "/napi/v1/user/nbs-info", timeout=10
            )
            return data.get("id") == "SUCCESS"
        except Exception as exc:
            logger.warning("[%s] 凭证验证失败: %s", self.email, exc)
            return False


class AccountPool:
    """账号池：管理多个 AccountSession，轮询分发。"""

    def __init__(self) -> None:
        self._sessions: list[AccountSession] = []
        self._index: int = 0
        self._lock = threading.Lock()
        # 定时任务互斥锁：防止 refresh_all 和 health_check_all 并发修改 session
        self._task_lock = threading.Lock()

    @property
    def sessions(self) -> list[AccountSession]:
        return self._sessions

    @property
    def size(self) -> int:
        return len(self._sessions)

    def initialize_all(self) -> None:
        """初始化所有账号（登录失败不阻塞启动，降级运行）。"""
        # 生命周期重复进入时避免追加重复会话。
        self.close()
        self._sessions.clear()
        self._index = 0

        for acc in config.ACCOUNTS:
            session = AccountSession(
                email=acc["email"],
                password=acc["password"],
                device_id=acc.get("deviceId", get_device_id()),
            )
            session.initialize()

            # 尝试恢复，失败则全新登录
            try:
                if not session.try_restore():
                    logger.info("[%s] 执行登录...", session.email)
                    session.login_and_refresh()
                    session.save_credentials()
                session.ready = True
                logger.info("[%s] 账号就绪", session.email)
            except Exception as exc:
                session.ready = False
                session.last_error = str(exc)
                session.last_error_time = time.time()
                logger.error(
                    "[%s] 初始化失败(服务降级运行，定时任务将重试): %s",
                    session.email,
                    exc,
                )

            self._sessions.append(session)

        ready_count = sum(1 for s in self._sessions if s.ready)
        logger.info(
            "账号池初始化完成: %d/%d 个账号就绪",
            ready_count,
            self.size,
        )

    def get_next_credentials(self) -> dict[str, Any]:
        """轮询获取下一个可用账号的凭证。"""
        with self._lock:
            if not self._sessions:
                raise RuntimeError("账号池为空")

            # 轮询找到第一个就绪且健康的账号
            for _ in range(len(self._sessions)):
                session = self._sessions[self._index % len(self._sessions)]
                self._index += 1
                if session.ready and session.is_healthy():
                    return session.get_credentials()

            # 所有账号都不可用
            raise RuntimeError("所有账号均不可用，请检查服务端日志")

    def get_all_status(self) -> list[dict[str, Any]]:
        """获取所有账号状态。"""
        result = []
        for s in self._sessions:
            result.append({
                "account": s.email,
                "ready": s.ready,
                "online": s.ready and s.is_healthy(),
                "jwtRemainSec": s.jwt_manager.remain_seconds,
                "consecutiveFailures": s.consecutive_failures,
                "lastError": s.last_error or None,
                "totalRelogins": s.total_relogins,
            })
        return result

    def refresh_all(self) -> None:
        """对所有就绪账号执行 JWT 续期（跳过未就绪账号）。"""
        with self._task_lock:
            for session in self._sessions:
                if not session.ready:
                    continue  # 未就绪账号由 health_check 负责重登
                try:
                    session.jwt_manager.refresh()
                    session.save_credentials()
                    session.consecutive_failures = 0
                    session.last_error = ""
                    logger.info("[%s] JWT 续期成功", session.email)
                except Exception as exc:
                    session.consecutive_failures += 1
                    session.last_error = str(exc)
                    session.last_error_time = time.time()
                    logger.error("[%s] JWT 续期失败: %s", session.email, exc)
                    self._try_relogin(session)

    def health_check_all(self) -> None:
        """对所有账号执行健康检查（含未就绪账号的重试）。"""
        with self._task_lock:
            for session in self._sessions:
                # 未就绪账号：尝试重新登录
                if not session.ready:
                    self._try_relogin(session)
                    continue
                try:
                    data = session.http_client.get_json(
                        "/napi/v1/user/nbs-info", timeout=10
                    )
                    if data.get("id") == "SUCCESS":
                        session.consecutive_failures = 0
                        session.last_error = ""
                        logger.debug("[%s] 健康检查通过", session.email)
                    else:
                        raise RuntimeError(f"凭证失效: {data.get('message')}")
                except Exception as exc:
                    session.consecutive_failures += 1
                    session.last_error = str(exc)
                    session.last_error_time = time.time()
                    logger.warning("[%s] 健康检查失败: %s", session.email, exc)
                    self._try_relogin(session)

    def _try_relogin(self, session: AccountSession) -> None:
        """尝试重新登录（带退避）。"""
        from server.scheduler.refresh_task import _get_backoff_delay

        elapsed = time.time() - session.last_relogin_time
        delay = _get_backoff_delay(session.consecutive_failures)
        if elapsed < delay:
            logger.debug("[%s] 退避中，跳过重登", session.email)
            return

        session.last_relogin_time = time.time()
        try:
            session.authenticator.relogin()
            session.jwt_manager.refresh()
            session.save_credentials()
            session.total_relogins += 1
            session.consecutive_failures = 0
            session.last_error = ""
            session.ready = True
            logger.info("[%s] 重登成功", session.email)
        except Exception as exc:
            session.consecutive_failures += 1
            session.last_error = str(exc)
            session.last_error_time = time.time()
            session.ready = session.is_healthy()
            logger.error("[%s] 重登失败: %s", session.email, exc)

    def close(self) -> None:
        """关闭所有账号的 HTTP 连接池。"""
        for session in self._sessions:
            if session.http_client is not None:
                session.http_client.close()
