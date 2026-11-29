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
        synced collection for ``list_decks`` / ``search_notes``.
        """

    @abstractmethod
    def list_decks(self) -> list[dict]:
        """Return all decks as ``[{"deckId": int, "name": "A::B", "cardCount": int}, ...]``.

        ``name`` is the full deck path (``::``-separated), including
        intermediate parent decks. ``cardCount`` covers the deck's whole
        subtree.
        """

    @abstractmethod
    def search_notes(self, query: str) -> list[dict]:
        """Return notes matching a full AnkiWeb search string.

        ``query`` uses Anki's complete search syntax (``deck:X``,
        ``is:new``, ``tag:y``, field queries, ... — whatever
        ``find_notes`` accepts). Each note dict has the shape
        ``{"noteId": int, "modelName": str, "fields": dict,
        "tags": list[str]}`` — sorted by ``noteId`` ascending (Anki
        creation order).

        Raises ``AnkiGatewayError`` when there is no synced collection,
        or when ``query`` is not valid search syntax (message includes
        the underlying error).
        """
