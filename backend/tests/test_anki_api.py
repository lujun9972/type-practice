"""Integration tests for Anki sync / decks API.

All tests run against an in-memory FakeAnkiGateway — the real gateway
(anki library / AnkiWeb) is never touched.
"""
import sys
import time
import types
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import (
    app,
    _set_store,
    _set_config_path,
    _set_progress_path,
    _set_stats_store,
    _clear_tokens,
)
from app.anki import router as anki_router
from app.anki.gateway import AnkiGateway, AnkiGatewayError
from app.anki.router import _reset_sync_state, _rng
from app.deps import set_anki_gateway
from app.stats import StatsStore
from app.store import MaterialStore

client = TestClient(app)

FAKE_DECKS = [
    {"deckId": 1, "name": "默认", "cardCount": 3},
    {"deckId": 2, "name": "默认::子牌组", "cardCount": 5},
    {"deckId": 3, "name": "英语", "cardCount": 12},
]

FAKE_MODEL_FIELDS = [
    {"modelName": "中文句子", "fieldNames": ["题目", "句子", "拼音注音"]},
    {"modelName": "单词卡", "fieldNames": ["Front", "Back"]},
]

# ruby + cloze + HTML mixed in; noteIds ascending = Anki add order.
FAKE_NOTES = [
    {
        "noteId": 101,
        "modelName": "中文句子",
        "fields": {
            "题目": "第三课",
            "句子": "今天<ruby>天气<rt>tiān qì</rt></ruby>很好。{{c1::很好}}",
            "拼音注音": "[sound:a.mp3]",
        },
        "tags": [],
    },
    {
        "noteId": 102,
        "modelName": "中文句子",
        "fields": {"题目": "", "句子": "短句。", "拼音注音": ""},
        "tags": [],
    },
    {
        "noteId": 103,
        "modelName": "单词卡",
        "fields": {"Front": "apple", "Back": "<b>苹果</b>"},
        "tags": [],
    },
]


class FakeAnkiGateway(AnkiGateway):
    """In-memory gateway; sync behaviour is scriptable per test.

    ``note_decks`` maps noteId -> owning deck name (for ``deck:`` search
    matching); ``new_note_ids`` is the set of noteIds counted as new (for
    ``is:new``).
    """

    def __init__(self, decks=None, model_fields=None, notes=None, delay=0.0, error=None,
                 note_decks=None, new_note_ids=None):
        self.decks = decks if decks is not None else FAKE_DECKS
        self.model_fields = model_fields if model_fields is not None else FAKE_MODEL_FIELDS
        self.notes = notes if notes is not None else FAKE_NOTES
        self.note_decks = note_decks if note_decks is not None else {}
        self.new_note_ids = new_note_ids if new_note_ids is not None else set()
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

    def _require_synced(self) -> None:
        if not self.synced:
            raise AnkiGatewayError("not synced")

    def list_decks(self) -> list[dict]:
        self._require_synced()
        return self.decks

    def get_model_fields(self, deck_name: str) -> list[dict]:
        self._require_synced()
        return self.model_fields

    def get_notes(self, deck_name: str) -> list[dict]:
        self._require_synced()
        return self.notes

    def search_notes(self, query: str) -> list[dict]:
        """Simplified Anki search: ``deck:X`` (subtree), ``tag:y``,
        ``is:new`` — tokens AND-combine, results sorted by noteId.

        Any other token raises AnkiGatewayError carrying the real gateway's
        invalid-query marker ("搜索串无效"): the fake only models the
        syntax subset the tests use (the real gateway accepts the full
        AnkiWeb grammar and rejects invalid queries the same way).
        """
        self._require_synced()
        notes = list(self.notes)
        for token in query.split():
            matcher = self._token_matcher(token)
            notes = [n for n in notes if matcher(n)]
        return sorted(notes, key=lambda n: n["noteId"])

    def _token_matcher(self, token: str):
        if token.startswith("deck:"):
            wanted = token[len("deck:"):]
            return lambda n: self._deck_of(n) == wanted or self._deck_of(n).startswith(wanted + "::")
        if token.startswith("tag:"):
            wanted = token[len("tag:"):]
            return lambda n: wanted in n.get("tags", [])
        if token == "is:new":
            return lambda n: n["noteId"] in self.new_note_ids
        raise AnkiGatewayError(f"搜索串无效：fake gateway 不支持的搜索语法：{token}")

    def _deck_of(self, note: dict) -> str:
        return self.note_decks.get(note["noteId"], "")


@pytest.fixture(autouse=True)
def _anki_env(tmp_path):
    _set_store(MaterialStore(tmp_path / "materials.json"))
    _set_config_path(tmp_path / "config.json")
    _set_progress_path(tmp_path / "progress.json")
    _set_stats_store(StatsStore(tmp_path / "stats.json"))
    _clear_tokens()
    _reset_sync_state()
    _rng.seed()  # OS 熵重新播种：一个测试的 seed 不得泄漏到下一个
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


def _synced_gateway(**kwargs) -> FakeAnkiGateway:
    gateway = FakeAnkiGateway(**kwargs)
    set_anki_gateway(gateway)
    _save_anki_credentials()
    client.post("/api/anki/sync", headers=_auth_header())
    _wait_for_state()
    return gateway


class TestImportPreview:
    """GET /api/anki/decks/import-preview"""

    def test_preview_without_token_returns_401(self):
        _setup_admin_password()
        resp = client.get("/api/anki/decks/import-preview?deck=默认")
        assert resp.status_code == 401

    def test_preview_before_sync_returns_409(self):
        _setup_admin_password()
        resp = client.get("/api/anki/decks/import-preview?deck=默认", headers=_auth_header())
        assert resp.status_code == 409
        assert "同步" in resp.json()["detail"]

    def test_preview_returns_models_with_heuristic_defaults(self):
        _synced_gateway()

        resp = client.get(
            "/api/anki/decks/import-preview?deck=默认", headers=_auth_header()
        )
        assert resp.status_code == 200
        models = resp.json()["models"]
        by_name = {m["modelName"]: m for m in models}

        # 中文句子: "句子" cleans longest (ruby/cloze/sound stripped);
        # "题目" matches the caption keyword 题.
        assert by_name["中文句子"]["fieldNames"] == ["题目", "句子", "拼音注音"]
        assert by_name["中文句子"]["suggestedTypingField"] == "句子"
        assert by_name["中文句子"]["suggestedCaptionField"] == "题目"

        # 单词卡: no caption-ish field name → None; typing = longest field.
        assert by_name["单词卡"]["suggestedTypingField"] == "Front"
        assert by_name["单词卡"]["suggestedCaptionField"] is None

    def test_preview_tie_goes_to_earliest_field(self):
        # All fields clean to the same length → first field wins.
        notes = [
            {"noteId": 1, "modelName": "M", "fields": {"甲": "同样", "乙": "同样"}, "tags": []}
        ]
        _synced_gateway(
            model_fields=[{"modelName": "M", "fieldNames": ["甲", "乙"]}],
            notes=notes,
        )
        resp = client.get(
            "/api/anki/decks/import-preview?deck=默认", headers=_auth_header()
        )
        models = resp.json()["models"]
        assert models[0]["suggestedTypingField"] == "甲"


