"""Deterministic smoke-test scripts for the 5 DEVELOPMENT split cases ONLY.

Scientific & Evaluation Integrity Invariant:
- These scripts belong exclusively to ``ScriptedProvider`` (`is_scripted=True`,
  `provider_kind=ProviderKind.SCRIPTED`), which is strictly labeled as an infrastructure
  smoke provider and NEVER counted as live-model empirical performance.
- Only the 5 ``development`` split cases (`cache-001`, `parse-001`, `logic-001`,
  `config-001`, `integ-001`) are registered here. Zero ``heldout`` cases are registered.
- Every experiment executes REAL Python probes or code searches inside the disposable
  workspace, and hypothesis updates are driven strictly by actual tool execution output.
"""

from __future__ import annotations

from typing import Any

from hypocode.providers.scripted import ScriptedProvider


def _make_dev_case_handler(spec: dict[str, Any]):
    """Build a deterministic task-tag router for one development smoke case."""

    def _handler(
        _system_prompt: str,
        _user_prompt: str,
        task_tag: str,
        meta: dict[str, Any],
    ) -> dict[str, Any] | None:
        if task_tag == "generate_hypotheses":
            return {"hypotheses": spec["hypotheses"]}

        if task_tag == "plan_experiments":
            return {"experiments": spec["experiments"]}

        if task_tag == "select_experiment":
            # Strategy B (LLM order heuristic without EIG/cost math): chooses the first
            # remaining candidate in planning order (typically a broader, costlier check).
            candidates = meta.get("candidate_experiments") or []
            if candidates and isinstance(candidates[0], dict):
                chosen_id = str(candidates[0].get("id", "E1"))
                return {
                    "selected_experiment_id": chosen_id,
                    "rationale": (
                        f"Selected {chosen_id} first to inspect surrounding subsystem context "
                        "before running narrower probes."
                    ),
                }
            return {"selected_experiment_id": "E1", "rationale": "Default first candidate."}

        if task_tag == "propose_repair":
            return dict(spec["repair"])

        if task_tag == "conventional_step":
            workspace_files = meta.get("workspace_files") or {}
            for req_file in spec["conventional_reads"]:
                if req_file not in workspace_files:
                    return {
                        "action": "tool",
                        "tool_name": "read_file",
                        "arguments": {"file_path": req_file, "start_line": 1, "end_line": 200},
                        "thought": f"Read {req_file} to inspect implementation.",
                    }
            if meta.get("has_unverified_patch"):
                return {
                    "action": "verify",
                    "thought": "Run reproduction and regression suite to verify applied edit.",
                }
            rep = spec["repair"]
            return {
                "action": "apply_patch",
                "file_path": rep["file_path"],
                "old_text": rep["old_text"],
                "new_text": rep["new_text"],
                "ready_to_verify": True,
                "root_cause_explanation": rep["root_cause_explanation"],
                "suspected_files": rep["suspected_files"],
                "suspected_functions": rep["suspected_functions"],
            }

        return None

    return _handler


