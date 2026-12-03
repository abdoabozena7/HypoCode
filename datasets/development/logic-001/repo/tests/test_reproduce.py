from tierbill import generate_invoice, standard_api_plan


def test_within_first_free_bracket() -> None:
    inv = generate_invoice(standard_api_plan(), total_units=650)
    assert inv.usage_fee_cents == 0
    assert inv.total_cents == 1000


def test_exact_bracket_boundary_and_second_tier_allocation() -> None:
    plan = standard_api_plan()

    at_boundary = generate_invoice(plan, total_units=1000)
    assert at_boundary.usage_fee_cents == 0
    assert [ln.units for ln in at_boundary.lines] == [1000, 0, 0]

    in_growth = generate_invoice(plan, total_units=1500)
    assert [ln.units for ln in in_growth.lines] == [1000, 500, 0]
    assert in_growth.usage_fee_cents == 500 * 5
