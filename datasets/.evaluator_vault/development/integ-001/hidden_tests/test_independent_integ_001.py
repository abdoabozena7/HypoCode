import pytest
from orderflow import (
    LedgerBook,
    LineItem,
    compute_promo_cents,
    finalize_checkout,
)


def test_compute_promo_cents_direct_contract_preserved() -> None:
    discount, net = compute_promo_cents(20_000, "SPRING25")
    assert discount == 5_000
    assert net == 15_000


def test_welcome10_and_spring25_multi_item_checkouts_reconcile() -> None:
    ledger = LedgerBook()
    items = [LineItem("seat", 3_000, 3), LineItem("addon", 1_000, 1)]

    r10 = finalize_checkout("ord-w10", items, tax_rate_bps=825, ledger=ledger, promo_code="welcome10")
    assert r10.discount_cents == 1_000
    assert r10.net_subtotal_cents == 9_000
    assert r10.tax_cents == 743
    assert r10.total_cents == 9_743

    r25 = finalize_checkout("ord-s25", items, tax_rate_bps=0, ledger=ledger, promo_code="SPRING25")
    assert r25.discount_cents == 2_500
    assert r25.net_subtotal_cents == 7_500
    assert r25.total_cents == 7_500


def test_unknown_promo_code_raises_key_error() -> None:
    ledger = LedgerBook()
    with pytest.raises(KeyError):
        finalize_checkout(
            "ord-bad",
            [LineItem("x", 1_000, 1)],
            tax_rate_bps=500,
            ledger=ledger,
            promo_code="INVALID99",
        )
