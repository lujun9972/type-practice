"""Anki sync / decks API — protected admin endpoints.

Sync runs in a background thread; clients poll ``GET /api/anki/sync/status``.
Only the collection is synced — never media.
"""
from __future__ import annotations

import random
import re
import threading
import time
import uuid

from fastapi import APIRouter, HTTPException, Query

from app.anki import converter as anki_converter
from app.anki.gateway import AnkiGatewayError
from app.deps import (
    get_anki_gateway,
    get_stats_store,
    get_store,
    load_config,
    load_progress,
    save_progress_data,
)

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


# ── Import (deck → Anki Material) ─────────────────────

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


@router.get("/decks/import-preview")
def import_preview(deck: str = Query(...)):
    _require_synced()
    try:
        models = get_anki_gateway().get_model_fields(deck)
        notes = get_anki_gateway().get_notes(deck)
    except AnkiGatewayError as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"models": [_suggest_fields(m, notes) for m in models]}


@router.post("/decks/import")
def import_deck(payload: dict):
    _require_synced()

    deck_name = payload.get("deckName")
    field_config = payload.get("fieldConfig")
    if not deck_name or not field_config:
        raise HTTPException(
            status_code=400, detail="参数缺失：需要 deckName 和 fieldConfig"
        )

    normalized_config: dict = {}
    for model_name, cfg in field_config.items():
        if not isinstance(cfg, dict) or not cfg.get("typingField"):
            raise HTTPException(
                status_code=400,
                detail=f"参数缺失：{model_name} 缺少 typingField",
            )
        normalized_config[model_name] = {
            "typingField": cfg["typingField"],
            "captionField": cfg.get("captionField") or None,
        }

    gateway = get_anki_gateway()
    try:
        deck = next(
            (d for d in gateway.list_decks() if d["name"] == deck_name), None
        )
        if deck is None:
            raise HTTPException(status_code=400, detail=f"牌组不存在：{deck_name}")
        deck_id = deck["deckId"]
        notes = gateway.get_notes(deck_name)
    except AnkiGatewayError as e:
        raise HTTPException(status_code=500, detail=str(e))

    segments = anki_converter.convert_notes(notes, normalized_config)
    if not segments:
        raise HTTPException(
            status_code=400,
            detail="没有可导入的卡片：所选打字字段内容全部为空，请检查字段配置",
        )

    store = get_store()
    # deckId is the stable identity: re-import updates in place instead
    # of creating a second material for the same deck.
    existing = next(
        (
            m
            for m in store.list_all()
            if m.get("source") == "anki" and m.get("deckId") == deck_id
        ),
        None,
    )
    material_id = existing["id"] if existing else uuid.uuid4().hex[:12]

    material = {
        "id": material_id,
        "title": deck_name,
        "tags": [],
        "source": "anki",
        "deckId": deck_id,
        "fieldConfig": normalized_config,
        "segments": segments,
    }
    store.save(material)

    # Manual re-import may change field config → content is regenerated
    # wholesale; old typing progress would point at stale segments.
    # AK-06's sync diff is the precision-preserving path; here we clear.
    if existing:
        progress = load_progress()
        if material_id in progress:
            del progress[material_id]
            save_progress_data(progress)

    return material


# ── Resync (AK-06: minimal diff against note identity) ──


def _group_by_note(segments: list[dict]) -> tuple[dict, list]:
    """Group segments by ``noteId`` preserving order.

    Returns ({noteId: {"fingerprint", "indices", "segments"}}, [noteId...])
    where ``indices`` are positions in the input list.
    """
    grouped: dict = {}
    order: list = []
    for idx, seg in enumerate(segments):
        nid = seg.get("noteId")
        if nid not in grouped:
            grouped[nid] = {
                "fingerprint": seg.get("fingerprint"),
                "indices": [],
                "segments": [],
            }
            order.append(nid)
        grouped[nid]["indices"].append(idx)
        grouped[nid]["segments"].append(seg)
    return grouped, order


