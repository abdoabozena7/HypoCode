import pytest
from tierbill import PricingPlan, UsageBracket, generate_invoice, standard_api_plan


def test_allocated_units_always_sum_to_total_units() -> None:
    plan = standard_api_plan()
    for qty in (0, 1, 999, 1000, 1001, 4999, 5000, 5001, 12345):
        inv = generate_invoice(plan, total_units=qty)
        assert sum(line.units for line in inv.lines) == qty


def test_scale_tier_above_5000_exact_math() -> None:
    inv = generate_invoice(standard_api_plan(), total_units=6200)
    assert [ln.units for ln in inv.lines] == [1000, 4000, 1200]
    expected_usage = 0 + (4000 * 5) + (1200 * 3)
    assert inv.usage_fee_cents == expected_usage
    assert inv.total_cents == 1000 + expected_usage


def test_custom_four_bracket_plan() -> None:
    custom = PricingPlan(
        plan_id="enterprise",
        base_fee_cents=0,
        brackets=(
            UsageBracket("t1", 0, 10, 100),
            UsageBracket("t2", 10, 25, 80),
            UsageBracket("t3", 25, 50, 50),
            UsageBracket("t4", 50, None, 20),
        ),
    )
    inv = generate_invoice(custom, 60)
    assert [ln.units for ln in inv.lines] == [10, 15, 25, 10]
    assert inv.total_cents == 10 * 100 + 15 * 80 + 25 * 50 + 10 * 20


def test_negative_quantity_raises_value_error() -> None:
    with pytest.raises(ValueError):
        generate_invoice(standard_api_plan(), total_units=-5)
