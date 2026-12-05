# HypoCode Benchmark Comparison (`exp_p3_stage3_qwen7b_verify`)

- **Split**: `development`
- **Provider / Model**: `ollama` / `qwen2.5-coder:7b`
- **Repeats per Case**: `1`
- **Created At**: `2026-12-04T15:33:15.057425+00:00`
- **Disclaimer**: Development/held-out is an engineering evaluation split and does not guarantee that a pretrained model never encountered public bugs during training.

## Strategy Aggregate Metrics

| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `hypocode` | 2 | 2 | 0 | 0 | 50.0% (1/2) | 50.0% (1/2) | 50.0% (1/2) | 0.0% (0/2) | 3.50 | 16.50 | 3.50 | 0.50 | 48.79s | 78.56s | 13430 / 3866 |

## Resource Efficiency & Sustainability Accounting (All Attempted Runs Included)

| Strategy | Verified Fixes | Total Tokens (All Runs) | Tokens / Verified Fix | Total Time (All Runs) | Seconds / Verified Fix | Model Calls / Verified Fix | Wasted Edits (Unverified Runs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `hypocode` | 1/2 | 17296 | 17296.00 | 157.13s | 157.13s | 7.00 | 0 |

## Per-Case Results

| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `config-001` | `config_errors` | `hypocode` | 1 | `verified_fixed` | `True` | `True` (1.00) | 1 | 13 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `integ-001` | `multifile_integration` | `hypocode` | 1 | `inconclusive` | `False` | `False` (0.00) | 6 | 20 | 0 | Investigation budget exhausted without supporting a root-cause hypothesis. |
