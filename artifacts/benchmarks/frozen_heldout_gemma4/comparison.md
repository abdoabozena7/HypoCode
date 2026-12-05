# HypoCode Benchmark Comparison (`frozen_heldout_gemma4`)

- **Split**: `heldout`
- **Provider / Model**: `ollama` / `gemma4:e4b`
- **Repeats per Case**: `1`
- **Created At**: `2026-12-04T17:34:45.292618+00:00`
- **Disclaimer**: Development/held-out is an engineering evaluation split and does not guarantee that a pretrained model never encountered public bugs during training.

## Strategy Aggregate Metrics

| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `conventional` | 6 | 5 | 0 | 1 | 20.0% (1/5) | 60.0% (3/5) | 0.0% (0/5) | 80.0% (4/5) | 0.00 | 11.40 | 7.00 | 1.20 | null | 87.97s | 70068 / 21343 |
| `hypothesis` | 6 | 6 | 0 | 0 | 16.7% (1/6) | 33.3% (2/6) | 50.0% (3/6) | 33.3% (2/6) | 3.50 | 18.17 | 13.67 | 0.83 | 69.87s | 103.76s | 168875 / 37955 |
| `hypocode` | 6 | 6 | 0 | 0 | 33.3% (2/6) | 66.7% (4/6) | 33.3% (2/6) | 50.0% (3/6) | 2.50 | 17.33 | 8.00 | 1.17 | 34.38s | 50.57s | 131029 / 16835 |

## Resource Efficiency & Sustainability Accounting (All Attempted Runs Included)

| Strategy | Verified Fixes | Total Tokens (All Runs) | Tokens / Verified Fix | Total Time (All Runs) | Seconds / Verified Fix | Model Calls / Verified Fix | Wasted Edits (Unverified Runs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `conventional` | 1/6 | 125574 | 125574.00 | 503.29s | 503.29s | 47.00 | 6 |
| `hypothesis` | 1/6 | 206830 | 206830.00 | 622.57s | 622.57s | 82.00 | 4 |
| `hypocode` | 2/6 | 147864 | 73932.00 | 303.41s | 151.70s | 24.00 | 4 |

## Per-Case Results

| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `cache-002` | `caching_state` | `conventional` | 1 | `failed_verification` | `False` | `True` (0.85) | 0 | 12 | 2 | Reproduction command failed after conventional patch.; Both visible and independent clean-room suites failed |
| `cache-002` | `caching_state` | `hypothesis` | 1 | `inconclusive` | `False` | `False` (0.00) | 2 | 11 | 0 | Wall-clock budget of 260.0s exceeded (263.45s). |
| `cache-002` | `caching_state` | `hypocode` | 1 | `failed_verification` | `False` | `True` (1.00) | 2 | 19 | 2 | Independent clean-room verification failed.; Independent hidden regression suite failed |
| `logic-002` | `boundary_logic` | `conventional` | 1 | `failed_verification` | `False` | `False` (0.00) | 0 | 16 | 1 | Wall-clock budget of 260.0s exceeded. |
| `logic-002` | `boundary_logic` | `hypothesis` | 1 | `failed_verification` | `False` | `False` (0.07) | 4 | 23 | 2 | Reproduction command failed after applying repair patch.; Independent hidden regression suite failed |
| `logic-002` | `boundary_logic` | `hypocode` | 1 | `inconclusive` | `False` | `False` (0.00) | 6 | 19 | 0 | Investigation budget exhausted without supporting a root-cause hypothesis. |
| `config-002` | `config_errors` | `conventional` | 1 | `failed_verification` | `False` | `False` (0.00) | 0 | 13 | 2 | Reproduction command failed after conventional patch.; Both visible and independent clean-room suites failed |
| `config-002` | `config_errors` | `hypothesis` | 1 | `failed_verification` | `False` | `True` (0.15) | 4 | 23 | 2 | Independent clean-room verification failed.; Independent hidden regression suite failed |
| `config-002` | `config_errors` | `hypocode` | 1 | `failed_verification` | `False` | `True` (0.93) | 4 | 22 | 2 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
| `integ-002` | `multifile_integration` | `conventional` | 1 | `infrastructure_error` | `False` | `False` (0.00) | 0 | 16 | 1 | Provider error in EXECUTE: Ollama returned HTTP 500: {"error":"prediction aborted, token repeat limit reached"} |
| `integ-002` | `multifile_integration` | `hypothesis` | 1 | `inconclusive` | `False` | `False` (0.00) | 6 | 20 | 0 | Investigation budget exhausted without supporting a root-cause hypothesis. |
| `integ-002` | `multifile_integration` | `hypocode` | 1 | `verified_fixed` | `True` | `True` (1.00) | 1 | 14 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `real-001` | `real_world` | `conventional` | 1 | `verified_fixed` | `True` | `True` (0.85) | 0 | 9 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `real-001` | `real_world` | `hypothesis` | 1 | `verified_fixed` | `True` | `True` (1.00) | 5 | 22 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `real-001` | `real_world` | `hypocode` | 1 | `verified_fixed` | `True` | `True` (1.00) | 2 | 20 | 2 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `real-004` | `real_world` | `conventional` | 1 | `failed_verification` | `False` | `True` (0.85) | 0 | 7 | 0 | Edit #1 failed: old_text not found in youtube_dl/utils.py (Closest verbatim lines 2576-2592 in youtube_dl/utils.py:     UNARY_OPERATORS = {         '': lambda v: v is not None,         '!': lambda v: v is None,     }     operator_rex = re.compile(r'''(?x)\s*         (?P<op>%s)\s*(?P<key>[a-z_]+)         \s*$         ''' % '\|'.join(map(re.escape, UNARY_OPERATORS.keys())))     m = operator_rex.search(filter_part)     if m:         op = UNARY_OPERATORS[m.group('op')]         actual_value = dct.get(m.group('key'))         return op(actual_value)      raise ValueError('Invalid filter part %r' % filter_part)   Ensure exact quotes and double-escaped JSON backslashes.) |
| `real-004` | `real_world` | `hypothesis` | 1 | `inconclusive` | `False` | `False` (0.00) | 0 | 10 | 0 | Investigation budget exhausted without supporting a root-cause hypothesis. |
| `real-004` | `real_world` | `hypocode` | 1 | `inconclusive` | `False` | `False` (0.00) | 0 | 10 | 0 | Investigation budget exhausted without supporting a root-cause hypothesis. |
