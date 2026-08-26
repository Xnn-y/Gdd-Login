"""使用独立 Chrome 配置抓取广大大页面的 Fetch/XHR/CDP 网络链路。

此工具不会读取你日常 Chrome 配置。第一次运行会打开一个独立浏览器窗口，
需要你手动登录；登录信息只保存在 --profile-dir 指定的本地目录。

默认输出已脱敏，并且只保留 /napi/ 链路：
    - Authorization、Cookie、x-token、x-nbs-user-token 等请求头会被替换。
    - password、token、email、phone、广告键等 JSON 字段会被替换。
    - 32 位十六进制动态对象键会被匿名编号替换。
    - 仅保存 guangdada.net 的 /napi/ JSON 响应体，并限制单体大小。
    - 只有显式传入 --include-all-requests 才保存其他请求元数据。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import time
from pathlib import Path
from typing import Any, Mapping, MutableMapping, Sequence
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from playwright.async_api import BrowserContext, CDPSession, Page, async_playwright


DEFAULT_URL = "https://guangdada.net/modules/ecom/creative/display-ads"
SENSITIVE_HEADERS = {
    "authorization",
    "cookie",
    "set-cookie",
    "x-token",
    "x-nbs-user-token",
    "x-device-id",
    "proxy-authorization",
}
SENSITIVE_KEYS = re.compile(
    r"(password|passwd|secret|token|authorization|cookie|email|phone|mobile|"
    r"identity|id_card|credit|account|device_id|user_id|ad_key|creative_key|"
    r"advertiser_key|association_kwd|keyword)",
    re.IGNORECASE,
)
SAFE_KEYS = {"keyword_type"}
HEX_IDENTIFIER = re.compile(r"^[0-9a-f]{32}$", re.IGNORECASE)


def is_sensitive_key(key: str) -> bool:
    return key.lower() not in SAFE_KEYS and bool(SENSITIVE_KEYS.search(key))


def redact_headers(headers: Mapping[str, Any] | None) -> dict[str, Any]:
    return {
        key: "<redacted>" if key.lower() in SENSITIVE_HEADERS else value
        for key, value in (headers or {}).items()
    }


def redact_value(value: Any, key: str = "") -> Any:
    if key and is_sensitive_key(key):
        return "<redacted>"
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for index, (item_key, item) in enumerate(value.items(), start=1):
            safe_key = (
                f"<redacted-key-{index}>"
                if HEX_IDENTIFIER.fullmatch(item_key)
                else item_key
            )
            result[safe_key] = redact_value(item, item_key)
        return result
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    return value


def redact_url(url: str) -> str:
    parts = urlsplit(url)
    query = []
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        query.append((key, "<redacted>" if is_sensitive_key(key) else value))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def decode_post_data(data: str | None) -> Any:
    if not data:
        return None
    try:
        return redact_value(json.loads(data))
    except json.JSONDecodeError:
        return "<redacted-non-json-body>"


class ChainRecorder:
    def __init__(self, *, response_body_limit: int) -> None:
        self.response_body_limit = response_body_limit
        self.started_at = time.time()
        self.requests: MutableMapping[str, dict[str, Any]] = {}
        self.events: list[dict[str, Any]] = []
        self._body_tasks: list[asyncio.Task[None]] = []

    def elapsed_ms(self, timestamp: float | None = None) -> int:
        if timestamp is None:
            return int((time.time() - self.started_at) * 1000)
        # CDP timestamp 是单调时钟，只适合请求间相对排序，单独保留原值。
        return int((time.time() - self.started_at) * 1000)

    async def attach(self, context: BrowserContext, page: Page) -> CDPSession:
        cdp = await context.new_cdp_session(page)
        await cdp.send("Network.enable", {"maxTotalBufferSize": 100_000_000})

        cdp.on("Network.requestWillBeSent", self._on_request)
        cdp.on("Network.responseReceived", self._on_response)
        cdp.on("Network.loadingFinished", lambda event: self._schedule_body(cdp, event))
        cdp.on("Network.loadingFailed", self._on_failed)
        return cdp

    def _on_request(self, event: Mapping[str, Any]) -> None:
        request = event.get("request", {})
        request_id = str(event.get("requestId"))
        item = {
            "request_id": request_id,
            "sequence": len(self.events) + 1,
            "kind": "request",
            "at_ms": self.elapsed_ms(),
            "cdp_timestamp": event.get("timestamp"),
            "wall_time": event.get("wallTime"),
            "document_url": redact_url(str(event.get("documentURL", ""))),
            "url": redact_url(str(request.get("url", ""))),
            "method": request.get("method"),
            "resource_type": event.get("type"),
            "headers": redact_headers(request.get("headers")),
            "post_data": decode_post_data(request.get("postData")),
            "initiator": redact_value(event.get("initiator", {})),
            "redirect_from": None,
        }
        redirect = event.get("redirectResponse")
        if redirect:
            item["redirect_from"] = {
                "url": redact_url(str(redirect.get("url", ""))),
                "status": redirect.get("status"),
                "headers": redact_headers(redirect.get("headers")),
            }
        self.requests[request_id] = item
        self.events.append(item)

    def _on_response(self, event: Mapping[str, Any]) -> None:
        response = event.get("response", {})
        request_id = str(event.get("requestId"))
        item = self.requests.setdefault(
            request_id,
            {
                "request_id": request_id,
                "sequence": len(self.events) + 1,
                "kind": "request",
                "at_ms": self.elapsed_ms(),
            },
        )
        item["response"] = {
            "status": response.get("status"),
            "status_text": response.get("statusText"),
            "mime_type": response.get("mimeType"),
            "protocol": response.get("protocol"),
            "remote_ip": response.get("remoteIPAddress"),
            "from_disk_cache": response.get("fromDiskCache"),
            "from_service_worker": response.get("fromServiceWorker"),
            "headers": redact_headers(response.get("headers")),
            "timing": response.get("timing"),
        }

    def _schedule_body(self, cdp: CDPSession, event: Mapping[str, Any]) -> None:
        task = asyncio.create_task(self._capture_body(cdp, str(event.get("requestId"))))
        self._body_tasks.append(task)

    async def _capture_body(self, cdp: CDPSession, request_id: str) -> None:
        item = self.requests.get(request_id)
        if not item:
            return
        url = str(item.get("url", ""))
        response = item.get("response", {})
        mime_type = str(response.get("mime_type", ""))
        if "guangdada.net/napi/" not in url or "json" not in mime_type:
            return
        encoded_size = response.get("headers", {}).get("content-length")
        if encoded_size:
            try:
                if int(encoded_size) > self.response_body_limit:
                    response["body"] = "<omitted: body exceeds limit>"
                    return
            except (TypeError, ValueError):
                pass
        try:
            raw = await cdp.send("Network.getResponseBody", {"requestId": request_id})
            body = str(raw.get("body", ""))
            if len(body.encode("utf-8")) > self.response_body_limit:
                response["body"] = "<omitted: body exceeds limit>"
                return
            response["body"] = redact_value(json.loads(body))
        except Exception as exc:  # 响应已被释放、非文本或跨进程时可能失败
            response["body_error"] = type(exc).__name__

    def _on_failed(self, event: Mapping[str, Any]) -> None:
        request_id = str(event.get("requestId"))
        item = self.requests.get(request_id)
        if item:
            item["failure"] = {
                "error_text": event.get("errorText"),
                "canceled": event.get("canceled"),
                "blocked_reason": event.get("blockedReason"),
            }

    async def finish(self, *, include_all_requests: bool = False) -> dict[str, Any]:
        if self._body_tasks:
            await asyncio.gather(*self._body_tasks, return_exceptions=True)
        ordered = sorted(self.requests.values(), key=lambda item: item.get("sequence", 0))
        api_requests = [item for item in ordered if "/napi/" in str(item.get("url", ""))]
        result = {
            "meta": {
                "captured_at_unix": int(time.time()),
                "duration_ms": self.elapsed_ms(),
                "request_count": len(ordered),
                "api_request_count": len(api_requests),
                "redacted": True,
            },
            "api_chain": api_requests,
        }
        if include_all_requests:
            result["all_requests"] = ordered
        return result


async def wait_for_manual_ready(page: Page) -> None:
    print("\n浏览器已打开。请在独立窗口中完成登录并进入展示广告页。")
    print("准备好后回到终端按 Enter；工具会清空当前记录并重新加载页面。")
    await asyncio.to_thread(input)
    if "/modules/ecom/creative/display-ads" not in page.url:
        await page.goto(DEFAULT_URL, wait_until="domcontentloaded")


async def capture(args: argparse.Namespace) -> dict[str, Any]:
    async with async_playwright() as playwright:
        context = await playwright.chromium.launch_persistent_context(
            user_data_dir=str(args.profile_dir),
            channel="chrome",
            headless=False,
            viewport={"width": 1440, "height": 1000},
        )
        try:
            page = context.pages[0] if context.pages else await context.new_page()
            await page.goto(args.url, wait_until="domcontentloaded")
            await wait_for_manual_ready(page)

            recorder = ChainRecorder(response_body_limit=args.max_body_bytes)
            await recorder.attach(context, page)
            recorder.started_at = time.time()
            await page.reload(wait_until="domcontentloaded")

            try:
                await page.wait_for_load_state("networkidle", timeout=args.timeout_ms)
            except Exception:
                # 广告页包含长连接/客服脚本，networkidle 超时不代表核心 API 未完成。
                pass
            await page.wait_for_timeout(args.settle_ms)
            result = await recorder.finish(
                include_all_requests=args.include_all_requests,
            )
            result["meta"]["url"] = page.url
            result["meta"]["title"] = await page.title()
            return result
        finally:
            await context.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="抓取广大大 Fetch/XHR/CDP 链路并脱敏保存")
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument(
        "--profile-dir",
        type=Path,
        default=Path(".gdd-browser-profile"),
        help="隔离的浏览器配置目录",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("artifacts/gdd-fetch-chain.json"),
    )
    parser.add_argument("--timeout-ms", type=int, default=90_000)
    parser.add_argument("--settle-ms", type=int, default=5_000)
    parser.add_argument("--max-body-bytes", type=int, default=512_000)
    parser.add_argument(
        "--include-all-requests",
        action="store_true",
        help="额外保存非 /napi/ 请求元数据；默认关闭以减少隐私暴露",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = asyncio.run(capture(args))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        f"抓取完成：{result['meta']['api_request_count']} 个 API 请求，"
        f"已写入 {args.output}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
