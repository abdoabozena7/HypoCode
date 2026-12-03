from __future__ import annotations

from dataclasses import dataclass

from tierbill.brackets import BracketAllocation, allocate_bracket_units
from tierbill.plans import PricingPlan


@dataclass(frozen=True)
class InvoiceSummary:
    plan_id: str
    total_units: int
    base_fee_cents: int
    usage_fee_cents: int
    total_cents: int
    lines: tuple[BracketAllocation, ...]


def generate_invoice(plan: PricingPlan, total_units: int) -> InvoiceSummary:
    lines = allocate_bracket_units(total_units, plan.brackets)
    usage_fee = sum(line.subtotal_cents for line in lines)
    return InvoiceSummary(
        plan_id=plan.plan_id,
        total_units=total_units,
        base_fee_cents=plan.base_fee_cents,
        usage_fee_cents=usage_fee,
        total_cents=plan.base_fee_cents + usage_fee,
        lines=tuple(lines),
    )
