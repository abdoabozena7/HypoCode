from __future__ import annotations

from dataclasses import dataclass

from orderflow.discounts import compute_promo_cents
from orderflow.ledger import LedgerBook
from orderflow.tax import calculate_sales_tax


@dataclass(frozen=True)
class LineItem:
    sku: str
    unit_price_cents: int
    quantity: int


@dataclass(frozen=True)
class OrderReceipt:
    order_id: str
    gross_subtotal_cents: int
    discount_cents: int
    net_subtotal_cents: int
    tax_cents: int
    total_cents: int


def finalize_checkout(
    order_id: str,
    items: list[LineItem],
    tax_rate_bps: int,
    ledger: LedgerBook,
    promo_code: str | None = None,
) -> OrderReceipt:
    gross_subtotal = sum(item.unit_price_cents * item.quantity for item in items)
    if promo_code:
        net_subtotal, discount_cents = compute_promo_cents(gross_subtotal, promo_code)
    else:
        discount_cents, net_subtotal = 0, gross_subtotal

    tax_cents = calculate_sales_tax(net_subtotal, tax_rate_bps)
    total_cents = net_subtotal + tax_cents

    ledger.post_order(
        order_id=order_id,
        gross_subtotal_cents=gross_subtotal,
        discount_cents=discount_cents,
        net_subtotal_cents=net_subtotal,
        tax_cents=tax_cents,
        charged_total_cents=total_cents,
    )
    return OrderReceipt(
        order_id=order_id,
        gross_subtotal_cents=gross_subtotal,
        discount_cents=discount_cents,
        net_subtotal_cents=net_subtotal,
        tax_cents=tax_cents,
        total_cents=total_cents,
    )
