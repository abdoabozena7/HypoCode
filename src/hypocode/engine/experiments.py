"""Stage 3 candidate experiment plan parsing, normalization, and lifecycle helpers."""

from __future__ import annotations

import re
from typing import Any

from hypocode.contracts import (
    ExperimentPlan,
    ExperimentStatus,
    Hypothesis,
    ObservableCheck,
    ObservableCheckKind,
    OutcomePrediction,
    ToolName,
)

_HYP_ID_PREFIX_RE = re.compile(r"^(H(?:_UNK|\d+))\b", re.IGNORECASE)


def normalize_hypothesis_id_ref(raw_ref: str, known_hypothesis_ids: set[str]) -> str:
    """Normalize LLM references like ``'H1: Cache key collision'`` to canonical ``'H1'``."""
    cleaned = raw_ref.strip()
    if cleaned in known_hypothesis_ids:
        return cleaned
    m = _HYP_ID_PREFIX_RE.match(cleaned)
    if m:
        candidate = m.group(1).upper()
        if not known_hypothesis_ids or candidate in known_hypothesis_ids:
            return candidate
    return cleaned


def normalize_tool_arguments(tool_name: ToolName, raw_args: dict[str, Any]) -> dict[str, Any]:
    """Normalize common LLM argument key aliases into canonical ToolExecutor argument names."""
    args = dict(raw_args)
    if tool_name == ToolName.READ_FILE:
        if "file_path" not in args:
            for alias in ("path", "filename", "file", "target"):
                if isinstance(args.get(alias), str) and args[alias].strip():
                    args["file_path"] = args.pop(alias)
                    break
    elif tool_name == ToolName.SEARCH_CODE:
        if "pattern" not in args:
            for alias in ("query", "regex", "search", "keyword"):
                if isinstance(args.get(alias), str) and args[alias].strip():
                    args["pattern"] = args.pop(alias)
                    break
    elif tool_name == ToolName.RUN_COMMAND:
        if "argv" not in args:
            for alias in ("command", "cmd", "args"):
                if args.get(alias) is not None:
                    args["argv"] = args.pop(alias)
                    break
    elif tool_name == ToolName.LIST_FILES:
        if "directory" not in args and isinstance(args.get("path"), str):
            args["directory"] = args.pop("path")
    return args


def _parse_tool_name(raw_tool: Any, has_probe_code: bool) -> ToolName:
    if has_probe_code and not raw_tool:
        return ToolName.RUN_PROBE
    raw_str = str(raw_tool or "").strip().lower()
    for member in ToolName:
        if member.value == raw_str:
            return member
    return ToolName.RUN_PROBE if has_probe_code else ToolName.SEARCH_CODE


def _parse_observable_check(item: dict[str, Any]) -> ObservableCheck:
    raw_check = item.get("observable_check")
    if isinstance(raw_check, dict):
        raw_kind = str(raw_check.get("kind", ObservableCheckKind.EXIT_ZERO.value)).strip().lower()
        kind = ObservableCheckKind.EXIT_ZERO
        for member in ObservableCheckKind:
            if member.value == raw_kind:
                kind = member
                break
        return ObservableCheck(
            kind=kind,
            value=str(raw_check.get("value", "")),
            case_sensitive=bool(raw_check.get("case_sensitive", True)),
        )
    return ObservableCheck(kind=ObservableCheckKind.EXIT_ZERO, value="", case_sensitive=True)


def _parse_predictions(
    raw_preds: Any,
    known_hypothesis_ids: set[str],
) -> dict[str, OutcomePrediction]:
    if not isinstance(raw_preds, dict):
        return {}
    predictions: dict[str, OutcomePrediction] = {}
    for hid, val in raw_preds.items():
        key = normalize_hypothesis_id_ref(str(hid), known_hypothesis_ids)
        # Keep open-world placeholder H_UNK strictly at its mathematical neutral prior (0.50)
        # so falsifying one concrete hypothesis H1 never inflates H_UNK over uncontradicted H2!
        if not key or key == "H_UNK":
            continue
        if isinstance(val, dict):
            raw_like = val.get("pass_likelihood", val.get("likelihood", 0.5))
            try:
                likelihood = min(1.0, max(0.0, float(raw_like)))
            except (TypeError, ValueError):
                likelihood = 0.5
            expected_obs = str(val.get("expected_observation", ""))
            predictions[key] = OutcomePrediction(
                pass_likelihood=likelihood,
                expected_observation=expected_obs,
            )
        elif isinstance(val, (int, float)) and not isinstance(val, bool):
            predictions[key] = OutcomePrediction(
                pass_likelihood=min(1.0, max(0.0, float(val))),
                expected_observation="",
            )
    return predictions


