# HypoCode Benchmark Comparison (`live_gemma4_cache001`)

- **Split**: `development`
- **Provider / Model**: `ollama` / `gemma4:e4b`
- **Repeats per Case**: `1`
- **Created At**: `2026-12-03T21:26:45.783950+00:00`
- **Disclaimer**: Development/held-out is an engineering evaluation split and does not guarantee that a pretrained model never encountered public bugs during training.

## Strategy Aggregate Metrics

| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `conventional` | 1 | 1 | 0 | 0 | 0.0% (0/1) | 100.0% (1/1) | 100.0% (1/1) | 0.0% (0/1) | 0.00 | 22.00 | 20.00 | 0.00 | null | 433.12s | 57101 / 5250 |
| `hypothesis` | 1 | 1 | 0 | 0 | 0.0% (0/1) | 100.0% (1/1) | 0.0% (0/1) | 100.0% (1/1) | 1.00 | 16.00 | 5.00 | 2.00 | 101.25s | 247.35s | 9936 / 2582 |
| `hypocode` | 1 | 1 | 0 | 0 | 100.0% (1/1) | 100.0% (1/1) | 0.0% (0/1) | 0.0% (0/1) | 1.00 | 13.00 | 3.00 | 1.00 | 78.91s | 135.90s | 6852 / 1110 |

## Per-Case Results

| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `cache-001` | `caching_state` | `conventional` | 1 | `inconclusive` | `False` | `True` (0.85) | 0 | 22 | 0 | Edit #1 failed: old_text not found in flagcache/resolver.py |
| `cache-001` | `caching_state` | `hypothesis` | 1 | `failed_verification` | `False` | `True` (0.93) | 1 | 16 | 2 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
| `cache-001` | `caching_state` | `hypocode` | 1 | `verified_fixed` | `True` | `True` (1.00) | 1 | 13 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
