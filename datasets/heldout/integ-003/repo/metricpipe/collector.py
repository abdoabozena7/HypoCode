from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MetricSample:
    route: str
    value: float
    unit: str = "ms"


class LatencyCollector:
    def __init__(self) -> None:
        self._by_route: dict[str, list[MetricSample]] = {}

    def record_seconds(self, route: str, duration_seconds: float) -> None:
        if duration_seconds < 0:
            raise ValueError("duration_seconds must be non-negative")
        sample = MetricSample(route=route, value=duration_seconds * 1_000.0, unit="ms")
        self._by_route.setdefault(route, []).append(sample)

    def record_raw(self, route: str, value: float, unit: str = "ms") -> None:
        if unit not in ("ms", "s"):
            raise ValueError(f"Unsupported latency unit: {unit!r}")
        if value < 0:
            raise ValueError("value must be non-negative")
        self._by_route.setdefault(route, []).append(MetricSample(route=route, value=value, unit=unit))

    def drain_route(self, route: str) -> list[MetricSample]:
        return list(self._by_route.pop(route, []))
