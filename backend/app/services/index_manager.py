"""Keeps the in-memory index snapshot in sync with the database."""

from __future__ import annotations

import threading

from sqlalchemy.orm import Session

from app.config import Settings
from app.indexing.indexer import get_index_version
from app.search.inverted_index import InMemoryIndex, load_index


class IndexManager:
    """Caches one ``InMemoryIndex`` snapshot and reloads it when the version changes."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._lock = threading.RLock()
        self._index = InMemoryIndex()
        self._version: int | None = None

    def invalidate(self) -> None:
        with self._lock:
            self._version = None

    def get(self, session: Session) -> InMemoryIndex:
        version = get_index_version(session)
        with self._lock:
            if self._version == version:
                return self._index
        snapshot = load_index(
            session,
            version=version,
            title_boost=self.settings.title_boost,
            description_boost=self.settings.description_boost,
        )
        with self._lock:
            if self._version is None or version >= self._version:
                self._index = snapshot
                self._version = version
            return self._index

    @property
    def loaded_version(self) -> int | None:
        with self._lock:
            return self._version
