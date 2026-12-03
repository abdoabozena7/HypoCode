from __future__ import annotations

import math
from dataclasses import dataclass

from metricpipe.collector import MetricSample


@dataclass(frozen=True)
class RouteSummary:
    route: str
    count: int
    p50: float
    p95: float
    max_value: float
    unit: str = "s"


def _percentile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = max(0, min(len(sorted_vals) - 1, math.ceil((q / 100.0) * len(sorted_vals)) - 1))
    return sorted_vals[idx]


def summarize_route(route: str, samples: list[MetricSample]) -> RouteSummary:
    if not samples:
        return RouteSummary(route=route, count=0, p50=0.0, p95=0.0, max_value=0.0, unit="ms")

    first_unit = samples[0].unit
    normalized: list[float] = []
    for sample in samples:
        if sample.unit == first_unit:
            normalized.append(sample.value)
        elif sample.unit == "s" and first_unit == "ms":
            normalized.append(sample.value * 1_000.0)
        elif sample.unit == "ms" and first_unit == "s":
            normalized.append(sample.value / 1_000.0)
        else:
            raise ValueError(f"Unsupported unit: {sample.unit!r}")

    ordered = sorted(normalized)
    return RouteSummary(
        route=route,
        count=len(ordered),
        p50=_percentile(ordered, 50.0),
        p95=_percentile(ordered, 95.0),
        max_value=ordered[-1],
    )
