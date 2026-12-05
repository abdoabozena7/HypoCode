# HypoCode Benchmark Comparison (`exp_c3_reg_bugsinpy_qwen7b`)

- **Split**: `heldout`
- **Provider / Model**: `ollama` / `qwen2.5-coder:7b`
- **Repeats per Case**: `1`
- **Created At**: `2026-12-04T19:49:26.661048+00:00`
- **Disclaimer**: Development/held-out is an engineering evaluation split and does not guarantee that a pretrained model never encountered public bugs during training.

## Strategy Aggregate Metrics

| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `hypocode` | 4 | 4 | 0 | 0 | 0.0% (0/4) | 25.0% (1/4) | 75.0% (3/4) | 25.0% (1/4) | 4.25 | 25.25 | 5.50 | 0.25 | 63.32s | 167.66s | 81905 / 15170 |

## Resource Efficiency & Sustainability Accounting (All Attempted Runs Included)

| Strategy | Verified Fixes | Total Tokens (All Runs) | Tokens / Verified Fix | Total Time (All Runs) | Seconds / Verified Fix | Model Calls / Verified Fix | Wasted Edits (Unverified Runs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `hypocode` | 0/4 | 97075 | null | 670.63s | null | null | 1 |

## Per-Case Results

| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `real-001` | `real_world` | `hypocode` | 1 | `inconclusive` | `False` | `False` (0.00) | 4 | 17 | 0 | Wall-clock budget of 300.0s exceeded (327.98s). |
| `real-002` | `real_world` | `hypocode` | 1 | `inconclusive` | `False` | `False` (0.00) | 6 | 24 | 0 | Investigation budget exhausted without supporting a root-cause hypothesis. |
| `real-003` | `real_world` | `hypocode` | 1 | `inconclusive` | `False` | `False` (0.00) | 6 | 25 | 0 | Investigation budget exhausted without supporting a root-cause hypothesis. |
| `real-004` | `real_world` | `hypocode` | 1 | `failed_verification` | `False` | `True` (1.00) | 1 | 35 | 1 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
