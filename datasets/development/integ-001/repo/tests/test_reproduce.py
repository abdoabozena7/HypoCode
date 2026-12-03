from orderflow import LedgerBook, LineItem, finalize_checkout


def test_half50_promo_and_no_promo_orders_succeed() -> None:
    ledger = LedgerBook()
    no_promo = finalize_checkout(
        "ord-1",
        [LineItem("book", 2_000, 2)],
        tax_rate_bps=1_000,
        ledger=ledger,
    )
    assert no_promo.total_cents == 4_400

    half = finalize_checkout(
        "ord-2",
        [LineItem("headphones", 10_000, 1)],
        tax_rate_bps=1_000,
        ledger=ledger,
        promo_code="HALF50",
    )
    assert half.discount_cents == 5_000
    assert half.net_subtotal_cents == 5_000
    assert half.total_cents == 5_500


def test_twenty_percent_promo_charges_eighty_percent_plus_tax() -> None:
    ledger = LedgerBook()
    receipt = finalize_checkout(
        "ord-3",
        [LineItem("monitor", 10_000, 1)],
        tax_rate_bps=1_000,
        ledger=ledger,
        promo_code="SAVE20",
    )
    assert receipt.gross_subtotal_cents == 10_000
    assert receipt.discount_cents == 2_000
    assert receipt.net_subtotal_cents == 8_000
    assert receipt.tax_cents == 800
    assert receipt.total_cents == 8_800
    assert ledger.get_entry("ord-3").charged_total_cents == 8_800
