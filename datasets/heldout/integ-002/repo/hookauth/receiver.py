from __future__ import annotations

import hmac
from typing import Any, Mapping

from hookauth.canonical import canonical_json_bytes
from hookauth.headers import extract_webhook_headers
from hookauth.signer import compute_hmac_hex


class SignatureVerificationError(ValueError):
    """Raised when webhook signature or freshness check fails."""


def verify_webhook(
    secret: str,
    payload: Mapping[str, Any],
    raw_headers: Mapping[str, str],
    now: int,
    tolerance_seconds: int = 300,
) -> str:
    try:
        parsed = extract_webhook_headers(raw_headers)
    except ValueError as exc:
        raise SignatureVerificationError(str(exc)) from exc

    if abs(now - parsed.timestamp) > tolerance_seconds:
        raise SignatureVerificationError("Webhook timestamp outside replay tolerance")

    expected = compute_hmac_hex(
        secret=secret,
        timestamp=parsed.timestamp,
        event_type=parsed.event_type,
        body_bytes=canonical_json_bytes(payload),
    )
    if not hmac.compare_digest(expected, parsed.signature_hex):
        raise SignatureVerificationError("Webhook HMAC signature mismatch")

    return parsed.event_type
