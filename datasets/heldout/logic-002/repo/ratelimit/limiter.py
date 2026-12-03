from __future__ import annotations

from dataclasses import dataclass

from ratelimit.bucket import WindowBucket
from ratelimit.policy import RatePolicy


@dataclass(frozen=True)
class Decision:
    allowed: bool
    remaining: int
    retry_after: float


class SlidingWindowLimiter:
    def __init__(self, policy: RatePolicy) -> None:
        self._policy = policy
        self._buckets: dict[str, WindowBucket] = {}

    def check_and_consume(self, key: str, now: float) -> Decision:
        bucket = self._buckets.setdefault(key, WindowBucket())
        bucket.prune(now, self._policy.window_seconds)

        if bucket.count() >= self._policy.max_requests:
            oldest_ts = bucket.oldest()
            wait = 0.0 if oldest_ts is None else max(0.0, (oldest_ts + self._policy.window_seconds) - now)
            return Decision(allowed=False, remaining=0, retry_after=round(wait, 6))

        bucket.record(now)
        remaining = self._policy.max_requests - bucket.count()
        return Decision(allowed=True, remaining=remaining, retry_after=0.0)
