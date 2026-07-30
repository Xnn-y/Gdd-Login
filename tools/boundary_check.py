"""边界测试脚本：测试广大大 API 的 QPS 限制和并发承受能力。

测试接口：/napi/v1/user/nbs-info（只读，不消耗搜索次数）

模式：
  1. 登录模式（默认）：自动登录后测试
     python tools/boundary_check.py

  2. 三因子模式：跳过登录，直接用已有凭证测试（用于多设备跨 IP 测试）
     python tools/boundary_check.py --token <user-token> --device <device-id> --jwt <jwt>

多设备跨 IP 测试方法：
  1. 先用 extract_credentials.py 获取三因子
  2. 在多台设备上同时运行：
     python tools/boundary_check.py --token xxx --device xxx --jwt xxx
  3. 观察是否有设备触发风控
"""

import argparse
import time
import threading
from dataclasses import dataclass, field
from concurrent.futures import ThreadPoolExecutor, as_completed

from server import config
from server.auth.login import Authenticator
from server.auth.jwt_manager import JWTManager
from server.utils.http_client import GddHttpClient


# ─── 测试结果统计 ─────────────────────────────────────────


@dataclass
class TestResult:
    total: int = 0
    success: int = 0
    failed: int = 0
    captcha: int = 0  # 人机验证
    rate_limited: int = 0  # 429
    unauthorized: int = 0  # 401/403
    errors: list = field(default_factory=list)

    def record(self, status_code: int, body: dict | None = None):
        self.total += 1
        if status_code == 200 and body and body.get("id") == "SUCCESS":
            self.success += 1
        elif status_code == 429:
            self.rate_limited += 1
            self.errors.append("429 Rate Limited")
        elif status_code in (401, 403):
            self.unauthorized += 1
            self.errors.append(f"{status_code} Unauthorized")
        elif body and "验证" in str(body.get("message", "")):
            self.captcha += 1
            self.errors.append(f"人机验证: {body.get('message')}")
        else:
            self.failed += 1
            msg = body.get("message", "") if body else f"HTTP {status_code}"
            self.errors.append(f"其他错误: {msg}")

    def summary(self) -> str:
        return (
            f"总计={self.total} 成功={self.success} "
            f"失败={self.failed} 人机验证={self.captcha} "
            f"限流={self.rate_limited} 鉴权失败={self.unauthorized}"
        )


# ─── 工具函数 ─────────────────────────────────────────────


def login_and_get_client() -> GddHttpClient:
    """登录并返回已认证的 HTTP 客户端。"""
    print("[准备] 正在登录 trial 账号...")
    client = GddHttpClient(device_id=config.DEVICE_ID)
    auth = Authenticator(client)
    auth._email = config.GDD_EMAIL
    auth._password = config.GDD_PASSWORD
    auth.login()

    jwt_mgr = JWTManager(client)
    jwt_mgr.refresh()

    print(f"[准备] 登录成功, JWT 剩余 {jwt_mgr.remain_seconds // 3600}h")
    return client


def static_client(user_token: str, device_id: str, jwt: str) -> GddHttpClient:
    """直接用三因子创建客户端（跳过登录，用于多设备测试）。"""
    print(f"[准备] 三因子模式, device-id: {device_id[:16]}...")
    client = GddHttpClient(device_id=device_id)
    client.set_user_token(user_token)
    client.set_authorization(jwt)
    print("[准备] 客户端就绪（未登录，直接使用已有凭证）")
    return client


def single_request(client: GddHttpClient) -> tuple[int, dict | None]:
    """发送单个测试请求，返回 (status_code, body)。"""
    try:
        resp = client.get("/napi/v1/user/nbs-info")
        try:
            body = resp.json()
        except ValueError:
            body = None
        return resp.status_code, body
    except Exception as e:
        return 0, {"message": str(e)}


# ─── 测试 1：递增 QPS ────────────────────────────────────


def test_increasing_qps(client: GddHttpClient):
    """从 1 QPS 逐步增加到 10 QPS，每级持续 5 秒。"""
    print("\n" + "=" * 60)
    print("  测试 1：递增 QPS（每级 5 秒）")
    print("=" * 60)

    for qps in range(1, 11):
        result = TestResult()
        interval = 1.0 / qps
        duration = 5.0
        start = time.time()

        print(f"\n  [{qps} QPS] 测试中...", end=" ", flush=True)

        while time.time() - start < duration:
            code, body = single_request(client)
            result.record(code, body)
            time.sleep(interval)

        print(result.summary())

        # 如果触发风控，停止测试
        if result.captcha > 0 or result.rate_limited > 0:
            print(f"\n  ⚠️  在 {qps} QPS 触发风控，停止递增测试")
            if result.errors:
                print(f"  错误详情: {result.errors[:3]}")
            return qps

        # 级间冷却
        time.sleep(2)

    print("\n  ✓ 10 QPS 内未触发风控")
    return 10