def _resync_material(material: dict, notes: list[dict], progress: dict) -> dict | None:
    """Diff-update one anki material in place.

    New sequence follows the gateway's note order. Per noteId:
    new → append; fingerprint unchanged → reuse old segments;
    fingerprint changed → replace with new segments. Missing → removed.

    Progress (if any) is rewritten through the old→new index remap so
    untouched cards keep every result. Returns per-deck counts, or None
    when nothing changed (material and progress left untouched).
    """
    old_grouped, old_order = _group_by_note(material.get("segments", []))
    new_segments = anki_converter.convert_notes(notes, material.get("fieldConfig") or {})
    new_grouped, new_order = _group_by_note(new_segments)

    # old segment index → noteId, for XP anti-refarm bookkeeping below.
    note_of_old = {
        old_idx: nid
        for nid, g in old_grouped.items()
        for old_idx in g["indices"]
    }

    idx_map: dict[int, int] = {}
    built: list[dict] = []
    added = changed = removed = 0
    changed_note_ids: list = []

    for nid in new_order:
        ng = new_grouped[nid]
        og = old_grouped.get(nid)
        if og is None:
            built.extend(ng["segments"])
            added += 1
        elif og["fingerprint"] == ng["fingerprint"]:
            start = len(built)
            built.extend(og["segments"])
            for offset, old_idx in enumerate(og["indices"]):
                idx_map[old_idx] = start + offset
        else:
            built.extend(ng["segments"])
            changed += 1
            changed_note_ids.append(nid)
    removed = sum(1 for nid in old_order if nid not in new_grouped)

    if added == 0 and changed == 0 and removed == 0:
        return None

    material["segments"] = built

    prog = progress.get(material["id"])
    if prog is not None:
        old_results = prog.get("segmentResults", [])
        # XP anti-refarm (AK-06): a changed card whose old segments were
        # already typed keeps its old fingerprint consumed, and its new
        # content is consumed too — retyping after the diff reset must not
        # re-award XP for the same card.
        typed_changed = {
            note_of_old[r.get("index")]
            for r in old_results
            if note_of_old.get(r.get("index")) in changed_note_ids
        }
        awarded: list = list(prog.get("awardedFingerprints", []))
        for nid in typed_changed:
            awarded.append(old_grouped[nid]["fingerprint"])
            ng = new_grouped.get(nid)
            if ng is not None:
                awarded.append(ng["fingerprint"])
        if awarded:
            prog["awardedFingerprints"] = list(dict.fromkeys(awarded))

        new_results = sorted(
            (
                {**r, "index": idx_map[r["index"]]}
                for r in old_results
                if r.get("index") in idx_map
            ),
            key=lambda r: r["index"],
        )
        new_completed = sorted(
            {
                idx_map[i]
                for i in prog.get("completedSegments", [])
                if i in idx_map
            }
        )
        total = len(built)
        old_cur = prog.get("currentSegmentIndex", 0)
        if old_cur in idx_map:
            new_cur = idx_map[old_cur]
        else:
            # Old cursor pointed into a replaced/removed card — continue at
            # the first not-yet-completed segment.
            done = set(new_completed)
            new_cur = next((i for i in range(total) if i not in done), total)
        prog["segmentResults"] = new_results
        prog["completedSegments"] = new_completed
        prog["currentSegmentIndex"] = new_cur
        prog["isComplete"] = total > 0 and len(new_completed) == total

    return {"added": added, "changed": changed, "removed": removed}


@router.post("/resync")
def resync():
    """Minimal-diff re-sync of every imported anki material (incl. hidden)."""
    _require_synced()
    gateway = get_anki_gateway()
    store = get_store()
    progress = load_progress()
    summary = {"updated": [], "added": 0, "changed": 0, "removed": 0, "skipped": []}

    for material in store.list_all():
        if material.get("source") != "anki":
            continue
        deck_name = material.get("title", "")
        try:
            notes = gateway.get_notes(deck_name)
        except AnkiGatewayError:
            # Deck vanished upstream — keep the material as-is; removal is
            # the parent's explicit call (uncheck/delete), not a sync side
            # effect. Surface it in the summary.
            summary["skipped"].append(deck_name)
            continue
        counts = _resync_material(material, notes, progress)
        if counts is None:
            continue
        # Only segments/content change here; visible/fieldConfig etc. are
        # preserved (AK-07 compatibility).
        store.save(material)
        summary["updated"].append(deck_name)
        summary["added"] += counts["added"]
        summary["changed"] += counts["changed"]
        summary["removed"] += counts["removed"]

    save_progress_data(progress)
    return summary


# ── Deck visibility (AK-07: hide from child, keep progress) ──


@router.post("/decks/select")
def select_deck(payload: dict):
    deck_name = payload.get("deckName")
    selected = payload.get("selected")
    if not deck_name or not isinstance(selected, bool):
        raise HTTPException(
            status_code=400, detail="参数缺失：需要 deckName 和 selected"
        )
    store = get_store()
    material = next(
        (
            m
            for m in store.list_all()
            if m.get("source") == "anki" and m.get("title") == deck_name
        ),
        None,
    )
    if material is None:
        raise HTTPException(
            status_code=404, detail=f"牌组尚未导入：{deck_name}"
        )
    material["visible"] = selected
    store.save(material)
    return material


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
    rejection happens in POST). ``suggestedFieldConfig`` reuses AK-05's
    ``_suggest_fields`` output shape so the admin UI can pre-fill the
    same field-config form as deck import.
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
    []`` is the empty state the child UI renders.
    """
    store = get_store()
    material = _get_search_material(store, material_id)
    _require_synced()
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

    total_xp = 0
    total_ms = 0
    for result in results:
        total_xp += result.get("correctChars", 0)
        total_ms += result.get("timeMs", 0)

    if total_xp > 0:
        get_stats_store().add_xp(total_xp)
    if total_ms > 0:
        get_stats_store().add_time(total_ms // 1000)
    return {"xpAwarded": max(total_xp, 0), "timeSeconds": max(total_ms // 1000, 0)}
