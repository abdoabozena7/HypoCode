# HypoCode Benchmark Comparison (`c3_frozen_unseen_gemma4`)

- **Split**: `heldout`
- **Provider / Model**: `ollama` / `gemma4:e4b`
- **Repeats per Case**: `1`
- **Created At**: `2026-12-04T21:31:16.441705+00:00`
- **Disclaimer**: Development/held-out is an engineering evaluation split and does not guarantee that a pretrained model never encountered public bugs during training.

## Strategy Aggregate Metrics

| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `conventional` | 5 | 3 | 0 | 2 | 0.0% (0/3) | 33.3% (1/3) | 33.3% (1/3) | 66.7% (2/3) | 0.00 | 16.33 | 11.67 | 1.33 | null | 64.80s | 116582 / 11219 |
| `hypothesis` | 5 | 5 | 0 | 0 | 0.0% (0/5) | 60.0% (3/5) | 40.0% (2/5) | 60.0% (3/5) | 1.80 | 14.60 | 11.40 | 0.20 | 34.21s | 106.94s | 209107 / 32364 |
| `hypocode` | 5 | 4 | 0 | 1 | 25.0% (1/4) | 100.0% (4/4) | 0.0% (0/4) | 75.0% (3/4) | 1.75 | 17.50 | 5.00 | 2.00 | 33.45s | 52.21s | 74331 / 10619 |

## Resource Efficiency & Sustainability Accounting (All Attempted Runs Included)

| Strategy | Verified Fixes | Total Tokens (All Runs) | Tokens / Verified Fix | Total Time (All Runs) | Seconds / Verified Fix | Model Calls / Verified Fix | Wasted Edits (Unverified Runs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `conventional` | 0/5 | 163828 | null | 293.24s | null | null | 5 |
| `hypothesis` | 0/5 | 241471 | null | 534.69s | null | null | 1 |
| `hypocode` | 1/5 | 90063 | 90063.00 | 236.66s | 236.66s | 22.00 | 7 |

## Per-Case Results

| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `real-006` | `real_world` | `conventional` | 1 | `infrastructure_error` | `False` | `False` (0.00) | 0 | 7 | 1 | Provider error in VERIFY: Failed to parse valid JSON object or array from model response. |
| `real-006` | `real_world` | `hypothesis` | 1 | `failed_verification` | `False` | `True` (0.15) | 3 | 23 | 1 | Repair attempt 2 failed to apply cleanly: Patch introduced Python SyntaxError in pysnooper/utils.py at line 53: invalid syntax (check indentation and JSON backslash escaping) |
| `real-006` | `real_world` | `hypocode` | 1 | `failed_verification` | `False` | `True` (0.70) | 2 | 23 | 2 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
| `real-007` | `real_world` | `conventional` | 1 | `inconclusive` | `False` | `False` (0.00) | 0 | 21 | 0 | Rejected patch targeting test file(s): tests/test_hooks.py |
| `real-007` | `real_world` | `hypothesis` | 1 | `failed_verification` | `False` | `True` (0.67) | 1 | 13 | 0 | Repair attempt 2 rejected for modifying test files: tests/test_hooks.py. |
| `real-007` | `real_world` | `hypocode` | 1 | `failed_verification` | `False` | `True` (0.12) | 2 | 15 | 0 | Repair attempt 2 rejected for modifying test files: tests/test_hooks.py. |
| `real-008` | `real_world` | `conventional` | 1 | `infrastructure_error` | `False` | `True` (0.55) | 0 | 6 | 0 | Provider error in EXECUTE: Failed to parse valid JSON object or array from model response. |
| `real-008` | `real_world` | `hypothesis` | 1 | `inconclusive` | `False` | `False` (0.00) | 4 | 16 | 0 | Investigation budget exhausted without supporting a root-cause hypothesis. |
| `real-008` | `real_world` | `hypocode` | 1 | `infrastructure_error` | `False` | `False` (0.00) | 0 | 10 | 0 | Provider error in PLAN_EXPERIMENTS: Ollama returned HTTP 500: {"error":"prediction aborted, token repeat limit reached"} |
| `config-003` | `config_errors` | `conventional` | 1 | `failed_verification` | `False` | `True` (0.85) | 0 | 14 | 2 | Reproduction command failed after conventional patch.; Both visible and independent clean-room suites failed |
| `config-003` | `config_errors` | `hypothesis` | 1 | `failed_verification` | `False` | `True` (0.15) | 1 | 14 | 0 | Repair attempt 2 failed to apply cleanly: Edit #1 is a no-op (old_text == new_text) |
| `config-003` | `config_errors` | `hypocode` | 1 | `verified_fixed` | `True` | `True` (1.00) | 2 | 15 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `integ-003` | `multifile_integration` | `conventional` | 1 | `failed_verification` | `False` | `False` (0.00) | 0 | 14 | 2 | Reproduction command failed after conventional patch.; Both visible and independent clean-room suites failed |
| `integ-003` | `multifile_integration` | `hypothesis` | 1 | `inconclusive` | `False` | `False` (0.00) | 0 | 7 | 0 | Wall-clock budget of 270.0s exceeded (283.14s). |
| `integ-003` | `multifile_integration` | `hypocode` | 1 | `failed_verification` | `False` | `True` (1.00) | 1 | 17 | 5 | Repair attempt 2 failed to apply cleanly: Edit #1 failed: old_text matched 2 locations in metricpipe/aggregator.py; must be unique |