# ─── 测试 2：并发模拟 ────────────────────────────────────


def test_concurrent_users(client: GddHttpClient):
    """模拟多用户并发：2/4/6/8 个线程同时请求。"""
    print("\n" + "=" * 60)
    print("  测试 2：并发模拟（多线程同时请求）")
    print("=" * 60)

    for num_users in [2, 4, 6, 8]:
        result = TestResult()
        lock = threading.Lock()

        def worker():
            code, body = single_request(client)
            with lock:
                result.record(code, body)

        print(f"\n  [{num_users} 并发] 测试中...", end=" ", flush=True)

        # 每轮发 3 波
        for _ in range(3):
            with ThreadPoolExecutor(max_workers=num_users) as pool:
                futures = [pool.submit(worker) for _ in range(num_users)]
                for f in as_completed(futures):
                    f.result()
            time.sleep(1)  # 波间间隔 1 秒

        print(result.summary())

        if result.captcha > 0 or result.rate_limited > 0:
            print(f"\n  ⚠️  在 {num_users} 并发触发风控")
            if result.errors:
                print(f"  错误详情: {result.errors[:3]}")
            return num_users

        time.sleep(3)  # 组间冷却

    print("\n  ✓ 8 并发内未触发风控")
    return 8


# ─── 测试 3：持续压力 ────────────────────────────────────


def test_sustained(client: GddHttpClient, qps: int = 2, duration: int = 30):
    """固定 QPS 持续请求，观察长期稳定性。"""
    print("\n" + "=" * 60)
    print(f"  测试 3：持续压力（{qps} QPS × {duration} 秒）")
    print("=" * 60)

    result = TestResult()
    interval = 1.0 / qps
    start = time.time()
    last_report = start

    print("\n  运行中（每 10 秒报告一次）...")

    while time.time() - start < duration:
        code, body = single_request(client)
        result.record(code, body)

        now = time.time()
        if now - last_report >= 10:
            elapsed = int(now - start)
            print(f"    [{elapsed}s] {result.summary()}")
            last_report = now

        time.sleep(interval)

    print(f"\n  最终结果: {result.summary()}")
    if result.errors:
        print(f"  错误样本: {result.errors[:5]}")

    return result


# ─── 主入口 ───────────────────────────────────────────────


def parse_args():
    parser = argparse.ArgumentParser(description="广大大 API 边界测试")
    parser.add_argument("--token", help="user-token（三因子模式）")
    parser.add_argument("--device", help="device-id（三因子模式）")
    parser.add_argument("--jwt", help="JWT（三因子模式）")
    parser.add_argument("--qps", type=int, default=2, help="持续测试 QPS（默认 2）")
    parser.add_argument("--duration", type=int, default=30, help="持续测试时长/秒（默认 30）")
    return parser.parse_args()


def main():
    args = parse_args()

    print("╔══════════════════════════════════════════════════════════╗")
    print("║          广大大 API 边界测试                          ║")
    print("╠══════════════════════════════════════════════════════════╣")
    print("║  测试接口: /napi/v1/user/nbs-info (只读,不耗搜索次数)  ║")
    print("╚══════════════════════════════════════════════════════════╝")

    # 三因子模式 or 登录模式
    if args.token and args.device and args.jwt:
        client = static_client(args.token, args.device, args.jwt)
    else:
        client = login_and_get_client()

    # 三因子模式：只做持续测试（多设备同时跑用）
    if args.token:
        print(f"\n  [三因子模式] 持续请求 {args.qps} QPS × {args.duration}s")
        result = test_sustained(client, qps=args.qps, duration=args.duration)
        if result.captcha > 0 or result.rate_limited > 0 or result.unauthorized > 0:
            print("\n  ⚠️  触发风控！跨 IP 使用可能有问题")
        else:
            print("\n  ✓ 本设备未触发风控")
        return

    # 登录模式：完整测试流程
    # 测试 1：递增 QPS
    safe_qps = test_increasing_qps(client)

    # 冷却 10 秒
    print("\n  [冷却 10 秒...]")
    time.sleep(10)

    # 测试 2：并发
    safe_concurrent = test_concurrent_users(client)

    # 冷却 10 秒
    print("\n  [冷却 10 秒...]")
    time.sleep(10)

    # 测试 3：持续压力（用安全 QPS）
    test_qps = min(safe_qps, 2)
    test_sustained(client, qps=test_qps, duration=30)

    # 总结
    print("\n" + "=" * 60)
    print("  测试总结")
    print("=" * 60)
    print(f"  安全 QPS 上限: ~{safe_qps}")
    print(f"  安全并发数: ~{safe_concurrent}")
    print(f"  建议多人使用: ≤{min(safe_concurrent, 3)} 人同时操作")
    print("=" * 60)


if __name__ == "__main__":
    main()
