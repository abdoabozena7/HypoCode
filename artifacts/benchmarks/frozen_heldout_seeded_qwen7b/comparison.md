# HypoCode Benchmark Comparison (`frozen_heldout_seeded_qwen7b`)

- **Split**: `heldout`
- **Provider / Model**: `ollama` / `qwen2.5-coder:7b`
- **Repeats per Case**: `1`
- **Created At**: `2026-12-04T17:09:50.843068+00:00`
- **Disclaimer**: Development/held-out is an engineering evaluation split and does not guarantee that a pretrained model never encountered public bugs during training.

## Strategy Aggregate Metrics

| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `conventional` | 5 | 5 | 0 | 0 | 0.0% (0/5) | 40.0% (2/5) | 20.0% (1/5) | 80.0% (4/5) | 0.00 | 16.80 | 10.80 | 1.20 | null | 55.43s | 122058 / 4625 |
| `hypothesis` | 5 | 5 | 0 | 0 | 0.0% (0/5) | 60.0% (3/5) | 20.0% (1/5) | 80.0% (4/5) | 2.20 | 16.40 | 6.20 | 1.20 | 64.94s | 94.68s | 38403 / 10260 |
| `hypocode` | 5 | 5 | 0 | 0 | 0.0% (0/5) | 60.0% (3/5) | 20.0% (1/5) | 80.0% (4/5) | 2.20 | 16.40 | 4.20 | 1.20 | 53.22s | 73.54s | 37132 / 8895 |

## Resource Efficiency & Sustainability Accounting (All Attempted Runs Included)

| Strategy | Verified Fixes | Total Tokens (All Runs) | Tokens / Verified Fix | Total Time (All Runs) | Seconds / Verified Fix | Model Calls / Verified Fix | Wasted Edits (Unverified Runs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `conventional` | 0/5 | 126683 | null | 277.17s | null | null | 6 |
| `hypothesis` | 0/5 | 48663 | null | 473.40s | null | null | 6 |
| `hypocode` | 0/5 | 46027 | null | 367.72s | null | null | 6 |

## Per-Case Results

| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `cache-002` | `caching_state` | `conventional` | 1 | `failed_verification` | `False` | `True` (0.85) | 0 | 12 | 1 | Edit #1 failed: old_text not found in sessionvault/store.py (Closest verbatim lines 39-45 in sessionvault/store.py:         entry = self._hot_cache.get(session_id)         if entry is not None and now < entry.expires_at:             if touch:                 entry.expires_at = now + self._ttl_seconds             return dict(entry.payload)          if entry is not None: Ensure exact quotes and double-escaped JSON backslashes.) |
| `cache-002` | `caching_state` | `hypothesis` | 1 | `failed_verification` | `False` | `True` (0.93) | 2 | 16 | 1 | Repair attempt 2 failed to apply cleanly: Patch introduced Python SyntaxError in sessionvault/store.py at line 38: expected an indented block after function definition on line 37 (check indentation and JSON backslash escaping) |
| `cache-002` | `caching_state` | `hypocode` | 1 | `failed_verification` | `False` | `True` (0.93) | 2 | 18 | 2 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
| `parse-002` | `data_parsing` | `conventional` | 1 | `failed_verification` | `False` | `False` (0.00) | 0 | 18 | 2 | Reproduction command failed after conventional patch.; Both visible and independent clean-room suites failed |
| `parse-002` | `data_parsing` | `hypothesis` | 1 | `failed_verification` | `False` | `False` (0.00) | 1 | 16 | 2 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
| `parse-002` | `data_parsing` | `hypocode` | 1 | `failed_verification` | `False` | `False` (0.00) | 1 | 16 | 2 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
| `logic-002` | `boundary_logic` | `conventional` | 1 | `failed_verification` | `False` | `False` (0.00) | 0 | 17 | 1 | Edit #1 failed: old_text not found in ratelimit/limiter.py (Closest verbatim lines 28-32 in ratelimit/limiter.py:             return Decision(allowed=False, remaining=0, retry_after=round(wait, 6))          bucket.record(now)         remaining = self._policy.max_requests - bucket.count()         return Decision(allowed=True, remaining=remaining, retry_after=0.0) Ensure exact quotes and double-escaped JSON backslashes.) |
| `logic-002` | `boundary_logic` | `hypothesis` | 1 | `failed_verification` | `False` | `True` (0.85) | 1 | 16 | 2 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
| `logic-002` | `boundary_logic` | `hypocode` | 1 | `failed_verification` | `False` | `True` (0.85) | 1 | 14 | 1 | Repair attempt 2 failed to apply cleanly: Edit #1 failed: old_text not found in ratelimit/limiter.py (Closest verbatim lines 28-32 in ratelimit/limiter.py:             return Decision(allowed=False, remaining=0, retry_after=round(wait, 6))          bucket.record(now)         remaining = self._policy.max_requests - bucket.count()         return Decision(allowed=True, remaining=remaining, retry_after=0.0) Ensure exact quotes and double-escaped JSON backslashes.) |
| `config-002` | `config_errors` | `conventional` | 1 | `failed_verification` | `False` | `False` (0.00) | 0 | 15 | 2 | Reproduction command failed after conventional patch.; Both visible and independent clean-room suites failed |
| `config-002` | `config_errors` | `hypothesis` | 1 | `failed_verification` | `False` | `True` (0.93) | 1 | 14 | 1 | Repair attempt 2 failed to apply cleanly: Edit #1 failed: old_text not found in profmerge/merger.py (Closest verbatim lines 14-18 in profmerge/merger.py:         elif isinstance(override_val, list):             result[key] = list(override_val)         else:             result[key] = override_val     return result Ensure exact quotes and double-escaped JSON backslashes.) |
| `config-002` | `config_errors` | `hypocode` | 1 | `failed_verification` | `False` | `True` (0.93) | 1 | 14 | 1 | Repair attempt 2 failed to apply cleanly: Edit #1 failed: old_text not found in profmerge/merger.py (Closest verbatim lines 14-18 in profmerge/merger.py:         elif isinstance(override_val, list):             result[key] = list(override_val)         else:             result[key] = override_val     return result Ensure exact quotes and double-escaped JSON backslashes.) |
| `integ-002` | `multifile_integration` | `conventional` | 1 | `inconclusive` | `False` | `True` (0.55) | 0 | 22 | 0 | Edit #1 failed: old_text not found in hookauth/receiver.py (Closest verbatim lines 13-19 in hookauth/receiver.py:   def verify_webhook(     secret: str,     payload: Mapping[str, Any],     raw_headers: Mapping[str, str],     now: int, Ensure exact quotes and double-escaped JSON backslashes.) |
| `integ-002` | `multifile_integration` | `hypothesis` | 1 | `inconclusive` | `False` | `False` (0.00) | 6 | 20 | 0 | Investigation budget exhausted without supporting a root-cause hypothesis. |
| `integ-002` | `multifile_integration` | `hypocode` | 1 | `inconclusive` | `False` | `False` (0.00) | 6 | 20 | 0 | Investigation budget exhausted without supporting a root-cause hypothesis. |