class TestImportDeck:
    """POST /api/anki/decks/import"""

    FIELD_CONFIG = {
        "中文句子": {"typingField": "句子", "captionField": "题目"},
        "单词卡": {"typingField": "Front", "captionField": None},
    }

    def test_import_without_token_returns_401(self):
        _setup_admin_password()
        resp = client.post(
            "/api/anki/decks/import",
            json={"deckName": "默认", "fieldConfig": self.FIELD_CONFIG},
        )
        assert resp.status_code == 401

    def test_import_before_sync_returns_409(self):
        _setup_admin_password()
        resp = client.post(
            "/api/anki/decks/import",
            json={"deckName": "默认", "fieldConfig": self.FIELD_CONFIG},
            headers=_auth_header(),
        )
        assert resp.status_code == 409

    def test_import_missing_params_returns_400(self):
        _synced_gateway()
        for payload in (
            {"deckName": "默认"},
            {"fieldConfig": self.FIELD_CONFIG},
            {"deckName": "", "fieldConfig": self.FIELD_CONFIG},
            {"deckName": "默认", "fieldConfig": {}},
            {"deckName": "默认", "fieldConfig": {"中文句子": {"captionField": "题目"}}},
        ):
            resp = client.post(
                "/api/anki/decks/import", json=payload, headers=_auth_header()
            )
            assert resp.status_code == 400, payload

    def test_import_creates_material_with_clean_segments(self):
        _synced_gateway()

        resp = client.post(
            "/api/anki/decks/import",
            json={"deckName": "默认", "fieldConfig": self.FIELD_CONFIG},
            headers=_auth_header(),
        )
        assert resp.status_code == 200
        material = resp.json()

        assert material["title"] == "默认"
        assert material["source"] == "anki"
        assert material["deckId"] == 1
        assert material["fieldConfig"] == self.FIELD_CONFIG
        assert "content" not in material

        segments = material["segments"]
        assert len(segments) > 0

        # No HTML / cloze / sound residue anywhere.
        joined = " ".join(s["content"] for s in segments)
        assert "<" not in joined
        assert "{{c" not in joined
        assert "[sound:" not in joined

        # ruby pinyin mapping survived on the 天气 segment.
        weather_segs = [s for s in segments if "天气" in s["content"]]
        assert weather_segs, "天气 segment should exist"
        assert weather_segs[0]["pinyinMap"]["天"] == "tiān qì"
        assert weather_segs[0]["pinyinMap"]["气"] == "tiān qì"

        # caption / noteId / fingerprint present.
        note101 = [s for s in segments if s["noteId"] == 101]
        assert all(s["caption"] == "第三课" for s in note101)
        assert all(len(s["fingerprint"]) == 64 for s in note101)
        note103 = [s for s in segments if s["noteId"] == 103]
        assert all("caption" not in s for s in note103)

        # Order: noteId ascending (Anki add order), subtree flattened.
        note_ids = [s["noteId"] for s in segments]
        assert note_ids == sorted(note_ids)
        assert set(note_ids) == {101, 102, 103}

        # Material is visible in the library.
        materials = client.get("/api/materials").json()
        assert [m["id"] for m in materials] == [material["id"]]
        fetched = client.get(f"/api/materials/{material['id']}").json()
        assert fetched["title"] == "默认"

    def test_import_all_empty_typing_fields_returns_400(self):
        notes = [
            {"noteId": 1, "modelName": "M", "fields": {"句子": "<img src=x.jpg>"}, "tags": []}
        ]
        _synced_gateway(
            model_fields=[{"modelName": "M", "fieldNames": ["句子"]}],
            notes=notes,
        )
        resp = client.post(
            "/api/anki/decks/import",
            json={"deckName": "默认", "fieldConfig": {"M": {"typingField": "句子"}}},
            headers=_auth_header(),
        )
        assert resp.status_code == 400
        assert "空" in resp.json()["detail"] or "检查" in resp.json()["detail"]
        assert client.get("/api/materials").json() == []

    def test_import_unknown_deck_returns_400(self):
        _synced_gateway()
        resp = client.post(
            "/api/anki/decks/import",
            json={"deckName": "不存在", "fieldConfig": self.FIELD_CONFIG},
            headers=_auth_header(),
        )
        assert resp.status_code == 400


class TestRepeatImportAndXp:
    """Re-import semantics (deckId identity) + XP/Daily Goal chain."""

    FIELD_CONFIG = {
        "中文句子": {"typingField": "句子", "captionField": "题目"},
    }

    def _import(self):
        resp = client.post(
            "/api/anki/decks/import",
            json={"deckName": "默认", "fieldConfig": self.FIELD_CONFIG},
            headers=_auth_header(),
        )
        assert resp.status_code == 200
        return resp.json()

    def test_reimport_updates_in_place_and_clears_progress(self):
        gateway = _synced_gateway()
        first = self._import()

        # Child finishes part of the material → XP awarded.
        segment = first["segments"][0]
        progress_body = {
            "materialId": first["id"],
            "currentSegmentIndex": 1,
            "completedSegments": [0],
            "segmentResults": [
                {"index": 0, "accuracy": 1.0, "timeMs": 5000,
                 "correctChars": len(segment["content"])},
            ],
            "isComplete": False,
        }
        put = client.put(
            f"/api/progress/{first['id']}", json=progress_body, headers=_auth_header()
        )
        assert put.status_code == 200
        stats_after_play = client.get("/api/stats").json()
        assert stats_after_play["totalXp"] == len(segment["content"])

        # Upstream content shrank (only one note left) → re-import picks it up.
        gateway.notes = [FAKE_NOTES[0]]

        second = self._import()

        # Same stable identity: one material, same id.
        materials = client.get("/api/materials").json()
        assert [m["id"] for m in materials] == [first["id"]]
        assert second["id"] == first["id"]
        assert second["deckId"] == first["deckId"]
        assert len(second["segments"]) < len(first["segments"])

        # Old progress was cleared.
        get = client.get(f"/api/progress/{first['id']}", headers=_auth_header())
        assert get.status_code == 404

        # Earned XP is not revoked by the clear.
        assert client.get("/api/stats").json()["totalXp"] == len(segment["content"])

    def test_xp_and_daily_goal_via_progress_chain(self):
        _synced_gateway()
        material = self._import()
        material_id = material["id"]

        client.post("/api/stats/daily-goal", json={"difficulty": "easy"})

        # Type the first two segments.
        results = [
            {"index": i, "accuracy": 1.0, "timeMs": 3000,
             "correctChars": len(material["segments"][i]["content"])}
            for i in (0, 1)
        ]
        put = client.put(
            f"/api/progress/{material_id}",
            json={
                "materialId": material_id,
                "currentSegmentIndex": 2,
                "completedSegments": [0, 1],
                "segmentResults": results,
                "isComplete": False,
            },
            headers=_auth_header(),
        )
        assert put.status_code == 200

        expected_xp = sum(r["correctChars"] for r in results)
        stats = client.get("/api/stats").json()
        assert stats["totalXp"] == expected_xp
        assert stats["todayEarned"] == expected_xp
        assert stats["todayTarget"] == 80  # easy preset


# ── AK-06: minimal-diff resync ─────────────────────────

RESYNC_CONFIG = {"M": {"typingField": "句子", "captionField": None}}


def _notes_3_cards() -> list[dict]:
    """Three notes, each converting to exactly 2 segments (6 total)."""
    return [
        {"noteId": 1, "modelName": "M", "fields": {"句子": "一甲。一乙。"}, "tags": []},
        {"noteId": 2, "modelName": "M", "fields": {"句子": "二甲。二乙。"}, "tags": []},
        {"noteId": 3, "modelName": "M", "fields": {"句子": "三甲。三乙。"}, "tags": []},
    ]


def _import_resync_deck(notes):
    _synced_gateway(
        model_fields=[{"modelName": "M", "fieldNames": ["句子"]}],
        notes=notes,
    )
    resp = client.post(
        "/api/anki/decks/import",
        json={"deckName": "默认", "fieldConfig": RESYNC_CONFIG},
        headers=_auth_header(),
    )
    assert resp.status_code == 200
    return resp.json()


def _put_progress(material_id, indices, segments):
    results = [
        {"index": i, "accuracy": 1.0, "timeMs": 1000,
         "correctChars": len(segments[i]["content"])}
        for i in indices
    ]
    body = {
        "materialId": material_id,
        "currentSegmentIndex": (max(indices) + 1) if indices else 0,
        "completedSegments": list(indices),
        "segmentResults": results,
        "isComplete": False,
    }
    put = client.put(f"/api/progress/{material_id}", json=body, headers=_auth_header())
    assert put.status_code == 200
    return put.json()


def _resync():
    resp = client.post("/api/anki/resync", headers=_auth_header())
    assert resp.status_code == 200
    return resp.json()


