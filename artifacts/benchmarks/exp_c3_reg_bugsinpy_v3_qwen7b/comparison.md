# HypoCode Benchmark Comparison (`exp_c3_reg_bugsinpy_v3_qwen7b`)

- **Split**: `heldout`
- **Provider / Model**: `ollama` / `qwen2.5-coder:7b`
- **Repeats per Case**: `1`
- **Created At**: `2026-12-04T20:14:19.181901+00:00`
- **Disclaimer**: Development/held-out is an engineering evaluation split and does not guarantee that a pretrained model never encountered public bugs during training.

## Strategy Aggregate Metrics

| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `hypocode` | 2 | 2 | 0 | 0 | 50.0% (1/2) | 100.0% (2/2) | 0.0% (0/2) | 50.0% (1/2) | 3.50 | 23.00 | 6.00 | 0.50 | 58.12s | 132.58s | 54175 / 4993 |

## Resource Efficiency & Sustainability Accounting (All Attempted Runs Included)

| Strategy | Verified Fixes | Total Tokens (All Runs) | Tokens / Verified Fix | Total Time (All Runs) | Seconds / Verified Fix | Model Calls / Verified Fix | Wasted Edits (Unverified Runs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `hypocode` | 1/2 | 59168 | 59168.00 | 265.15s | 265.15s | 12.00 | 0 |

## Per-Case Results

| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `real-002` | `real_world` | `hypocode` | 1 | `verified_fixed` | `True` | `True` (0.85) | 6 | 27 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `real-004` | `real_world` | `hypocode` | 1 | `failed_verification` | `False` | `True` (1.00) | 1 | 19 | 0 | Repair attempt 2 failed to apply cleanly: Edit #1 is a no-op (old_text == new_text) |
