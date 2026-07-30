"""凭证持久化：JSON 文件读写。"""

from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from typing import Any

from server import config
from server.storage.file_utils import (
    atomic_write_private_text,
    ensure_private_directory,
)

logger = logging.getLogger(__name__)


class CredentialStore:
    """将凭证持久化到 JSON 文件，服务重启后可恢复。"""

    def __init__(self, path: Path | None = None, suffix: str = "") -> None:
        if path:
            self._path = path
        elif suffix:
            # 多账号模式：data/credentials_<suffix>.json
            safe_suffix = re.sub(r"[^A-Za-z0-9_.-]+", "_", suffix)
            safe_suffix = safe_suffix.strip("._") or "account"
            self._path = (
                config.CREDENTIAL_FILE.parent
                / f"credentials_{safe_suffix}.json"
            )
        else:
            self._path = config.CREDENTIAL_FILE
        ensure_private_directory(self._path.parent)

    @property
    def path(self) -> Path:
        return self._path

    def save(
        self,
        *,
        user_token: str,
        device_id: str,
        jwt: str,
        expire_at: int,
    ) -> None:
        """保存当前凭证快照。"""
        data: dict[str, Any] = {
            "user_token": user_token,
            "device_id": device_id,
            "jwt": jwt,
            "expire_at": expire_at,
            "saved_at": int(time.time()),
        }
        try:
            atomic_write_private_text(
                self._path,
                json.dumps(data, ensure_ascii=False, indent=2),
            )
            logger.debug("凭证已保存: %s", self._path)
        except OSError as exc:
            logger.error("保存凭证失败: %s", exc)

    def load(self) -> dict[str, Any] | None:
        """加载已保存的凭证，文件不存在或格式错误返回 None。"""
        if not self._path.exists():
            return None
        try:
            text = self._path.read_text(encoding="utf-8")
            data = json.loads(text)
            if not data.get("user_token") or not data.get("jwt"):
                return None
            return data
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("加载凭证文件失败: %s", exc)
            return None

    def clear(self) -> None:
        """删除凭证文件。"""
        if self._path.exists():
            self._path.unlink(missing_ok=True)
            logger.info("凭证文件已清除")