class TestResync:
    """POST /api/anki/resync — minimal diff by note identity."""

    def test_resync_without_token_returns_401(self):
        _setup_admin_password()
        assert client.post("/api/anki/resync").status_code == 401

    def test_resync_before_sync_returns_409(self):
        _setup_admin_password()
        resp = client.post("/api/anki/resync", headers=_auth_header())
        assert resp.status_code == 409
        assert "同步" in resp.json()["detail"]

    def test_unchanged_material_and_progress_are_untouched(self):
        material = _import_resync_deck(_notes_3_cards())
        _put_progress(material["id"], [0, 1], material["segments"])

        material_before = client.get(
            f"/api/materials/{material['id']}"
        ).json()
        progress_before = client.get(
            f"/api/progress/{material['id']}", headers=_auth_header()
        ).json()

        summary = _resync()
        assert summary["updated"] == []
        assert summary["added"] == 0

        assert client.get(f"/api/materials/{material['id']}").json() == material_before
        assert (
            client.get(f"/api/progress/{material['id']}", headers=_auth_header()).json()
            == progress_before
        )

    def test_added_note_appends_segments_and_keeps_progress(self):
        material = _import_resync_deck(_notes_3_cards()[:2])
        _put_progress(material["id"], [0, 1], material["segments"])
        old_len = len(material["segments"])

        # Parent adds a third card (mutate the gateway fixture in place).
        from app.deps import get_anki_gateway
        get_anki_gateway().notes = _notes_3_cards()

        summary = _resync()
        assert summary["updated"] == ["默认"]
        assert summary["added"] == 1
        assert summary["changed"] == 0
        assert summary["removed"] == 0

        updated = client.get(f"/api/materials/{material['id']}").json()
        assert len(updated["segments"]) == old_len + 2
        # New note's segments appended at the end.
        assert [s["noteId"] for s in updated["segments"]][-2:] == [3, 3]

        # Every old result preserved with its original index.
        prog = client.get(
            f"/api/progress/{material['id']}", headers=_auth_header()
        ).json()
        assert prog["completedSegments"] == [0, 1]
        assert [r["index"] for r in prog["segmentResults"]] == [0, 1]

    def test_changed_middle_note_replaces_and_shifts_later_progress(self):
        material = _import_resync_deck(_notes_3_cards())
        segs = material["segments"]
        # Type card 1 (idx 0-1), first segment of card 2 (idx 2), card 3 (idx 4-5).
        _put_progress(material["id"], [0, 1, 2, 4, 5], segs)

        notes = _notes_3_cards()
        # Card 2 grows from 2 to 3 segments.
        notes[1]["fields"]["句子"] = "二甲。二乙。二丙。"
        from app.deps import get_anki_gateway
        get_anki_gateway().notes = notes

        summary = _resync()
        assert summary["changed"] == 1

        updated = client.get(f"/api/materials/{material['id']}").json()
        new_segs = updated["segments"]
        assert len(new_segs) == 7  # 2 + 3 + 2
        assert [s["noteId"] for s in new_segs] == [1, 1, 2, 2, 2, 3, 3]
        assert "二丙" in new_segs[4]["content"]

        prog = client.get(
            f"/api/progress/{material['id']}", headers=_auth_header()
        ).json()
        by_index = {r["index"]: r for r in prog["segmentResults"]}
        # Card 1's entries kept verbatim at 0-1.
        assert by_index[0]["accuracy"] == 1.0
        assert by_index[0]["correctChars"] == len("一甲。")
        # Card 2's entry is gone.
        assert 2 not in by_index and 3 not in by_index
        # Card 3's entries shifted from 4-5 to 5-6, values intact.
        assert sorted(by_index) == [0, 1, 5, 6]
        assert by_index[5]["correctChars"] == len("三甲。")
        assert by_index[6]["correctChars"] == len("三乙。")
        assert prog["completedSegments"] == [0, 1, 5, 6]
        # Cursor pointed at 3 (replaced card) → continue at first incomplete.
        assert prog["currentSegmentIndex"] == 2

    def test_removed_note_drops_segments_and_keeps_other_progress(self):
        material = _import_resync_deck(_notes_3_cards())
        segs = material["segments"]
        _put_progress(material["id"], [0, 1, 4, 5], segs)

        notes = [n for n in _notes_3_cards() if n["noteId"] != 2]
        from app.deps import get_anki_gateway
        get_anki_gateway().notes = notes

        summary = _resync()
        assert summary["removed"] == 1

        updated = client.get(f"/api/materials/{material['id']}").json()
        assert [s["noteId"] for s in updated["segments"]] == [1, 1, 3, 3]

        prog = client.get(
            f"/api/progress/{material['id']}", headers=_auth_header()
        ).json()
        # Cards 1 and 3 shift up by 2; all results preserved.
        assert sorted(r["index"] for r in prog["segmentResults"]) == [0, 1, 2, 3]
        assert prog["completedSegments"] == [0, 1, 2, 3]

    def test_xp_not_re_farmed_after_resync_reset_but_new_card_awards(self):
        material = _import_resync_deck(_notes_3_cards())
        segs = material["segments"]
        # Type card 1 fully → XP awarded.
        _put_progress(material["id"], [0, 1], segs)
        xp_card1 = sum(len(segs[i]["content"]) for i in (0, 1))
        assert client.get("/api/stats").json()["totalXp"] == xp_card1

        notes = _notes_3_cards()
        # Card 1 content changes → its progress is reset by the diff.
        notes[0]["fields"]["句子"] = "一甲。一乙。一新。"
        from app.deps import get_anki_gateway
        get_anki_gateway().notes = notes

        _resync()
        updated = client.get(f"/api/materials/{material['id']}").json()
        new_segs = updated["segments"]

        # Retype the changed card's NEW content → no second XP.
        _put_progress(material["id"], [0, 1, 2], new_segs)
        assert client.get("/api/stats").json()["totalXp"] == xp_card1

        # Control: type the newly appended card 3 → XP is awarded normally.
        _put_progress(material["id"], [0, 1, 2, 5, 6], new_segs)
        xp_card3 = sum(len(new_segs[i]["content"]) for i in (5, 6))
        assert client.get("/api/stats").json()["totalXp"] == xp_card1 + xp_card3

    def test_per_segment_retype_after_resync_never_re_farms_xp(self):
        """Real PlayPage flow: one PUT per completed segment.

        The awardedFingerprints list written by resync must survive every
        incremental PUT (PlayPage's payload never carries the key, and each
        PUT replaces the stored record wholesale).
        """
        material = _import_resync_deck(_notes_3_cards())
        segs = material["segments"]
        # Type card 1 (segments 0-1), one PUT per segment.
        for i in (0, 1):
            _put_progress(material["id"], [i], segs)
        xp_card1 = sum(len(segs[i]["content"]) for i in (0, 1))
        assert client.get("/api/stats").json()["totalXp"] == xp_card1

        # Card 1 content changes → diff resets its progress.
        notes = _notes_3_cards()
        notes[0]["fields"]["句子"] = "一甲。一乙。一新。"
        from app.deps import get_anki_gateway
        get_anki_gateway().notes = notes
        _resync()

        updated = client.get(f"/api/materials/{material['id']}").json()
        new_segs = updated["segments"]
        assert len(new_segs) == 7

        # Retype the changed card's new content segment by segment —
        # the bug this guards: segment 1 would leak XP if the first PUT
        # dropped awardedFingerprints.
        for i in (0, 1, 2):
            _put_progress(material["id"], [i], new_segs)
        assert client.get("/api/stats").json()["totalXp"] == xp_card1

        # The list survived every incremental PUT.
        prog = client.get(
            f"/api/progress/{material['id']}", headers=_auth_header()
        ).json()
        assert prog["awardedFingerprints"]

        # Control: new appended card 3 (indices 5-6) awards normally,
        # also across per-segment PUTs.
        _put_progress(material["id"], [5], new_segs)
        _put_progress(material["id"], [5, 6], new_segs)
        xp_card3 = sum(len(new_segs[i]["content"]) for i in (5, 6))
        assert client.get("/api/stats").json()["totalXp"] == xp_card1 + xp_card3

    def test_resync_skips_vanished_deck_and_keeps_material(self):
        material = _import_resync_deck(_notes_3_cards())
        _put_progress(material["id"], [0], material["segments"])

        class NoDeckGateway:
            def get_notes(self, deck_name):
                from app.anki.gateway import AnkiGatewayError
                raise AnkiGatewayError("deck gone")

        from app.deps import set_anki_gateway
        set_anki_gateway(NoDeckGateway())

        summary = _resync()
        assert summary["skipped"] == ["默认"]
        assert summary["updated"] == []

        # Material and progress untouched.
        assert client.get(f"/api/materials/{material['id']}").status_code == 200
        prog = client.get(
            f"/api/progress/{material['id']}", headers=_auth_header()
        ).json()
        assert [r["index"] for r in prog["segmentResults"]] == [0]

    def test_resync_covers_multiple_materials_aggregated(self):
        notes = _notes_3_cards()
        _synced_gateway(
            model_fields=[{"modelName": "M", "fieldNames": ["句子"]}],
            notes=notes,
        )
        for deck in ("默认", "英语"):
            resp = client.post(
                "/api/anki/decks/import",
                json={"deckName": deck, "fieldConfig": RESYNC_CONFIG},
                headers=_auth_header(),
            )
            assert resp.status_code == 200
        from app.deps import get_anki_gateway
        get_anki_gateway().notes = _notes_3_cards()[:1]

        summary = _resync()
        assert set(summary["updated"]) == {"默认", "英语"}
        assert summary["removed"] == 4  # 2 notes removed per deck


# ── AK-07: deck select (hide/restore with progress kept) ──


