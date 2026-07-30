from __future__ import annotations

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from server import config
from server.api import routes
from server.storage.credential_store import CredentialStore


VALID_KEY = "test-api-key-with-at-least-24-characters"


class FakeSession:
    ready = True

    @staticmethod
    def is_healthy() -> bool:
        return True


class FakePool:
    def __init__(self, *, ready: bool = True) -> None:
        self.sessions = [FakeSession()] if ready else []
        self.size = len(self.sessions)
        self.refresh_count = 0

    @staticmethod
    def get_next_credentials() -> dict[str, object]:
        return {
            "userToken": "user-token",
            "deviceId": "device-id-1234567890",
            "jwt": "jwt",
            "expireAt": 9999999999,
            "account": "account@example.com",
        }

    def get_all_status(self) -> list[dict[str, object]]:
        return [{"ready": bool(self.sessions), "online": bool(self.sessions)}]

    def refresh_all(self) -> None:
        self.refresh_count += 1


class FakeState:
    def __init__(self, *, ready: bool = True) -> None:
        self.pool = FakePool(ready=ready)
        self.total_requests = 0
        self.requests_by_key: dict[str, int] = {}


def make_client() -> TestClient:
    app = FastAPI()
    app.include_router(routes.router)
    return TestClient(app)


class ApiRouteTests(unittest.TestCase):
    def test_liveness_does_not_expose_credentials(self) -> None:
        with make_client() as client:
            response = client.get("/health/live")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "version": "2.0.0"})

    def test_readiness_reports_no_available_account(self) -> None:
        state = FakeState(ready=False)
        with patch.object(routes, "_get_app_state", return_value=state):
            with make_client() as client:
                response = client.get("/health/ready")

        self.assertEqual(response.status_code, 503)

    def test_credentials_require_api_key(self) -> None:
        state = FakeState()
        with (
            patch.object(config, "API_KEYS", [VALID_KEY]),
            patch.object(config, "ALLOW_UNAUTHENTICATED", False),
            patch.object(routes, "_get_app_state", return_value=state),
        ):
            with make_client() as client:
                missing = client.get("/credentials")
                invalid = client.get(
                    "/credentials", headers={"X-API-Key": "wrong"}
                )
                valid = client.get(
                    "/credentials", headers={"X-API-Key": VALID_KEY}
                )

        self.assertEqual(missing.status_code, 401)
        self.assertEqual(invalid.status_code, 403)
        self.assertEqual(valid.status_code, 200)
        self.assertEqual(valid.json()["jwt"], "jwt")
        self.assertEqual(state.total_requests, 1)
        self.assertNotIn(VALID_KEY, state.requests_by_key)
        self.assertEqual(len(state.requests_by_key), 1)

    def test_missing_server_keys_fail_closed(self) -> None:
        with (
            patch.object(config, "API_KEYS", []),
            patch.object(config, "ALLOW_UNAUTHENTICATED", False),
        ):
            with make_client() as client:
                response = client.get("/credentials")

        self.assertEqual(response.status_code, 503)

    def test_manual_refresh_runs_and_returns_status(self) -> None:
        state = FakeState()
        with (
            patch.object(config, "API_KEYS", [VALID_KEY]),
            patch.object(routes, "_get_app_state", return_value=state),
        ):
            with make_client() as client:
                response = client.post(
                    "/refresh", headers={"X-API-Key": VALID_KEY}
                )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(state.pool.refresh_count, 1)


class RuntimeConfigTests(unittest.TestCase):
    def test_production_rejects_unauthenticated_mode(self) -> None:
        with (
            patch.object(config, "APP_ENV", "production"),
            patch.object(config, "ACCOUNTS", [{
                "email": "account@example.com",
                "password": "secret",
                "deviceId": "1234567890abcdef",
            }]),
            patch.object(config, "API_KEYS", []),
            patch.object(config, "ALLOW_UNAUTHENTICATED", True),
            patch.object(config, "SERVER_PORT", 8900),
            patch.object(config, "HEALTH_CHECK_INTERVAL", 1800),
        ):
            with self.assertRaisesRegex(RuntimeError, "禁止"):
                config.validate_runtime_config()

    def test_valid_production_config_passes(self) -> None:
        with (
            patch.object(config, "APP_ENV", "production"),
            patch.object(config, "ACCOUNTS", [{
                "email": "account@example.com",
                "password": "real-secret",
                "deviceId": "1234567890abcdef",
            }]),
            patch.object(config, "API_KEYS", [VALID_KEY]),
            patch.object(config, "ALLOW_UNAUTHENTICATED", False),
            patch.object(config, "SERVER_PORT", 8900),
            patch.object(config, "HEALTH_CHECK_INTERVAL", 1800),
        ):
            config.validate_runtime_config()


class CredentialStoreTests(unittest.TestCase):
    def test_save_is_atomic_and_private(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "credentials.json"
            store = CredentialStore(path=path)
            store.save(
                user_token="token",
                device_id="device-id-1234567890",
                jwt="jwt",
                expire_at=9999999999,
            )

            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["user_token"], "token")
            self.assertEqual(list(path.parent.glob("*.tmp")), [])
            if os.name == "posix":
                self.assertEqual(
                    stat.S_IMODE(path.stat().st_mode),
                    stat.S_IRUSR | stat.S_IWUSR,
                )

    def test_suffix_cannot_escape_data_directory(self) -> None:
        store = CredentialStore(suffix="../../account@example.com")
        self.assertEqual(store.path.parent, config.CREDENTIAL_FILE.parent)
        self.assertNotIn("..", store.path.name)


class StatsStorageTests(unittest.TestCase):
    def test_legacy_raw_api_key_is_hashed_when_loaded(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            stats_path = Path(directory) / "stats.json"
            stats_path.write_text(
                json.dumps({
                    "total_requests": 3,
                    "requests_by_key": {VALID_KEY: 3},
                }),
                encoding="utf-8",
            )
            with patch.object(config, "STATS_FILE", stats_path):
                total, by_key = routes.load_stats()

        self.assertEqual(total, 3)
        self.assertNotIn(VALID_KEY, by_key)
        self.assertEqual(sum(by_key.values()), 3)


if __name__ == "__main__":
    unittest.main()
