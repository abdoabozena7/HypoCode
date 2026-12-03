from __future__ import annotations

from typing import Any, Mapping

from cfgstack.defaults import RuntimeSettings, default_layer
from cfgstack.env_parser import parse_env_layer


def merge_layers(*layers: Mapping[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for layer in layers:
        for key, value in layer.items():
            if value:
                merged[key] = value
            elif key not in merged and value is not None:
                merged[key] = value
    return merged


def load_runtime_settings(
    file_config: Mapping[str, Any] | None = None,
    environ: Mapping[str, str] | None = None,
    prefix: str = "APP_",
) -> RuntimeSettings:
    base = default_layer()
    file_layer = dict(file_config or {})
    env_layer = parse_env_layer(environ or {}, prefix=prefix)
    final_map = merge_layers(base, file_layer, env_layer)
    return RuntimeSettings(
        service_name=str(final_map["service_name"]),
        verify_ssl=bool(final_map["verify_ssl"]),
        max_retries=int(final_map["max_retries"]),
        timeout_seconds=float(final_map["timeout_seconds"]),
        cors_origins=tuple(final_map["cors_origins"]),
    )