class TestDeckSelect:
    """POST /api/anki/decks/select — visible flag on anki materials."""

    def _import(self):
        return _import_resync_deck(_notes_3_cards())

    def test_select_without_token_returns_401(self):
        _setup_admin_password()
        resp = client.post(
            "/api/anki/decks/select", json={"deckName": "默认", "selected": False}
        )
        assert resp.status_code == 401

    def test_select_unknown_deck_returns_404(self):
        _synced_gateway()
        resp = client.post(
            "/api/anki/decks/select",
            json={"deckName": "没导入", "selected": False},
            headers=_auth_header(),
        )
        assert resp.status_code == 404
        assert "导入" in resp.json()["detail"]

    def test_deselect_hides_from_child_list_but_keeps_progress(self):
        material = self._import()
        _put_progress(material["id"], [0, 1], material["segments"])

        resp = client.post(
            "/api/anki/decks/select",
            json={"deckName": "默认", "selected": False},
            headers=_auth_header(),
        )
        assert resp.status_code == 200
        assert resp.json()["visible"] is False

        # Child view (default): hidden.
        child = client.get("/api/materials").json()
        assert child == []
        # Admin view: present with visible=False.
        admin = client.get("/api/materials?includeHidden=true").json()
        assert [m["id"] for m in admin] == [material["id"]]
        assert admin[0]["visible"] is False
        # Progress survives.
        prog = client.get(
            f"/api/progress/{material['id']}", headers=_auth_header()
        )
        assert prog.status_code == 200
        assert prog.json()["completedSegments"] == [0, 1]

    def test_reselect_restores_visibility_and_progress(self):
        material = self._import()
        _put_progress(material["id"], [0, 1], material["segments"])

        client.post(
            "/api/anki/decks/select",
            json={"deckName": "默认", "selected": False},
            headers=_auth_header(),
        )
        resp = client.post(
            "/api/anki/decks/select",
            json={"deckName": "默认", "selected": True},
            headers=_auth_header(),
        )
        assert resp.status_code == 200
        assert resp.json()["visible"] is True

        child = client.get("/api/materials").json()
        assert [m["id"] for m in child] == [material["id"]]
        prog = client.get(
            f"/api/progress/{material['id']}", headers=_auth_header()
        ).json()
        assert prog["completedSegments"] == [0, 1]

    def test_hidden_material_still_resyncs_and_keeps_progress(self):
        """AK-06/07 compatibility: diff runs on hidden materials too."""
        material = self._import()
        segs = material["segments"]
        # Type card 1 (0-1) and card 3 (4-5).
        _put_progress(material["id"], [0, 1, 4, 5], segs)

        client.post(
            "/api/anki/decks/select",
            json={"deckName": "默认", "selected": False},
            headers=_auth_header(),
        )
        # Deck changes while hidden: card 1 gains a segment.
        notes = _notes_3_cards()
        notes[0]["fields"]["句子"] = "一甲。一乙。一丙。"
        from app.deps import get_anki_gateway
        get_anki_gateway().notes = notes

        summary = _resync()
        assert summary["updated"] == ["默认"]

        # Still hidden for the child, but content updated.
        assert client.get("/api/materials").json() == []
        admin = client.get("/api/materials?includeHidden=true").json()
        assert admin[0]["visible"] is False
        assert [s["noteId"] for s in admin[0]["segments"]] == [1, 1, 1, 2, 2, 3, 3]

        # Changed card 1's progress reset; untouched card 3's entries
        # shifted 4-5 → 5-6 and survive.
        prog = client.get(
            f"/api/progress/{material['id']}", headers=_auth_header()
        ).json()
        assert prog["completedSegments"] == [5, 6]

        # Restore → child sees it again; typing resumes from kept progress.
        client.post(
            "/api/anki/decks/select",
            json={"deckName": "默认", "selected": True},
            headers=_auth_header(),
        )
        child = client.get("/api/materials").json()
        assert [m["id"] for m in child] == [material["id"]]
        assert client.get(
            f"/api/progress/{material['id']}", headers=_auth_header()
        ).json()["completedSegments"] == [5, 6]

    def test_select_requires_deck_name_and_bool(self):
        _synced_gateway()
        for payload in ({"deckName": "默认"}, {"selected": False}, {}):
            resp = client.post(
                "/api/anki/decks/select", json=payload, headers=_auth_header()
            )
            assert resp.status_code == 400, payload


class TestRealGatewayVersionGuard:
    """ADR 0003 lockstep guard: drifted anki installs fail with a clear message."""

    def test_drifted_anki_version_fails_with_actionable_error(self, tmp_path, monkeypatch):
        from app.anki.real import RealAnkiGateway

        gateway = RealAnkiGateway(collection_path=tmp_path / "collection.anki2")
        # 2.1.58 is now the drifted side: AnkiWeb's sync23 endpoint rejects
        # its requests with 400 "missing original size" (ADR 0003 修订).
        monkeypatch.setattr("importlib.metadata.version", lambda name: "2.1.58" if name == "anki" else None)
        with pytest.raises(AnkiGatewayError, match=r"26\.09\.4.*2\.1\.58"):
            gateway.login_and_sync("user@example.com", "not-a-real-password")

    def test_matching_version_passes_guard(self, tmp_path, monkeypatch):
        """Version guard must not fire when anki==26.09.4 (failure later is a different path)."""
        from app.anki.real import RealAnkiGateway

        gateway = RealAnkiGateway(collection_path=tmp_path / "collection.anki2")
        monkeypatch.setattr("importlib.metadata.version", lambda name: "26.09.4" if name == "anki" else None)
        with pytest.raises(AnkiGatewayError) as exc_info:
            gateway.login_and_sync("user@example.com", "not-a-real-password")
        assert "版本必须" not in str(exc_info.value)


# ── Task 01: search_notes gateway contract ─────────────


class TestFakeSearchNotes:
    """FakeAnkiGateway.search_notes — simplified Anki search syntax.

    The fake models the subset the tests need (``deck:X`` subtree,
    ``tag:y``, ``is:new``, AND-combined); anything else is an error, the
    same contract shape as the real gateway's invalid-query path.
    """

    def _gateway(self, **kwargs) -> FakeAnkiGateway:
        defaults = dict(
            note_decks={101: "默认", 102: "默认::子牌组", 103: "英语"},
            new_note_ids={102},
        )
        defaults.update(kwargs)
        gateway = FakeAnkiGateway(**defaults)
        gateway.login_and_sync("u", "p")
        return gateway

    def test_deck_matches_subtree_and_sorts_by_note_id(self):
        gateway = self._gateway()
        assert gateway.search_notes("deck:默认") == [FAKE_NOTES[0], FAKE_NOTES[1]]
        # Exact deck without subtree.
        assert gateway.search_notes("deck:默认::子牌组") == [FAKE_NOTES[1]]

    def test_tag_and_is_new_and_combined(self):
        gateway = self._gateway()
        FAKE_NOTES[1]["tags"] = ["诗"]
        try:
            assert gateway.search_notes("tag:诗") == [FAKE_NOTES[1]]
            assert gateway.search_notes("is:new") == [FAKE_NOTES[1]]
            # AND: tag hits 101+102 after tagging, is:new narrows to 102.
            assert gateway.search_notes("tag:诗 is:new") == [FAKE_NOTES[1]]
            assert gateway.search_notes("tag:诗 is:new deck:英语") == []
        finally:
            FAKE_NOTES[1]["tags"] = []

    def test_fixture_is_mutable(self):
        gateway = self._gateway(note_decks={999: "默认"})
        new_note = {"noteId": 999, "modelName": "M", "fields": {"句子": "新卡"}, "tags": []}
        gateway.notes.append(new_note)
        assert gateway.search_notes("deck:默认") == [new_note]

    def test_unsupported_token_raises_gateway_error(self):
        gateway = self._gateway()
        with pytest.raises(AnkiGatewayError):
            gateway.search_notes("is:bogus")

    def test_before_sync_raises_gateway_error(self):
        gateway = FakeAnkiGateway()
        with pytest.raises(AnkiGatewayError):
            gateway.search_notes("deck:默认")


class _FakeNote:
    """Minimal anki.note.Note stand-in for read-path tests."""

    def __init__(self, nid, mid, fields, tags=()):
        self.id = nid
        self.mid = mid
        self._fields = dict(fields)
        self.tags = list(tags)

    def items(self):
        return self._fields.items()


class _FakeModels:
    def __init__(self):
        self._models = {"1": {"name": "中文句子", "flds": [{"name": "句子"}]}}

    def get(self, mid):
        return self._models.get(str(mid))


class _FakeSearchCollection:
    """Collection stand-in covering sync + the search_notes read path."""

    def __init__(self, notes=(), find_results=(), find_error=None):
        self._notes = {n.id: n for n in notes}
        self._find_results = list(find_results)
        self._find_error = find_error
        self.models = _FakeModels()
        self.find_queries: list[str] = []

    # ── sync protocol (login_and_sync) ──
    def sync_login(self, username, password, endpoint=None):
        return object()

    def sync_collection(self, auth, sync_media=False):
        out = type("SyncOutput", (), {})
        out.FULL_SYNC = "full-sync"
        out.FULL_DOWNLOAD = "full-download"
        out.FULL_UPLOAD = "full-upload"
        out.required = "incremental-ok"
        out.new_endpoint = None
        return out

    # ── reads ──
    def find_notes(self, query, order=False, reverse=False):
        self.find_queries.append(query)
        if self._find_error is not None:
            raise self._find_error
        return self._find_results

    def get_note(self, nid):
        return self._notes[nid]


def _install_fake_anki_collection(monkeypatch, collection_factory) -> None:
    """Point ``anki.collection.Collection`` at a factory (no anki, no network)."""
    fake_module = types.ModuleType("anki.collection")
    fake_module.Collection = collection_factory
    monkeypatch.setitem(sys.modules, "anki.collection", fake_module)
    monkeypatch.setattr(
        "importlib.metadata.version",
        lambda name: "26.09.4" if name == "anki" else None,
    )


def _synced_real_gateway(tmp_path, monkeypatch, col):
    from app.anki import real

    _install_fake_anki_collection(monkeypatch, lambda path: col)
    gateway = real.RealAnkiGateway(collection_path=tmp_path / "collection.anki2")
    gateway.login_and_sync("user@example.com", "password")
    return gateway