def _repair_json_unescaped_newlines_in_python_strings(code: str) -> str:
    """Re-escape literal newlines inside single-line Python string literals caused by JSON decoding."""
    import ast

    try:
        ast.parse(code)
        return code
    except SyntaxError:
        pass

    out: list[str] = []
    in_quote: str | None = None
    i = 0
    n = len(code)
    while i < n:
        ch = code[i]
        if in_quote is None:
            if code[i : i + 3] in ("'''", '"""'):
                in_quote = code[i : i + 3]
                out.append(in_quote)
                i += 3
                continue
            if ch in ("'", '"'):
                in_quote = ch
                out.append(ch)
                i += 1
                continue
            if ch == "#":
                nl = code.find("\n", i)
                if nl == -1:
                    out.append(code[i:])
                    break
                out.append(code[i : nl + 1])
                i = nl + 1
                continue
            out.append(ch)
            i += 1
        elif len(in_quote) == 3:
            if ch == "\\" and i + 1 < n:
                out.append(code[i : i + 2])
                i += 2
                continue
            if code[i : i + 3] == in_quote:
                out.append(in_quote)
                in_quote = None
                i += 3
                continue
            out.append(ch)
            i += 1
        else:
            if ch == "\\" and i + 1 < n:
                out.append(code[i : i + 2])
                i += 2
                continue
            if ch == in_quote:
                out.append(ch)
                in_quote = None
                i += 1
                continue
            if ch == "\n":
                out.append("\\n")
                i += 1
                continue
            if ch == "\r":
                i += 1
                continue
            out.append(ch)
            i += 1

    repaired = "".join(out)
    try:
        ast.parse(repaired)
        return repaired
    except SyntaxError:
        return code


