# HypoCode Benchmark Comparison (`frozen_realworld_bugsinpy_qwen7b`)

- **Split**: `heldout`
- **Provider / Model**: `ollama` / `qwen2.5-coder:7b`
- **Repeats per Case**: `1`
- **Created At**: `2026-12-04T16:50:11.716308+00:00`
- **Disclaimer**: Development/held-out is an engineering evaluation split and does not guarantee that a pretrained model never encountered public bugs during training.

## Strategy Aggregate Metrics

| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `conventional` | 5 | 5 | 0 | 0 | 40.0% (2/5) | 100.0% (5/5) | 20.0% (1/5) | 40.0% (2/5) | 0.00 | 15.20 | 9.80 | 1.20 | null | 51.36s | 197710 / 4001 |
| `hypothesis` | 5 | 5 | 0 | 0 | 20.0% (1/5) | 40.0% (2/5) | 40.0% (2/5) | 40.0% (2/5) | 3.00 | 17.40 | 7.00 | 0.40 | 51.07s | 104.67s | 88539 / 10396 |
| `hypocode` | 5 | 5 | 0 | 0 | 20.0% (1/5) | 40.0% (2/5) | 40.0% (2/5) | 40.0% (2/5) | 3.00 | 17.60 | 3.80 | 0.40 | 47.05s | 86.41s | 82034 / 8309 |

## Resource Efficiency & Sustainability Accounting (All Attempted Runs Included)

| Strategy | Verified Fixes | Total Tokens (All Runs) | Tokens / Verified Fix | Total Time (All Runs) | Seconds / Verified Fix | Model Calls / Verified Fix | Wasted Edits (Unverified Runs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `conventional` | 2/5 | 201711 | 100855.50 | 256.79s | 128.39s | 24.50 | 4 |
| `hypothesis` | 1/5 | 98935 | 98935.00 | 523.35s | 523.35s | 35.00 | 1 |
| `hypocode` | 1/5 | 90343 | 90343.00 | 432.07s | 432.07s | 19.00 | 1 |

## Per-Case Results

| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `real-001` | `real_world` | `conventional` | 1 | `verified_fixed` | `True` | `True` (0.85) | 0 | 10 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `real-001` | `real_world` | `hypothesis` | 1 | `verified_fixed` | `True` | `True` (1.00) | 1 | 14 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `real-001` | `real_world` | `hypocode` | 1 | `verified_fixed` | `True` | `True` (1.00) | 1 | 14 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `real-002` | `real_world` | `conventional` | 1 | `verified_fixed` | `True` | `True` (0.85) | 0 | 18 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `real-002` | `real_world` | `hypothesis` | 1 | `inconclusive` | `False` | `False` (0.00) | 6 | 22 | 0 | Investigation budget exhausted without supporting a root-cause hypothesis. |
| `real-002` | `real_world` | `hypocode` | 1 | `inconclusive` | `False` | `False` (0.00) | 6 | 22 | 0 | Investigation budget exhausted without supporting a root-cause hypothesis. |
| `real-003` | `real_world` | `conventional` | 1 | `failed_verification` | `False` | `True` (0.85) | 0 | 14 | 2 | Reproduction command failed after conventional patch.; Both visible and independent clean-room suites failed |
| `real-003` | `real_world` | `hypothesis` | 1 | `failed_verification` | `False` | `True` (0.93) | 1 | 16 | 1 | Repair attempt 2 failed to apply cleanly: Repair proposal missing target file_path or unified_diff. |
| `real-003` | `real_world` | `hypocode` | 1 | `failed_verification` | `False` | `True` (0.93) | 1 | 17 | 1 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
| `real-004` | `real_world` | `conventional` | 1 | `failed_verification` | `False` | `True` (0.85) | 0 | 12 | 2 | Reproduction command failed after conventional patch.; Both visible and independent clean-room suites failed |
| `real-004` | `real_world` | `hypothesis` | 1 | `failed_verification` | `False` | `False` (0.00) | 1 | 13 | 0 | Repair attempt 2 failed to apply cleanly: Repair proposal missing target file_path or unified_diff. |
| `real-004` | `real_world` | `hypocode` | 1 | `failed_verification` | `False` | `False` (0.00) | 1 | 13 | 0 | Repair attempt 2 failed to apply cleanly: Repair proposal missing target file_path or unified_diff. |
| `real-005` | `real_world` | `conventional` | 1 | `inconclusive` | `False` | `True` (0.85) | 0 | 22 | 0 | Edit #1 failed: old_text not found in youtube_dl/extractor/common.py (Closest verbatim lines 1384-1390 in youtube_dl/extractor/common.py:                 'preference': preference,             }]          groups = {}         last_stream_inf = {}          def extract_media(x_media_line): Ensure exact quotes and double-escaped JSON backslashes.) |
| `real-005` | `real_world` | `hypothesis` | 1 | `inconclusive` | `False` | `False` (0.00) | 6 | 22 | 0 | Investigation budget exhausted without supporting a root-cause hypothesis. |
| `real-005` | `real_world` | `hypocode` | 1 | `inconclusive` | `False` | `False` (0.00) | 6 | 22 | 0 | Investigation budget exhausted without supporting a root-cause hypothesis. |
