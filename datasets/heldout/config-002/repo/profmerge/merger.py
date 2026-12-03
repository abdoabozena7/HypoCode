from __future__ import annotations

from typing import Any, Mapping


def deep_merge(base: Mapping[str, Any], overrides: Mapping[str, Any]) -> dict[str, Any]:
    """Return a merged configuration dictionary without mutating input mappings."""
    result = dict(base)
    for key, override_val in overrides.items():
        existing = result.get(key)
        if isinstance(existing, dict) and isinstance(override_val, Mapping):
            existing.update(override_val)
            result[key] = existing
        elif isinstance(override_val, list):
            result[key] = list(override_val)
        else:
            result[key] = override_val
    return result