DEV_SMOKE_SPECS: dict[str, dict[str, Any]] = {
    "cache-001": {
        "conventional_reads": [
            "flagcache/models.py",
            "flagcache/backend.py",
            "flagcache/resolver.py",
        ],
        "hypotheses": [
            {
                "id": "H1",
                "description": (
                    "_build_cache_key in flagcache/resolver.py omits user trait attributes, "
                    "causing different trait segments under the same tenant/flag to collide on one cache key."
                ),
                "suspected_files": ["flagcache/resolver.py"],
                "suspected_functions": ["_build_cache_key", "FeatureFlagResolver.evaluate"],
            },
            {
                "id": "H2",
                "description": (
                    "CacheBackend.get in flagcache/backend.py ignores entry expiration or returns "
                    "aliased mutable EvaluationResult instances across keys."
                ),
                "suspected_files": ["flagcache/backend.py"],
                "suspected_functions": ["CacheBackend.get", "CacheBackend.put"],
            },
            {
                "id": "H3",
                "description": (
                    "SegmentRule.matches in flagcache/models.py evaluates plan_tier predicates "
                    "incorrectly even when uncached."
                ),
                "suspected_files": ["flagcache/models.py"],
                "suspected_functions": ["SegmentRule.matches"],
            },
        ],
        "experiments": [
            {
                "title": "Test CacheBackend key isolation and TTL boundaries",
                "what_is_tested": "Check whether CacheBackend mixes distinct keys or ignores TTL",
                "distinguishes_hypotheses": ["H1", "H2", "H3"],
                "predictions": {
                    "H1": {"pass_likelihood": 0.15, "expected_observation": "Backend isolates distinct keys properly"},
                    "H2": {"pass_likelihood": 0.85, "expected_observation": "Backend mixes keys or ignores TTL"},
                    "H3": {"pass_likelihood": 0.15, "expected_observation": "Backend isolates distinct keys properly"},
                },
                "tool_name": "run_probe",
                "tool_arguments": {},
                "probe_code": (
                    "from flagcache.backend import CacheBackend\n"
                    "b = CacheBackend(ttl_seconds=10.0)\n"
                    "b.put('k1', 'v1', tags={'t'}, now=0.0)\n"
                    "b.put('k2', 'v2', tags={'t'}, now=0.0)\n"
                    "isolated = (b.get('k1', now=1.0) == 'v1' and b.get('k2', now=1.0) == 'v2' and b.get('k1', now=10.0) is None)\n"
                    "print('BACKEND_BUG' if not isolated else 'BACKEND_OK')\n"
                ),
                "estimated_cost": 1.8,
                "observable_check": {"kind": "stdout_contains", "value": "BACKEND_BUG", "case_sensitive": True},
                "observable_assertion": "Probe prints BACKEND_BUG if CacheBackend fails key/TTL isolation",
            },
            {
                "title": "Compare _build_cache_key outputs for distinct user trait dicts",
                "what_is_tested": "Directly compare cache keys generated for plan_tier='pro' vs plan_tier='free'",
                "distinguishes_hypotheses": ["H1", "H2", "H3"],
                "predictions": {
                    "H1": {"pass_likelihood": 0.95, "expected_observation": "Identical cache keys emitted for distinct traits"},
                    "H2": {"pass_likelihood": 0.05, "expected_observation": "Distinct cache keys emitted"},
                    "H3": {"pass_likelihood": 0.05, "expected_observation": "Distinct cache keys emitted"},
                },
                "tool_name": "run_probe",
                "tool_arguments": {},
                "probe_code": (
                    "from flagcache.resolver import _build_cache_key\n"
                    "k_pro = _build_cache_key('acme', 'ai_search', {'plan_tier': 'pro'})\n"
                    "k_free = _build_cache_key('acme', 'ai_search', {'plan_tier': 'free'})\n"
                    "print(f'k_pro={k_pro} k_free={k_free}')\n"
                    "print('KEY_COLLISION_CONFIRMED' if k_pro == k_free else 'KEYS_DISTINCT')\n"
                ),
                "estimated_cost": 0.35,
                "observable_check": {
                    "kind": "stdout_contains",
                    "value": "KEY_COLLISION_CONFIRMED",
                    "case_sensitive": True,
                },
                "observable_assertion": "Probe confirms _build_cache_key produces identical keys for pro and free traits",
            },
        ],
        "repair": {
            "file_path": "flagcache/resolver.py",
            "old_text": (
                "def _build_cache_key(tenant_id: str, flag_name: str, traits: dict[str, Any] | None) -> str:\n"
                "    normalized_tenant = tenant_id.strip().lower()\n"
                "    normalized_flag = flag_name.strip()\n"
                '    return f"{normalized_tenant}::{normalized_flag}"'
            ),
            "new_text": (
                "def _build_cache_key(tenant_id: str, flag_name: str, traits: dict[str, Any] | None) -> str:\n"
                "    normalized_tenant = tenant_id.strip().lower()\n"
                "    normalized_flag = flag_name.strip()\n"
                "    if not traits:\n"
                '        return f"{normalized_tenant}::{normalized_flag}::*"\n'
                "    serialized_traits = \"|\".join(\n"
                '        f"{k}={repr(traits[k])}" for k in sorted(traits.keys())\n'
                "    )\n"
                '    return f"{normalized_tenant}::{normalized_flag}::{serialized_traits}"'
            ),
            "root_cause_explanation": (
                "_build_cache_key in flagcache/resolver.py discarded the traits dictionary and keyed "
                "entries solely by tenant_id and flag_name, causing subsequent evaluations with "
                "different user traits to receive stale cached segment decisions."
            ),
            "suspected_files": ["flagcache/resolver.py"],
            "suspected_functions": ["_build_cache_key"],
        },
    },
    "parse-001": {
        "conventional_reads": [
            "telemparse/coercer.py",
            "telemparse/ingest.py",
            "telemparse/lexer.py",
        ],
        "hypotheses": [
            {
                "id": "H1",
                "description": (
                    "split_csv_record in telemparse/lexer.py treats backslash as an escape character "
                    "and fails to unescape RFC-4180 doubled quotes ('\"\"'), swallowing closing quotes "
                    "after trailing Windows path backslashes."
                ),
                "suspected_files": ["telemparse/lexer.py"],
                "suspected_functions": ["split_csv_record"],
            },
            {
                "id": "H2",
                "description": (
                    "coerce_float in telemparse/coercer.py strips surrounding whitespace improperly "
                    "on negative or decimal latency values."
                ),
                "suspected_files": ["telemparse/coercer.py"],
                "suspected_functions": ["coerce_float"],
            },
            {
                "id": "H3",
                "description": (
                    "ingest_batch in telemparse/ingest.py splits records with str.split(',') "
                    "instead of delegating to the CSV lexer."
                ),
                "suspected_files": ["telemparse/ingest.py"],
                "suspected_functions": ["ingest_batch"],
            },
        ],
        "experiments": [
            {
                "title": "Inspect ingest.py and coercer.py field handling",
                "what_is_tested": "Check whether ingest_batch bypasses split_csv_record",
                "distinguishes_hypotheses": ["H1", "H2", "H3"],
                "predictions": {
                    "H1": {"pass_likelihood": 0.15, "expected_observation": "ingest_batch delegates to split_csv_record"},
                    "H2": {"pass_likelihood": 0.20, "expected_observation": "ingest_batch delegates to split_csv_record"},
                    "H3": {"pass_likelihood": 0.85, "expected_observation": "ingest_batch uses raw str.split"},
                },
                "tool_name": "search_code",
                "tool_arguments": {"pattern": "split_csv_record", "directory": "telemparse", "file_glob": "*.py"},
                "estimated_cost": 1.9,
                "observable_check": {"kind": "stdout_not_contains", "value": "ingest.py", "case_sensitive": True},
                "observable_assertion": "ingest.py does not call split_csv_record",
            },
            {
                "title": "Probe split_csv_record on quoted Windows path and RFC-4180 doubled quotes",
                "what_is_tested": "Test split_csv_record directly with trailing backslash and '\"\"' escapes",
                "distinguishes_hypotheses": ["H1", "H2", "H3"],
                "predictions": {
                    "H1": {"pass_likelihood": 0.95, "expected_observation": "Lexer fails on trailing backslash or doubled quotes"},
                    "H2": {"pass_likelihood": 0.05, "expected_observation": "Lexer parses fields cleanly"},
                    "H3": {"pass_likelihood": 0.05, "expected_observation": "Lexer parses fields cleanly"},
                },
                "tool_name": "run_probe",
                "tool_arguments": {},
                "probe_code": (
                    "from telemparse.lexer import split_csv_record\n"
                    "failed = False\n"
                    "try:\n"
                    "    out = split_csv_record('host1,\"C:\\\\ProgramData\\\\Agent\\\\\",12.5')\n"
                    "    if out != ['host1', 'C:\\\\ProgramData\\\\Agent\\\\', '12.5']:\n"
                    "        failed = True\n"
                    "except ValueError:\n"
                    "    failed = True\n"
                    "out2 = split_csv_record('host1,\"say \"\"hi\"\"\",12.5')\n"
                    "if out2 != ['host1', 'say \"hi\"', '12.5']:\n"
                    "    failed = True\n"
                    "print('LEXER_DEFECT_CONFIRMED' if failed else 'LEXER_OK')\n"
                ),
                "estimated_cost": 0.35,
                "observable_check": {
                    "kind": "stdout_contains",
                    "value": "LEXER_DEFECT_CONFIRMED",
                    "case_sensitive": True,
                },
                "observable_assertion": "Probe confirms split_csv_record mishandles trailing backslash and doubled quotes",
            },
        ],
        "repair": {
            "file_path": "telemparse/lexer.py",
            "old_text": (
                "def split_csv_record(line: str, delimiter: str = \",\") -> list[str]:\n"
                "    fields: list[str] = []\n"
                "    buf: list[str] = []\n"
                "    in_quotes = False\n"
                "    escaped = False\n"
                "\n"
                "    for ch in line:\n"
                "        if escaped:\n"
                "            buf.append(ch)\n"
                "            escaped = False\n"
                "            continue\n"
                "        if ch == \"\\\\\":\n"
                "            buf.append(ch)\n"
                "            escaped = True\n"
                "            continue\n"
                "        if ch == '\"':\n"
                "            in_quotes = not in_quotes\n"
                "            continue\n"
                "        if ch == delimiter and not in_quotes:\n"
                "            fields.append(\"\".join(buf))\n"
                "            buf = []\n"
                "            continue\n"
                "        buf.append(ch)\n"
                "\n"
                "    if in_quotes:\n"
                "        raise ValueError(f\"Unterminated quoted field in CSV line: {line!r}\")\n"
                "\n"
                "    fields.append(\"\".join(buf))\n"
                "    return fields"
            ),
            "new_text": (
                "def split_csv_record(line: str, delimiter: str = \",\") -> list[str]:\n"
                "    fields: list[str] = []\n"
                "    buf: list[str] = []\n"
                "    in_quotes = False\n"
                "    i = 0\n"
                "    n = len(line)\n"
                "\n"
                "    while i < n:\n"
                "        ch = line[i]\n"
                "        if ch == '\"':\n"
                "            if in_quotes and i + 1 < n and line[i + 1] == '\"':\n"
                "                buf.append('\"')\n"
                "                i += 2\n"
                "                continue\n"
                "            in_quotes = not in_quotes\n"
                "            i += 1\n"
                "            continue\n"
                "        if ch == delimiter and not in_quotes:\n"
                "            fields.append(\"\".join(buf))\n"
                "            buf = []\n"
                "            i += 1\n"
                "            continue\n"
                "        buf.append(ch)\n"
                "        i += 1\n"
                "\n"
                "    if in_quotes:\n"
                "        raise ValueError(f\"Unterminated quoted field in CSV line: {line!r}\")\n"
                "\n"
                "    fields.append(\"\".join(buf))\n"
                "    return fields"
            ),
            "root_cause_explanation": (
                "split_csv_record in telemparse/lexer.py used backslash escaping instead of RFC-4180 "
                "quote doubling, so a literal trailing backslash consumed the closing quote and '\"\"' "
                "toggled quote mode without emitting a literal quote character."
            ),
            "suspected_files": ["telemparse/lexer.py"],
            "suspected_functions": ["split_csv_record"],
        },
    },
    "logic-001": {
        "conventional_reads": [
            "tierbill/plans.py",
            "tierbill/invoice.py",
            "tierbill/brackets.py",
        ],
        "hypotheses": [
            {
                "id": "H1",
                "description": (
                    "allocate_bracket_units in tierbill/brackets.py treats half-open bracket "
                    "boundaries (start_unit..end_unit) as inclusive on both ends by using `<` instead "
                    "of `<=` and adding `+ 1` for non-zero start_unit."
                ),
                "suspected_files": ["tierbill/brackets.py"],
                "suspected_functions": ["allocate_bracket_units"],
            },
            {
                "id": "H2",
                "description": (
                    "standard_api_plan in tierbill/plans.py defines overlapping start_unit=999 "
                    "instead of contiguous 1000/5000 thresholds."
                ),
                "suspected_files": ["tierbill/plans.py"],
                "suspected_functions": ["standard_api_plan"],
            },
            {
                "id": "H3",
                "description": (
                    "generate_invoice in tierbill/invoice.py double-adds base_fee_cents or rounds "
                    "line subtotals upward."
                ),
                "suspected_files": ["tierbill/invoice.py"],
                "suspected_functions": ["generate_invoice"],
            },
        ],
        "experiments": [
            {
                "title": "Inspect PricingPlan bracket thresholds in tierbill/plans.py",
                "what_is_tested": "Verify whether plan bracket start_unit/end_unit definitions overlap",
                "distinguishes_hypotheses": ["H1", "H2", "H3"],
                "predictions": {
                    "H1": {"pass_likelihood": 0.10, "expected_observation": "Brackets use clean 0/1000/5000 boundaries"},
                    "H2": {"pass_likelihood": 0.85, "expected_observation": "Brackets use 999 or off-by-one definitions"},
                    "H3": {"pass_likelihood": 0.10, "expected_observation": "Brackets use clean 0/1000/5000 boundaries"},
                },
                "tool_name": "search_code",
                "tool_arguments": {"pattern": "999", "directory": "tierbill", "file_glob": "*.py"},
                "estimated_cost": 1.8,
                "observable_check": {"kind": "stdout_contains", "value": "999", "case_sensitive": True},
                "observable_assertion": "Search finds 999 in tierbill/plans.py",
            },
            {
                "title": "Probe allocate_bracket_units directly at boundary total_units=1000 and 1500",
                "what_is_tested": "Check per-bracket allocated units against total_units conservation invariant",
                "distinguishes_hypotheses": ["H1", "H2", "H3"],
                "predictions": {
                    "H1": {"pass_likelihood": 0.95, "expected_observation": "Sum of allocated units exceeds total_units by +1"},
                    "H2": {"pass_likelihood": 0.05, "expected_observation": "Sum of allocated units equals total_units"},
                    "H3": {"pass_likelihood": 0.05, "expected_observation": "Sum of allocated units equals total_units"},
                },
                "tool_name": "run_probe",
                "tool_arguments": {},
                "probe_code": (
                    "from tierbill.brackets import allocate_bracket_units\n"
                    "from tierbill.plans import standard_api_plan\n"
                    "plan = standard_api_plan()\n"
                    "alloc_1000 = allocate_bracket_units(1000, plan.brackets)\n"
                    "sum_1000 = sum(a.units for a in alloc_1000)\n"
                    "print('sum_1000=', sum_1000, [(a.bracket_name, a.units) for a in alloc_1000])\n"
                    "print('BOUNDARY_OVERCOUNT_CONFIRMED' if sum_1000 != 1000 else 'ALLOC_OK')\n"
                ),
                "estimated_cost": 0.35,
                "observable_check": {
                    "kind": "stdout_contains",
                    "value": "BOUNDARY_OVERCOUNT_CONFIRMED",
                    "case_sensitive": True,
                },
                "observable_assertion": "Probe confirms allocate_bracket_units allocates 1001 units for 1000 total_units",
            },
        ],
        "repair": {
            "file_path": "tierbill/brackets.py",
            "old_text": (
                "    for bracket in brackets:\n"
                "        if total_units < bracket.start_unit:\n"
                "            allocations.append(BracketAllocation(bracket.name, 0, 0))\n"
                "            continue\n"
                "        capped = total_units if bracket.end_unit is None else min(total_units, bracket.end_unit)\n"
                "        units = (capped - bracket.start_unit) + (1 if bracket.start_unit > 0 else 0)"
            ),
            "new_text": (
                "    for bracket in brackets:\n"
                "        if total_units <= bracket.start_unit:\n"
                "            allocations.append(BracketAllocation(bracket.name, 0, 0))\n"
                "            continue\n"
                "        capped = total_units if bracket.end_unit is None else min(total_units, bracket.end_unit)\n"
                "        units = capped - bracket.start_unit"
            ),
            "root_cause_explanation": (
                "allocate_bracket_units in tierbill/brackets.py checked `total_units < bracket.start_unit` "
                "instead of `<=` and added `+ 1` for brackets with `start_unit > 0`, double-counting "
                "the boundary unit across contiguous half-open tiers `(start_unit, end_unit]`."
            ),
            "suspected_files": ["tierbill/brackets.py"],
            "suspected_functions": ["allocate_bracket_units"],
        },
    },
    "config-001": {
        "conventional_reads": [
            "cfgstack/defaults.py",
            "cfgstack/env_parser.py",
            "cfgstack/loader.py",
        ],
        "hypotheses": [
            {
                "id": "H1",
                "description": (
                    "merge_layers in cfgstack/loader.py uses `if value:` truthiness filtering instead "
                    "of `if value is not None:`, discarding valid falsy overrides (`False`, `0`, `()`)."
                ),
                "suspected_files": ["cfgstack/loader.py"],
                "suspected_functions": ["merge_layers"],
            },
            {
                "id": "H2",
                "description": (
                    "parse_env_layer in cfgstack/env_parser.py parses 'false' as non-empty truthy "
                    "string or omits keys whose values are '0' or ''."
                ),
                "suspected_files": ["cfgstack/env_parser.py"],
                "suspected_functions": ["parse_env_layer"],
            },
            {
                "id": "H3",
                "description": (
                    "load_runtime_settings in cfgstack/loader.py passes layers in reversed precedence "
                    "order (`env_layer` before `base`)."
                ),
                "suspected_files": ["cfgstack/loader.py"],
                "suspected_functions": ["load_runtime_settings"],
            },
        ],
        "experiments": [
            {
                "title": "Probe parse_env_layer output on APP_VERIFY_SSL='false' and APP_MAX_RETRIES='0'",
                "what_is_tested": "Check whether parse_env_layer itself drops or misparses falsy env values",
                "distinguishes_hypotheses": ["H1", "H2", "H3"],
                "predictions": {
                    "H1": {"pass_likelihood": 0.05, "expected_observation": "parse_env_layer returns False and 0 accurately"},
                    "H2": {"pass_likelihood": 0.90, "expected_observation": "parse_env_layer drops or misparses falsy values"},
                    "H3": {"pass_likelihood": 0.05, "expected_observation": "parse_env_layer returns False and 0 accurately"},
                },
                "tool_name": "run_probe",
                "tool_arguments": {},
                "probe_code": (
                    "from cfgstack.env_parser import parse_env_layer\n"
                    "parsed = parse_env_layer({'APP_VERIFY_SSL': 'false', 'APP_MAX_RETRIES': '0', 'APP_CORS_ORIGINS': ''})\n"
                    "bad = (parsed.get('verify_ssl') is not False or parsed.get('max_retries') != 0)\n"
                    "print('ENV_PARSER_BAD' if bad else 'ENV_PARSER_OK', parsed)\n"
                ),
                "estimated_cost": 1.6,
                "observable_check": {"kind": "stdout_contains", "value": "ENV_PARSER_BAD", "case_sensitive": True},
                "observable_assertion": "Probe prints ENV_PARSER_BAD if env_parser fails on falsy strings",
            },
            {
                "title": "Probe merge_layers with explicit falsy override dictionary",
                "what_is_tested": "Test merge_layers({'verify_ssl': True, 'max_retries': 4}, {'verify_ssl': False, 'max_retries': 0})",
                "distinguishes_hypotheses": ["H1", "H2", "H3"],
                "predictions": {
                    "H1": {"pass_likelihood": 0.95, "expected_observation": "merge_layers ignores False and 0 overrides"},
                    "H2": {"pass_likelihood": 0.05, "expected_observation": "merge_layers preserves False and 0 overrides"},
                    "H3": {"pass_likelihood": 0.05, "expected_observation": "merge_layers preserves False and 0 overrides"},
                },
                "tool_name": "run_probe",
                "tool_arguments": {},
                "probe_code": (
                    "from cfgstack.loader import merge_layers\n"
                    "res = merge_layers({'verify_ssl': True, 'max_retries': 4}, {'verify_ssl': False, 'max_retries': 0})\n"
                    "print('MERGE_DROPPED_FALSY' if (res['verify_ssl'] is True or res['max_retries'] == 4) else 'MERGE_OK', res)\n"
                ),
                "estimated_cost": 0.35,
                "observable_check": {
                    "kind": "stdout_contains",
                    "value": "MERGE_DROPPED_FALSY",
                    "case_sensitive": True,
                },
                "observable_assertion": "Probe confirms merge_layers drops False and 0 overrides",
            },
        ],
        "repair": {
            "file_path": "cfgstack/loader.py",
            "old_text": (
                "def merge_layers(*layers: Mapping[str, Any]) -> dict[str, Any]:\n"
                "    merged: dict[str, Any] = {}\n"
                "    for layer in layers:\n"
                "        for key, value in layer.items():\n"
                "            if value:\n"
                "                merged[key] = value\n"
                "            elif key not in merged and value is not None:\n"
                "                merged[key] = value\n"
                "    return merged"
            ),
            "new_text": (
                "def merge_layers(*layers: Mapping[str, Any]) -> dict[str, Any]:\n"
                "    merged: dict[str, Any] = {}\n"
                "    for layer in layers:\n"
                "        for key, value in layer.items():\n"
                "            if value is not None:\n"
                "                merged[key] = value\n"
                "    return merged"
            ),
            "root_cause_explanation": (
                "merge_layers in cfgstack/loader.py guarded overrides with `if value:` instead of "
                "`if value is not None:`, preventing legitimate falsy settings (`False`, `0`, empty "
                "tuples/strings) in higher-precedence layers from overriding earlier truthy values."
            ),
            "suspected_files": ["cfgstack/loader.py"],
            "suspected_functions": ["merge_layers"],
        },
    },
    "integ-001": {
        "conventional_reads": [
            "orderflow/tax.py",
            "orderflow/discounts.py",
            "orderflow/checkout.py",
        ],
        "hypotheses": [
            {
                "id": "H1",
                "description": (
                    "finalize_checkout in orderflow/checkout.py unpacks compute_promo_cents() as "
                    "`(net_subtotal, discount_cents)` in reversed order relative to "
                    "orderflow/discounts.py's `(discount_cents, net_subtotal_cents)` return contract."
                ),
                "suspected_files": ["orderflow/checkout.py", "orderflow/discounts.py"],
                "suspected_functions": ["finalize_checkout", "compute_promo_cents"],
            },
            {
                "id": "H2",
                "description": (
                    "compute_promo_cents in orderflow/discounts.py sets `net_subtotal_cents = discount_cents` "
                    "or multiplies by `(100 - pct)` inverted."
                ),
                "suspected_files": ["orderflow/discounts.py"],
                "suspected_functions": ["compute_promo_cents"],
            },
            {
                "id": "H3",
                "description": (
                    "calculate_sales_tax in orderflow/tax.py applies tax against discount_cents "
                    "or mutates subtotal scaling."
                ),
                "suspected_files": ["orderflow/tax.py"],
                "suspected_functions": ["calculate_sales_tax"],
            },
        ],
        "experiments": [
            {
                "title": "Test calculate_sales_tax basis-point math in isolation",
                "what_is_tested": "Check whether calculate_sales_tax(8000, 1000) returns 800 cents",
                "distinguishes_hypotheses": ["H1", "H2", "H3"],
                "predictions": {
                    "H1": {"pass_likelihood": 0.10, "expected_observation": "Tax math returns 800 cents accurately"},
                    "H2": {"pass_likelihood": 0.10, "expected_observation": "Tax math returns 800 cents accurately"},
                    "H3": {"pass_likelihood": 0.85, "expected_observation": "Tax math miscomputes cents"},
                },
                "tool_name": "run_probe",
                "tool_arguments": {},
                "probe_code": (
                    "from orderflow.tax import calculate_sales_tax\n"
                    "t = calculate_sales_tax(8000, 1000)\n"
                    "print('TAX_BUG' if t != 800 else 'TAX_OK', t)\n"
                ),
                "estimated_cost": 1.7,
                "observable_check": {"kind": "stdout_contains", "value": "TAX_BUG", "case_sensitive": True},
                "observable_assertion": "Probe prints TAX_BUG if calculate_sales_tax fails",
            },
            {
                "title": "Compare compute_promo_cents return tuple against finalize_checkout unpacking",
                "what_is_tested": "Inspect actual tuple returned by compute_promo_cents(10000, 'SAVE20') vs receipt fields",
                "distinguishes_hypotheses": ["H1", "H2", "H3"],
                "predictions": {
                    "H1": {"pass_likelihood": 0.95, "expected_observation": "discounts returns (2000, 8000) while checkout assigns net_subtotal=2000"},
                    "H2": {"pass_likelihood": 0.05, "expected_observation": "discounts itself returns inverted values"},
                    "H3": {"pass_likelihood": 0.05, "expected_observation": "Both discounts and checkout net_subtotal equal 8000"},
                },
                "tool_name": "run_probe",
                "tool_arguments": {},
                "probe_code": (
                    "from orderflow.discounts import compute_promo_cents\n"
                    "from orderflow.checkout import LineItem, finalize_checkout\n"
                    "from orderflow.ledger import LedgerBook\n"
                    "raw_tuple = compute_promo_cents(10000, 'SAVE20')\n"
                    "receipt = finalize_checkout('ord-1', [LineItem('sku', 10000, 1)], 1000, LedgerBook(), 'SAVE20')\n"
                    "swapped = (raw_tuple == (2000, 8000) and receipt.net_subtotal_cents == 2000 and receipt.discount_cents == 8000)\n"
                    "print('TUPLE_SWAP_CONFIRMED' if swapped else 'NO_SWAP', raw_tuple, receipt)\n"
                ),
                "estimated_cost": 0.35,
                "observable_check": {
                    "kind": "stdout_contains",
                    "value": "TUPLE_SWAP_CONFIRMED",
                    "case_sensitive": True,
                },
                "observable_assertion": "Probe confirms compute_promo_cents returns (2000, 8000) which finalize_checkout swaps",
            },
        ],
        "repair": {
            "file_path": "orderflow/checkout.py",
            "old_text": (
                "    if promo_code:\n"
                "        net_subtotal, discount_cents = compute_promo_cents(gross_subtotal, promo_code)\n"
                "    else:"
            ),
            "new_text": (
                "    if promo_code:\n"
                "        discount_cents, net_subtotal = compute_promo_cents(gross_subtotal, promo_code)\n"
                "    else:"
            ),
            "root_cause_explanation": (
                "compute_promo_cents in orderflow/discounts.py returns `(discount_cents, net_subtotal_cents)`, "
                "but finalize_checkout in orderflow/checkout.py unpacked the tuple in reversed order as "
                "`net_subtotal, discount_cents`, masking the bug on symmetric 50% promos while inverting "
                "asymmetric discounts."
            ),
            "suspected_files": ["orderflow/checkout.py"],
            "suspected_functions": ["finalize_checkout"],
        },
    },
}


def register_development_smoke_scripts(provider: ScriptedProvider) -> ScriptedProvider:
    """Register deterministic smoke-test handlers for the 5 development cases ONLY."""
    for case_id, spec in DEV_SMOKE_SPECS.items():
        provider.register_case_script(case_id, _make_dev_case_handler(spec))
    return provider
