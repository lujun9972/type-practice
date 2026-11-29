"""Anki sync / search-material API — protected admin endpoints.

Sync runs in a background thread; clients poll ``GET /api/anki/sync/status``.
Only the collection is synced — never media. Materials are search strings
(ADR 0004): the match set is evaluated live, never stored.
"""
from __future__ import annotations

import random
import re
import threading
import time
import uuid

from fastapi import APIRouter, HTTPException, Query
from pydantic import ValidationError

from app.anki import converter as anki_converter
from app.anki.gateway import AnkiGatewayError
from app.deps import get_anki_gateway, get_stats_store, get_store, load_config
from app.payout import SegmentResultModel, award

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


def _start_background_sync(username: str, password: str) -> None:
    """Set state and launch _run_sync in a daemon thread.

    Shared by the manual trigger and the session endpoint's
    stale-while-revalidate. State flips to ``syncing`` synchronously in
    the caller's thread — before ``thread.start()`` — so "did the state
    change" is a race-free signal that a sync was kicked off.
    """
    global _sync_thread
    _sync_state["state"] = "syncing"
    _sync_state["error"] = None
    thread = threading.Thread(target=_run_sync, args=(username, password), daemon=True)
    _sync_thread = thread
    thread.start()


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

    _start_background_sync(username, password)
    return {"started": True}


@router.get("/sync/status")
def sync_status():
    return {"state": _sync_state["state"], "error": _sync_state["error"]}


@router.get("/decks")
def list_decks():
    _require_synced()
    try:
        return get_anki_gateway().list_decks()
    except AnkiGatewayError as e:
        raise HTTPException(status_code=500, detail=str(e))


def _require_synced() -> None:
    if not _sync_succeeded:
        raise HTTPException(status_code=409, detail="尚未同步，请先点击“立即同步”")


# ── Field heuristics (shared by the search preview) ──

# Caption heuristic: first field whose *name* matches one of these
# keywords (case-insensitive). No match → no caption.
_CAPTION_FIELD_RE = re.compile(
    r"title|题|author|作者|翻译|译文|translation|中文|chinese", re.IGNORECASE
)


def _suggest_fields(model: dict, notes: list[dict]) -> dict:
    """Heuristic defaults for one note type.

    suggestedTypingField: the field whose cleaned text is longest across
    the model's notes (ties → earliest field). suggestedCaptionField:
    first field name matching _CAPTION_FIELD_RE, else None.
    """
    field_names = model["fieldNames"]
    max_lens = {name: 0 for name in field_names}
    for note in notes:
        if note.get("modelName") != model["modelName"]:
            continue
        fields = note.get("fields") or {}
        for name in field_names:
            text, _ = anki_converter._clean_field(fields.get(name, ""))
            if len(text) > max_lens[name]:
                max_lens[name] = len(text)
    # max() keeps the first maximal element — ties resolve to the
    # earliest field in schema order.
    typing_field = max(field_names, key=lambda n: max_lens[n]) if field_names else None
    caption_field = next(
        (n for n in field_names if _CAPTION_FIELD_RE.search(n)), None
    )
    return {
        "modelName": model["modelName"],
        "fieldNames": field_names,
        "suggestedTypingField": typing_field,
        "suggestedCaptionField": caption_field,
    }


# ── Search materials (ADR 0004: store the query, evaluate live) ──

# The search string is the material's identity; the match set is NEVER
# stored — every read (preview / play) re-evaluates against the resident
# collection copy.
_SEARCH_SOURCE = "anki-search"
_DEFAULT_DRAW_COUNT = 20


