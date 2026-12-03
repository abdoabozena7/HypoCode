from __future__ import annotations

from dataclasses import dataclass

from tierbill.plans import UsageBracket


@dataclass(frozen=True)
class BracketAllocation:
    bracket_name: str
    units: int
    subtotal_cents: int


def allocate_bracket_units(
    total_units: int,
    brackets: tuple[UsageBracket, ...],
) -> list[BracketAllocation]:
    if total_units < 0:
        raise ValueError("total_units cannot be negative")

    allocations: list[BracketAllocation] = []
    for bracket in brackets:
        if total_units < bracket.start_unit:
            allocations.append(BracketAllocation(bracket.name, 0, 0))
            continue
        capped = total_units if bracket.end_unit is None else min(total_units, bracket.end_unit)
        units = (capped - bracket.start_unit) + (1 if bracket.start_unit > 0 else 0)
        allocations.append(
            BracketAllocation(
                bracket_name=bracket.name,
                units=units,
                subtotal_cents=units * bracket.unit_price_cents,
            )
        )
    return allocations
