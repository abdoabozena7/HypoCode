from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sessionvault.clock import MonotonicClock
from sessionvault.serializer import decode_snapshot, encode_snapshot


@dataclass
class _CachedSession:
    payload: dict[str, Any]
    expires_at: float
    revision: int


class SessionStore:
    def __init__(self, clock: MonotonicClock, ttl_seconds: float = 300.0) -> None:
        self._clock = clock
        self._ttl_seconds = ttl_seconds
        self._hot_cache: dict[str, _CachedSession] = {}
        self._backing_blobs: dict[str, str] = {}

    def save(self, session_id: str, payload: dict[str, Any]) -> int:
        now = self._clock.now()
        existing = self._hot_cache.get(session_id)
        next_rev = 1 if existing is None else existing.revision + 1
        snapshot_dict = dict(payload)
        self._backing_blobs[session_id] = encode_snapshot(snapshot_dict)
        self._hot_cache[session_id] = _CachedSession(
            payload=snapshot_dict,
            expires_at=now + self._ttl_seconds,
            revision=next_rev,
        )
        return next_rev

    def load(self, session_id: str, touch: bool = True) -> dict[str, Any] | None:
        now = self._clock.now()
        entry = self._hot_cache.get(session_id)
        if entry is not None and now < entry.expires_at:
            if touch:
                entry.expires_at = now + self._ttl_seconds
            return dict(entry.payload)

        if entry is not None:
            del self._hot_cache[session_id]
            self._backing_blobs.pop(session_id, None)
            return None

        raw = self._backing_blobs.get(session_id)
        if raw is None:
            return None
        restored = decode_snapshot(raw)
        self._hot_cache[session_id] = _CachedSession(
            payload=restored,
            expires_at=now + self._ttl_seconds,
            revision=1,
        )
        return dict(restored)

    def evict_hot(self, session_id: str) -> None:
        self._hot_cache.pop(session_id, None)
