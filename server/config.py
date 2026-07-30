"""配置管理：从 .env 读取所有运行时参数。"""

from __future__ import annotations

import json
import os
from pathlib import Path

from dotenv import load_dotenv

# 项目根目录（server/ 的上一级）
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# 加载 .env（优先项目根目录）
_env_file = PROJECT_ROOT / ".env"
if _env_file.exists():
    load_dotenv(_env_file)
else:
    load_dotenv()  # 尝试 cwd 或系统环境变量


def _get(name: str, default: str = "") -> str:
    return os.getenv(name, default)


def _get_int(name: str, default: int = 0) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _get_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return default


def _get_csv(name: str) -> list[str]:
    return [item.strip() for item in _get(name).split(",") if item.strip()]


# ─── 账号池 ─────────────────────────────────────────────
def _load_accounts() -> list[dict[str, str]]:
    """加载账号池。

    支持两种格式：
    1. GDD_ACCOUNTS='[{"email":"a@b.com","password":"x","deviceId":"aaa"}]'
    2. 向后兼容: GDD_EMAIL + GDD_PASSWORD + DEVICE_ID (单账号)
    """
    raw = os.getenv("GDD_ACCOUNTS", "")
    if raw:
        try:
            accounts = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError("GDD_ACCOUNTS 不是有效的 JSON") from exc
        if not isinstance(accounts, list) or not accounts:
            raise RuntimeError("GDD_ACCOUNTS 必须是非空 JSON 数组")

        normalized: list[dict[str, str]] = []
        for index, account in enumerate(accounts, start=1):
            if not isinstance(account, dict):
                raise RuntimeError(f"GDD_ACCOUNTS 第 {index} 项必须是对象")
            normalized.append(
                {
                    "email": str(account.get("email", "")).strip(),
                    "password": str(account.get("password", "")),
                    "deviceId": str(account.get("deviceId", "")).strip(),
                }
            )
        return normalized

    # 回退到单账号模式
    email = _get("GDD_EMAIL")
    password = _get("GDD_PASSWORD")
    device_id = _get("DEVICE_ID", "82c351793d6c2b74d48a4f21a07cd57d")
    if email and password:
        return [{"email": email, "password": password, "deviceId": device_id}]
    return []


ACCOUNTS: list[dict[str, str]] = _load_accounts()

# 向后兼容：单账号快捷访问
GDD_EMAIL: str = ACCOUNTS[0].get("email", "") if ACCOUNTS else ""
GDD_PASSWORD: str = ACCOUNTS[0].get("password", "") if ACCOUNTS else ""

# ─── 服务 ───────────────────────────────────────────────
SERVER_PORT: int = _get_int("SERVER_PORT", 8900)
SERVER_HOST: str = _get("SERVER_HOST", "127.0.0.1").strip()
APP_ENV: str = _get("APP_ENV", "production").strip().lower()
ALLOW_PUBLIC_BIND: bool = _get_bool("ALLOW_PUBLIC_BIND", False)
DEVICE_ID: str = (
    ACCOUNTS[0].get("deviceId", "82c351793d6c2b74d48a4f21a07cd57d")
    if ACCOUNTS
    else ""
)

# ─── 访问控制 ───────────────────────────────────────────
# 默认闭合：除非显式允许，否则缺少 API Key 时拒绝启动。
API_KEYS: list[str] = _get_csv("API_KEYS")
ALLOW_UNAUTHENTICATED: bool = _get_bool("ALLOW_UNAUTHENTICATED", False)

# 浏览器扩展通过 host permission 访问服务，不依赖 CORS。
# 仅在确有普通网页前端时按需配置，例如：
# CORS_ORIGINS=https://admin.example.com
CORS_ORIGINS: list[str] = _get_csv("CORS_ORIGINS")

# ─── 刷新策略 ───────────────────────────────────────────
JWT_REFRESH_BEFORE_EXPIRE: int = _get_int("JWT_REFRESH_BEFORE_EXPIRE", 3600)
HEALTH_CHECK_INTERVAL: int = _get_int("HEALTH_CHECK_INTERVAL", 1800)

# ─── 广大大 API ─────────────────────────────────────────
BASE_URL: str = _get("GDD_BASE_URL", "https://guangdada.net")
PRODUCT_ID: str = _get("GDD_PRODUCT_ID", "2")
TIMEZONE: str = _get("GDD_TIMEZONE", "+0800")

# ─── 存储 ───────────────────────────────────────────────
CREDENTIAL_FILE: Path = PROJECT_ROOT / "data" / "credentials.json"
STATS_FILE: Path = PROJECT_ROOT / "data" / "stats.json"


def validate_runtime_config() -> None:
    """在服务启动前验证生产关键配置，避免以不安全状态运行。"""
    errors: list[str] = []

    if APP_ENV not in {"production", "staging", "development", "test"}:
        errors.append("APP_ENV 必须是 production/staging/development/test")

    if not 1 <= SERVER_PORT <= 65535:
        errors.append("SERVER_PORT 必须在 1-65535 之间")
    if not SERVER_HOST:
        errors.append("SERVER_HOST 不能为空")
    if (
        APP_ENV in {"production", "staging"}
        and SERVER_HOST in {"0.0.0.0", "::"}
        and not ALLOW_PUBLIC_BIND
    ):
        errors.append("production/staging 默认禁止监听所有网卡")

    if HEALTH_CHECK_INTERVAL < 60:
        errors.append("HEALTH_CHECK_INTERVAL 不应小于 60 秒")

    if not ACCOUNTS:
        errors.append("至少需要配置一个 GDD 账号")
    else:
        for index, account in enumerate(ACCOUNTS, start=1):
            if not account.get("email"):
                errors.append(f"账号 {index} 缺少 email")
            if not account.get("password"):
                errors.append(f"账号 {index} 缺少 password")
            elif "replace-with" in account["password"].lower():
                errors.append(f"账号 {index} 仍在使用示例 password")
            device_id = account.get("deviceId", "")
            if device_id and len(device_id) < 16:
                errors.append(f"账号 {index} 的 deviceId 长度不足")
            elif "replace-with" in device_id.lower():
                errors.append(f"账号 {index} 仍在使用示例 deviceId")

    if not API_KEYS and not ALLOW_UNAUTHENTICATED:
        errors.append("未配置 API_KEYS；如仅本地调试需显式设置 ALLOW_UNAUTHENTICATED=true")

    if APP_ENV in {"production", "staging"} and ALLOW_UNAUTHENTICATED:
        errors.append("production/staging 环境禁止 ALLOW_UNAUTHENTICATED=true")

    weak_keys = [key for key in API_KEYS if len(key) < 24]
    if weak_keys:
        errors.append("所有 API_KEYS 长度至少应为 24 个字符")
    if any("replace-with" in key.lower() for key in API_KEYS):
        errors.append("API_KEYS 仍在使用示例值")

    if errors:
        raise RuntimeError("运行配置无效:\n- " + "\n- ".join(errors))
