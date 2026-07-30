"""FastAPI 入口：启动凭证服务。"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from server import config
from server.auth.account_pool import AccountPool

logger = logging.getLogger(__name__)


# ─── 全局应用状态 ─────────────────────────────────────────


@dataclass
class AppState:
    """持有账号池和统计信息。"""

    pool: AccountPool = field(default_factory=AccountPool)

    # 使用统计
    total_requests: int = 0
    requests_by_key: dict[str, int] = field(default_factory=dict)


# 全局单例
app_state: AppState = AppState()


# ─── 生命周期 ─────────────────────────────────────────────


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理。"""
    from server.api.routes import load_stats
    from server.scheduler.refresh_task import setup_scheduler

    config.validate_runtime_config()

    # 恢复统计数据
    total, by_key = load_stats()
    app_state.total_requests = total
    app_state.requests_by_key = by_key

    # 初始化账号池
    app_state.pool.initialize_all()
    logger.info("凭证服务初始化完成 (%d 个账号)", app_state.pool.size)

    # 启动定时任务
    scheduler = setup_scheduler(app_state)
    try:
        scheduler.start()
        logger.info("定时任务调度器已启动")
        yield
    finally:
        if scheduler.running:
            scheduler.shutdown(wait=False)
        app_state.pool.close()
        logger.info("服务已停止")


# ─── FastAPI 应用 ─────────────────────────────────────────

app = FastAPI(
    title="GDD Credential Server",
    description="广大大凭证共享服务",
    version="2.0.0",
    lifespan=lifespan,
)

# 扩展通过 host permission 访问，不需要开放 CORS。
# 仅在配置了可信普通网页前端时启用。
if config.CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.CORS_ORIGINS,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-API-Key"],
        allow_credentials=False,
    )

# 注册路由
from server.api.routes import router  # noqa: E402

app.include_router(router)


# ─── 启动入口 ─────────────────────────────────────────────


def main() -> None:
    """命令行启动入口。"""
    from server.utils.logger import setup_logging

    setup_logging(level=logging.INFO)
    logger.info(
        "启动凭证服务: host=%s, port=%d, 账号数=%d",
        config.SERVER_HOST,
        config.SERVER_PORT,
        len(config.ACCOUNTS),
    )
    uvicorn.run(
        "server.main:app",
        host=config.SERVER_HOST,
        port=config.SERVER_PORT,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()
