"""Deterministic ScriptedProvider for unit tests, smoke runs, and replay validation.

Security & Epistemic Integrity Invariant:
- ``is_scripted`` is ALWAYS ``True`` and ``usage`` is ALWAYS ``TokenUsage()`` (all ``None``).
- The built-in fallback operates strictly in-memory on ``user_prompt`` and ``context_metadata``
  supplied by the caller. It NEVER opens filesystem paths or inspects external directories.
"""

from __future__ import annotations

import ast
import json
import re
import time
from collections import deque
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, Callable, Sequence

from hypocode.contracts import ModelResponse, ProviderKind, TokenUsage
from hypocode.providers.base import ModelProvider, ProviderError, extract_json_payload

ScriptResponseItem = dict[str, Any] | list[Any] | str | Exception | Callable[..., Any]
ScriptHandler = Callable[[str, str, str, dict[str, Any]], dict[str, Any] | list[Any] | str]

_TRACEBACK_FILE_RE = re.compile(r'File "([^"]+)", line (\d+), in ([A-Za-z0-9_<>\-]+)')
_PY_IDENT_RE = re.compile(r"\b([a-zA-Z_][a-zA-Z0-9_]{2,})\b")


def _is_test_path(path: str) -> bool:
    norm = path.replace("\\", "/").lstrip("./")
    name = PurePosixPath(norm).name
    parts = PurePosixPath(norm).parts
    if name.startswith("test_") and name.endswith(".py"):
        return True
    if name.endswith("_test.py") or name == "conftest.py":
        return True
    return "tests" in parts or "test" in parts


@dataclass
class _SuspectCandidate:
    file_path: str
    function_name: str
    description: str
    old_text: str = ""
    new_text: str = ""
    probe_snippet: str = ""
    score: float = 1.0


