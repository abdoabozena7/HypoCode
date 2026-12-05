# HypoCode Benchmark Comparison (`cycle2_info_matched_ablation_qwen7b`)

- **Split**: `development`
- **Provider / Model**: `ollama` / `qwen2.5-coder:7b`
- **Repeats per Case**: `1`
- **Created At**: `2026-12-04T18:07:55.205973+00:00`
- **Disclaimer**: Development/held-out is an engineering evaluation split and does not guarantee that a pretrained model never encountered public bugs during training.

## Strategy Aggregate Metrics

| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `hypothesis` | 3 | 3 | 0 | 0 | 33.3% (1/3) | 33.3% (1/3) | 33.3% (1/3) | 33.3% (1/3) | 3.33 | 18.00 | 7.00 | 1.00 | 51.42s | 90.52s | 28107 / 6559 |
| `hypocode` | 3 | 3 | 0 | 0 | 100.0% (3/3) | 100.0% (3/3) | 0.0% (0/3) | 0.0% (0/3) | 1.67 | 15.00 | 3.00 | 1.00 | 44.76s | 57.80s | 18675 / 3963 |

## Resource Efficiency & Sustainability Accounting (All Attempted Runs Included)

| Strategy | Verified Fixes | Total Tokens (All Runs) | Tokens / Verified Fix | Total Time (All Runs) | Seconds / Verified Fix | Model Calls / Verified Fix | Wasted Edits (Unverified Runs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `hypothesis` | 1/3 | 34666 | 34666.00 | 271.55s | 271.55s | 21.00 | 2 |
| `hypocode` | 3/3 | 22638 | 7546.00 | 173.40s | 57.80s | 3.00 | 0 |

## Per-Case Results

| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `cache-001` | `caching_state` | `hypothesis` | 1 | `inconclusive` | `False` | `False` (0.00) | 6 | 20 | 0 | Investigation budget exhausted without supporting a root-cause hypothesis. |
| `cache-001` | `caching_state` | `hypocode` | 1 | `verified_fixed` | `True` | `True` (0.93) | 1 | 14 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `config-001` | `config_errors` | `hypothesis` | 1 | `failed_verification` | `False` | `False` (0.07) | 1 | 16 | 2 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
| `config-001` | `config_errors` | `hypocode` | 1 | `verified_fixed` | `True` | `True` (1.00) | 1 | 13 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `integ-001` | `multifile_integration` | `hypothesis` | 1 | `verified_fixed` | `True` | `True` (1.00) | 3 | 18 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `integ-001` | `multifile_integration` | `hypocode` | 1 | `verified_fixed` | `True` | `True` (1.00) | 3 | 18 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
