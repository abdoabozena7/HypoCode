from __future__ import annotations

from collections import deque


class WindowBucket:
    def __init__(self) -> None:
        self._timestamps: deque[float] = deque()

    def prune(self, now: float, window_seconds: float) -> None:
        cutoff = now - window_seconds
        while self._timestamps and self._timestamps[0] < cutoff:
            self._timestamps.popleft()

    def count(self) -> int:
        return len(self._timestamps)

    def oldest(self) -> float | None:
        return self._timestamps[0] if self._timestamps else None

    def record(self, now: float) -> None:
        self._timestamps.append(now)
