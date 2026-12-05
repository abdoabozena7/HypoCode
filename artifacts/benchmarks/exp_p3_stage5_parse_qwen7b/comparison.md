# HypoCode Benchmark Comparison (`exp_p3_stage5_parse_qwen7b`)

- **Split**: `development`
- **Provider / Model**: `ollama` / `qwen2.5-coder:7b`
- **Repeats per Case**: `1`
- **Created At**: `2026-12-04T15:41:42.547549+00:00`
- **Disclaimer**: Development/held-out is an engineering evaluation split and does not guarantee that a pretrained model never encountered public bugs during training.

## Strategy Aggregate Metrics

| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `hypocode` | 1 | 1 | 0 | 0 | 0.0% (0/1) | 100.0% (1/1) | 0.0% (0/1) | 100.0% (1/1) | 2.00 | 14.00 | 4.00 | 0.00 | 45.25s | 54.27s | 7866 / 1477 |

## Resource Efficiency & Sustainability Accounting (All Attempted Runs Included)

| Strategy | Verified Fixes | Total Tokens (All Runs) | Tokens / Verified Fix | Total Time (All Runs) | Seconds / Verified Fix | Model Calls / Verified Fix | Wasted Edits (Unverified Runs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `hypocode` | 0/1 | 9343 | null | 54.27s | null | null | 0 |

## Per-Case Results

| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `parse-001` | `data_parsing` | `hypocode` | 1 | `failed_verification` | `False` | `True` (0.93) | 2 | 14 | 0 | Repair attempt 2 failed to apply cleanly: Edit #1 failed: old_text not found in telemparse/lexer.py |
