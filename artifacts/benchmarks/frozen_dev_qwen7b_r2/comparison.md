# HypoCode Benchmark Comparison (`frozen_dev_qwen7b_r2`)

- **Split**: `development`
- **Provider / Model**: `ollama` / `qwen2.5-coder:7b`
- **Repeats per Case**: `2`
- **Created At**: `2026-12-04T16:27:49.077822+00:00`
- **Disclaimer**: Development/held-out is an engineering evaluation split and does not guarantee that a pretrained model never encountered public bugs during training.

## Strategy Aggregate Metrics

| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `conventional` | 10 | 10 | 0 | 0 | 0.0% (0/10) | 40.0% (4/10) | 60.0% (6/10) | 40.0% (4/10) | 0.00 | 18.80 | 14.80 | 0.60 | null | 65.42s | 352727 / 10818 |
| `hypothesis` | 10 | 10 | 0 | 0 | 30.0% (3/10) | 50.0% (5/10) | 30.0% (3/10) | 40.0% (4/10) | 3.20 | 17.00 | 6.80 | 0.70 | 53.78s | 106.17s | 82623 / 20924 |
| `hypocode` | 10 | 10 | 0 | 0 | 60.0% (6/10) | 80.0% (8/10) | 20.0% (2/10) | 20.0% (2/10) | 2.70 | 15.80 | 3.30 | 0.60 | 49.42s | 81.64s | 65616 / 16019 |

## Resource Efficiency & Sustainability Accounting (All Attempted Runs Included)

