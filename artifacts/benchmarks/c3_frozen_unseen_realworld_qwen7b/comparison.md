# HypoCode Benchmark Comparison (`c3_frozen_unseen_realworld_qwen7b`)

- **Split**: `heldout`
- **Provider / Model**: `ollama` / `qwen2.5-coder:7b`
- **Repeats per Case**: `1`
- **Created At**: `2026-12-04T20:46:48.980035+00:00`
- **Disclaimer**: Development/held-out is an engineering evaluation split and does not guarantee that a pretrained model never encountered public bugs during training.

## Strategy Aggregate Metrics

| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `conventional` | 4 | 4 | 0 | 0 | 0.0% (0/4) | 50.0% (2/4) | 75.0% (3/4) | 25.0% (1/4) | 0.00 | 18.50 | 16.00 | 0.25 | null | 67.46s | 269128 / 4918 |
| `hypothesis` | 4 | 4 | 0 | 0 | 0.0% (0/4) | 25.0% (1/4) | 50.0% (2/4) | 50.0% (2/4) | 3.00 | 19.75 | 10.50 | 0.50 | 81.38s | 173.66s | 131805 / 14667 |
| `hypocode` | 4 | 4 | 0 | 0 | 0.0% (0/4) | 50.0% (2/4) | 50.0% (2/4) | 50.0% (2/4) | 4.25 | 22.75 | 8.75 | 0.75 | 105.33s | 204.85s | 149240 / 17067 |

## Resource Efficiency & Sustainability Accounting (All Attempted Runs Included)

| Strategy | Verified Fixes | Total Tokens (All Runs) | Tokens / Verified Fix | Total Time (All Runs) | Seconds / Verified Fix | Model Calls / Verified Fix | Wasted Edits (Unverified Runs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `conventional` | 0/4 | 274046 | null | 269.84s | null | null | 1 |
| `hypothesis` | 0/4 | 146472 | null | 694.64s | null | null | 2 |
| `hypocode` | 0/4 | 166307 | null | 819.41s | null | null | 3 |

## Per-Case Results

| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `real-006` | `real_world` | `conventional` | 1 | `failed_verification` | `False` | `False` (0.00) | 0 | 10 | 1 | Edit #1 is a no-op (old_text == new_text) |
| `real-006` | `real_world` | `hypothesis` | 1 | `inconclusive` | `False` | `False` (0.00) | 4 | 18 | 0 | Wall-clock budget of 240.0s exceeded (246.13s). |
| `real-006` | `real_world` | `hypocode` | 1 | `inconclusive` | `False` | `False` (0.00) | 4 | 18 | 0 | Wall-clock budget of 240.0s exceeded (258.63s). |
| `real-007` | `real_world` | `conventional` | 1 | `inconclusive` | `False` | `False` (0.00) | 0 | 21 | 0 | Rejected patch targeting test file(s): tests/test_hooks.py |
| `real-007` | `real_world` | `hypothesis` | 1 | `inconclusive` | `False` | `False` (0.00) | 5 | 20 | 0 | Wall-clock budget of 240.0s exceeded (243.55s). |
| `real-007` | `real_world` | `hypocode` | 1 | `failed_verification` | `False` | `True` (0.55) | 6 | 29 | 1 | Repair attempt 2 failed to apply cleanly: Repair proposal missing non-empty old_text/edits/unified_diff. |
| `real-008` | `real_world` | `conventional` | 1 | `inconclusive` | `False` | `True` (0.85) | 0 | 21 | 0 | Edit #1 failed: old_text not found in youtube_dl/utils.py (Closest verbatim lines 2270-2276 in youtube_dl/utils.py:         [a-zA-Z_][.a-zA-Z_0-9]*\|         \b(?:0[xX][0-9a-fA-F]+\|0+[0-7]+)(?:{skip}:)?\|         [0-9]+(?={skip}:)         '''.format(comment=COMMENT_RE, skip=SKIP_RE), fix_kv, code)   def qualities(quality_ids): Ensure exact quotes and double-escaped JSON backslashes.) |
| `real-008` | `real_world` | `hypothesis` | 1 | `failed_verification` | `False` | `False` (0.00) | 1 | 19 | 0 | Repair attempt 2 failed to apply cleanly: Target file for apply_patch does not exist: path/to/module.py |
| `real-008` | `real_world` | `hypocode` | 1 | `inconclusive` | `False` | `False` (0.00) | 5 | 22 | 0 | Wall-clock budget of 240.0s exceeded (240.17s). |
| `real-009` | `real_world` | `conventional` | 1 | `inconclusive` | `False` | `True` (0.55) | 0 | 22 | 0 | Edit #1 failed: old_text not found in youtube_dl/YoutubeDL.py (Closest verbatim lines 932-938 in youtube_dl/YoutubeDL.py:                 entries = entries[::-1]              if self.params.get('playlistrandom', False):                 random.shuffle(entries)              x_forwarded_for = ie_result.get('__x_forwarded_for_ip')  Ensure exact quotes and double-escaped JSON backslashes.) |
| `real-009` | `real_world` | `hypothesis` | 1 | `failed_verification` | `False` | `True` (1.00) | 2 | 22 | 2 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
| `real-009` | `real_world` | `hypocode` | 1 | `failed_verification` | `False` | `True` (1.00) | 2 | 22 | 2 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
