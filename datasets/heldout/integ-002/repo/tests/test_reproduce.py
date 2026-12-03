from hookauth import sign_webhook, verify_webhook


def test_anonymous_ping_webhook_roundtrip_verifies() -> None:
    secret = "whsec_test_secret"
    payload = {"ok": True}
    headers = sign_webhook(secret, payload, timestamp=1_700_000_000)
    verified_event = verify_webhook(secret, payload, headers, now=1_700_000_050)
    assert verified_event == ""


def test_typed_domain_event_webhook_roundtrip_verifies() -> None:
    secret = "whsec_prod_9981"
    payload = {"invoice_id": "inv_42", "amount_cents": 19_900, "currency": "USD"}
    headers = sign_webhook(
        secret,
        payload,
        timestamp=1_700_000_100,
        event_type="invoice.paid",
    )
    proxy_headers = {k.lower(): v for k, v in headers.items()}

    verified_event = verify_webhook(
        secret,
        {"currency": "USD", "invoice_id": "inv_42", "amount_cents": 19_900},
        proxy_headers,
        now=1_700_000_120,
    )
    assert verified_event == "invoice.paid"
