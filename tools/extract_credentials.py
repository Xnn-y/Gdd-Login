"""实验脚本：登录广大大账号，提取三因子（user-token / device-id / JWT）。

用法:
    python tools/extract_credentials.py <邮箱> <密码> [device-id]

示例:
    python tools/extract_credentials.py account@example.com mypassword
    python tools/extract_credentials.py account@example.com mypassword <device-id>
"""

import sys
import time

from server import config
from server.auth.login import Authenticator, LoginError
from server.auth.jwt_manager import JWTManager, JWTError
from server.utils.http_client import GddHttpClient


def extract(email: str, password: str, device_id: str = "") -> dict:
    """登录并提取三因子。"""
    did = device_id or config.DEVICE_ID

    print(f"\n{'='*50}")
    print(f"  账号: {email}")
    print(f"  Device-ID: {did}")
    print(f"{'='*50}\n")

    # 1. 创建 HTTP 客户端
    client = GddHttpClient(device_id=did)

    # 2. 登录获取 user-token
    print("[1/3] 正在登录...")
    auth = Authenticator(client)
    auth._email = email
    auth._password = password
    try:
        user_token = auth.login()
    except LoginError as e:
        print(f"  ✗ 登录失败: {e}")
        sys.exit(1)
    print(f"  ✓ user-token: {user_token}")

    # 3. 换发 JWT
    print("\n[2/3] 正在换发 JWT...")
    jwt_mgr = JWTManager(client)
    try:
        jwt = jwt_mgr.refresh()
    except JWTError as e:
        print(f"  ✗ JWT 换发失败: {e}")
        sys.exit(1)
    print(f"  ✓ JWT: {jwt[:50]}...")
    print(f"  ✓ 过期时间: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(jwt_mgr.expire_at))}")
    print(f"  ✓ 剩余有效: {jwt_mgr.remain_seconds // 3600}h {(jwt_mgr.remain_seconds % 3600) // 60}m")

    # 4. 输出三因子
    print("\n[3/3] 三因子提取完成:")
    print(f"\n{'─'*50}")
    print(f"  user-token : {user_token}")
    print(f"  device-id  : {did}")
    print(f"  jwt        : {jwt}")
    print(f"  expire_at  : {jwt_mgr.expire_at}")
    print(f"{'─'*50}")

    return {
        "user_token": user_token,
        "device_id": did,
        "jwt": jwt,
        "expire_at": jwt_mgr.expire_at,
    }


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)

    email = sys.argv[1]
    password = sys.argv[2]
    device_id = sys.argv[3] if len(sys.argv) > 3 else ""

    extract(email, password, device_id)
