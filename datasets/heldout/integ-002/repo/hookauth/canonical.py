from __future__ import annotations

import json
from typing import Any, Mapping


def canonical_json_bytes(payload: Mapping[str, Any]) -> bytes:
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return serialized.encode("utf-8")
