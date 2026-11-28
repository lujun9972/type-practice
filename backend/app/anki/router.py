"""Anki sync / decks API — protected admin endpoints.

Sync runs in a background thread; clients poll ``GET /api/anki/sync/status``.
Only the collection is synced — never media.
"""
from __future__ import annotations

import threading

from fastapi import APIRouter, HTTPException

from app.anki.gateway import AnkiGatewayError
from app.deps import get_anki_gateway, load_config

router = APIRouter(prefix="/api/anki", tags=["anki"])

# ── Sync state (module-level; GIL makes single-key assignment atomic) ──
_sync_state: dict = {"state": "idle", "error": None}
_sync_succeeded: bool = False
_sync_thread: threading.Thread | None = None


def _reset_sync_state() -> None:
    """Reset state (for testing)."""
    global _sync_succeeded, _sync_thread
    _sync_state["state"] = "idle"
    _sync_state["error"] = None
    _sync_succeeded = False
    _sync_thread = None


def _run_sync(username: str, password: str) -> None:
    global _sync_succeeded
    try:
        get_anki_gateway().login_and_sync(username, password)
        _sync_state["state"] = "success"
        _sync_state["error"] = None
        _sync_succeeded = True
    except AnkiGatewayError as e:
        _sync_state["state"] = "error"
        _sync_state["error"] = str(e)
    except Exception as e:  # noqa: BLE001 — surface any failure to the UI
        _sync_state["state"] = "error"
        _sync_state["error"] = f"同步失败：{e}"


@router.post("/sync", status_code=202)
def trigger_sync():
    config = load_config()
    anki_cfg = config.get("anki", {})
    username = anki_cfg.get("username", "")
    password = anki_cfg.get("password", "")
    if not username or not password:
        raise HTTPException(
            status_code=400,
            detail="未配置 AnkiWeb 凭据，请先在设置页填写用户名和密码",
        )
    if _sync_state["state"] == "syncing":
        raise HTTPException(status_code=409, detail="同步正在进行中")

    _sync_state["state"] = "syncing"
    _sync_state["error"] = None
    thread = threading.Thread(target=_run_sync, args=(username, password), daemon=True)
    global _sync_thread
    _sync_thread = thread
    thread.start()
    return {"started": True}


@router.get("/sync/status")
def sync_status():
    return {"state": _sync_state["state"], "error": _sync_state["error"]}


@router.get("/decks")
def list_decks():
    if not _sync_succeeded:
        raise HTTPException(status_code=409, detail="尚未同步，请先点击“立即同步”")
    try:
        return get_anki_gateway().list_decks()
    except AnkiGatewayError as e:
        raise HTTPException(status_code=500, detail=str(e))
