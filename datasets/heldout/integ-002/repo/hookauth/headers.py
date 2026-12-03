from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping


@dataclass(frozen=True)
class WebhookHeaders:
    timestamp: int
    event_type: str
    signature_hex: str


def extract_webhook_headers(raw_headers: Mapping[str, str]) -> WebhookHeaders:
    lowered = {k.strip().lower(): v.strip() for k, v in raw_headers.items()}

    if "x-webhook-timestamp" not in lowered:
        raise ValueError("Missing X-Webhook-Timestamp header")
    if "x-webhook-signature" not in lowered:
        raise ValueError("Missing X-Webhook-Signature header")

    sig_raw = lowered["x-webhook-signature"]
    if not sig_raw.startswith("v1="):
        raise ValueError("Unsupported webhook signature version")

    return WebhookHeaders(
        timestamp=int(lowered["x-webhook-timestamp"]),
        event_type=lowered.get("x-webhook-event-type", ""),
        signature_hex=sig_raw[3:],
    )
