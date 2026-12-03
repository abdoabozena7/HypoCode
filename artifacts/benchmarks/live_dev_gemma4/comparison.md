# HypoCode Benchmark Comparison (`live_dev_gemma4`)

- **Split**: `development`
- **Provider / Model**: `ollama` / `gemma4:e4b`
- **Repeats per Case**: `1`
- **Created At**: `2026-12-03T21:10:17.550326+00:00`
- **Disclaimer**: Development/held-out is an engineering evaluation split and does not guarantee that a pretrained model never encountered public bugs during training.

## Strategy Aggregate Metrics

| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `conventional` | 5 | 0 | 0 | 5 | N/A (0/0) | N/A (0/0) | N/A (0/0) | N/A (0/0) | null | null | null | null | null | null | null / null |
| `hypothesis` | 5 | 4 | 0 | 1 | 25.0% (1/4) | 25.0% (1/4) | 75.0% (3/4) | 0.0% (0/4) | 1.00 | 9.50 | 9.00 | 0.25 | 61.55s | 404.56s | 67801 / 28148 |
| `hypocode` | 5 | 4 | 0 | 1 | 50.0% (2/4) | 50.0% (2/4) | 25.0% (1/4) | 25.0% (1/4) | 1.50 | 12.25 | 5.00 | 0.50 | 63.74s | 203.95s | 41143 / 14124 |

## Per-Case Results

| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `cache-001` | `caching_state` | `conventional` | 1 | `infrastructure_error` | `False` | `True` (0.55) | 0 | 21 | 1 | Provider error in EXECUTE: Ollama returned HTTP 500: {"error":"prediction aborted, token repeat limit reached"} |
| `cache-001` | `caching_state` | `hypothesis` | 1 | `verified_fixed` | `True` | `True` (1.00) | 1 | 13 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `cache-001` | `caching_state` | `hypocode` | 1 | `verified_fixed` | `True` | `True` (1.00) | 1 | 13 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `parse-001` | `data_parsing` | `conventional` | 1 | `infrastructure_error` | `False` | `False` (0.00) | 0 | 4 | 0 | Provider error in EXECUTE: Ollama returned HTTP 500: {"error":"prediction aborted, token repeat limit reached"} |
| `parse-001` | `data_parsing` | `hypothesis` | 1 | `infrastructure_error` | `False` | `False` (0.00) | 2 | 10 | 0 | Provider error in PLAN_EXPERIMENTS: Ollama returned HTTP 500: {"error":"prediction aborted, token repeat limit reached"} |
| `parse-001` | `data_parsing` | `hypocode` | 1 | `infrastructure_error` | `False` | `False` (0.00) | 0 | 6 | 0 | Provider error in HYPOTHESIZE: Ollama returned HTTP 500: {"error":"prediction aborted, token repeat limit reached"} |
| `logic-001` | `boundary_logic` | `conventional` | 1 | `infrastructure_error` | `False` | `False` (0.00) | 0 | 6 | 0 | Provider error in EXECUTE: Failed to parse valid JSON object or array from model response. |
| `logic-001` | `boundary_logic` | `hypothesis` | 1 | `inconclusive` | `False` | `False` (0.00) | 0 | 6 | 0 | Wall-clock budget of 480.0s exceeded (495.94s). |
| `logic-001` | `boundary_logic` | `hypocode` | 1 | `verified_fixed` | `True` | `True` (1.00) | 1 | 12 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `config-001` | `config_errors` | `conventional` | 1 | `infrastructure_error` | `False` | `False` (0.00) | 0 | 5 | 0 | Provider error in EXECUTE: Failed to parse valid JSON object or array from model response. |
| `config-001` | `config_errors` | `hypothesis` | 1 | `inconclusive` | `False` | `False` (0.00) | 2 | 10 | 0 | Wall-clock budget of 480.0s exceeded (522.56s). |
| `config-001` | `config_errors` | `hypocode` | 1 | `inconclusive` | `False` | `False` (0.00) | 2 | 10 | 0 | Wall-clock budget of 480.0s exceeded (510.58s). |
| `integ-001` | `multifile_integration` | `conventional` | 1 | `infrastructure_error` | `False` | `False` (0.00) | 0 | 3 | 0 | Provider error in EXECUTE: Ollama returned HTTP 500: {"error":"prediction aborted, token repeat limit reached"} |
| `integ-001` | `multifile_integration` | `hypothesis` | 1 | `inconclusive` | `False` | `False` (0.00) | 1 | 9 | 0 | Wall-clock budget of 480.0s exceeded (510.57s). |
| `integ-001` | `multifile_integration` | `hypocode` | 1 | `failed_verification` | `False` | `False` (0.07) | 2 | 14 | 0 | Repair attempt 2 failed to apply cleanly: Edit #1 is a no-op (old_text == new_text) |
