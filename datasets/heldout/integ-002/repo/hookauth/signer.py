from __future__ import annotations

import hashlib
import hmac
from typing import Any, Mapping

from hookauth.canonical import canonical_json_bytes


def compute_hmac_hex(
    secret: str,
    timestamp: int,
    event_type: str,
    body_bytes: bytes,
) -> str:
    prefix = f"{timestamp}.{event_type}.".encode("utf-8")
    mac = hmac.new(secret.encode("utf-8"), prefix + body_bytes, hashlib.sha256)
    return mac.hexdigest()


def sign_webhook(
    secret: str,
    payload: Mapping[str, Any],
    timestamp: int,
    event_type: str = "",
) -> dict[str, str]:
    body = canonical_json_bytes(payload)
    digest = compute_hmac_hex(secret, timestamp=timestamp, event_type=event_type, body_bytes=body)
    return {
        "X-Webhook-Timestamp": str(timestamp),
        "X-Webhook-Event": event_type,
        "X-Webhook-Signature": f"v1={digest}",
    }
