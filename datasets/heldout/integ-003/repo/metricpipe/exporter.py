from __future__ import annotations

from metricpipe.aggregator import RouteSummary


def _to_ms(value: float, unit: str) -> float:
    if unit == "ms":
        return value
    if unit == "s":
        return value * 1_000.0
    raise ValueError(f"Unsupported summary unit: {unit!r}")


def render_latency_lines(summaries: list[RouteSummary]) -> list[str]:
    lines: list[str] = []
    for summary in summaries:
        p50_ms = _to_ms(summary.p50, summary.unit)
        p95_ms = _to_ms(summary.p95, summary.unit)
        max_ms = _to_ms(summary.max_value, summary.unit)
        lines.append(
            f'http_latency_ms{{route="{summary.route}"}} '
            f"count={summary.count} p50={p50_ms:.1f} p95={p95_ms:.1f} max={max_ms:.1f}"
        )
    return lines
