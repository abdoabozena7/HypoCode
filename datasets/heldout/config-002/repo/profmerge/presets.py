from __future__ import annotations

from typing import Any

_PRESETS: dict[str, dict[str, Any]] = {
    "starter": {
        "limits": {"max_connections": 10, "rate_per_min": 120},
        "features": {"audit_log": False, "webhooks": True},
        "allowed_scopes": ["read:items"],
    },
    "enterprise": {
        "limits": {"max_connections": 200, "rate_per_min": 5000},
        "features": {"audit_log": True, "webhooks": True},
        "allowed_scopes": ["read:items", "write:items", "admin:export"],
    },
}


def get_preset_template(preset_name: str) -> dict[str, Any]:
    if preset_name not in _PRESETS:
        raise KeyError(f"Unknown preset: {preset_name}")
    return dict(_PRESETS[preset_name])
