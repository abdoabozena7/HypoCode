# HypoCode Benchmark Comparison (`c3_realworld_breadth_gemma4`)

- **Split**: `heldout`
- **Provider / Model**: `ollama` / `gemma4:e4b`
- **Repeats per Case**: `1`
- **Created At**: `2026-12-04T21:54:56.530394+00:00`
- **Disclaimer**: Development/held-out is an engineering evaluation split and does not guarantee that a pretrained model never encountered public bugs during training.

## Strategy Aggregate Metrics

| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `hypocode` | 3 | 2 | 0 | 1 | 0.0% (0/2) | 0.0% (0/2) | 100.0% (2/2) | 0.0% (0/2) | 2.00 | 15.50 | 12.00 | 0.00 | null | 116.77s | 128671 / 11786 |

## Resource Efficiency & Sustainability Accounting (All Attempted Runs Included)

| Strategy | Verified Fixes | Total Tokens (All Runs) | Tokens / Verified Fix | Total Time (All Runs) | Seconds / Verified Fix | Model Calls / Verified Fix | Wasted Edits (Unverified Runs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `hypocode` | 0/3 | 168339 | null | 338.54s | null | null | 0 |

## Per-Case Results

| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `real-009` | `real_world` | `hypocode` | 1 | `inconclusive` | `False` | `False` (0.00) | 2 | 15 | 0 | All concrete root-cause hypotheses were contradicted and revision budget was exhausted. |
| `real-003` | `real_world` | `hypocode` | 1 | `infrastructure_error` | `False` | `True` (1.00) | 4 | 20 | 0 | Provider error in REPAIR: Ollama returned HTTP 500: {"error":"prediction aborted, token repeat limit reached"} |
| `real-004` | `real_world` | `hypocode` | 1 | `inconclusive` | `False` | `False` (0.00) | 2 | 16 | 0 | Investigation budget exhausted without supporting a root-cause hypothesis. |