| Strategy | Verified Fixes | Total Tokens (All Runs) | Tokens / Verified Fix | Total Time (All Runs) | Seconds / Verified Fix | Model Calls / Verified Fix | Wasted Edits (Unverified Runs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `conventional` | 0/10 | 363545 | null | 654.22s | null | null | 6 |
| `hypothesis` | 3/10 | 103547 | 34515.67 | 1061.67s | 353.89s | 22.67 | 4 |
| `hypocode` | 6/10 | 81635 | 13605.83 | 816.41s | 136.07s | 5.50 | 0 |

## Per-Case Results

| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `cache-001` | `caching_state` | `conventional` | 1 | `inconclusive` | `False` | `True` (0.85) | 0 | 22 | 0 | Edit #1 failed: old_text not found in flagcache/resolver.py (Closest verbatim lines 40-51 in flagcache/resolver.py:          if tenant_id in definition.tenant_overrides:             forced = definition.tenant_overrides[tenant_id]             result = EvaluationResult(                 flag_name=flag_name,                 tenant_id=tenant_id,                 enabled=forced,                 variant="tenant_override" if forced else "disabled",                 matched_rule="tenant_override",             )         else:             result = self._evaluate_rules(definition, tenant_id, effective_traits) Ensure exact quotes and double-escaped JSON backslashes.) |
| `cache-001` | `caching_state` | `conventional` | 2 | `inconclusive` | `False` | `True` (0.85) | 0 | 22 | 0 | Edit #1 failed: old_text not found in flagcache/resolver.py (Closest verbatim lines 40-51 in flagcache/resolver.py:          if tenant_id in definition.tenant_overrides:             forced = definition.tenant_overrides[tenant_id]             result = EvaluationResult(                 flag_name=flag_name,                 tenant_id=tenant_id,                 enabled=forced,                 variant="tenant_override" if forced else "disabled",                 matched_rule="tenant_override",             )         else:             result = self._evaluate_rules(definition, tenant_id, effective_traits) Ensure exact quotes and double-escaped JSON backslashes.) |
| `cache-001` | `caching_state` | `hypothesis` | 1 | `inconclusive` | `False` | `False` (0.00) | 6 | 20 | 0 | Investigation budget exhausted without supporting a root-cause hypothesis. |
| `cache-001` | `caching_state` | `hypothesis` | 2 | `inconclusive` | `False` | `False` (0.00) | 6 | 20 | 0 | Investigation budget exhausted without supporting a root-cause hypothesis. |
| `cache-001` | `caching_state` | `hypocode` | 1 | `inconclusive` | `False` | `False` (0.00) | 6 | 20 | 0 | Investigation budget exhausted without supporting a root-cause hypothesis. |
| `cache-001` | `caching_state` | `hypocode` | 2 | `verified_fixed` | `True` | `True` (0.93) | 1 | 14 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `parse-001` | `data_parsing` | `conventional` | 1 | `failed_verification` | `False` | `True` (0.85) | 0 | 14 | 1 | Edit #1 failed: old_text not found in telemparse/lexer.py |
| `parse-001` | `data_parsing` | `conventional` | 2 | `failed_verification` | `False` | `True` (0.85) | 0 | 11 | 1 | Patch introduced Python SyntaxError in telemparse/lexer.py at line 33: unexpected indent (check indentation and JSON backslash escaping) |
| `parse-001` | `data_parsing` | `hypothesis` | 1 | `failed_verification` | `False` | `True` (0.93) | 2 | 14 | 0 | Repair attempt 2 failed to apply cleanly: Edit #1 failed: old_text not found in telemparse/lexer.py |
| `parse-001` | `data_parsing` | `hypothesis` | 2 | `failed_verification` | `False` | `True` (0.93) | 2 | 14 | 0 | Repair attempt 2 failed to apply cleanly: Edit #1 failed: old_text not found in telemparse/lexer.py |
| `parse-001` | `data_parsing` | `hypocode` | 1 | `failed_verification` | `False` | `True` (0.93) | 2 | 14 | 0 | Repair attempt 2 failed to apply cleanly: Edit #1 failed: old_text not found in telemparse/lexer.py |
| `parse-001` | `data_parsing` | `hypocode` | 2 | `failed_verification` | `False` | `True` (0.93) | 2 | 14 | 0 | Repair attempt 2 failed to apply cleanly: Patch introduced Python SyntaxError in telemparse/lexer.py at line 23: expected an indented block after 'if' statement on line 22 (check indentation and JSON backslash escaping) |
| `logic-001` | `boundary_logic` | `conventional` | 1 | `inconclusive` | `False` | `False` (0.00) | 0 | 22 | 0 | Edit #1 failed: old_text not found in tierbill/invoice.py (Closest verbatim lines 16-22 in tierbill/invoice.py:     lines: tuple[BracketAllocation, ...]   def generate_invoice(plan: PricingPlan, total_units: int) -> InvoiceSummary:     lines = allocate_bracket_units(total_units, plan.brackets)     usage_fee = sum(line.subtotal_cents for line in lines)     return InvoiceSummary( Ensure exact quotes and double-escaped JSON backslashes.) |
| `logic-001` | `boundary_logic` | `conventional` | 2 | `inconclusive` | `False` | `False` (0.00) | 0 | 22 | 0 | Edit #1 failed: old_text not found in tierbill/invoice.py (Closest verbatim lines 16-22 in tierbill/invoice.py:     lines: tuple[BracketAllocation, ...]   def generate_invoice(plan: PricingPlan, total_units: int) -> InvoiceSummary:     lines = allocate_bracket_units(total_units, plan.brackets)     usage_fee = sum(line.subtotal_cents for line in lines)     return InvoiceSummary( Ensure exact quotes and double-escaped JSON backslashes.) |
| `logic-001` | `boundary_logic` | `hypothesis` | 1 | `inconclusive` | `False` | `False` (0.00) | 6 | 19 | 0 | Investigation budget exhausted without supporting a root-cause hypothesis. |
| `logic-001` | `boundary_logic` | `hypothesis` | 2 | `verified_fixed` | `True` | `True` (1.00) | 2 | 15 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `logic-001` | `boundary_logic` | `hypocode` | 1 | `inconclusive` | `False` | `False` (0.00) | 6 | 19 | 0 | Investigation budget exhausted without supporting a root-cause hypothesis. |
| `logic-001` | `boundary_logic` | `hypocode` | 2 | `verified_fixed` | `True` | `True` (0.93) | 2 | 15 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `config-001` | `config_errors` | `conventional` | 1 | `inconclusive` | `False` | `False` (0.00) | 0 | 22 | 0 | Edit #1 failed: old_text not found in cfgstack/env_parser.py (Closest verbatim lines 19-25 in cfgstack/env_parser.py:     if key not in _BOOL_MAP:         raise ValueError(f"Invalid boolean setting: {raw!r}")     return _BOOL_MAP[key]   def _parse_csv_list(raw: str) -> list[str]:     stripped = raw.strip() Ensure exact quotes and double-escaped JSON backslashes.) |
| `config-001` | `config_errors` | `conventional` | 2 | `inconclusive` | `False` | `False` (0.00) | 0 | 22 | 0 | Edit #1 failed: old_text not found in cfgstack/env_parser.py (Closest verbatim lines 19-25 in cfgstack/env_parser.py:     if key not in _BOOL_MAP:         raise ValueError(f"Invalid boolean setting: {raw!r}")     return _BOOL_MAP[key]   def _parse_csv_list(raw: str) -> list[str]:     stripped = raw.strip() Ensure exact quotes and double-escaped JSON backslashes.) |
| `config-001` | `config_errors` | `hypothesis` | 1 | `failed_verification` | `False` | `False` (0.07) | 1 | 16 | 2 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
| `config-001` | `config_errors` | `hypothesis` | 2 | `failed_verification` | `False` | `False` (0.07) | 1 | 16 | 2 | Reproduction command failed after applying repair patch.; Both visible and independent clean-room suites failed |
| `config-001` | `config_errors` | `hypocode` | 1 | `verified_fixed` | `True` | `True` (1.00) | 1 | 13 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `config-001` | `config_errors` | `hypocode` | 2 | `verified_fixed` | `True` | `True` (1.00) | 1 | 13 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `integ-001` | `multifile_integration` | `conventional` | 1 | `failed_verification` | `False` | `False` (0.00) | 0 | 14 | 2 | Reproduction command failed after conventional patch.; Both visible and independent clean-room suites failed |
| `integ-001` | `multifile_integration` | `conventional` | 2 | `failed_verification` | `False` | `False` (0.00) | 0 | 17 | 2 | Reproduction command failed after conventional patch.; Both visible and independent clean-room suites failed |
| `integ-001` | `multifile_integration` | `hypothesis` | 1 | `verified_fixed` | `True` | `True` (1.00) | 3 | 18 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `integ-001` | `multifile_integration` | `hypothesis` | 2 | `verified_fixed` | `True` | `True` (1.00) | 3 | 18 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `integ-001` | `multifile_integration` | `hypocode` | 1 | `verified_fixed` | `True` | `True` (1.00) | 3 | 18 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
| `integ-001` | `multifile_integration` | `hypocode` | 2 | `verified_fixed` | `True` | `True` (1.00) | 3 | 18 | 1 | Reproduction, visible tests, and independent clean-room verification all passed.; Clean-room visible and independent regression suites passed |