class TestRealGatewayPersistentCollection:
    """Task 01: collection cache lives under backend/data/anki/ (persistent)."""

    def test_default_collection_path_is_persistent_data_dir(self):
        from app.anki import real

        gateway = real.RealAnkiGateway()
        expected = (
            Path(real.__file__).resolve().parents[2] / "data" / "anki" / "collection.anki2"
        )
        assert gateway._collection_path == expected

    def test_sync_creates_missing_collection_dir(self, tmp_path, monkeypatch):
        from app.anki import real

        created_paths: list[Path] = []

        class _FakeSyncOutput:
            FULL_SYNC = "full-sync"
            FULL_DOWNLOAD = "full-download"
            FULL_UPLOAD = "full-upload"
            required = "incremental-ok"
            new_endpoint = None

        class _FakeSyncCollection:
            def __init__(self, path):
                created_paths.append(Path(path))

            def sync_login(self, username, password, endpoint=None):
                return object()

            def sync_collection(self, auth, sync_media=False):
                return _FakeSyncOutput()

        _install_fake_anki_collection(monkeypatch, _FakeSyncCollection)
        collection_path = tmp_path / "deep" / "anki" / "collection.anki2"
        gateway = real.RealAnkiGateway(collection_path=collection_path)

        assert not collection_path.parent.exists()
        gateway.login_and_sync("user@example.com", "password")
        assert collection_path.parent.is_dir()
        assert created_paths == [collection_path]


class TestRealGatewaySearchNotes:
    """RealAnkiGateway.search_notes — find_notes + existing note reading."""

    def test_query_passthrough_contract_and_note_id_order(self, tmp_path, monkeypatch):
        col = _FakeSearchCollection(
            notes=[
                _FakeNote(202, 1, {"句子": "二"}, tags=("诗",)),
                _FakeNote(201, 1, {"句子": "一"}),
                _FakeNote(203, 1, {"句子": "三"}),
            ],
            # find_notes answers out of order — search_notes must sort.
            find_results=[203, 201, 202],
        )
        gateway = _synced_real_gateway(tmp_path, monkeypatch, col)

        notes = gateway.search_notes("deck:00.古诗词 is:new")

        assert col.find_queries == ["deck:00.古诗词 is:new"]
        assert [n["noteId"] for n in notes] == [201, 202, 203]
        assert notes[0] == {
            "noteId": 201,
            "modelName": "中文句子",
            "fields": {"句子": "一"},
            "tags": [],
        }
        assert notes[1]["tags"] == ["诗"]

    def test_invalid_query_raises_with_original_message(self, tmp_path, monkeypatch):
        col = _FakeSearchCollection(
            find_error=Exception("Invalid search: 'is:bogus' not recognized")
        )
        gateway = _synced_real_gateway(tmp_path, monkeypatch, col)

        with pytest.raises(AnkiGatewayError, match="is:bogus"):
            gateway.search_notes("is:bogus")

    def test_before_sync_raises_gateway_error(self, tmp_path):
        from app.anki import real

        gateway = real.RealAnkiGateway(collection_path=tmp_path / "collection.anki2")
        with pytest.raises(AnkiGatewayError):
            gateway.search_notes("deck:X")


# ── Task 02: search-material CRUD + save-time live preview ────────────


def _search_notes() -> list[dict]:
    """Fresh notes for search-material tests (no cross-test mutation).

    Decks (via note_decks): 101/104 in 00.古诗词, 102 in its subtree
    00.古诗词::上册, 103 in 英语. 102 is is:new and tagged 诗.
    """
    return [
        {
            "noteId": 101,
            "modelName": "中文句子",
            "fields": {
                "题目": "静夜思",
                "句子": "床前<ruby>明月<rt>míng yuè</rt></ruby>光。",
                "拼音注音": "",
            },
            "tags": [],
        },
        {
            "noteId": 102,
            "modelName": "中文句子",
            "fields": {"题目": "春晓", "句子": "春眠不觉晓。", "拼音注音": ""},
            "tags": ["诗"],
        },
        {
            "noteId": 103,
            "modelName": "单词卡",
            "fields": {"Front": "apple", "Back": "<b>苹果</b>"},
            "tags": [],
        },
        {
            "noteId": 104,
            "modelName": "中文句子",
            "fields": {"题目": "悯农", "句子": "锄禾日当午。", "拼音注音": ""},
            "tags": [],
        },
    ]


def _search_synced_gateway(**kwargs) -> FakeAnkiGateway:
    """Synced gateway preloaded with _search_notes() in 00.古诗词 (+ subtree)."""
    defaults = dict(
        notes=_search_notes(),
        note_decks={
            101: "00.古诗词",
            102: "00.古诗词::上册",
            103: "英语",
            104: "00.古诗词",
        },
        new_note_ids={102},
    )
    defaults.update(kwargs)
    return _synced_gateway(**defaults)


