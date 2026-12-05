# HypoCode Benchmark Comparison (`c3_unseen_realworld_480s_qwen7b`)

- **Split**: `heldout`
- **Provider / Model**: `ollama` / `qwen2.5-coder:7b`
- **Repeats per Case**: `1`
- **Created At**: `2026-12-04T23:15:57.809833+00:00`
- **Disclaimer**: Development/held-out is an engineering evaluation split and does not guarantee that a pretrained model never encountered public bugs during training.

## Strategy Aggregate Metrics

| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `hypocode` | 4 | 4 | 0 | 0 | 0.0% (0/4) | 75.0% (3/4) | 0.0% (0/4) | 100.0% (4/4) | 4.00 | 25.25 | 7.00 | 1.25 | 85.16s | 167.74s | 125040 / 12503 |

## Resource Efficiency & Sustainability Accounting (All Attempted Runs Included)

| Strategy | Verified Fixes | Total Tokens (All Runs) | Tokens / Verified Fix | Total Time (All Runs) | Seconds / Verified Fix | Model Calls / Verified Fix | Wasted Edits (Unverified Runs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `hypocode` | 0/4 | 137543 | null | 670.95s | null | null | 5 |

## Per-Case Results

| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `real-006` | `real_world` | `hypocode` | 1 | `failed_verification` | `False` | `False` (0.00) | 6 | 29 | 2 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
| `real-007` | `real_world` | `hypocode` | 1 | `failed_verification` | `False` | `True` (0.55) | 6 | 29 | 1 | Repair attempt 2 failed to apply cleanly: Repair proposal missing non-empty old_text/edits/unified_diff. |
| `real-008` | `real_world` | `hypocode` | 1 | `failed_verification` | `False` | `True` (0.93) | 2 | 21 | 0 | Repair attempt 2 failed to apply cleanly: Edit #1 is a no-op (old_text == new_text) |
| `real-009` | `real_world` | `hypocode` | 1 | `failed_verification` | `False` | `True` (1.00) | 2 | 22 | 2 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
