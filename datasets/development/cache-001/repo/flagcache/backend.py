from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class _CacheEntry:
    value: Any
    expires_at: float
    tags: frozenset[str]


class CacheBackend:
    def __init__(self, ttl_seconds: float = 60.0) -> None:
        self._ttl_seconds = ttl_seconds
        self._entries: dict[str, _CacheEntry] = {}

    def get(self, key: str, now: float = 0.0) -> Any | None:
        entry = self._entries.get(key)
        if entry is None:
            return None
        if now >= entry.expires_at:
            del self._entries[key]
            return None
        return entry.value

    def put(self, key: str, value: Any, tags: set[str], now: float = 0.0) -> None:
        self._entries[key] = _CacheEntry(
            value=value,
            expires_at=now + self._ttl_seconds,
            tags=frozenset(tags),
        )

    def delete_by_tag(self, tag: str) -> int:
        to_remove = [k for k, entry in self._entries.items() if tag in entry.tags]
        for key in to_remove:
            del self._entries[key]
        return len(to_remove)

    def size(self) -> int:
        return len(self._entries)
