# HypoCode Benchmark Comparison (`live_qwen25coder_cache001`)

- **Split**: `development`
- **Provider / Model**: `ollama` / `qwen2.5-coder:3b`
- **Repeats per Case**: `1`
- **Created At**: `2026-12-03T21:12:48.601338+00:00`
- **Disclaimer**: Development/held-out is an engineering evaluation split and does not guarantee that a pretrained model never encountered public bugs during training.

## Strategy Aggregate Metrics

| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `conventional` | 1 | 1 | 0 | 0 | 0.0% (0/1) | 100.0% (1/1) | 0.0% (0/1) | 100.0% (1/1) | 0.00 | 25.00 | 20.00 | 1.00 | null | 30.79s | 51666 / 1419 |
| `hypothesis` | 1 | 1 | 0 | 0 | 0.0% (0/1) | 0.0% (0/1) | 0.0% (0/1) | 100.0% (1/1) | 1.00 | 14.00 | 5.00 | 1.00 | 15.44s | 21.59s | 8893 / 1771 |
| `hypocode` | 1 | 1 | 0 | 0 | 0.0% (0/1) | 0.0% (0/1) | 0.0% (0/1) | 100.0% (1/1) | 1.00 | 14.00 | 4.00 | 1.00 | 14.92s | 20.55s | 8519 / 1823 |

## Per-Case Results

| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `cache-001` | `caching_state` | `conventional` | 1 | `failed_verification` | `False` | `True` (0.85) | 0 | 25 | 1 | Reproduction command failed after conventional patch. |
| `cache-001` | `caching_state` | `hypothesis` | 1 | `failed_verification` | `False` | `False` (0.00) | 1 | 14 | 1 | Repair attempt 2 failed to apply cleanly: Edit #1 failed: old_text not found in flagcache/backend.py |
| `cache-001` | `caching_state` | `hypocode` | 1 | `failed_verification` | `False` | `False` (0.00) | 1 | 14 | 1 | Repair attempt 2 failed to apply cleanly: Edit #1 failed: old_text not found in flagcache/backend.py |
