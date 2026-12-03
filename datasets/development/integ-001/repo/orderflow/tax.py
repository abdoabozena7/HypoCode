from __future__ import annotations


def calculate_sales_tax(taxable_cents: int, rate_bps: int) -> int:
    """Compute sales tax in cents from basis points (e.g., 800 bps = 8.00%)."""
    if taxable_cents < 0 or rate_bps < 0:
        raise ValueError("Taxable amount and rate must be non-negative")
    return (taxable_cents * rate_bps + 5_000) // 10_000
