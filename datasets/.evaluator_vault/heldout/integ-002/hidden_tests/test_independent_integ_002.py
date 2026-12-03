import pytest
from hookauth import SignatureVerificationError, sign_webhook, verify_webhook


def test_event_spoofing_in_header_is_rejected_by_hmac() -> None:
    secret = "whsec_spoof_guard"
    payload = {"user_id": "u_9"}
    headers = sign_webhook(secret, payload, timestamp=5000, event_type="user.created")
    tampered = dict(headers)
    tampered["X-Webhook-Event"] = "user.deleted"

    with pytest.raises(SignatureVerificationError):
        verify_webhook(secret, payload, tampered, now=5010)


def test_stale_timestamp_outside_tolerance_is_rejected() -> None:
    secret = "whsec_replay"
    payload = {"status": "paid"}
    headers = sign_webhook(secret, payload, timestamp=1000, event_type="order.paid")

    with pytest.raises(SignatureVerificationError):
        verify_webhook(secret, payload, headers, now=2000, tolerance_seconds=300)


def test_payload_mutation_is_rejected() -> None:
    secret = "whsec_integrity"
    headers = sign_webhook(
        secret,
        {"amount": 500, "meta": {"tier": "basic"}},
        timestamp=3000,
        event_type="charge.succeeded",
    )
    with pytest.raises(SignatureVerificationError):
        verify_webhook(
            secret,
            {"amount": 5000, "meta": {"tier": "basic"}},
            headers,
            now=3050,
        )
