"""RealAnkiGateway — implementation backed by the ``anki`` library.

Locked to anki==26.09.4: AnkiWeb does not validate the client schema, so
mixing client generations silently drops/mangles fields — the server
version must move in lockstep with the desktop client. (2026-11 修订：
基准原为 2.1.58，但 AnkiWeb 已迁移到 sync23 端点的新协议，要求请求
携带 original size 元数据，2.1.58 客户端被 400 "missing original size"
拒绝；26.09.4 与桌面版同代，实测可正常同步。见 ADR 0003。)

The ``anki`` package (Rust backend) is imported lazily so that the app
still boots (and tests still run with fakes) on machines without it.

Collection sync only — ``sync_media`` is always False.

The local collection cache is **persistent**: it lives under
``backend/data/anki/collection.anki2`` and survives restarts, so reads
(``search_notes`` / stale-while-revalidate) work between syncs.
"""
from __future__ import annotations

from pathlib import Path

from app.anki.gateway import AnkiGateway, AnkiGatewayError

# Persistent local copy of the synced collection (same data-dir injection
# pattern as the video dir in app.deps). Created on first sync.
_DATA_DIR = Path(__file__).resolve().parents[2] / "data"
_COLLECTION_DIR = _DATA_DIR / "anki"
_COLLECTION_PATH = _COLLECTION_DIR / "collection.anki2"


class RealAnkiGateway(AnkiGateway):
    def __init__(self, collection_path: Path = _COLLECTION_PATH):
        self._collection_path = collection_path
        self._col = None  # anki.collection.Collection after successful sync

    @property
    def collection_path(self) -> Path:
        """Read-only path of the resident collection copy.

        The session endpoint stats this for stale-while-revalidate
        (task 05): an mtime older than the threshold kicks off a
        fire-and-forget background sync.
        """
        return self._collection_path

    # ── Sync ──────────────────────────────────────────────

    def login_and_sync(self, username: str, password: str) -> None:
        try:
            from anki.collection import Collection
        except ImportError as e:
            raise AnkiGatewayError(
                "anki 库未安装（需要 anki==26.09.4）"
            ) from e

        # ADR 0003 lockstep guard: a drifted anki install changes sync API
        # signatures and protocol dialect, failing in confusing ways
        # mid-sync — fail fast with an actionable message instead.
        try:
            from importlib.metadata import version as _pkg_version

            installed = _pkg_version("anki")
        except Exception:
            installed = None
        if installed != "26.09.4":
            raise AnkiGatewayError(
                f"anki 库版本必须为 26.09.4（ADR 0003 lockstep），当前为 {installed or '未知'}，"
                "请按 backend/pyproject.toml 安装后重试"
            )

        try:
            self._collection_path.parent.mkdir(parents=True, exist_ok=True)
            col = Collection(str(self._collection_path))
        except Exception as e:
            raise AnkiGatewayError(f"Anki 同步失败：{e}") from e

        try:
            auth = col.sync_login(username, password, endpoint=None)
            # 26.09.4: sync_media is a required parameter — we pass False
            # explicitly, which IS the "collection sync only" spec.
            output = col.sync_collection(auth, sync_media=False)
            # Incremental sync already ran inside sync_collection.
            # FULL_* means server and local diverged irreconcilably;
            # we never push (read-only consumer), so pull instead.
            if output.required in (
                output.FULL_SYNC,
                output.FULL_DOWNLOAD,
                output.FULL_UPLOAD,
            ):
                # Server migrates clients via new_endpoint (sync23); aqt
                # persists it and uses it for the full sync — without it the
                # full download hits the legacy endpoint and dies with
                # 400 "missing original size".
                if output.new_endpoint:
                    auth.endpoint = output.new_endpoint
                # 26.09.4: full_download was replaced by
                # full_upload_or_download(upload=False), and the collection
                # must be closed first / reopened after — same sequence as
                # aqt's full_download().
                col.close_for_full_sync()
                col.full_upload_or_download(auth=auth, server_usn=None, upload=False)
                col.reopen(after_full_sync=True)
        except Exception as e:
            col.close()
            self._col = None
            raise AnkiGatewayError(f"Anki 同步失败：{e}") from e

        # Keep the collection open — list_decks/get_notes read from it.
        self._col = col

    # ── Reads (against the synced collection) ─────────────

    def list_decks(self) -> list[dict]:
        col = self._require_collection()
        decks = col.decks.all_names_and_ids(include_filtered=False)
        result = []
        for deck in decks:
            dids = [deck.id] + [d.id for d in decks if d.name.startswith(deck.name + "::")]
            # cardCount covers the deck's whole subtree, matching the
            # flattening semantics of get_notes().
            id_list = ",".join(map(str, dids))
            count = col.db.scalar(
                f"select count() from cards where did in ({id_list})"
            )
            result.append(
                {"deckId": deck.id, "name": deck.name, "cardCount": int(count or 0)}
            )
        return result

    def get_notes(self, deck_name: str) -> list[dict]:
        col = self._require_collection()
        decks = col.decks.all_names_and_ids(include_filtered=False)
        deck_ids = [
            d.id
            for d in decks
            if d.name == deck_name or d.name.startswith(deck_name + "::")
        ]
        if not deck_ids:
            raise AnkiGatewayError(f"牌组不存在：{deck_name}")
        id_list = ",".join(map(str, deck_ids))
        nids = col.db.list(
            f"select id from notes where id in "
            f"(select nid from cards where did in ({id_list})) order by id"
        )
        return self._read_notes(col, nids)

    def search_notes(self, query: str) -> list[dict]:
        col = self._require_collection()
        try:
            nids = col.find_notes(query)
        except Exception as e:
            raise AnkiGatewayError(f"搜索串无效：{e}") from e
        # Contract parity with get_notes: stable noteId ascending order
        # (find_notes' own ordering is card-based, not note-based).
        return self._read_notes(col, sorted(nids))

    def get_model_fields(self, deck_name: str) -> list[dict]:
        col = self._require_collection()
        deck_ids = [
            d.id
            for d in col.decks.all_names_and_ids(include_filtered=False)
            if d.name == deck_name or d.name.startswith(deck_name + "::")
        ]
        if not deck_ids:
            raise AnkiGatewayError(f"牌组不存在：{deck_name}")
        id_list = ",".join(map(str, deck_ids))
        mids = col.db.list(
            f"select distinct mid from notes where id in "
            f"(select nid from cards where did in ({id_list})) order by mid"
        )
        result = []
        for mid in mids:
            model = col.models.get(mid)
            if model:
                result.append(
                    {
                        "modelName": model["name"],
                        "fieldNames": [f["name"] for f in model["flds"]],
                    }
                )
        return result

    def _require_collection(self):
        if self._col is None:
            raise AnkiGatewayError("尚未同步，没有可用的 collection")
        return self._col

    @staticmethod
    def _read_notes(col, nids) -> list[dict]:
        """Shared note-dict reader for get_notes / search_notes."""
        notes = []
        for nid in nids:
            note = col.get_note(nid)
            model = col.models.get(note.mid)
            notes.append(
                {
                    "noteId": nid,
                    "modelName": model["name"] if model else "",
                    "fields": dict(note.items()),
                    "tags": list(note.tags),
                }
            )
        return notes
