"""日志配置：控制台 + 文件轮转。"""

from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler

# 日志目录
LOG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "logs")

# 日志格式
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
LOG_DATEFMT = "%Y-%m-%d %H:%M:%S"

# 文件轮转配置
MAX_BYTES = 5 * 1024 * 1024  # 5MB
BACKUP_COUNT = 5  # 保留 5 个备份


def setup_logging(level: int = logging.INFO) -> None:
    """初始化全局日志配置。

    - 控制台：彩色输出（INFO 级别）
    - 文件：logs/server.log（DEBUG 级别，轮转）
    - 错误文件：logs/error.log（仅 ERROR+，轮转）
    """
    os.makedirs(LOG_DIR, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(logging.DEBUG)

    # 避免重复添加 handler
    if root.handlers:
        return

    # ─── 控制台 Handler ──────────────────────────────────
    console_handler = logging.StreamHandler()
    console_handler.setLevel(level)
    console_handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt=LOG_DATEFMT))
    root.addHandler(console_handler)

    # ─── 全量日志文件（DEBUG+）──────────────────────────
    file_handler = RotatingFileHandler(
        os.path.join(LOG_DIR, "server.log"),
        maxBytes=MAX_BYTES,
        backupCount=BACKUP_COUNT,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt=LOG_DATEFMT))
    root.addHandler(file_handler)

    # ─── 错误日志文件（ERROR+）──────────────────────────
    error_handler = RotatingFileHandler(
        os.path.join(LOG_DIR, "error.log"),
        maxBytes=MAX_BYTES,
        backupCount=BACKUP_COUNT,
        encoding="utf-8",
    )
    error_handler.setLevel(logging.ERROR)
    error_handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt=LOG_DATEFMT))
    root.addHandler(error_handler)

    # 降低第三方库日志级别
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("apscheduler").setLevel(logging.WARNING)

    logging.getLogger(__name__).info(
        "日志系统初始化完成: dir=%s, level=%s", LOG_DIR, logging.getLevelName(level)
    )