def parse_candidate_experiments(
    payload: dict[str, Any] | list[Any],
    *,
    hypotheses: list[Hypothesis],
    existing_experiments: list[ExperimentPlan] | None = None,
    max_candidates: int = 5,
) -> list[ExperimentPlan]:
    """Parse and validate candidate ``ExperimentPlan`` items from model JSON output."""
    if isinstance(payload, dict):
        raw_list = payload.get("experiments", [])
        if not isinstance(raw_list, list):
            raw_list = []
    elif isinstance(payload, list):
        raw_list = payload
    else:
        raw_list = []

    prior = list(existing_experiments or [])
    used_ids = {exp.id for exp in prior}
    known_hids = {h.id for h in hypotheses}

    next_idx = len(prior) + 1
    parsed: list[ExperimentPlan] = []

    for item in raw_list:
        if len(parsed) >= max_candidates:
            break
        if not isinstance(item, dict):
            continue

        raw_id = str(item.get("id", "")).strip()
        if raw_id and raw_id not in used_ids:
            exp_id = raw_id
        else:
            while f"E{next_idx}" in used_ids:
                next_idx += 1
            exp_id = f"E{next_idx}"
            next_idx += 1
        used_ids.add(exp_id)

        raw_args = item.get("tool_arguments")
        tool_args = dict(raw_args) if isinstance(raw_args, dict) else {}

        probe_code_raw = item.get("probe_code")
        if not (isinstance(probe_code_raw, str) and probe_code_raw.strip()):
            for nested_key in ("probe_code", "python_code", "code", "script"):
                nested_val = tool_args.get(nested_key)
                if isinstance(nested_val, str) and nested_val.strip():
                    probe_code_raw = tool_args.pop(nested_key)
                    break

        probe_code = (
            _repair_json_unescaped_newlines_in_python_strings(str(probe_code_raw))
            if isinstance(probe_code_raw, str) and probe_code_raw.strip()
            else None
        )
        probe_name_raw = item.get("probe_name") or tool_args.get("probe_name")
        probe_name = (
            str(probe_name_raw).strip().removesuffix(".py")
            if isinstance(probe_name_raw, str) and str(probe_name_raw).strip()
            else (f"probe_{exp_id.lower()}" if probe_code else None)
        )

        tool_name = _parse_tool_name(item.get("tool_name"), has_probe_code=probe_code is not None)
        tool_args = normalize_tool_arguments(tool_name, tool_args)

        # Skip broken run_probe candidates that neither supply probe_code nor reference an existing probe_name.
        if tool_name == ToolName.RUN_PROBE and probe_code is None and "probe_name" not in tool_args:
            used_ids.discard(exp_id)
            next_idx -= 1
            continue

        try:
            estimated_cost = float(item.get("estimated_cost", 1.0))
        except (TypeError, ValueError):
            estimated_cost = 1.0
        if estimated_cost <= 0.0:
            estimated_cost = 0.1

        predictions = _parse_predictions(item.get("predictions"), known_hids)
        raw_distinguishes = item.get("distinguishes_hypotheses")
        if isinstance(raw_distinguishes, list):
            distinguishes = [
                normalize_hypothesis_id_ref(str(x), known_hids)
                for x in raw_distinguishes
                if str(x).strip()
            ]
        else:
            distinguishes = [hid for hid in predictions if hid != "H_UNK"]

        raw_preconds = item.get("required_preconditions")
        preconditions = (
            [str(x).strip() for x in raw_preconds if str(x).strip()]
            if isinstance(raw_preconds, list)
            else []
        )

        temp_mod = bool(item.get("temporarily_modifies_code", False)) or (
            tool_name == ToolName.APPLY_PATCH
        )

        # Ground experiment cost in empirical tool execution profiles so LLMs cannot
        # assign unrealistically low costs to expensive full test runs or mutating probes.
        tool_cost_floors: dict[ToolName, float] = {
            ToolName.LIST_FILES: 0.15,
            ToolName.SEARCH_CODE: 0.20,
            ToolName.READ_FILE: 0.20,
            ToolName.INSPECT_GIT_DIFF: 0.20,
            ToolName.COLLECT_ENVIRONMENT_INFO: 0.25,
            ToolName.CREATE_PROBE: 0.25,
            ToolName.RUN_PROBE: 0.30,
            ToolName.RUN_COMMAND: 0.80,
            ToolName.RUN_TESTS: 1.50,
            ToolName.APPLY_PATCH: 1.20,
            ToolName.RESET_WORKSPACE: 0.50,
        }
        floor_cost = tool_cost_floors.get(tool_name, 0.25) + (0.75 if temp_mod else 0.0)
        if "estimated_cost" not in item or item.get("estimated_cost") is None:
            estimated_cost = floor_cost
        else:
            estimated_cost = max(estimated_cost, floor_cost)

        title = str(item.get("title") or f"Diagnostic experiment {exp_id}").strip()
        what_is_tested = str(item.get("what_is_tested") or title).strip()
        observable_check = _parse_observable_check(item)
        observable_assertion = str(
            item.get("observable_assertion") or f"{observable_check.kind.value}({observable_check.value!r})"
        ).strip()

        parsed.append(
            ExperimentPlan(
                id=exp_id,
                title=title,
                what_is_tested=what_is_tested,
                distinguishes_hypotheses=distinguishes,
                predictions=predictions,
                tool_name=tool_name,
                tool_arguments=tool_args,
                probe_code=probe_code,
                probe_name=probe_name,
                estimated_cost=estimated_cost,
                required_preconditions=preconditions,
                temporarily_modifies_code=temp_mod,
                observable_check=observable_check,
                observable_assertion=observable_assertion,
                status=ExperimentStatus.CANDIDATE,
            )
        )

    return parsed


def mark_remaining_candidates_skipped(experiments: list[ExperimentPlan]) -> list[ExperimentPlan]:
    """Transition any unexecuted ``CANDIDATE`` experiments to ``SKIPPED``."""
    return [
        exp.model_copy(update={"status": ExperimentStatus.SKIPPED})
        if exp.status == ExperimentStatus.CANDIDATE
        else exp
        for exp in experiments
    ]
