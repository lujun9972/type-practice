"""Integration tests for Anki sync / decks API.

All tests run against an in-memory FakeAnkiGateway — the real gateway
(anki library / AnkiWeb) is never touched.
"""
import time

import pytest
from fastapi.testclient import TestClient

from app.main import (
    app,
    _set_store,
    _set_config_path,
    _set_progress_path,
    _clear_tokens,
)
from app.anki.gateway import AnkiGateway, AnkiGatewayError
from app.anki.router import _reset_sync_state
from app.deps import set_anki_gateway
from app.store import MaterialStore

client = TestClient(app)

FAKE_DECKS = [
    {"name": "默认", "cardCount": 3},
    {"name": "默认::子牌组", "cardCount": 5},
    {"name": "英语", "cardCount": 12},
]


class FakeAnkiGateway(AnkiGateway):
    """In-memory gateway; sync behaviour is scriptable per test."""

    def __init__(self, decks=None, delay=0.0, error=None):
        self.decks = decks if decks is not None else FAKE_DECKS
        self.delay = delay
        self.error = error
        self.synced = False
        self.sync_calls: list[tuple[str, str]] = []

    def login_and_sync(self, username: str, password: str) -> None:
        self.sync_calls.append((username, password))
        if self.delay:
            time.sleep(self.delay)
        if self.error is not None:
            raise self.error
        self.synced = True

    def list_decks(self) -> list[dict]:
        if not self.synced:
            raise AnkiGatewayError("not synced")
        return self.decks

    def get_notes(self, deck_name: str) -> list[dict]:
        return []


@pytest.fixture(autouse=True)
def _anki_env(tmp_path):
    _set_store(MaterialStore(tmp_path / "materials.json"))
    _set_config_path(tmp_path / "config.json")
    _set_progress_path(tmp_path / "progress.json")
    _clear_tokens()
    _reset_sync_state()
    yield
    _reset_sync_state()


def _setup_admin_password():
    resp = client.post("/api/auth/setup", json={"password": "admin-pass"})
    assert resp.status_code == 200
    return resp.json()["token"]


def _save_anki_credentials(username="user@example.com", password="secret"):
    """Write credentials straight into the config store.

    We do not go through PUT /api/config because that endpoint currently
    replaces the whole config and drops ``adminPasswordHash``.
    """
    from app.deps import load_config, save_config

    token = _setup_admin_password()
    config = load_config()
    config["anki"] = {"username": username, "password": password}
    save_config(config)
    return token


def _wait_for_state(terminals=("success", "error"), timeout=5.0):
    deadline = time.monotonic() + timeout
    headers = _auth_header()
    while time.monotonic() < deadline:
        body = client.get("/api/anki/sync/status", headers=headers).json()
        if body.get("state") in terminals:
            return body
        time.sleep(0.02)
    raise AssertionError(f"sync did not reach terminal state within {timeout}s; last={body!r}")


class TestAuthProtection:
    """Anki endpoints require admin token."""

    def test_sync_without_token_returns_401(self):
        _setup_admin_password()
        resp = client.post("/api/anki/sync")
        assert resp.status_code == 401

    def test_status_without_token_returns_401(self):
        _setup_admin_password()
        resp = client.get("/api/anki/sync/status")
        assert resp.status_code == 401

    def test_decks_without_token_returns_401(self):
        _setup_admin_password()
        resp = client.get("/api/anki/decks")
        assert resp.status_code == 401


class TestTriggerSync:
    """POST /api/anki/sync"""

    def test_missing_credentials_returns_400_with_clear_message(self):
        _setup_admin_password()  # config exists but anki credentials empty
        resp = client.post("/api/anki/sync", headers=_auth_header())
        assert resp.status_code == 400
        assert "凭据" in resp.json()["detail"]

    def test_trigger_returns_202_and_runs_background_sync(self):
        _save_anki_credentials()
        gateway = FakeAnkiGateway()
        set_anki_gateway(gateway)

        resp = client.post("/api/anki/sync", headers=_auth_header())
        assert resp.status_code == 202
        assert resp.json() == {"started": True}

        body = _wait_for_state()
        assert body == {"state": "success", "error": None}
        assert gateway.sync_calls == [("user@example.com", "secret")]

    def test_sync_failure_is_reported_with_error_message(self):
        _save_anki_credentials()
        gateway = FakeAnkiGateway(error=AnkiGatewayError("wrong password"))
        set_anki_gateway(gateway)

        client.post("/api/anki/sync", headers=_auth_header())
        body = _wait_for_state()
        assert body["state"] == "error"
        assert body["error"] == "wrong password"

    def test_failed_sync_does_not_affect_imported_materials(self):
        _save_anki_credentials()
        # Pre-existing imported content.
        client.post(
            "/api/materials",
            json={"title": "已有素材", "tags": "测试", "content": "内容。很好。"},
            headers=_auth_header(),
        )
        gateway = FakeAnkiGateway(error=AnkiGatewayError("wrong password"))
        set_anki_gateway(gateway)

        client.post("/api/anki/sync", headers=_auth_header())
        _wait_for_state()

        materials = client.get("/api/materials").json()
        assert [m["title"] for m in materials] == ["已有素材"]

    def test_repeat_trigger_while_syncing_returns_409(self):
        _save_anki_credentials()
        gateway = FakeAnkiGateway(delay=0.3)
        set_anki_gateway(gateway)

        first = client.post("/api/anki/sync", headers=_auth_header())
        assert first.status_code == 202

        # Poll until the background thread actually entered "syncing".
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            if client.get("/api/anki/sync/status", headers=_auth_header()).json()["state"] == "syncing":
                break
            time.sleep(0.01)

        second = client.post("/api/anki/sync", headers=_auth_header())
        assert second.status_code == 409
        assert "同步" in second.json()["detail"]

        _wait_for_state()


def _auth_header(token=None):
    if token is None:
        token = client.post("/api/auth/login", json={"password": "admin-pass"}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


class TestListDecks:
    """GET /api/anki/decks"""

    def test_decks_before_sync_returns_409(self):
        _setup_admin_password()
        resp = client.get("/api/anki/decks", headers=_auth_header())
        assert resp.status_code == 409
        assert "同步" in resp.json()["detail"]

    def test_decks_after_successful_sync_returns_tree_with_card_counts(self):
        _save_anki_credentials()
        gateway = FakeAnkiGateway()
        set_anki_gateway(gateway)
        client.post("/api/anki/sync", headers=_auth_header())
        _wait_for_state()

        resp = client.get("/api/anki/decks", headers=_auth_header())
        assert resp.status_code == 200
        assert resp.json() == FAKE_DECKS
