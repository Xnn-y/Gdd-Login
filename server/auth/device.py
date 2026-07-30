"""device-id 管理：生成与固定设备标识。"""

from __future__ import annotations

import hashlib
import uuid

from server import config


def get_device_id() -> str:
    """获取固定 device-id。

    优先使用 .env 中配置的 DEVICE_ID；
    若未配置则基于机器特征生成一个稳定的 32 位 hex。
    """
    if config.DEVICE_ID:
        return config.DEVICE_ID
    # 基于 uuid.getnode()（MAC 地址）生成稳定值
    raw = f"gdd-server-{uuid.getnode()}"
    return hashlib.md5(raw.encode()).hexdigest()