def _validate_draw_count(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise HTTPException(status_code=400, detail="drawCount 必须是正整数")
    return value


def _validate_field_config(value) -> dict:
    if not isinstance(value, dict):
        raise HTTPException(status_code=400, detail="fieldConfig 必须是对象")
    return value


def _raise_for_search_error(e: AnkiGatewayError) -> HTTPException:
    """Map a gateway failure during search_notes to 400 vs 409.

    The real gateway marks invalid search syntax with ``搜索串无效：...``
    — that is the caller's input problem (400, fixable in the form).
    Everything else (no synced collection, credentials, network) means
    the environment is not ready (409).
    """
    if "搜索串无效" in str(e):
        return HTTPException(status_code=400, detail=str(e))
    return HTTPException(status_code=409, detail=str(e))


def _find_search_material(store, query: str) -> dict | None:
    return next(
        (
            m
            for m in store.list_all()
            if m.get("source") == _SEARCH_SOURCE and m.get("query") == query
        ),
        None,
    )


def _get_search_material(store, material_id: str) -> dict:
    material = store.get(material_id)
    if material is None or material.get("source") != _SEARCH_SOURCE:
        raise HTTPException(
            status_code=404, detail=f"搜索素材不存在：{material_id}"
        )
    return material


@router.post("/search-materials")
def create_search_material(payload: dict):
    """Create a search material; the same query updates the existing one.

    The query is evaluated first: 0 matches and invalid syntax are
    rejected (400), an unsynced collection is 409. Only the config is
    stored — no notes, no segments, no progress (ADR 0004: dynamic
    materials have none).
    """
    _require_synced()

    query = payload.get("query")
    if not isinstance(query, str) or not query.strip():
        raise HTTPException(status_code=400, detail="参数缺失：需要 query")
    query = query.strip()

    title = payload.get("title")
    if title is not None and not isinstance(title, str):
        raise HTTPException(status_code=400, detail="title 必须是字符串")
    if "drawCount" in payload:
        _validate_draw_count(payload["drawCount"])
    if "fieldConfig" in payload:
        _validate_field_config(payload["fieldConfig"])

    try:
        notes = get_anki_gateway().search_notes(query)
    except AnkiGatewayError as e:
        raise _raise_for_search_error(e) from e
    if not notes:
        raise HTTPException(
            status_code=400, detail=f"搜索串无匹配卡片：{query}"
        )

    store = get_store()
    existing = _find_search_material(store, query)
    material = existing or {
        "id": uuid.uuid4().hex[:12],
        "source": _SEARCH_SOURCE,
        "query": query,
        "tags": [],
        "visible": True,
    }
    material["title"] = (
        payload.get("title") or (existing["title"] if existing else query)
    )
    if "drawCount" in payload:
        material["drawCount"] = payload["drawCount"]
    elif not existing:
        material["drawCount"] = _DEFAULT_DRAW_COUNT
    if "fieldConfig" in payload:
        material["fieldConfig"] = payload["fieldConfig"]
    elif not existing:
        material["fieldConfig"] = {}
    store.save(material)
    return material


@router.get("/search-materials")
def list_search_materials(includeHidden: bool = False):
    """Search materials; hidden ones need includeHidden (same as materials)."""
    materials = [
        m
        for m in get_store().list_all()
        if m.get("source") == _SEARCH_SOURCE
    ]
    if not includeHidden:
        materials = [m for m in materials if m.get("visible") is not False]
    return materials


@router.get("/search-materials/preview")
def preview_search(query: str = Query(...)):
    """Live preview of a query: match count + samples + heuristic pre-fill.

    Preview is exploratory — 0 matches is a valid answer (the save-time
    rejection happens in POST). ``suggestedFieldConfig`` is ``_suggest_fields``
    output — the admin UI pre-fills the field-config form from it.
    """
    _require_synced()

    q = query.strip()
    if not q:
        raise HTTPException(status_code=400, detail="参数缺失：需要 query")

    try:
        notes = get_anki_gateway().search_notes(q)
    except AnkiGatewayError as e:
        raise _raise_for_search_error(e) from e

    samples = [
        {
            "modelName": note.get("modelName", ""),
            "fields": {
                name: anki_converter._clean_field(text)[0]
                for name, text in (note.get("fields") or {}).items()
            },
        }
        for note in notes[:3]
    ]

    # One suggestion entry per model in the match set. fieldNames come
    # from the note dicts — the gateway builds ``fields`` from
    # ``note.items()``, which preserves the model's schema order.
    suggested = []
    seen_models: set = set()
    for note in notes:
        model_name = note.get("modelName", "")
        if model_name in seen_models:
            continue
        seen_models.add(model_name)
        pseudo_model = {
            "modelName": model_name,
            "fieldNames": list((note.get("fields") or {}).keys()),
        }
        suggested.append(_suggest_fields(pseudo_model, notes))

    return {
        "matchCount": len(notes),
        "samples": samples,
        "suggestedFieldConfig": suggested,
    }


@router.put("/search-materials/{material_id}")
def update_search_material(material_id: str, payload: dict):
    """Update attributes of one search material (partial merge by id)."""
    store = get_store()
    material = _get_search_material(store, material_id)

    # Validate everything before mutating — store.get() returns the live
    # stored dict, and a half-applied update must never survive a 400.
    updates: dict = {}
    if "title" in payload:
        title = payload["title"]
        if not isinstance(title, str) or not title.strip():
            raise HTTPException(status_code=400, detail="title 不能为空")
        updates["title"] = title.strip()
    if "drawCount" in payload:
        updates["drawCount"] = _validate_draw_count(payload["drawCount"])
    if "fieldConfig" in payload:
        updates["fieldConfig"] = _validate_field_config(payload["fieldConfig"])
    if "visible" in payload:
        visible = payload["visible"]
        if not isinstance(visible, bool):
            raise HTTPException(status_code=400, detail="visible 必须是布尔值")
        updates["visible"] = visible

    material.update(updates)
    store.save(material)
    return material


@router.delete("/search-materials/{material_id}", status_code=204)
def delete_search_material(material_id: str):
    store = get_store()
    _get_search_material(store, material_id)
    store.delete(material_id)


# ── Play a search material (ADR 0004: evaluate live, no progress) ──

# Injectable RNG for the per-session draw: tests seed it via
# ``_rng.seed(...)`` for deterministic sessions; unseeded it draws from
# the OS entropy pool.
_rng = random.Random()

# Stale-while-revalidate: a collection copy older than this triggers a
# background incremental sync when the child opens a dynamic material;
# typing is served from the stale copy without waiting (task 05).
_SWR_STALE_SECONDS = 3600


def _collection_mtime() -> float | None:
    """mtime of the resident collection copy; None when unknowable.

    Only the real gateway keeps an on-disk copy — fakes (tests) have no
    ``collection_path``, and an unreadable/missing path is also None:
    SWR silently skips instead of blocking typing. Module-level so tests
    can monkeypatch the probe.
    """
    try:
        path = getattr(get_anki_gateway(), "collection_path", None)
        if path is None:
            return None
        return path.stat().st_mtime
    except OSError:
        return None


def _require_readable_collection() -> None:
    """Session gate: sync flag OR resident disk copy proves readability.

    Process-local ``_sync_succeeded`` is lost on every restart, but the
    persistent copy survives it — reads (and SWR) must keep working
    (PRD US-13/14; the real gateway reopens the copy lazily for reads).
    Either signal is enough: the flag (this process really synced —
    also the fakes' only signal, they have no disk copy), or the copy
    itself (mtime probe). Neither → 409, same as before.

    Admin endpoints keep ``_require_synced``: saving/previewing means
    the parent has live AnkiWeb access, which a stale disk copy does
    not prove.
    """
    if _collection_mtime() is None and not _sync_succeeded:
        raise HTTPException(status_code=409, detail="尚未同步，请先点击“立即同步”")


def _maybe_swr_revalidate() -> None:
    """Kick off a background sync when the collection copy is stale.

    Called by the session endpoint before serving (stale) segments. The
    response never waits for the thread; the child UI watches
    /sync/status during dynamic sessions and toasts once on the
    syncing→success transition. A sync already running (manual or a
    previous SWR) is never duplicated; missing credentials or an
    unreadable mtime silently skip the whole thing.
    """
    if _sync_state["state"] == "syncing":
        return
    mtime = _collection_mtime()
    if mtime is None or (time.time() - mtime) <= _SWR_STALE_SECONDS:
        return
    anki_cfg = load_config().get("anki", {})
    username = anki_cfg.get("username", "")
    password = anki_cfg.get("password", "")
    if not username or not password:
        return
    _start_background_sync(username, password)


@router.get("/search-materials/{material_id}/session")
def get_search_session(material_id: str):
    """Evaluate the query live and return one practice session.

    Every open re-runs the stored query against the resident collection
    copy, draws up to ``drawCount`` notes (fewer when the hit set is
    smaller, empty when it is gone) and converts them fresh — segments
    are never stored, so the hit set is never snapshotted. ``segments:
    []`` is the empty state the child UI renders. Restart-safe: the gate
    accepts either the process-local sync flag or the on-disk copy
    (which survives restarts).
    """
    store = get_store()
    material = _get_search_material(store, material_id)
    _require_readable_collection()
    _maybe_swr_revalidate()
    try:
        notes = get_anki_gateway().search_notes(material["query"])
    except AnkiGatewayError as e:
        raise _raise_for_search_error(e) from e

    draw_count = material.get("drawCount", _DEFAULT_DRAW_COUNT)
    drawn = _rng.sample(notes, min(draw_count, len(notes)))
    segments = anki_converter.convert_notes(
        drawn, material.get("fieldConfig") or {}
    )
    return {
        "materialId": material["id"],
        "title": material["title"],
        "segments": segments,
    }


@router.post("/search-materials/{material_id}/award")
def award_search_session(material_id: str, payload: dict):
    """Award XP + time for one finished dynamic session.

    Dynamic materials have no progress baseline (ADR 0004: type and
    throw away), so the payload is the *full* session's results — every
    correctChars is newly earned; no per-segment dedup applies and no
    progress record is written. All-wrong sessions award 0 XP, not an
    error.
    """
    _get_search_material(get_store(), material_id)

    results = payload.get("segmentResults")
    if results is None:
        results = []
    if not isinstance(results, list):
        raise HTTPException(
            status_code=400, detail="segmentResults 必须是数组"
        )
    try:
        validated = [SegmentResultModel.model_validate(r) for r in results]
    except ValidationError as e:
        raise HTTPException(
            status_code=422,
            detail="segmentResults 字段缺失或类型错误",
        ) from e

    # Dynamic sessions have no progress baseline (ADR 0004): every result
    # is newly earned — no dedup. Shape + payout rule live in app.payout.
    total_xp, seconds = award(validated)
    if total_xp > 0:
        get_stats_store().add_xp(total_xp)
    if seconds > 0:
        get_stats_store().add_time(seconds)
    return {"xpAwarded": total_xp, "timeSeconds": seconds}
