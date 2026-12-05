# HypoCode Diagnostic Triage Brief — `integ-001`

- **Verdict**: **SAFE ABSTENTION — INCONCLUSIVE (Zero Unverified Source Edits Shipped)**
- **Execution Mode**: Live model `ollama / gemma4:e4b` (`strategy=hypocode`)
- **Reproduction Command**: `pytest -q tests/test_reproduce.py`
- **Resource Footprint**: `2` experiments • `3` model calls • `11` tool calls • `37.6s` • tokens: `9570`

## 1. Reported Symptom
> Orders without promo codes or with a 50% promo ('HALF50') charge the expected total, but orders using asymmetric percentage promos such as 'SAVE20' (20% off $100.00) charge $20.00 + tax instead of $80.00 + tax.

## 2. Hypothesis Elimination & Root-Cause Localization

| Hypothesis | Final Status | Decision Weight | Suspected Location | Evidence Summary |
| :--- | :---: | :---: | :--- | :--- |
| **H1** | `Inconclusive` | `0.250` | orderflow/discounts.py, `compute_promo_cents()` | The `compute_promo_cents` function incorrectly calculates the discount amount for percentage-based promos like 'SAVE20'. It might be calculating the discount based on a fixed value or an incorrect base, leading to $20.00 (2000 cents) instead of 20% of the gross subtotal ($10,000 * 0.20 = 2000 cents). However, the test failure shows `assert receipt.discount_cents == 2_000` fails because the actual value is $8000 (8000 cents), suggesting the function might be calculating the discount as if it were a fixed amount or applying an incorrect multiplier/logic that results in double the expected discount, OR the test assertion itself is flawed regarding what `discount_cents` should represent when using percentage promos. (+0 / -0 (EV-002, EV-003)) |
| **H2** | `Inconclusive` | `0.250` | orderflow/checkout.py, `finalize_checkout()` | The logic within `finalize_checkout` in `orderflow/checkout.py` incorrectly handles the calculation flow when a promo code is present. Specifically, after calling `net_subtotal, discount_cents = compute_promo_cents(gross_subtotal, promo_code)`, it might be using an outdated or incorrect value for `net_subtotal` in subsequent calculations (like tax/total), even if `compute_promo_cents` returns the correct pair. The test failure suggests that while `discount_cents` is wrong (8000 vs 2000), the resulting `net_subtotal_cents` (which should be $8,000) might also be incorrectly derived or used. (+0 / -0 (EV-002, EV-003)) |
| **H3** | `Inconclusive` | `0.250` | orderflow/discounts.py, `compute_promo_cents()` | The contract between `compute_promo_cents` and the calling function (`finalize_checkout`) is violated regarding how 'SAVE20' should be processed. If 'SAVE20' implies a 20% discount, then for $10,000 gross subtotal, the discount must be 20% ($2,000). The test failure shows `assert receipt.discount_cents == 2_000` fails because the actual value is $8,000. This suggests that when 'SAVE20' is passed, `compute_promo_cents` returns a discount of 80% ($8,000) instead of 20% ($2,000). (+0 / -0 (EV-002, EV-003)) |
| **H_UNK** | `Untested` | `0.250` | (open-world placeholder) | Unmodeled or alternative root cause not captured by the current explicit hypotheses. (+0 / -0 (none)) |

## 3. Executed Diagnostic Probes & Causal Validity

| Exp | Title | EIG (bits) | Score (EIG/Cost) | Scientific Validity | Traced Target Functions | Outcome |
| :--- | :--- | :---: | :---: | :---: | :--- | :--- |
| **E1** | Test 'SAVE20' promo code calculation using a controlled environment. | `0.363` | `1.210` | `non_diagnostic` | `orderflow/discounts.py:compute_promo_cents` | `matched_assertion [non_diagnostic] (exit=0)` |
| **E2** | Test SAVE20 calculation using a controlled environment. | `0.326` | `0.932` | `non_diagnostic` | `orderflow/checkout.py:<genexpr>`, `orderflow/checkout.py:finalize_checkout`, `orderflow/discounts.py:compute_promo_cents` | `matched_assertion [non_diagnostic] (exit=0)` |

## 4. Safe Abstention & Next Human Investigation Step

HypoCode **abstained from modifying source files** (`inconclusive`: Investigation budget exhausted without supporting a root-cause hypothesis.).
Temporary `.hypocode_probes/` scripts were purged; the original source repository was never modified.
