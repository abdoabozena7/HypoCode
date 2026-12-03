from __future__ import annotations

from typing import Any, Mapping

from netconf.schema import ClientTimeoutConfig
from netconf.units import parse_duration_ms, parse_duration_seconds

_PROFILE_DEFAULTS: dict[str, dict[str, str]] = {
    "fast": {"connect_timeout": "250ms", "read_timeout": "500ms", "total_timeout": "1000ms"},
    "standard": {"connect_timeout": "1s", "read_timeout": "3s", "total_timeout": "5s"},
}


def build_timeout_config(
    overrides: Mapping[str, Any] | None = None,
    profile: str = "standard",
) -> ClientTimeoutConfig:
    if profile not in _PROFILE_DEFAULTS:
        raise KeyError(f"Unknown timeout profile: {profile}")

    merged: dict[str, Any] = dict(_PROFILE_DEFAULTS[profile])
    if overrides:
        for key in ("connect_timeout", "read_timeout", "total_timeout"):
            if key in overrides and overrides[key] is not None:
                merged[key] = overrides[key]

    connect_ms = parse_duration_ms(merged["connect_timeout"])
    read_ms = parse_duration_ms(merged["read_timeout"])
    total_ms = (
        int(parse_duration_seconds(merged["total_timeout"]))
        if overrides and "total_timeout" in overrides
        else parse_duration_ms(merged["total_timeout"])
    )

    cfg = ClientTimeoutConfig(
        connect_timeout_ms=connect_ms,
        read_timeout_ms=read_ms,
        total_timeout_ms=total_ms,
    )
    cfg.validate()
    return cfg
