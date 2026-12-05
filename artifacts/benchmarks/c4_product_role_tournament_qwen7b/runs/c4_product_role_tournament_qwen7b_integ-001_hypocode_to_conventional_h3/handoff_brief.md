# HypoCode Diagnostic Triage Brief — `integ-001`

- **Verdict**: **SAFE ABSTENTION — INCONCLUSIVE (Zero Unverified Source Edits Shipped)**
- **Execution Mode**: Live model `ollama / qwen2.5-coder:7b` (`strategy=hypocode`)
- **Reproduction Command**: `pytest -q tests/test_reproduce.py`
- **Resource Footprint**: `2` experiments • `2` model calls • `11` tool calls • `29.8s` • tokens: `4388`

## 1. Reported Symptom
> Orders without promo codes or with a 50% promo ('HALF50') charge the expected total, but orders using asymmetric percentage promos such as 'SAVE20' (20% off $100.00) charge $20.00 + tax instead of $80.00 + tax.

## 2. Hypothesis Elimination & Root-Cause Localization

| Hypothesis | Final Status | Decision Weight | Suspected Location | Evidence Summary |
| :--- | :---: | :---: | :--- | :--- |
| **H1** | `Supported` | `0.704` | orderflow/discounts.py, `compute_promo_cents()` | The `compute_promo_cents` function is incorrectly calculating the discount for asymmetric percentage promos. (+2 / -0 (EV-002, EV-003)) |
| **H2** | `Inconclusive` | `0.078` | orderflow/checkout.py, `finalize_checkout()` | There is an issue with how the `finalize_checkout` function handles the calculation of net subtotal and discount for asymmetric percentage promos. (+1 / -1 (EV-002, EV-003)) |
| **H3** | `Contradicted` | `0.000` | orderflow/tax.py, `calculate_sales_tax()` | The `calculate_sales_tax` function is incorrectly calculating the tax for the net subtotal, leading to an incorrect total. (+0 / -1 (EV-002)) |
| **H_UNK** | `Untested` | `0.217` | (open-world placeholder) | Unmodeled or alternative root cause not captured by the current explicit hypotheses. (+0 / -0 (none)) |

**Eliminated Candidate Hypotheses**: Falsified **1** competing hypothesis(es) (H3) via diagnostic checks prior to repair.

## 3. Executed Diagnostic Probes & Causal Validity

| Exp | Title | EIG (bits) | Score (EIG/Cost) | Scientific Validity | Traced Target Functions | Outcome |
| :--- | :--- | :---: | :---: | :---: | :--- | :--- |
| **E1** | Experiment to Discriminate H1 and H2 | `0.416` | `1.187` | `valid_evidence` | `orderflow/discounts.py:compute_promo_cents` | `matched_assertion (exit=0)` |
| **E2** | Experiment to Discriminate H3 | `0.369` | `1.055` | `valid_evidence` | `orderflow/tax.py:calculate_sales_tax` | `mismatched_assertion (exit=0)` |

## 4. Safe Abstention & Next Human Investigation Step

HypoCode **abstained from modifying source files** (`inconclusive`: Diagnostic-only investigation supported H1: The `compute_promo_cents` function is incorrectly calculating the discount for asymmetric percentage promos.).
Temporary `.hypocode_probes/` scripts were purged; the original source repository was never modified.
