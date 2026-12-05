# HypoCode Benchmark Comparison (`exp_c3_reg_bugsinpy_v2_qwen7b`)

- **Split**: `heldout`
- **Provider / Model**: `ollama` / `qwen2.5-coder:7b`
- **Repeats per Case**: `1`
- **Created At**: `2026-12-04T20:06:25.317200+00:00`
- **Disclaimer**: Development/held-out is an engineering evaluation split and does not guarantee that a pretrained model never encountered public bugs during training.

## Strategy Aggregate Metrics

| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `hypocode` | 4 | 4 | 0 | 0 | 25.0% (1/4) | 75.0% (3/4) | 25.0% (1/4) | 50.0% (2/4) | 3.75 | 26.50 | 8.25 | 0.75 | 98.34s | 190.26s | 139057 / 16611 |

## Resource Efficiency & Sustainability Accounting (All Attempted Runs Included)

| Strategy | Verified Fixes | Total Tokens (All Runs) | Tokens / Verified Fix | Total Time (All Runs) | Seconds / Verified Fix | Model Calls / Verified Fix | Wasted Edits (Unverified Runs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `hypocode` | 1/4 | 155668 | 155668.00 | 761.04s | 761.04s | 33.00 | 2 |

## Per-Case Results

| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `real-001` | `real_world` | `hypocode` | 1 | `verified_fixed` | `True` | `True` (0.15) | 6 | 25 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `real-002` | `real_world` | `hypocode` | 1 | `inconclusive` | `False` | `False` (0.00) | 2 | 14 | 0 | Wall-clock budget of 360.0s exceeded (368.53s). |
| `real-003` | `real_world` | `hypocode` | 1 | `failed_verification` | `False` | `True` (0.55) | 6 | 33 | 2 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
| `real-004` | `real_world` | `hypocode` | 1 | `failed_verification` | `False` | `True` (1.00) | 1 | 34 | 0 | Repair attempt 1 failed to apply cleanly: Edit #1 is a no-op (old_text == new_text) |
