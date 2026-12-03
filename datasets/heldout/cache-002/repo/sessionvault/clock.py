from __future__ import annotations


class MonotonicClock:
    def __init__(self, initial: float = 0.0) -> None:
        self._now = initial

    def now(self) -> float:
        return self._now

    def advance(self, seconds: float) -> float:
        if seconds < 0:
            raise ValueError("Cannot move monotonic clock backwards")
        self._now += seconds
        return self._now