def _create_search_material(query="deck:00.古诗词", **overrides) -> dict:
    payload = {"query": query, **overrides}
    resp = client.post(
        "/api/anki/search-materials", json=payload, headers=_auth_header()
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


class TestSearchMaterialAuth:
    """admin 保护前缀覆盖 /api/anki/search-materials* 全部新端点。"""

    def test_post_create_without_token_returns_401(self):
        _setup_admin_password()
        resp = client.post(
            "/api/anki/search-materials", json={"query": "deck:默认"}
        )
        assert resp.status_code == 401

    def test_get_list_without_token_returns_401(self):
        _setup_admin_password()
        assert client.get("/api/anki/search-materials").status_code == 401

    def test_get_preview_without_token_returns_401(self):
        _setup_admin_password()
        resp = client.get(
            "/api/anki/search-materials/preview",
            params={"query": "deck:默认"},
        )
        assert resp.status_code == 401

    def test_put_without_token_returns_401(self):
        _setup_admin_password()
        resp = client.put(
            "/api/anki/search-materials/someid", json={"title": "x"}
        )
        assert resp.status_code == 401

    def test_delete_without_token_returns_401(self):
        _setup_admin_password()
        assert (
            client.delete("/api/anki/search-materials/someid").status_code == 401
        )


class TestCreateSearchMaterial:
    """POST /api/anki/search-materials — create-or-update by query."""

    def test_create_with_defaults(self):
        _search_synced_gateway()
        material = _create_search_material()

        assert material["source"] == "anki-search"
        assert material["query"] == "deck:00.古诗词"
        assert material["title"] == "deck:00.古诗词"  # 默认 title = query
        assert material["visible"] is True
        assert material["drawCount"] == 20
        assert material["fieldConfig"] == {}
        # 命中集不落库：没有 segments/notes，只存配置。
        assert "segments" not in material
        assert "notes" not in material

        # 同一 store：孩子端通用素材列表可见。
        materials = client.get("/api/materials").json()
        assert [m["id"] for m in materials] == [material["id"]]

    def test_create_with_overrides(self):
        _search_synced_gateway()
        fc = {"中文句子": {"typingField": "句子", "captionField": "题目"}}
        material = _create_search_material(
            query="deck:00.古诗词 is:new",
            title="每日新卡",
            drawCount=10,
            fieldConfig=fc,
        )
        assert material["query"] == "deck:00.古诗词 is:new"
        assert material["title"] == "每日新卡"
        assert material["drawCount"] == 10
        assert material["fieldConfig"] == fc

    def test_zero_matches_rejected_400_and_nothing_saved(self):
        _search_synced_gateway()
        resp = client.post(
            "/api/anki/search-materials",
            json={"query": "deck:00.古诗词 tag:不存在"},
            headers=_auth_header(),
        )
        assert resp.status_code == 400
        assert "无匹配" in resp.json()["detail"]
        assert client.get("/api/materials").json() == []

    def test_missing_or_blank_query_returns_400(self):
        _search_synced_gateway()
        for payload in ({}, {"query": ""}, {"query": "   "}):
            resp = client.post(
                "/api/anki/search-materials",
                json=payload,
                headers=_auth_header(),
            )
            assert resp.status_code == 400, payload

    def test_invalid_query_returns_400(self):
        _search_synced_gateway()
        resp = client.post(
            "/api/anki/search-materials",
            json={"query": "deck:00.古诗词 is:bogus"},
            headers=_auth_header(),
        )
        assert resp.status_code == 400
        assert "搜索串无效" in resp.json()["detail"]

    def test_before_sync_returns_409(self):
        _setup_admin_password()
        resp = client.post(
            "/api/anki/search-materials",
            json={"query": "deck:默认"},
            headers=_auth_header(),
        )
        assert resp.status_code == 409
        assert "同步" in resp.json()["detail"]

    def test_bad_draw_count_returns_400(self):
        _search_synced_gateway()
        for bad in (0, -1, 1.5, "很多", True):
            resp = client.post(
                "/api/anki/search-materials",
                json={"query": "deck:00.古诗词", "drawCount": bad},
                headers=_auth_header(),
            )
            assert resp.status_code == 400, bad

    def test_same_query_updates_existing_reusing_id(self):
        _search_synced_gateway()
        first = _create_search_material(title="旧标题", drawCount=5)

        updated = _create_search_material(title="每日新卡")

        assert updated["id"] == first["id"]  # 复用 id（动态素材无进度可清）
        assert updated["title"] == "每日新卡"  # 按请求更新
        assert updated["drawCount"] == 5  # 无传保持原值

        # 没有重复创建：仍然只有一条。
        admin = client.get(
            "/api/anki/search-materials?includeHidden=true",
            headers=_auth_header(),
        ).json()
        assert [m["id"] for m in admin] == [first["id"]]

    def test_resave_with_now_zero_hits_rejected_and_existing_kept(self):
        gateway = _search_synced_gateway()
        created = _create_search_material()

        # 上游命中集清空后按原 query 重存 → 拒绝，原素材保留。
        gateway.notes = []
        resp = client.post(
            "/api/anki/search-materials",
            json={"query": "deck:00.古诗词"},
            headers=_auth_header(),
        )
        assert resp.status_code == 400
        admin = client.get(
            "/api/anki/search-materials?includeHidden=true",
            headers=_auth_header(),
        ).json()
        assert [m["id"] for m in admin] == [created["id"]]


class TestListSearchMaterials:
    """GET /api/anki/search-materials — child default hides, admin includeHidden."""

    def test_list_returns_only_search_materials(self):
        _search_synced_gateway()
        created = _create_search_material()
        # 同 store 里的其他素材不进这个列表。
        client.post(
            "/api/materials",
            json={"title": "普通", "tags": "", "content": "内容。"},
            headers=_auth_header(),
        )
        resp = client.get(
            "/api/anki/search-materials", headers=_auth_header()
        )
        assert [m["id"] for m in resp.json()] == [created["id"]]

    def test_hidden_filtered_by_default_and_included_with_flag(self):
        _search_synced_gateway()
        a = _create_search_material(title="A")
        b = _create_search_material(
            query="deck:00.古诗词 is:new", title="B"
        )
        client.put(
            f"/api/anki/search-materials/{b['id']}",
            json={"visible": False},
            headers=_auth_header(),
        )

        # 孩子端默认（不带 includeHidden）：hidden 不可见。
        child = client.get(
            "/api/anki/search-materials", headers=_auth_header()
        ).json()
        assert [m["id"] for m in child] == [a["id"]]

        # AdminPage includeHidden：全量，且带 visible=False。
        admin = client.get(
            "/api/anki/search-materials?includeHidden=true",
            headers=_auth_header(),
        ).json()
        assert sorted(m["id"] for m in admin) == sorted([a["id"], b["id"]])
        by_id = {m["id"]: m for m in admin}
        assert by_id[b["id"]]["visible"] is False
        assert by_id[a["id"]]["visible"] is True


class TestUpdateSearchMaterial:
    """PUT /api/anki/search-materials/{id} — partial attribute update."""

    def _create(self, **overrides) -> dict:
        _search_synced_gateway()
        return _create_search_material(**overrides)

    def test_partial_update_changes_only_given_fields(self):
        material = self._create(title="原标题", drawCount=7)
        resp = client.put(
            f"/api/anki/search-materials/{material['id']}",
            json={"title": "新标题"},
            headers=_auth_header(),
        )
        assert resp.status_code == 200
        updated = resp.json()
        assert updated["title"] == "新标题"
        assert updated["drawCount"] == 7
        assert updated["query"] == "deck:00.古诗词"
        assert updated["fieldConfig"] == {}

    def test_update_visible_hides_from_child_list(self):
        material = self._create()
        resp = client.put(
            f"/api/anki/search-materials/{material['id']}",
            json={"visible": False},
            headers=_auth_header(),
        )
        assert resp.status_code == 200
        assert resp.json()["visible"] is False

        child = client.get(
            "/api/anki/search-materials", headers=_auth_header()
        ).json()
        assert child == []
        admin = client.get(
            "/api/anki/search-materials?includeHidden=true",
            headers=_auth_header(),
        ).json()
        assert [m["visible"] for m in admin] == [False]

    def test_update_draw_count_and_field_config(self):
        material = self._create()
        fc = {"中文句子": {"typingField": "句子", "captionField": "题目"}}
        resp = client.put(
            f"/api/anki/search-materials/{material['id']}",
            json={"drawCount": 30, "fieldConfig": fc},
            headers=_auth_header(),
        )
        updated = resp.json()
        assert updated["drawCount"] == 30
        assert updated["fieldConfig"] == fc

    def test_update_unknown_id_returns_404(self):
        _search_synced_gateway()
        resp = client.put(
            "/api/anki/search-materials/nosuch",
            json={"title": "x"},
            headers=_auth_header(),
        )
        assert resp.status_code == 404

    def test_update_non_search_material_returns_404(self):
        _search_synced_gateway()
        other = client.post(
            "/api/materials",
            json={"title": "普通", "tags": "", "content": "内容。"},
            headers=_auth_header(),
        ).json()
        resp = client.put(
            f"/api/anki/search-materials/{other['id']}",
            json={"title": "劫持"},
            headers=_auth_header(),
        )
        assert resp.status_code == 404
        # 原素材未被改动。
        assert (
            client.get(f"/api/materials/{other['id']}").json()["title"] == "普通"
        )

    def test_update_bad_values_return_400(self):
        material = self._create()
        for payload in (
            {"visible": "yes"},
            {"drawCount": 0},
            {"drawCount": True},
            {"fieldConfig": []},
            {"title": ""},
        ):
            resp = client.put(
                f"/api/anki/search-materials/{material['id']}",
                json=payload,
                headers=_auth_header(),
            )
            assert resp.status_code == 400, payload


class TestDeleteSearchMaterial:
    """DELETE /api/anki/search-materials/{id}."""

    def test_delete_removes_material(self):
        _search_synced_gateway()
        material = _create_search_material()

        resp = client.delete(
            f"/api/anki/search-materials/{material['id']}",
            headers=_auth_header(),
        )
        assert resp.status_code == 204
        assert (
            client.get(
                "/api/anki/search-materials", headers=_auth_header()
            ).json()
            == []
        )
        assert (
            client.get(
                "/api/anki/search-materials?includeHidden=true",
                headers=_auth_header(),
            ).json()
            == []
        )

    def test_delete_keeps_other_materials(self):
        _search_synced_gateway()
        a = _create_search_material(title="A")
        b = _create_search_material(query="deck:00.古诗词 is:new", title="B")

        client.delete(
            f"/api/anki/search-materials/{a['id']}", headers=_auth_header()
        )
        rest = client.get(
            "/api/anki/search-materials", headers=_auth_header()
        ).json()
        assert [m["id"] for m in rest] == [b["id"]]

    def test_delete_unknown_id_returns_404(self):
        _search_synced_gateway()
        resp = client.delete(
            "/api/anki/search-materials/nosuch", headers=_auth_header()
        )
        assert resp.status_code == 404


class TestPreviewSearchMaterials:
    """GET /api/anki/search-materials/preview — live count + samples + pre-fill."""

    def _preview(self, query):
        return client.get(
            "/api/anki/search-materials/preview",
            params={"query": query},
            headers=_auth_header(),
        )

    def test_preview_returns_count_samples_and_suggestions(self):
        _search_synced_gateway()
        resp = self._preview("deck:00.古诗词")
        assert resp.status_code == 200
        body = resp.json()

        # 子牌组包含：101（本组）+ 102（::上册）+ 104（本组）。
        assert body["matchCount"] == 3

        # 前 3 张样本，noteId 升序；字段名 → 清洗后文本。
        samples = body["samples"]
        assert len(samples) == 3
        assert samples[0] == {
            "modelName": "中文句子",
            "fields": {"题目": "静夜思", "句子": "床前明月光。", "拼音注音": ""},
        }
        assert samples[1]["fields"]["句子"] == "春眠不觉晓。"
        assert samples[2] == {
            "modelName": "中文句子",
            "fields": {"题目": "悯农", "句子": "锄禾日当午。", "拼音注音": ""},
        }

        # 启发式预填：只含命中集内的 model，结构与 import-preview 的
        # models 元素一致（AK-05 复用）。
        assert body["suggestedFieldConfig"] == [
            {
                "modelName": "中文句子",
                "fieldNames": ["题目", "句子", "拼音注音"],
                "suggestedTypingField": "句子",
                "suggestedCaptionField": "题目",
            }
        ]

    def test_preview_cleans_html_and_suggests_for_hit_models(self):
        _search_synced_gateway()
        resp = self._preview("deck:英语")
        body = resp.json()
        assert body["matchCount"] == 1
        assert body["samples"][0]["fields"]["Back"] == "苹果"  # <b> 被剥掉

        # 单词卡：无 caption 字段名 → None；typing = 最长清洗文本字段。
        assert body["suggestedFieldConfig"] == [
            {
                "modelName": "单词卡",
                "fieldNames": ["Front", "Back"],
                "suggestedTypingField": "Front",
                "suggestedCaptionField": None,
            }
        ]

    def test_preview_zero_matches_returns_empty_not_error(self):
        # 预览是探索动作：0 命中是合法结果（拦截发生在保存时）。
        _search_synced_gateway()
        resp = self._preview("deck:00.古诗词 tag:不存在")
        assert resp.status_code == 200
        assert resp.json() == {
            "matchCount": 0,
            "samples": [],
            "suggestedFieldConfig": [],
        }

    def test_preview_before_sync_returns_409(self):
        _setup_admin_password()
        resp = self._preview("deck:默认")
        assert resp.status_code == 409
        assert "同步" in resp.json()["detail"]

    def test_preview_invalid_query_returns_400(self):
        _search_synced_gateway()
        resp = self._preview("is:bogus")
        assert resp.status_code == 400
        assert "搜索串无效" in resp.json()["detail"]

    def test_preview_blank_query_returns_400(self):
        _search_synced_gateway()
        assert self._preview("   ").status_code == 400

    def test_preview_missing_query_param_is_rejected(self):
        _search_synced_gateway()
        resp = client.get(
            "/api/anki/search-materials/preview", headers=_auth_header()
        )
        assert resp.status_code == 422


# ── Task 03: dynamic session + no-progress XP awarding ────────────────

_SESSION_FIELD_CONFIG = {
    "中文句子": {"typingField": "句子", "captionField": "题目"},
}


def _create_session_material(**overrides) -> dict:
    """Search material with a real field config (segments actually convert)."""
    overrides.setdefault("fieldConfig", _SESSION_FIELD_CONFIG)
    return _create_search_material(**overrides)


def _session_material(**overrides) -> dict:
    """Synced gateway + session material (auth-ready, award tests' entry)."""
    _search_synced_gateway()
    return _create_session_material(**overrides)


def _poem_notes(count: int, first_id: int = 1000) -> list[dict]:
    """``count`` single-segment notes in 00.古诗词 (noteId = first_id + i).

    One sentence per note → note↔segment is 1:1, so drawn noteIds are
    directly readable off session segments.
    """
    return [
        {
            "noteId": first_id + i,
            "modelName": "中文句子",
            "fields": {"题目": f"诗{i}", "句子": f"诗句内容{i}。", "拼音注音": ""},
            "tags": [],
        }
        for i in range(count)
    ]


def _get_session(material_id: str):
    return client.get(
        f"/api/anki/search-materials/{material_id}/session",
        headers=_auth_header(),
    )


def _award(material_id: str, segment_results: list[dict]):
    return client.post(
        f"/api/anki/search-materials/{material_id}/award",
        json={"segmentResults": segment_results},
        headers=_auth_header(),
    )


class TestSearchSessionAuth:
    """session / award 端点在 admin 保护前缀内（auth.py 未改）。"""

    def test_session_without_token_returns_401(self):
        _setup_admin_password()
        assert client.get(
            "/api/anki/search-materials/x/session"
        ).status_code == 401

    def test_award_without_token_returns_401(self):
        _setup_admin_password()
        resp = client.post(
            "/api/anki/search-materials/x/award", json={"segmentResults": []}
        )
        assert resp.status_code == 401


class TestSearchSession:
    """GET /api/anki/search-materials/{id}/session — live draw + convert."""

    def test_unknown_id_returns_404(self):
        _search_synced_gateway()
        assert _get_session("nosuch").status_code == 404

    def test_non_search_material_returns_404(self):
        _search_synced_gateway()
        other = client.post(
            "/api/materials",
            json={"title": "普通", "tags": "", "content": "内容。"},
            headers=_auth_header(),
        ).json()
        assert _get_session(other["id"]).status_code == 404

    def test_session_before_sync_returns_409(self):
        _search_synced_gateway()
        material = _create_session_material()
        # 素材是持久的，但进程内 synced 标志随重启丢失——孩子打开时
        # 先要求同步（stale-while-revalidate 是任务 05 的事）。
        _reset_sync_state()
        resp = _get_session(material["id"])
        assert resp.status_code == 409
        assert "同步" in resp.json()["detail"]

    def test_session_contract_and_converted_segments(self):
        _search_synced_gateway()
        material = _create_session_material()  # 3 hits < drawCount 20
        _rng.seed(2024)

        resp = _get_session(material["id"])
        assert resp.status_code == 200
        body = resp.json()
        assert body["materialId"] == material["id"]
        assert body["title"] == material["title"]

        segments = body["segments"]
        # 命中不足 drawCount → 取全部命中（101/102/104，各 1 段）。
        assert sorted({s["noteId"] for s in segments}) == [101, 102, 104]

        # converter 产物：caption / pinyinMap / noteId / fingerprint 保留。
        by_note = {s["noteId"]: s for s in segments}
        assert by_note[101]["caption"] == "静夜思"
        assert by_note[101]["pinyinMap"]["明"] == "míng yuè"
        assert all(len(s["fingerprint"]) == 64 for s in segments)
        # 103（英语单词卡）不在命中集内。
        assert 103 not in by_note

        # 临时求值不落库：store 里没有 segments，也没有 progress 记录。
        stored = client.get(
            "/api/anki/search-materials?includeHidden=true",
            headers=_auth_header(),
        ).json()
        assert "segments" not in stored[0]
        assert client.get(
            f"/api/progress/{material['id']}", headers=_auth_header()
        ).status_code == 404

    def test_session_re_evaluates_live_query_each_open(self):
        # ADR 0004 核心语义：每次打开重新求值——上游命中集收缩，卷子跟着缩
        # （is:new「打完即缩」的机制基础）。
        gateway = _search_synced_gateway()
        material = _create_session_material()
        gateway.notes = _search_notes()[:1]  # 上游只剩 101

        _rng.seed(1)
        body = _get_session(material["id"]).json()
        assert [s["noteId"] for s in body["segments"]] == [101]

    def test_zero_hits_returns_200_with_empty_segments(self):
        gateway = _search_synced_gateway()
        material = _create_session_material()
        gateway.notes = []  # 上游命中集清空（如 is:new 全部学完）

        resp = _get_session(material["id"])
        assert resp.status_code == 200
        assert resp.json()["segments"] == []

    def test_draw_count_limits_taken_notes(self):
        notes = _poem_notes(10)
        _search_synced_gateway(
            notes=notes,
            note_decks={n["noteId"]: "00.古诗词" for n in notes},
        )
        material = _create_session_material(drawCount=3)
        _rng.seed(7)

        body = _get_session(material["id"]).json()
        segments = body["segments"]
        assert len(segments) == 3  # 数量 = min(drawCount, 命中)
        drawn_ids = {s["noteId"] for s in segments}
        assert len(drawn_ids) == 3  # 不重复抽同一张
        assert drawn_ids <= set(range(1000, 1010))  # 全部 ∈ 命中集

    def test_same_seed_yields_identical_session(self):
        notes = _poem_notes(10)
        _search_synced_gateway(
            notes=notes,
            note_decks={n["noteId"]: "00.古诗词" for n in notes},
        )
        material = _create_session_material(drawCount=3)

        _rng.seed(99)
        first = _get_session(material["id"]).json()
        _rng.seed(99)
        second = _get_session(material["id"]).json()
        assert first == second

    def test_draw_varies_across_runs_and_stays_in_hit_set(self):
        # 统计断言：多次运行，每次数量正确且 ∈ 命中集；seed 多样 →
        # 抽取组合多样（C(10,3)=120 种，10 个不同 seed 全同的概率 ~1e-17）。
        notes = _poem_notes(10)
        _search_synced_gateway(
            notes=notes,
            note_decks={n["noteId"]: "00.古诗词" for n in notes},
        )
        material = _create_session_material(drawCount=3)

        combos: set[frozenset] = set()
        for seed in range(10):
            _rng.seed(seed)
            segments = _get_session(material["id"]).json()["segments"]
            assert len(segments) == 3
            ids = frozenset(s["noteId"] for s in segments)
            assert ids <= frozenset(range(1000, 1010))
            combos.add(ids)
        assert len(combos) >= 2


class TestSearchAward:
    """POST /api/anki/search-materials/{id}/award — XP + time, no progress."""

    def test_unknown_id_returns_404(self):
        _search_synced_gateway()
        assert _award("nosuch", []).status_code == 404

    def test_award_sums_correct_chars_and_time(self):
        material = _session_material()
        resp = _award(
            material["id"],
            [
                {"correctChars": 10, "timeMs": 3000},
                {"correctChars": 5, "timeMs": 1500},
            ],
        )
        assert resp.status_code == 200
        assert resp.json() == {"xpAwarded": 15, "timeSeconds": 4}  # 4500ms

        stats = client.get("/api/stats").json()
        assert stats["totalXp"] == 15
        assert stats["todayTimeEarned"] == 4

    def test_award_counts_into_xp_daily_goal(self):
        material = _session_material()
        client.post("/api/stats/daily-goal", json={"difficulty": "easy"})  # 80 XP

        _award(material["id"], [{"correctChars": 30, "timeMs": 0}])
        stats = client.get("/api/stats").json()
        assert stats["todayEarned"] == 30
        assert stats["todayCompleted"] is False

        _award(material["id"], [{"correctChars": 50, "timeMs": 0}])
        stats = client.get("/api/stats").json()
        assert stats["todayEarned"] == 80
        assert stats["todayCompleted"] is True

    def test_award_counts_into_time_daily_goal(self):
        material = _session_material()
        client.post(
            "/api/stats/daily-goal",
            json={"difficulty": "easy", "goal_type": "time"},  # 300s
        )

        _award(material["id"], [{"correctChars": 0, "timeMs": 120000}])
        stats = client.get("/api/stats").json()
        assert stats["todayEarned"] == 120
        assert stats["todayTimeEarned"] == 120

    def test_award_all_wrong_session_returns_200_with_zero_xp(self):
        # 全错会话：发 0 XP 不报错，time 照计。
        material = _session_material()
        resp = _award(material["id"], [{"correctChars": 0, "timeMs": 2000}])
        assert resp.status_code == 200
        assert resp.json() == {"xpAwarded": 0, "timeSeconds": 2}

        stats = client.get("/api/stats").json()
        assert stats["totalXp"] == 0
        assert stats["todayTimeEarned"] == 2

    def test_award_missing_fields_default_to_zero(self):
        material = _session_material()
        resp = _award(material["id"], [{"correctChars": 7}, {}])
        assert resp.status_code == 200
        assert resp.json() == {"xpAwarded": 7, "timeSeconds": 0}

    def test_award_empty_results_is_a_noop(self):
        material = _session_material()
        resp = _award(material["id"], [])
        assert resp.status_code == 200
        assert resp.json() == {"xpAwarded": 0, "timeSeconds": 0}
        stats = client.get("/api/stats").json()
        assert stats["totalXp"] == 0
        assert stats["todayTimeEarned"] == 0

    def test_award_never_writes_progress(self):
        material = _session_material()
        assert _award(material["id"], [{"correctChars": 9, "timeMs": 1000}]).status_code == 200

        assert client.get(
            f"/api/progress/{material['id']}", headers=_auth_header()
        ).status_code == 404
        # 进度文件本身也保持无记录（不写任何 Progress）。
        from app.deps import load_progress
        assert load_progress() == {}

    def test_non_search_material_progress_flow_unaffected(self):
        # 回归保护：前置检查只拦 anki-search，普通素材照常 PUT + 发 XP。
        _setup_admin_password()
        client.post(
            "/api/materials",
            json={"title": "普通", "tags": "", "content": "内容。很好。"},
            headers=_auth_header(),
        )
        material = client.get("/api/materials").json()[0]
        resp = client.put(
            f"/api/progress/{material['id']}",
            json={
                "segmentResults": [
                    {"index": 0, "accuracy": 1.0, "timeMs": 1000, "correctChars": 2}
                ],
                "currentSegmentIndex": 1,
                "completedSegments": [0],
                "isComplete": False,
            },
            headers=_auth_header(),
        )
        assert resp.status_code == 200
        assert client.get("/api/stats").json()["totalXp"] == 2


class TestPutProgressRejectedForSearchMaterials:
    """PUT /api/progress/{动态id} → 400（防前端误用现有流程）。"""

    def _put(self, material_id):
        return client.put(
            f"/api/progress/{material_id}",
            json={
                "segmentResults": [
                    {"index": 0, "accuracy": 1.0, "timeMs": 1000, "correctChars": 99}
                ],
                "currentSegmentIndex": 1,
                "completedSegments": [0],
                "isComplete": False,
            },
            headers=_auth_header(),
        )

    def test_put_on_search_material_returns_400_with_guidance(self):
        material = _session_material()
        resp = self._put(material["id"])
        assert resp.status_code == 400
        assert "award" in resp.json()["detail"]

        # 拦截发生在任何 XP 发放/写库之前。
        assert client.get("/api/stats").json()["totalXp"] == 0
        assert client.get(
            f"/api/progress/{material['id']}", headers=_auth_header()
        ).status_code == 404

    def test_put_without_token_returns_401(self):
        _setup_admin_password()
        assert client.put("/api/progress/whatever", json={}).status_code == 401

    def test_put_unknown_material_keeps_existing_semantics(self):
        # material 不存在维持现状（已删除素材的旧进度仍可保存），不误伤。
        _setup_admin_password()
        resp = client.put(
            "/api/progress/ghost-id", json={"segmentResults": []},
            headers=_auth_header(),
        )
        assert resp.status_code == 200


class TestSearchMaterialFullFlow:
    """创建 → session(seed 固定) → award → XP 增长 + 无 progress 记录。"""

    def test_create_session_award_flow(self):
        notes = _poem_notes(10)
        _search_synced_gateway(
            notes=notes,
            note_decks={n["noteId"]: "00.古诗词" for n in notes},
        )
        material = _create_session_material(drawCount=2)

        _rng.seed(42)
        session = _get_session(material["id"]).json()
        assert 1 <= len(session["segments"]) <= 2

        results = [
            {"correctChars": len(s["content"]), "timeMs": 2500}
            for s in session["segments"]
        ]
        award = _award(material["id"], results)
        assert award.status_code == 200

        expected_xp = sum(r["correctChars"] for r in results)
        stats = client.get("/api/stats").json()
        assert stats["totalXp"] == expected_xp
        assert stats["totalXp"] == award.json()["xpAwarded"]
        assert stats["todayTimeEarned"] == sum(r["timeMs"] for r in results) // 1000

        assert client.get(
            f"/api/progress/{material['id']}", headers=_auth_header()
        ).status_code == 404


# ── Task 05: stale-while-revalidate on session open ───────────────────


def _clear_anki_credentials() -> None:
    from app.deps import load_config, save_config

    config = load_config()
    config["anki"] = {}
    save_config(config)


class TestSearchSessionSwr:
    """打开动态素材时副本过期 → 后台增量 sync（fire-and-forget，响应不等）。

    触发判定全部走可注入探针 ``anki_router._collection_mtime``（真实网关
    stat 常驻副本，fake 网关没有磁盘副本 → None → 静默跳过）。关键断言
    依据：``_start_background_sync`` 在请求线程内同步置 ``syncing``，所以
    「响应后 state 是否变化」是无竞态的触发信号（注意 fake 网关同步瞬时
    完成时会直接落到 success——所以「未触发」同时以 sync_calls 计数兜底）。
    ``_search_synced_gateway`` 的 setup 同步本身占 sync_calls[0]。
    """

    def test_fresh_copy_does_not_trigger_sync(self, monkeypatch):
        gateway = _search_synced_gateway()
        material = _create_session_material()
        monkeypatch.setattr(anki_router, "_collection_mtime", lambda: time.time())

        resp = _get_session(material["id"])
        assert resp.status_code == 200
        # 同步触发的第一步（置 syncing）在请求线程内——仍是 success 即未触发。
        status = client.get("/api/anki/sync/status", headers=_auth_header()).json()
        assert status["state"] == "success"
        assert len(gateway.sync_calls) == 1  # 只有 setup 那次，无新增

    def test_stale_copy_triggers_background_sync_and_serves_stale(self, monkeypatch):
        gateway = _search_synced_gateway(delay=0.3)
        material = _create_session_material()
        monkeypatch.setattr(
            anki_router, "_collection_mtime", lambda: time.time() - 7200
        )

        resp = _get_session(material["id"])
        # stale-while-revalidate：打字不等 sync，旧内容照常先返回。
        assert resp.status_code == 200
        assert len(resp.json()["segments"]) > 0
        status = client.get("/api/anki/sync/status", headers=_auth_header()).json()
        assert status["state"] == "syncing"

        body = _wait_for_state()
        assert body == {"state": "success", "error": None}
        # setup + SWR 各一次，凭据复用 trigger_sync 读到的 config 值。
        assert gateway.sync_calls == [
            ("user@example.com", "secret"),
            ("user@example.com", "secret"),
        ]

    def test_unknown_mtime_skips_swr_silently(self, monkeypatch):
        gateway = _search_synced_gateway()
        material = _create_session_material()
        monkeypatch.setattr(anki_router, "_collection_mtime", lambda: None)

        resp = _get_session(material["id"])
        assert resp.status_code == 200
        status = client.get("/api/anki/sync/status", headers=_auth_header()).json()
        assert status["state"] == "success"
        assert len(gateway.sync_calls) == 1

    def test_sync_already_running_does_not_start_second_thread(self, monkeypatch):
        gateway = _search_synced_gateway(delay=0.3)
        material = _create_session_material()
        monkeypatch.setattr(
            anki_router, "_collection_mtime", lambda: time.time() - 7200
        )

        manual = client.post("/api/anki/sync", headers=_auth_header())
        assert manual.status_code == 202

        resp = _get_session(material["id"])
        assert resp.status_code == 200  # SWR 不阻塞，也不叠加线程
        _wait_for_state()
        assert len(gateway.sync_calls) == 2  # setup + 手动，SWR 没有再起

    def test_missing_credentials_skips_swr_silently(self, monkeypatch):
        gateway = _search_synced_gateway()
        material = _create_session_material()
        _clear_anki_credentials()
        monkeypatch.setattr(
            anki_router, "_collection_mtime", lambda: time.time() - 7200
        )

        resp = _get_session(material["id"])
        assert resp.status_code == 200
        status = client.get("/api/anki/sync/status", headers=_auth_header()).json()
        assert status["state"] == "success"
        assert len(gateway.sync_calls) == 1

    def test_real_gateway_exposes_collection_path_property(self, tmp_path):
        # mtime 探针依赖的只读属性（real.py 的最小暴露）。
        from app.anki.real import RealAnkiGateway

        gateway = RealAnkiGateway(collection_path=tmp_path / "collection.anki2")
        assert gateway.collection_path == tmp_path / "collection.anki2"
