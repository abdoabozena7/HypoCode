# HypoCode Benchmark Comparison (`c3_unseen_real009_480s_gemma4`)

- **Split**: `heldout`
- **Provider / Model**: `ollama` / `gemma4:e4b`
- **Repeats per Case**: `1`
- **Created At**: `2026-12-04T23:17:37.329048+00:00`
- **Disclaimer**: Development/held-out is an engineering evaluation split and does not guarantee that a pretrained model never encountered public bugs during training.

## Strategy Aggregate Metrics

| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `hypocode` | 1 | 1 | 0 | 0 | 0.0% (0/1) | 100.0% (1/1) | 0.0% (0/1) | 100.0% (1/1) | 2.00 | 16.00 | 7.00 | 0.00 | 61.06s | 90.84s | 36338 / 3332 |

## Resource Efficiency & Sustainability Accounting (All Attempted Runs Included)

| Strategy | Verified Fixes | Total Tokens (All Runs) | Tokens / Verified Fix | Total Time (All Runs) | Seconds / Verified Fix | Model Calls / Verified Fix | Wasted Edits (Unverified Runs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `hypocode` | 0/1 | 39670 | null | 90.84s | null | null | 0 |

## Per-Case Results

| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `real-009` | `real_world` | `hypocode` | 1 | `failed_verification` | `False` | `True` (0.85) | 2 | 16 | 0 | Repair attempt 2 failed to apply cleanly: Repair proposal missing target file_path or unified_diff. |
