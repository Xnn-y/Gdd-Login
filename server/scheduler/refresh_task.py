"""定时任务：JWT 续期、健康检查（基于 AccountPool）。"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from apscheduler.schedulers.background import BackgroundScheduler

from server import config

if TYPE_CHECKING:
    from server.main import AppState

logger = logging.getLogger(__name__)

# JWT 续期间隔：每 10 小时（JWT 有效 12h，留 2h 容错窗口）
JWT_REFRESH_INTERVAL_HOURS = 10

# 退避策略
RELOGIN_BASE_DELAY = 60
RELOGIN_MAX_DELAY = 1800
MAX_CONSECUTIVE_FAILURES = 10


def setup_scheduler(state: "AppState") -> BackgroundScheduler:
    """创建并配置定时任务调度器。"""
    scheduler = BackgroundScheduler()

    scheduler.add_job(
        _job_jwt_refresh,
        "interval",
        hours=JWT_REFRESH_INTERVAL_HOURS,
        id="jwt_refresh",
        args=[state],
        coalesce=True,
        max_instances=1,
        replace_existing=True,
    )

    scheduler.add_job(
        _job_health_check,
        "interval",
        seconds=config.HEALTH_CHECK_INTERVAL,
        id="health_check",
        args=[state],
        coalesce=True,
        max_instances=1,
        replace_existing=True,
    )

    logger.info(
        "定时任务已配置: JWT续期=%dh, 健康检查=%ds",
        JWT_REFRESH_INTERVAL_HOURS,
        config.HEALTH_CHECK_INTERVAL,
    )
    return scheduler


def _get_backoff_delay(failures: int) -> float:
    """计算指数退避延迟（秒）。"""
    delay = RELOGIN_BASE_DELAY * (2 ** max(0, failures - 1))
    return min(delay, RELOGIN_MAX_DELAY)


def _job_jwt_refresh(state: "AppState") -> None:
    """定时换发所有账号的 JWT。"""
    logger.info("[定时] 执行 JWT 续期 (所有账号)...")
    state.pool.refresh_all()
    logger.info("[定时] JWT 续期完成")


def _job_health_check(state: "AppState") -> None:
    """健康检查所有账号。"""
    logger.debug("[健康检查] 开始...")
    state.pool.health_check_all()
    logger.debug("[健康检查] 完成")
