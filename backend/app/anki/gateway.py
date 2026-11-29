"""AnkiGateway data contract.

Shared with the converter (AK-04). All concrete gateways — real (anki
library / AnkiWeb) and fake (tests) — implement this interface. Heavy
dependencies (the ``anki`` package) and the network stay behind this
boundary; API tests only ever see fakes.
"""
from __future__ import annotations

from abc import ABC, abstractmethod


class AnkiGatewayError(Exception):
    """Raised on credential, network, or sync failures."""


class AnkiGateway(ABC):
    """Data contract for talking to an AnkiWeb account.

    - ``login_and_sync`` only syncs the **collection** — never media.
    - After a successful ``login_and_sync``, the gateway holds the synced
      collection and the read methods answer from it.
    """

    @abstractmethod
    def login_and_sync(self, username: str, password: str) -> None:
        """Log in to AnkiWeb and sync the collection.

        Raises ``AnkiGatewayError`` on failure (bad credentials, network
        unreachable, ...). On success the gateway internally holds the
        synced collection for ``list_decks`` / ``get_notes``.
        """

    @abstractmethod
    def list_decks(self) -> list[dict]:
        """Return all decks as ``[{"deckId": int, "name": "A::B", "cardCount": int}, ...]``.

        ``name`` is the full deck path (``::``-separated), including
        intermediate parent decks. ``deckId`` is the stable Anki deck
        identity — imported materials key on it.
        """

    @abstractmethod
    def get_model_fields(self, deck_name: str) -> list[dict]:
        """Return note types involved in ``deck_name``'s subtree, flattened.

        Each element: ``{"modelName": str, "fieldNames": [str]}`` —
        field names in schema order. Read from the synced collection's
        schema (no note values involved).
        """

    @abstractmethod
    def get_notes(self, deck_name: str) -> list[dict]:
        """Return notes of ``deck_name`` and its whole subtree, flattened.

        Each note: ``{"noteId": int, "modelName": str, "fields": dict,
        "tags": list[str]}`` — sorted by ``noteId`` ascending (Anki
        creation order).
        """

    @abstractmethod
    def search_notes(self, query: str) -> list[dict]:
        """Return notes matching a full AnkiWeb search string.

        ``query`` uses Anki's complete search syntax (``deck:X``,
        ``is:new``, ``tag:y``, field queries, ... — whatever
        ``find_notes`` accepts), not just the deck-scoped reads of
        ``get_notes``. Each note dict matches the ``get_notes`` element
        contract: ``{"noteId": int, "modelName": str, "fields": dict,
        "tags": list[str]}`` — sorted by ``noteId`` ascending.

        Raises ``AnkiGatewayError`` when there is no synced collection,
        or when ``query`` is not valid search syntax (message includes
        the underlying error).
        """
