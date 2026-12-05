# HypoCode Benchmark Comparison (`exp_p3_stage3_gemma4_verify`)

- **Split**: `development`
- **Provider / Model**: `ollama` / `gemma4:e4b`
- **Repeats per Case**: `1`
- **Created At**: `2026-12-04T15:29:41.945341+00:00`
- **Disclaimer**: Development/held-out is an engineering evaluation split and does not guarantee that a pretrained model never encountered public bugs during training.

## Strategy Aggregate Metrics

| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `hypocode` | 2 | 2 | 0 | 0 | 50.0% (1/2) | 100.0% (2/2) | 0.0% (0/2) | 50.0% (1/2) | 2.00 | 15.00 | 4.50 | 0.50 | 30.59s | 47.62s | 21661 / 4949 |

## Resource Efficiency & Sustainability Accounting (All Attempted Runs Included)

| Strategy | Verified Fixes | Total Tokens (All Runs) | Tokens / Verified Fix | Total Time (All Runs) | Seconds / Verified Fix | Model Calls / Verified Fix | Wasted Edits (Unverified Runs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `hypocode` | 1/2 | 26610 | 26610.00 | 95.24s | 95.24s | 9.00 | 0 |

## Per-Case Results

| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `config-001` | `config_errors` | `hypocode` | 1 | `verified_fixed` | `True` | `True` (1.00) | 2 | 15 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `integ-001` | `multifile_integration` | `hypocode` | 1 | `failed_verification` | `False` | `True` (0.15) | 2 | 15 | 0 | Repair attempt 2 failed to apply cleanly: Edit #1 is a no-op (old_text == new_text) |
