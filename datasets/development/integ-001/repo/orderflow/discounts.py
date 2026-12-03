from __future__ import annotations

_PROMO_RATES_PCT: dict[str, int] = {
    "WELCOME10": 10,
    "SAVE20": 20,
    "SPRING25": 25,
    "HALF50": 50,
}


def compute_promo_cents(subtotal_cents: int, promo_code: str | None) -> tuple[int, int]:
    """Return (discount_cents, net_subtotal_cents) for the given subtotal and promo code."""
    if subtotal_cents < 0:
        raise ValueError("subtotal_cents cannot be negative")
    if not promo_code:
        return 0, subtotal_cents

    normalized = promo_code.strip().upper()
    if normalized not in _PROMO_RATES_PCT:
        raise KeyError(f"Unknown promo code: {promo_code}")

    pct = _PROMO_RATES_PCT[normalized]
    discount_cents = (subtotal_cents * pct) // 100
    net_subtotal_cents = subtotal_cents - discount_cents
    return discount_cents, net_subtotal_cents
