from __future__ import annotations

import base64
import json


def encode_cursor(score: int, item_id: str) -> str:
    payload = json.dumps({"s": score, "id": item_id}, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii")


def decode_cursor(token: str) -> tuple[int, str]:
    raw = base64.urlsafe_b64decode(token.encode("ascii")).decode("utf-8")
    obj = json.loads(raw)
    return int(obj["s"]), str(obj["id"])
