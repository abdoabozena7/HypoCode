# HypoCode Benchmark Comparison (`smoke_dev_v1`)

> **WARNING — SCRIPTED SMOKE BENCHMARK (`is_scripted_smoke_benchmark=True`)**
> Executed with deterministic `ScriptedProvider`. These figures verify runtime
> state transitions, workspace resets, and clean-room evaluation infrastructure only;
> they do **not** represent live frontier/local model empirical accuracy.

- **Split**: `development`
- **Provider / Model**: `scripted` / `scripted-deterministic`
- **Repeats per Case**: `1`
- **Created At**: `2026-12-03T19:00:27.267142+00:00`
- **Disclaimer**: Development/held-out is an engineering evaluation split and does not guarantee that a pretrained model never encountered public bugs during training.

## Strategy Aggregate Metrics

| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `conventional` | 5 | 5 | 0 | 0 | 100.0% (5/5) | 100.0% (5/5) | 0.0% (0/5) | 0.0% (0/5) | 0.00 | 9.00 | 4.00 | 1.00 | null | 4.27s | null / null |
| `hypothesis` | 5 | 5 | 0 | 0 | 100.0% (5/5) | 100.0% (5/5) | 0.0% (0/5) | 0.0% (0/5) | 2.00 | 14.00 | 5.00 | 1.00 | 1.35s | 4.80s | null / null |
| `hypocode` | 5 | 5 | 0 | 0 | 100.0% (5/5) | 100.0% (5/5) | 0.0% (0/5) | 0.0% (0/5) | 1.00 | 12.40 | 3.00 | 1.00 | 1.13s | 4.65s | null / null |

## Per-Case Results

| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `cache-001` | `caching_state` | `conventional` | 1 | `verified_fixed` | `True` | `True` (0.85) | 0 | 9 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `cache-001` | `caching_state` | `hypothesis` | 1 | `verified_fixed` | `True` | `True` (1.00) | 2 | 15 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `cache-001` | `caching_state` | `hypocode` | 1 | `verified_fixed` | `True` | `True` (1.00) | 1 | 13 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `parse-001` | `data_parsing` | `conventional` | 1 | `verified_fixed` | `True` | `True` (0.85) | 0 | 9 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `parse-001` | `data_parsing` | `hypothesis` | 1 | `verified_fixed` | `True` | `True` (0.93) | 2 | 13 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `parse-001` | `data_parsing` | `hypocode` | 1 | `verified_fixed` | `True` | `True` (0.93) | 1 | 12 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `logic-001` | `boundary_logic` | `conventional` | 1 | `verified_fixed` | `True` | `True` (0.85) | 0 | 9 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `logic-001` | `boundary_logic` | `hypothesis` | 1 | `verified_fixed` | `True` | `True` (1.00) | 2 | 13 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `logic-001` | `boundary_logic` | `hypocode` | 1 | `verified_fixed` | `True` | `True` (1.00) | 1 | 12 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `config-001` | `config_errors` | `conventional` | 1 | `verified_fixed` | `True` | `True` (0.85) | 0 | 9 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `config-001` | `config_errors` | `hypothesis` | 1 | `verified_fixed` | `True` | `True` (1.00) | 2 | 14 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `config-001` | `config_errors` | `hypocode` | 1 | `verified_fixed` | `True` | `True` (1.00) | 1 | 12 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `integ-001` | `multifile_integration` | `conventional` | 1 | `verified_fixed` | `True` | `True` (0.85) | 0 | 9 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `integ-001` | `multifile_integration` | `hypothesis` | 1 | `verified_fixed` | `True` | `True` (1.00) | 2 | 15 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `integ-001` | `multifile_integration` | `hypocode` | 1 | `verified_fixed` | `True` | `True` (1.00) | 1 | 13 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