class ScriptedProvider(ModelProvider):
    """Deterministic model provider supporting custom scripts and pure in-memory code analysis."""

    def __init__(
        self,
        model_name: str = "scripted-deterministic",
        responses: Sequence[ScriptResponseItem] | dict[str, Any] | None = None,
        task_handlers: dict[str, ScriptHandler] | None = None,
        case_handlers: dict[str, ScriptHandler] | None = None,
    ) -> None:
        self._model_name = model_name
        self._response_queue: deque[ScriptResponseItem] = deque()
        self._task_queues: dict[str, deque[ScriptResponseItem]] = {}
        self._task_handlers: dict[str, ScriptHandler] = dict(task_handlers or {})
        self._case_handlers: dict[str, ScriptHandler] = dict(case_handlers or {})
        self._case_queues: dict[str, deque[ScriptResponseItem]] = {}
        self.call_history: list[dict[str, Any]] = []

        if isinstance(responses, dict):
            for tag, item in responses.items():
                self.register_task_handler(tag, item)
        elif responses is not None:
            for item in responses:
                self._response_queue.append(item)

    @property
    def provider_kind(self) -> ProviderKind:
        return ProviderKind.SCRIPTED

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def is_scripted(self) -> bool:
        return True

    def enqueue_response(self, response: ScriptResponseItem) -> None:
        """Append a scripted response (dict, list, JSON string, callable, or Exception) to FIFO queue."""
        self._response_queue.append(response)

    def register_task_handler(
        self,
        task_tag: str,
        handler: ScriptHandler | Sequence[ScriptResponseItem] | dict[str, Any],
    ) -> None:
        """Register a callback, static dict, or response sequence for a specific ``task_tag``."""
        if callable(handler):
            self._task_handlers[task_tag] = handler
        elif isinstance(handler, dict):
            self._task_handlers[task_tag] = lambda _s, _u, _t, _m, _d=handler: _d
        else:
            self._task_queues[task_tag] = deque(handler)

    def register_case_script(
        self,
        case_id: str,
        handler: ScriptHandler | Sequence[ScriptResponseItem] | dict[str, Any],
    ) -> None:
        """Register a deterministic script handler or response queue for a specific ``case_id``."""
        if callable(handler):
            self._case_handlers[case_id] = handler
        elif isinstance(handler, dict):
            by_tag = handler
            self._case_handlers[case_id] = (
                lambda sys_p, usr_p, tag, meta, _map=by_tag: _map[tag](sys_p, usr_p, tag, meta)
                if tag in _map and callable(_map[tag])
                else _map.get(tag, _map)
            )
        else:
            self._case_queues[case_id] = deque(handler)

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        task_tag: str,
        context_metadata: dict[str, Any] | None = None,
    ) -> ModelResponse:
        start_time = time.perf_counter()
        meta = dict(context_metadata or {})
        self.call_history.append(
            {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "task_tag": task_tag,
                "context_metadata": meta,
            }
        )

        raw_item = self._resolve_next_scripted_item(system_prompt, user_prompt, task_tag, meta)
        if isinstance(raw_item, Exception):
            if isinstance(raw_item, ProviderError):
                raise raw_item
            raise ProviderError(
                f"Scripted provider error: {raw_item}",
                provider_kind=self.provider_kind,
                cause=raw_item,
            ) from raw_item

        if isinstance(raw_item, str):
            content = raw_item
            parsed_json = extract_json_payload(content, provider_kind=self.provider_kind)
        elif isinstance(raw_item, (dict, list)):
            parsed_json = raw_item
            content = json.dumps(raw_item, indent=2)
        else:
            raise ProviderError(
                f"Unsupported scripted response type: {type(raw_item).__name__}",
                provider_kind=self.provider_kind,
            )

        latency = max(0.0, time.perf_counter() - start_time)
        return ModelResponse(
            content=content,
            parsed_json=parsed_json,
            provider_kind=ProviderKind.SCRIPTED,
            model_name=self._model_name,
            is_scripted=True,
            usage=TokenUsage(),
            latency_seconds=latency,
        )

    def _resolve_next_scripted_item(
        self,
        system_prompt: str,
        user_prompt: str,
        task_tag: str,
        meta: dict[str, Any],
    ) -> Any:
        if self._response_queue:
            item = self._response_queue.popleft()
            return self._invoke_if_callable(item, system_prompt, user_prompt, task_tag, meta)

        case_id = str(meta.get("case_id", "") or "")
        if case_id and case_id in self._case_queues and self._case_queues[case_id]:
            item = self._case_queues[case_id].popleft()
            return self._invoke_if_callable(item, system_prompt, user_prompt, task_tag, meta)

        if case_id and case_id in self._case_handlers:
            result = self._case_handlers[case_id](system_prompt, user_prompt, task_tag, meta)
            if result is not None:
                return result

        if task_tag in self._task_queues and self._task_queues[task_tag]:
            item = self._task_queues[task_tag].popleft()
            return self._invoke_if_callable(item, system_prompt, user_prompt, task_tag, meta)

        if task_tag in self._task_handlers:
            return self._task_handlers[task_tag](system_prompt, user_prompt, task_tag, meta)

        return self._fallback_analyze(user_prompt, task_tag, meta)

    @staticmethod
    def _invoke_if_callable(
        item: Any,
        system_prompt: str,
        user_prompt: str,
        task_tag: str,
        meta: dict[str, Any],
    ) -> Any:
        if callable(item) and not isinstance(item, type):
            return item(system_prompt, user_prompt, task_tag, meta)
        return item

    # ------------------------------------------------------------------
    # Pure in-memory deterministic code-inspection fallback
    # ------------------------------------------------------------------

    def _fallback_analyze(
        self,
        user_prompt: str,
        task_tag: str,
        meta: dict[str, Any],
    ) -> dict[str, Any]:
        workspace_files: dict[str, str] = {
            str(k).replace("\\", "/").lstrip("./"): str(v)
            for k, v in (meta.get("workspace_files") or {}).items()
            if isinstance(v, str)
        }
        known_file_paths: list[str] = [
            str(p).replace("\\", "/").lstrip("./")
            for p in (meta.get("file_list") or list(workspace_files.keys()))
            if str(p).strip()
        ]
        bug_report = str(meta.get("bug_report") or "")
        repro_output = str(meta.get("reproduction_output") or "")
        combined_text = f"{bug_report}\n{repro_output}\n{user_prompt}"

        candidates = self._discover_suspects(workspace_files, known_file_paths, combined_text)

        if task_tag == "generate_hypotheses":
            return self._build_hypotheses_response(candidates, meta)
        if task_tag == "plan_experiments":
            return self._build_experiments_response(candidates, workspace_files, known_file_paths, meta)
        if task_tag == "select_experiment":
            return self._build_llm_selection_response(meta)
        if task_tag == "propose_repair":
            return self._build_repair_response(candidates, workspace_files, combined_text, meta)
        if task_tag == "conventional_step":
            return self._build_conventional_step_response(
                candidates, workspace_files, known_file_paths, combined_text, meta
            )
        return {"status": "ok", "task_tag": task_tag}

    def _discover_suspects(
        self,
        workspace_files: dict[str, str],
        known_file_paths: list[str],
        combined_text: str,
    ) -> list[_SuspectCandidate]:
        source_files = {p: c for p, c in workspace_files.items() if p.endswith(".py") and not _is_test_path(p)}
        tb_mentions: dict[str, set[str]] = {}
        for fpath, _lineno, func_name in _TRACEBACK_FILE_RE.findall(combined_text):
            norm = fpath.replace("\\", "/")
            for known in list(source_files.keys()) + known_file_paths:
                if norm.endswith(known) or PurePosixPath(norm).name == PurePosixPath(known).name:
                    tb_mentions.setdefault(known, set()).add(func_name)

        prompt_tokens = set(_PY_IDENT_RE.findall(combined_text.lower()))
        suspects: list[_SuspectCandidate] = []

        for file_path, source in sorted(source_files.items()):
            suspects.extend(
                self._inspect_python_source(
                    file_path=file_path,
                    source=source,
                    tb_funcs=tb_mentions.get(file_path, set()),
                    prompt_tokens=prompt_tokens,
                    combined_text=combined_text,
                )
            )

        if not suspects:
            non_test_paths = [p for p in known_file_paths if p.endswith(".py") and not _is_test_path(p)]
            for idx, path in enumerate(non_test_paths[:3]):
                suspects.append(
                    _SuspectCandidate(
                        file_path=path,
                        function_name="module_entry",
                        description=f"Potential defect in {path} affecting reported reproduction failure.",
                        score=max(0.1, 1.0 - idx * 0.2),
                    )
                )

        suspects.sort(key=lambda c: (-round(c.score, 6), c.file_path, c.function_name, c.description))
        return suspects

    def _inspect_python_source(
        self,
        *,
        file_path: str,
        source: str,
        tb_funcs: set[str],
        prompt_tokens: set[str],
        combined_text: str,
    ) -> list[_SuspectCandidate]:
        results: list[_SuspectCandidate] = []
        lines = source.splitlines()
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return results

        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            func_name = node.name
            start = max(1, node.lineno)
            end = max(start, getattr(node, "end_lineno", start))
            func_lines = lines[start - 1 : end]
            func_text = "\n".join(func_lines)

            base_score = 1.0
            if func_name in tb_funcs:
                base_score += 3.0
            elif tb_funcs:
                base_score += 0.8
            if func_name.lower() in prompt_tokens:
                base_score += 2.0
            if PurePosixPath(file_path).stem.lower() in prompt_tokens:
                base_score += 1.2

            mutations = self._detect_function_defects(node, func_lines, combined_text)
            if mutations:
                for rank_idx, (desc, old_txt, new_txt, probe_expr, bonus) in enumerate(mutations):
                    results.append(
                        _SuspectCandidate(
                            file_path=file_path,
                            function_name=func_name,
                            description=f"In {file_path}:{func_name} — {desc}",
                            old_text=old_txt,
                            new_text=new_txt,
                            probe_snippet=probe_expr,
                            score=base_score + bonus - rank_idx * 0.15,
                        )
                    )
            else:
                results.append(
                    _SuspectCandidate(
                        file_path=file_path,
                        function_name=func_name,
                        description=f"Suspected logic or boundary handling defect in {file_path}:{func_name}.",
                        old_text="",
                        new_text="",
                        probe_snippet="",
                        score=base_score,
                    )
                )
            del func_text
        return results

    def _detect_function_defects(
        self,
        func_node: ast.FunctionDef | ast.AsyncFunctionDef,
        func_lines: list[str],
        combined_text: str,
    ) -> list[tuple[str, str, str, str, float]]:
        """Detect candidate single-block mutations in a function strictly from visible source & failure text."""
        candidates: list[tuple[str, str, str, str, float]] = []
        lower_ctx = combined_text.lower()

        # 1. Mutable default arguments: def f(x, items=[]) or def f(x, cache={})
        for default_node in list(func_node.args.defaults) + [
            d for d in func_node.args.kw_defaults if d is not None
        ]:
            if isinstance(default_node, (ast.List, ast.Dict, ast.Set)):
                header_line = func_lines[0]
                if "=[]" in header_line.replace(" ", "") or "={}" in header_line.replace(" ", ""):
                    m = re.search(r"(\b[a-zA-Z_][a-zA-Z0-9_]*)\s*=\s*(\[\]|\{\})", header_line)
                    if m:
                        param_name, literal = m.group(1), m.group(2)
                        indent_match = re.match(r"^(\s*)", func_lines[1] if len(func_lines) > 1 else "    ")
                        body_indent = indent_match.group(1) if indent_match and indent_match.group(1) else "    "
                        new_header = re.sub(
                            rf"\b{re.escape(param_name)}\s*=\s*{re.escape(literal)}",
                            f"{param_name}=None",
                            header_line,
                            count=1,
                        )
                        init_guard = f"{body_indent}if {param_name} is None:\n{body_indent}    {param_name} = {literal}"
                        candidates.append(
                            (
                                f"Mutable default argument '{param_name}={literal}' retains state across calls",
                                header_line,
                                f"{new_header}\n{init_guard}",
                                f"{param_name}={literal}",
                                4.0,
                            )
                        )

        # Line-by-line deterministic pattern checks within the function body
        for line in func_lines[1:]:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue

            # 2. Falsy config/value fallback: `x or default` when 0 / False / "" are valid
            or_match = re.search(r"^(\s*(?:return|[a-zA-Z0-9_.\[\]'\"]+\s*=)\s*)([a-zA-Z_][a-zA-Z0-9_.\[\]'\"]*)\s+or\s+(.+)$", line)
            if or_match and ("0" in lower_ctx or "false" in lower_ctx or "empty" in lower_ctx or "none" in lower_ctx or "override" in lower_ctx or "default" in lower_ctx):
                prefix, lhs, rhs = or_match.group(1), or_match.group(2), or_match.group(3)
                new_line = f"{prefix}{rhs} if {lhs} is None else {lhs}"
                candidates.append(
                    (
                        f"Truthiness fallback '{lhs} or {rhs}' clobbers valid falsy values (0/False/'')",
                        line,
                        new_line,
                        stripped,
                        3.8,
                    )
                )

            # 3. Key-value split without maxsplit=1: `.split("=")` or `.split(":")`
            split_match = re.search(r"\.split\(\s*(['\"][=:]['\"])\s*\)", line)
            if split_match:
                sep = split_match.group(1)
                new_line = line.replace(split_match.group(0), f".split({sep}, 1)", 1)
                candidates.append(
                    (
                        f"Unbounded split({sep}) breaks values containing {sep}",
                        line,
                        new_line,
                        split_match.group(0),
                        3.6,
                    )
                )

            # 4. Arithmetic sign inversion on discount/deduction/offset/delta/fee
            arith_add = re.search(r"(\b(?:price|total|subtotal|amount|balance|score|value|remaining|count)\b\s*)(\+)(\s*\b(?:discount|deduction|rebate|fee_refund|decrement|cost|used|spent|step)\b)", line)
            if arith_add:
                new_line = line[: arith_add.start(2)] + "-" + line[arith_add.end(2) :]
                candidates.append(
                    (
                        f"Addition used instead of subtraction in '{stripped}'",
                        line,
                        new_line,
                        stripped,
                        3.7,
                    )
                )

            arith_sub = re.search(r"(\b(?:price|total|subtotal|amount|balance|score|value|count)\b\s*)(-)(\s*\b(?:tax|fee|bonus|increment|surcharge|interest)\b)", line)
            if arith_sub:
                new_line = line[: arith_sub.start(2)] + "+" + line[arith_sub.end(2) :]
                candidates.append(
                    (
                        f"Subtraction used instead of addition in '{stripped}'",
                        line,
                        new_line,
                        stripped,
                        3.7,
                    )
                )

            # 5. Off-by-one range(len(...) - 1) or range(1, len(...))
            if "range(len(" in stripped and "- 1)" in stripped:
                new_line = re.sub(r"range\(len\(([^)]+)\)\s*-\s*1\)", r"range(len(\1))", line, count=1)
                if new_line != line:
                    candidates.append(
                        (
                            f"Off-by-one loop bound in '{stripped}' skips final element",
                            line,
                            new_line,
                            stripped,
                            3.5,
                        )
                    )

            # 6. Integer floor division `//` truncating float result
            if "//" in stripped and not stripped.startswith("#"):
                # Avoid comments or URLs
                new_line = line.replace("//", "/", 1)
                bonus = 3.4 if ("float" in lower_ctx or "." in lower_ctx or "average" in lower_ctx or "mean" in lower_ctx or "ratio" in lower_ctx or "rate" in lower_ctx) else 2.1
                candidates.append(
                    (
                        f"Floor division '//' truncates fractional precision in '{stripped}'",
                        line,
                        new_line,
                        stripped,
                        bonus,
                    )
                )

            # 7. Boundary comparison `<` vs `<=` and `>` vs `>=`
            if any(op in stripped for op in (" <= ", " >= ", " < ", " > ")):
                boundary_hint = any(
                    kw in lower_ctx
                    for kw in ("boundary", "equal", "exact", "inclusive", "exclusive", "ttl", "expir", "limit", "threshold", "zero", "edge")
                )
                bonus = 3.1 if boundary_hint else 1.8
                if " < " in line and " <= " not in line:
                    candidates.append(
                        (
                            f"Strict '<' boundary comparison instead of '<=' in '{stripped}'",
                            line,
                            line.replace(" < ", " <= ", 1),
                            stripped,
                            bonus,
                        )
                    )
                elif " <= " in line:
                    candidates.append(
                        (
                            f"Inclusive '<=' boundary comparison instead of '<' in '{stripped}'",
                            line,
                            line.replace(" <= ", " < ", 1),
                            stripped,
                            bonus,
                        )
                    )
                elif " > " in line and " >= " not in line and "->" not in line:
                    candidates.append(
                        (
                            f"Strict '>' boundary comparison instead of '>=' in '{stripped}'",
                            line,
                            line.replace(" > ", " >= ", 1),
                            stripped,
                            bonus,
                        )
                    )
                elif " >= " in line:
                    candidates.append(
                        (
                            f"Inclusive '>=' boundary comparison instead of '>' in '{stripped}'",
                            line,
                            line.replace(" >= ", " > ", 1),
                            stripped,
                            bonus,
                        )
                    )

            # 8. Generic `+` vs `-` on return/assignment lines as lower-priority fallback
            if stripped.startswith("return ") and (" + " in stripped or " - " in stripped):
                if " + " in line:
                    candidates.append(
                        (
                            f"Potential inverted '+' operator in return expression '{stripped}'",
                            line,
                            line.replace(" + ", " - ", 1),
                            stripped,
                            1.5,
                        )
                    )
                elif " - " in line:
                    candidates.append(
                        (
                            f"Potential inverted '-' operator in return expression '{stripped}'",
                            line,
                            line.replace(" - ", " + ", 1),
                            stripped,
                            1.5,
                        )
                    )

        return candidates

    def _build_hypotheses_response(
        self,
        candidates: list[_SuspectCandidate],
        meta: dict[str, Any],
    ) -> dict[str, Any]:
        revision_round = int(meta.get("revision_round", 0) or 0)
        contradicted_descs = {
            str(h.get("description", ""))
            for h in (meta.get("existing_hypotheses") or [])
            if isinstance(h, dict) and str(h.get("status", "")).lower() == "contradicted"
        }

        filtered = [c for c in candidates if c.description not in contradicted_descs]
        if not filtered:
            filtered = candidates

        chosen: list[_SuspectCandidate] = []
        seen_keys: set[tuple[str, str, str]] = set()
        start_offset = 0 if revision_round == 0 else min(len(filtered) - 1, 1) if len(filtered) > 3 else 0
        for cand in filtered[start_offset:]:
            key = (cand.file_path, cand.function_name, cand.description)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            chosen.append(cand)
            if len(chosen) >= 3:
                break

        hypotheses_payload: list[dict[str, Any]] = []
        for idx, cand in enumerate(chosen, start=1):
            h_num = idx + (3 * revision_round)
            hypotheses_payload.append(
                {
                    "id": f"H{h_num}",
                    "description": cand.description,
                    "suspected_files": [cand.file_path] if cand.file_path else [],
                    "suspected_functions": [cand.function_name] if cand.function_name else [],
                }
            )

        if not hypotheses_payload:
            hypotheses_payload.append(
                {
                    "id": f"H{1 + 3 * revision_round}",
                    "description": "Root-cause defect in primary module logic causing reproduction assertion failure.",
                    "suspected_files": [],
                    "suspected_functions": [],
                }
            )

        return {"hypotheses": hypotheses_payload}

    def _build_experiments_response(
        self,
        candidates: list[_SuspectCandidate],
        workspace_files: dict[str, str],
        known_file_paths: list[str],
        meta: dict[str, Any],
    ) -> dict[str, Any]:
        active_hyps = [
            h
            for h in (meta.get("hypotheses") or [])
            if isinstance(h, dict)
            and not h.get("is_unknown_placeholder", False)
            and str(h.get("status", "Untested")).lower() != "contradicted"
        ]
        if not active_hyps:
            active_hyps = [{"id": "H1", "suspected_files": [], "suspected_functions": []}]

        lead = active_hyps[0]
        lead_id = str(lead.get("id", "H1"))
        lead_files = lead.get("suspected_files") or []
        lead_file = str(lead_files[0]) if lead_files else (known_file_paths[0] if known_file_paths else "")
        lead_funcs = lead.get("suspected_functions") or []
        lead_func = str(lead_funcs[0]) if lead_funcs else ""

        other_ids = [str(h.get("id")) for h in active_hyps[1:] if h.get("id")]

        # Candidate 1: higher-cost broad code search (lower EIG/cost ratio — Strategy B picks first if unguided,
        # Strategy C skips in favor of the sharp low-cost probe below!).
        broad_preds: dict[str, dict[str, Any]] = {
            lead_id: {"pass_likelihood": 0.60, "expected_observation": f"Symbol {lead_func or 'def'} found"},
        }
        for oid in other_ids:
            broad_preds[oid] = {"pass_likelihood": 0.50, "expected_observation": "General symbol match"}

        # Candidate 2: low-cost, high-information-gain targeted probe inspecting the exact suspected construct.
        matching_cand = next(
            (
                c
                for c in candidates
                if (not lead_file or c.file_path == lead_file)
                and (not lead_func or c.function_name == lead_func)
            ),
            candidates[0] if candidates else None,
        )
        snippet = matching_cand.probe_snippet if matching_cand and matching_cand.probe_snippet else lead_func

        sharp_preds: dict[str, dict[str, Any]] = {
            lead_id: {
                "pass_likelihood": 0.92,
                "expected_observation": f"Targeted diagnostic confirms suspected construct in {lead_file or 'module'}",
            },
        }
        for oid in other_ids:
            sharp_preds[oid] = {
                "pass_likelihood": 0.10,
                "expected_observation": "Suspected construct absent under competing hypothesis",
            }

        experiments: list[dict[str, Any]] = [
            {
                "title": f"Broad symbol search for {lead_func or 'entry points'}",
                "what_is_tested": "Check symbol occurrences across workspace files",
                "distinguishes_hypotheses": [lead_id, *other_ids],
                "predictions": broad_preds,
                "tool_name": "search_code",
                "tool_arguments": {
                    "pattern": lead_func or "def ",
                    "directory": ".",
                    "file_glob": "*.py",
                },
                "estimated_cost": 2.2,
                "observable_check": {"kind": "exit_zero", "value": "", "case_sensitive": True},
                "observable_assertion": "search_code exits with status 0",
            },
        ]

        if lead_file and lead_file not in workspace_files:
            # Need to read the suspected file first with high information gain and low cost.
            experiments.append(
                {
                    "title": f"Read suspected source file {lead_file}",
                    "what_is_tested": f"Inspect source definitions in {lead_file} for {lead_id}",
                    "distinguishes_hypotheses": [lead_id, *other_ids],
                    "predictions": sharp_preds,
                    "tool_name": "read_file",
                    "tool_arguments": {"file_path": lead_file, "start_line": 1, "end_line": 250},
                    "estimated_cost": 0.25,
                    "observable_check": {
                        "kind": "stdout_contains",
                        "value": lead_func or "def ",
                        "case_sensitive": True,
                    },
                    "observable_assertion": f"{lead_file} defines {lead_func or 'target function'}",
                }
            )
        else:
            probe_target_file = lead_file or (matching_cand.file_path if matching_cand else "")
            probe_needle = snippet or lead_func or "def "
            mod_dotted = (
                probe_target_file.removesuffix(".py").removeprefix("src/").replace("/", ".")
                if probe_target_file.endswith(".py")
                else ""
            )
            probe_code = (
                "import importlib, inspect, pathlib, sys\n"
                f"target = pathlib.Path({probe_target_file!r})\n"
                "if not target.is_file():\n"
                "    sys.exit(1)\n"
                f"mod = importlib.import_module({mod_dotted!r}) if {bool(mod_dotted)!r} else None\n"
                f"fn_obj = getattr(mod, {lead_func!r}, None) if mod is not None and {bool(lead_func)!r} else None\n"
                "text = inspect.getsource(fn_obj) if fn_obj is not None else (inspect.getsource(mod) if mod is not None else target.read_text(encoding='utf-8'))\n"
                f"needle = {probe_needle!r}\n"
                "print('PROBE_MATCH' if needle in text else 'PROBE_MISS')\n"
                "sys.exit(0 if needle in text else 1)\n"
            )
            experiments.append(
                {
                    "title": f"Targeted diagnostic probe on {probe_target_file or 'suspected function'}",
                    "what_is_tested": f"Verify suspected root-cause construct in {probe_target_file}:{lead_func}",
                    "distinguishes_hypotheses": [lead_id, *other_ids],
                    "predictions": sharp_preds,
                    "tool_name": "run_probe",
                    "tool_arguments": {},
                    "probe_code": probe_code,
                    "estimated_cost": 0.35,
                    "observable_check": {
                        "kind": "stdout_contains",
                        "value": "PROBE_MATCH",
                        "case_sensitive": True,
                    },
                    "observable_assertion": "Probe prints PROBE_MATCH and exits 0",
                }
            )

        return {"experiments": experiments}

    def _build_llm_selection_response(self, meta: dict[str, Any]) -> dict[str, Any]:
        candidates = meta.get("candidate_experiments") or []
        if candidates and isinstance(candidates[0], dict):
            chosen_id = str(candidates[0].get("id", "E1"))
            return {
                "selected_experiment_id": chosen_id,
                "rationale": f"Selected {chosen_id} via heuristic inspection order.",
            }
        return {"selected_experiment_id": "E1", "rationale": "Default first candidate."}

    def _build_repair_response(
        self,
        candidates: list[_SuspectCandidate],
        workspace_files: dict[str, str],
        combined_text: str,
        meta: dict[str, Any],
    ) -> dict[str, Any]:
        del combined_text
        supported = meta.get("supported_hypothesis") or {}
        supp_files = set(supported.get("suspected_files") or [])
        supp_funcs = set(supported.get("suspected_functions") or [])
        failed_edits: set[tuple[str, str, str]] = {
            (
                str(fp.get("file_path", "")),
                str(fp.get("old_text", "")),
                str(fp.get("new_text", "")),
            )
            for fp in (meta.get("failed_patches") or [])
            if isinstance(fp, dict)
        }

        # Prioritize actionable candidates matching supported hypothesis first, then any actionable candidate.
        ordered = sorted(
            [c for c in candidates if c.old_text and c.new_text and c.old_text != c.new_text],
            key=lambda c: (
                0 if (not supp_files or c.file_path in supp_files) else 1,
                0 if (not supp_funcs or c.function_name in supp_funcs) else 1,
                -round(c.score, 6),
            ),
        )

        for cand in ordered:
            if (cand.file_path, cand.old_text, cand.new_text) in failed_edits:
                continue
            file_src = workspace_files.get(cand.file_path, "")
            if not file_src or cand.old_text in file_src:
                return {
                    "file_path": cand.file_path,
                    "old_text": cand.old_text,
                    "new_text": cand.new_text,
                    "root_cause_explanation": cand.description,
                    "suspected_files": [cand.file_path],
                    "suspected_functions": [cand.function_name],
                }

        return {
            "file_path": next(iter(supp_files), next(iter(workspace_files.keys()), "")),
            "old_text": "",
            "new_text": "",
            "root_cause_explanation": str(supported.get("description", "Unable to synthesize exact patch.")),
            "suspected_files": list(supp_files),
            "suspected_functions": list(supp_funcs),
        }

    def _build_conventional_step_response(
        self,
        candidates: list[_SuspectCandidate],
        workspace_files: dict[str, str],
        known_file_paths: list[str],
        combined_text: str,
        meta: dict[str, Any],
    ) -> dict[str, Any]:
        # 1. If non-test source files haven't been read yet, read the first unread source file.
        non_test_py = [p for p in known_file_paths if p.endswith(".py") and not _is_test_path(p)]
        for path in non_test_py:
            if path not in workspace_files:
                return {
                    "action": "tool",
                    "tool_name": "read_file",
                    "arguments": {"file_path": path, "start_line": 1, "end_line": 250},
                    "thought": f"Inspect {path} to locate root cause.",
                }

        # 2. If a patch has already been applied and has not been verified yet, trigger verification.
        if meta.get("has_unverified_patch"):
            return {
                "action": "verify",
                "thought": "Run verification suite on applied patch.",
            }

        # 3. Propose an edit using the deterministic repair detector.
        repair = self._build_repair_response(candidates, workspace_files, combined_text, meta)
        if repair.get("file_path") and repair.get("old_text"):
            return {
                "action": "apply_patch",
                "file_path": repair["file_path"],
                "old_text": repair["old_text"],
                "new_text": repair["new_text"],
                "ready_to_verify": True,
                "root_cause_explanation": repair.get("root_cause_explanation", ""),
                "suspected_files": repair.get("suspected_files", []),
                "suspected_functions": repair.get("suspected_functions", []),
            }

        return {
            "action": "finish",
            "thought": "No further actionable edits identified.",
        }
