"""HTTP 接口定义：/credentials, /status, /refresh, /stats。"""

from __future__ import annotations

import hashlib
import json
import logging
import secrets
import time
from typing import Any

from fastapi import APIRouter, Header, HTTPException
from starlette.concurrency import run_in_threadpool

from server import config
from server.storage.file_utils import atomic_write_private_text

logger = logging.getLogger(__name__)

router = APIRouter()


def _api_key_id(api_key: str) -> str:
    """生成不可逆的短标识，统计数据中不保存原始 API Key。"""
    digest = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
    return f"key_{digest[:12]}"


def _get_app_state() -> Any:
    """获取全局应用状态。"""
    from server.main import app_state
    return app_state


def _verify_api_key(x_api_key: str | None) -> str:
    """校验 API Key，返回 key 标识。"""
    if not config.API_KEYS:
        if config.ALLOW_UNAUTHENTICATED:
            return "anonymous"
        raise HTTPException(status_code=503, detail="服务端访问控制未配置")

    if not x_api_key:
        raise HTTPException(status_code=401, detail="缺少 X-API-Key 头")

    if not any(
        secrets.compare_digest(x_api_key, expected)
        for expected in config.API_KEYS
    ):
        raise HTTPException(status_code=403, detail="无效的 API Key")

    return _api_key_id(x_api_key)


def _record_request(key: str) -> None:
    """记录请求统计（每 10 次持久化一次）。"""
    state = _get_app_state()
    state.total_requests += 1
    state.requests_by_key[key] = state.requests_by_key.get(key, 0) + 1
    # 每 10 次请求持久化一次，避免频繁 I/O
    if state.total_requests % 10 == 0:
        _save_stats(state)


@router.get("/health/live")
async def health_live() -> dict[str, str]:
    """进程存活探针，不暴露账号或凭证信息。"""
    return {"status": "ok", "version": "2.0.0"}


@router.get("/health/ready")
async def health_ready() -> dict[str, Any]:
    """就绪探针：至少一个账号可分发有效凭证。"""
    state = _get_app_state()
    ready_count = sum(
        1
        for session in state.pool.sessions
        if session.ready and session.is_healthy()
    )
    if ready_count == 0:
        raise HTTPException(status_code=503, detail="暂无可用账号")
    return {
        "status": "ready",
        "readyAccounts": ready_count,
        "accountCount": state.pool.size,
    }


@router.get("/credentials")
async def get_credentials(
    x_api_key: str | None = Header(None, alias="X-API-Key"),
) -> dict[str, Any]:
    """获取当前有效凭证（轮询分发）。"""
    key = _verify_api_key(x_api_key)
    _record_request(key)

    state = _get_app_state()

    try:
        creds = state.pool.get_next_credentials()
    except Exception as exc:
        logger.warning("凭证分发失败: %s", exc)
        raise HTTPException(status_code=503, detail="凭证暂不可用") from exc

    return creds


@router.get("/status")
async def get_status(
    x_api_key: str | None = Header(None, alias="X-API-Key"),
) -> dict[str, Any]:
    """服务状态概览（所有账号）。"""
    _verify_api_key(x_api_key)
    state = _get_app_state()

    return {
        "version": "2.0.0",
        "accountCount": state.pool.size,
        "accounts": state.pool.get_all_status(),
        "totalRequests": state.total_requests,
    }


@router.post("/refresh")
async def manual_refresh(
    x_api_key: str | None = Header(None, alias="X-API-Key"),
) -> dict[str, Any]:
    """手动触发所有账号 JWT 换发。"""
    _verify_api_key(x_api_key)

    state = _get_app_state()
    await run_in_threadpool(state.pool.refresh_all)

    return {
        "success": True,
        "accounts": state.pool.get_all_status(),
    }


@router.get("/stats")
async def get_stats(
    x_api_key: str | None = Header(None, alias="X-API-Key"),
) -> dict[str, Any]:
    """使用统计（按 API Key 分组）。"""
    _verify_api_key(x_api_key)
    state = _get_app_state()

    return {
        "totalRequests": state.total_requests,
        "byKey": state.requests_by_key,
        "accountCount": state.pool.size,
    }


# ─── 统计持久化 ─────────────────────────────────────


def _save_stats(state: Any) -> None:
    """将统计数据写入文件（原子写入：先写临时文件再 rename）。"""
    try:
        config.STATS_FILE.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "total_requests": state.total_requests,
            "requests_by_key": state.requests_by_key,
            "saved_at": int(time.time()),
        }
        atomic_write_private_text(
            config.STATS_FILE,
            json.dumps(data, ensure_ascii=False, indent=2),
        )
    except OSError as exc:
        logger.warning("保存统计文件失败: %s", exc)


def load_stats() -> tuple[int, dict[str, int]]:
    """启动时从文件恢复统计数据。"""
    try:
        if config.STATS_FILE.exists():
            data = json.loads(config.STATS_FILE.read_text(encoding="utf-8"))
            raw_by_key = data.get("requests_by_key", {})
            by_key: dict[str, int] = {}
            if isinstance(raw_by_key, dict):
                for key, count in raw_by_key.items():
                    safe_key = (
                        key
                        if str(key).startswith("key_")
                        else _api_key_id(str(key))
                    )
                    by_key[safe_key] = by_key.get(safe_key, 0) + int(count)
            return (
                data.get("total_requests", 0),
                by_key,
            )
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        logger.warning("加载统计文件失败: %s", exc)
    return 0, {}

