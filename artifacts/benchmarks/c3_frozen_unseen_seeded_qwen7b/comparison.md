# HypoCode Benchmark Comparison (`c3_frozen_unseen_seeded_qwen7b`)

- **Split**: `heldout`
- **Provider / Model**: `ollama` / `qwen2.5-coder:7b`
- **Repeats per Case**: `1`
- **Created At**: `2026-12-04T21:11:51.720628+00:00`
- **Disclaimer**: Development/held-out is an engineering evaluation split and does not guarantee that a pretrained model never encountered public bugs during training.

## Strategy Aggregate Metrics

| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `conventional` | 5 | 5 | 0 | 0 | 0.0% (0/5) | 20.0% (1/5) | 20.0% (1/5) | 80.0% (4/5) | 0.00 | 17.80 | 11.80 | 1.20 | null | 44.04s | 141443 / 4933 |
| `hypothesis` | 5 | 5 | 0 | 0 | 0.0% (0/5) | 40.0% (2/5) | 0.0% (0/5) | 100.0% (5/5) | 3.60 | 21.20 | 10.00 | 1.20 | 75.34s | 114.03s | 90087 / 14581 |
| `hypocode` | 5 | 5 | 0 | 0 | 0.0% (0/5) | 40.0% (2/5) | 0.0% (0/5) | 100.0% (5/5) | 4.20 | 22.80 | 6.40 | 1.60 | 34.78s | 114.06s | 81021 / 13753 |

## Resource Efficiency & Sustainability Accounting (All Attempted Runs Included)

| Strategy | Verified Fixes | Total Tokens (All Runs) | Tokens / Verified Fix | Total Time (All Runs) | Seconds / Verified Fix | Model Calls / Verified Fix | Wasted Edits (Unverified Runs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `conventional` | 0/5 | 146376 | null | 220.19s | null | null | 6 |
| `hypothesis` | 0/5 | 104668 | null | 570.13s | null | null | 6 |
| `hypocode` | 0/5 | 94774 | null | 570.32s | null | null | 8 |

## Per-Case Results

| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `cache-003` | `caching_state` | `conventional` | 1 | `failed_verification` | `False` | `False` (0.00) | 0 | 13 | 1 | Edit #1 failed: old_text not found in depgraph/planner.py (Closest verbatim lines 43-50 in depgraph/planner.py:          hasher = hashlib.sha256()         hasher.update(f"self:{name}:{self._sources[name]}\n".encode("utf-8"))         for dep in sorted(self._graph.dependencies_of(name)):             dep_digest = self.target_digest(dep)             hasher.update(f"dep:{dep}:{dep_digest}\n".encode("utf-8"))         digest = hasher.hexdigest()[:16]         self._memo.put(name, digest) Ensure exact quotes and double-escaped JSON backslashes.) |
| `cache-003` | `caching_state` | `hypothesis` | 1 | `failed_verification` | `False` | `False` (0.00) | 1 | 16 | 2 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
| `cache-003` | `caching_state` | `hypocode` | 1 | `failed_verification` | `False` | `False` (0.00) | 6 | 26 | 2 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
| `parse-003` | `data_parsing` | `conventional` | 1 | `failed_verification` | `False` | `False` (0.00) | 0 | 14 | 2 | Reproduction command failed after conventional patch.; Both visible and independent clean-room suites failed |
| `parse-003` | `data_parsing` | `hypothesis` | 1 | `failed_verification` | `False` | `False` (0.07) | 4 | 22 | 1 | Repair attempt 2 failed to apply cleanly: Edit #1 failed: old_text not found in dslquery/scanner.py (Closest verbatim lines 35-41 in dslquery/scanner.py:                 i += 1             if i >= n:                 raise ValueError("Unterminated string literal in query")             i += 1             tokens.append(Token("WORD", "".join(buf), quoted=True))             continue         start = i Ensure exact quotes and double-escaped JSON backslashes.) |
| `parse-003` | `data_parsing` | `hypocode` | 1 | `failed_verification` | `False` | `False` (0.00) | 2 | 20 | 2 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
| `logic-003` | `boundary_logic` | `conventional` | 1 | `inconclusive` | `False` | `True` (0.55) | 0 | 22 | 0 | Edit #1 failed: old_text not found in cursorpage/paginator.py (Closest verbatim lines 26-32 in cursorpage/paginator.py:         return item.score > cursor_score     return item.item_id > cursor_id   class KeysetPaginator:     def __init__(self, items: list[LeaderboardItem], descending_score: bool = True) -> None:         self._descending = descending_score Ensure exact quotes and double-escaped JSON backslashes.) |
| `logic-003` | `boundary_logic` | `hypothesis` | 1 | `failed_verification` | `False` | `True` (0.93) | 1 | 18 | 1 | Repair attempt 2 failed to apply cleanly: Edit #1 failed: old_text not found in cursorpage/paginator.py (Closest verbatim lines 42-48 in cursorpage/paginator.py:             c_score, c_id = decode_cursor(after_cursor)             candidates = [                 it                 for it in self._ordered                 if _is_strictly_after(it, c_score, c_id, self._descending)             ]  Ensure exact quotes and double-escaped JSON backslashes.) |
| `logic-003` | `boundary_logic` | `hypocode` | 1 | `failed_verification` | `False` | `True` (0.85) | 1 | 18 | 2 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
| `config-003` | `config_errors` | `conventional` | 1 | `failed_verification` | `False` | `False` (0.00) | 0 | 14 | 2 | Reproduction command failed after conventional patch.; Both visible and independent clean-room suites failed |
| `config-003` | `config_errors` | `hypothesis` | 1 | `failed_verification` | `False` | `False` (0.00) | 6 | 26 | 2 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
| `config-003` | `config_errors` | `hypocode` | 1 | `failed_verification` | `False` | `False` (0.00) | 6 | 26 | 2 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
| `integ-003` | `multifile_integration` | `conventional` | 1 | `failed_verification` | `False` | `False` (0.00) | 0 | 26 | 1 | Independent clean-room verification failed.; Independent hidden regression suite failed |
| `integ-003` | `multifile_integration` | `hypothesis` | 1 | `failed_verification` | `False` | `True` (0.85) | 6 | 24 | 0 | Repair attempt 2 failed to apply cleanly: Edit #1 failed: old_text not found in metricpipe/aggregator.py (Closest verbatim lines 44-49 in metricpipe/aggregator.py:         route=route,         count=len(ordered),         p50=_percentile(ordered, 50.0),         p95=_percentile(ordered, 95.0),         max_value=ordered[-1],     ) Ensure exact quotes and double-escaped JSON backslashes.) |
| `integ-003` | `multifile_integration` | `hypocode` | 1 | `failed_verification` | `False` | `True` (0.85) | 6 | 24 | 0 | Repair attempt 2 failed to apply cleanly: Edit #1 failed: old_text not found in metricpipe/aggregator.py (Closest verbatim lines 44-49 in metricpipe/aggregator.py:         route=route,         count=len(ordered),         p50=_percentile(ordered, 50.0),         p95=_percentile(ordered, 95.0),         max_value=ordered[-1],     ) Ensure exact quotes and double-escaped JSON backslashes.) |
