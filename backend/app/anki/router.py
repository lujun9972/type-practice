"""Anki sync / decks API — protected admin endpoints.

Sync runs in a background thread; clients poll ``GET /api/anki/sync/status``.
Only the collection is synced — never media.
"""
from __future__ import annotations

import re
import threading
import uuid

from fastapi import APIRouter, HTTPException, Query

from app.anki import converter as anki_converter
from app.anki.gateway import AnkiGatewayError
from app.deps import (
    get_anki_gateway,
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
