from __future__ import annotations

from dataclasses import dataclass


class LedgerReconciliationError(ValueError):
    """Raised when debits and credits for an order do not balance."""


@dataclass(frozen=True)
class LedgerEntry:
    order_id: str
    gross_subtotal_cents: int
    discount_cents: int
    net_subtotal_cents: int
    tax_cents: int
    charged_total_cents: int


class LedgerBook:
    def __init__(self) -> None:
        self._entries: dict[str, LedgerEntry] = {}

    def post_order(
        self,
        order_id: str,
        gross_subtotal_cents: int,
        discount_cents: int,
        net_subtotal_cents: int,
        tax_cents: int,
        charged_total_cents: int,
    ) -> LedgerEntry:
        if gross_subtotal_cents - discount_cents != net_subtotal_cents:
            raise LedgerReconciliationError("Net subtotal does not equal gross minus discount")
        if net_subtotal_cents + tax_cents != charged_total_cents:
            raise LedgerReconciliationError("Charged total does not equal net subtotal plus tax")

        entry = LedgerEntry(
            order_id=order_id,
            gross_subtotal_cents=gross_subtotal_cents,
            discount_cents=discount_cents,
            net_subtotal_cents=net_subtotal_cents,
            tax_cents=tax_cents,
            charged_total_cents=charged_total_cents,
        )
        self._entries[order_id] = entry
        return entry

    def get_entry(self, order_id: str) -> LedgerEntry:
        return self._entries[order_id]
