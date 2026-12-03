from __future__ import annotations

import json
from typing import Any


def encode_snapshot(data: dict[str, Any]) -> str:
    return json.dumps(data, sort_keys=True)


def decode_snapshot(raw: str) -> dict[str, Any]:
    loaded = json.loads(raw)
    if not isinstance(loaded, dict):
        raise ValueError("Session snapshot must decode to a mapping")
    return loaded
