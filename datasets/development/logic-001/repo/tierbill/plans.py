from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class UsageBracket:
    name: str
    start_unit: int
    end_unit: int | None
    unit_price_cents: int


@dataclass(frozen=True)
class PricingPlan:
    plan_id: str
    base_fee_cents: int
    brackets: tuple[UsageBracket, ...]


def standard_api_plan() -> PricingPlan:
    return PricingPlan(
        plan_id="api-standard",
        base_fee_cents=1000,
        brackets=(
            UsageBracket("free_tier", start_unit=0, end_unit=1000, unit_price_cents=0),
            UsageBracket("growth_tier", start_unit=1000, end_unit=5000, unit_price_cents=5),
            UsageBracket("scale_tier", start_unit=5000, end_unit=None, unit_price_cents=3),
        ),
    )
