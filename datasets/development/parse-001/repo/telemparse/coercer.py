from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TelemetryRow:
    host: str
    install_dir: str
    latency_ms: float
    status_code: int
    note: str


def coerce_row(columns: dict[str, str]) -> TelemetryRow:
    return TelemetryRow(
        host=columns["host"].strip(),
        install_dir=columns["install_dir"],
        latency_ms=float(columns["latency_ms"].strip()),
        status_code=int(columns["status_code"].strip()),
        note=columns["note"],
    )
