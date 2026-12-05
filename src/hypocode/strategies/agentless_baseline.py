"""External debugging/repair baseline modeled after Agentless (Xia et al., FSE 2024).

Implements a clean 3-stage non-agentic localization-and-repair pipeline sharing the exact
same WorkspaceToolExecutor, ModelProviderProtocol, InvestigationBudget, anti-test-tampering
guards, and clean-room independent verifier as HypoCode:

1. **Hierarchical Localization**:
   - Stage 1a: Rank top-3 suspicious source files from repository file list + reproduction output.
   - Stage 1b: Extract AST class/function skeleton headers of those files and pinpoint target
     `(file_path, function_name, diagnosis)`.
2. **Function-Windowed Patch Synthesis**:
   - Show exact source window around localized function(s) and generate minimal `old_text -> new_text`
     or AST-verified function-definition replacement.
3. **Reproduction & Regression Filtering**:
   - Validate against reproduction + visible tests (with bounded retry up to `max_repair_attempts`),
     followed by clean-room independent verification.

Also supports **HypoCode-Assisted Mode (`H3`)**: when `diagnostic_brief` + `pre_localized_files`
are supplied from an upstream HypoCode investigation (with HypoCode's full model/tool/time usage
already deducted from `budget`), Stage 1a file-guessing is skipped or seeded directly from the
verified diagnostic handoff.
"""

from __future__ import annotations

import ast
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from hypocode.contracts import (
    DatasetSourceType,
    DatasetSplit,
    EventCallback,
    EventType,
    EvidenceRecord,
    FinalStatus,
    IndependentVerifierCallback,
    InvestigationBudget,
    InvestigationReport,
    ModelProviderProtocol,
    ModelResponse,
    RunControl,
    RunMetrics,
    StrategyName,
    ToolExecutorProtocol,
    ToolName,
    ToolResult,
    VerificationSummary,
    WorkflowPhase,
)
from hypocode.engine.controller import (
    count_regression_failures,
    extract_candidate_symbols,
    extract_focused_file_snippet,
    find_tampered_test_files,
    is_test_file_path,
    normalize_read_file_output,
    parse_list_files_output,
    rank_relevant_files,
    split_command_argv,
    strip_benign_python_warnings,
)
from hypocode.engine.events import EventRecorder
from hypocode.providers.base import ProviderError


def extract_python_skeleton(file_path: str, source: str, max_chars: int = 3500) -> str:
    """Build an Agentless-style compact class/function signature skeleton with 1-based line ranges."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return source[:max_chars]

    src_lines = source.splitlines()
    out: list[str] = [f"# Skeleton of {file_path} ({len(src_lines)} lines)"]
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            end_ln = getattr(node, "end_lineno", node.lineno)
            sig = src_lines[node.lineno - 1].strip()
            out.append(f"L{node.lineno}-L{end_ln}: {sig}")
        elif isinstance(node, ast.ClassDef):
            c_end = getattr(node, "end_lineno", node.lineno)
            out.append(f"L{node.lineno}-L{c_end}: {src_lines[node.lineno - 1].strip()}")
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    s_end = getattr(sub, "end_lineno", sub.lineno)
                    out.append(f"  L{sub.lineno}-L{s_end}: {src_lines[sub.lineno - 1].strip()}")
        elif isinstance(node, ast.Assign) and node.lineno <= 80:
            out.append(f"L{node.lineno}: {src_lines[node.lineno - 1].strip()[:100]}")
    text = "\n".join(out)
    return text[:max_chars]


def extract_exact_function_block(source: str, func_name: str) -> str | None:
    """Extract the exact verbatim lines of `def func_name` or `Method` from `source` if unique."""
    short_name = func_name.split(".")[-1].split("::")[-1].strip()
    if not short_name:
        return None
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None

    matches: list[tuple[int, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == short_name:
            end_ln = getattr(node, "end_lineno", None)
            if end_ln is not None:
                matches.append((node.lineno, end_ln))
    if len(matches) != 1:
        return None
    start_ln, end_ln = matches[0]
    lines = source.splitlines(keepends=True)
    return "".join(lines[start_ln - 1 : end_ln])


class AgentlessBaselineRunner:
    """3-stage Agentless-style hierarchical localization -> patch -> test-filter runner."""

    def __init__(
        self,
        *,
        tool_executor: ToolExecutorProtocol,
        provider: ModelProviderProtocol,
        bug_report: str,
        reproduction_command: str,
        visible_test_command: str | None = None,
        case_id: str = "local-project",
        split: DatasetSplit = DatasetSplit.LOCAL,
        source_type: DatasetSourceType = DatasetSourceType.USER_PROJECT,
        budget: InvestigationBudget | None = None,
        run_artifacts_dir: Path,
        run_id: str | None = None,
        run_control: RunControl | None = None,
        on_event: EventCallback | None = None,
        independent_verifier: IndependentVerifierCallback | None = None,
        diagnostic_brief: str = "",
        pre_localized_files: list[str] | None = None,
        pre_localized_functions: list[str] | None = None,
    ) -> None:
        self.tool_executor = tool_executor
        self.provider = provider
        self.bug_report = bug_report
        self.reproduction_command = reproduction_command
        self.visible_test_command = visible_test_command
        self.case_id = case_id
        self.split = split
        self.source_type = source_type
        self.budget = budget or InvestigationBudget()
        self.run_artifacts_dir = Path(run_artifacts_dir)
        self.run_id = run_id or f"agentless-{uuid.uuid4().hex[:8]}"
        self.run_control = run_control or RunControl()
        self.independent_verifier = independent_verifier
        self.diagnostic_brief = diagnostic_brief.strip()
        self._pre_files = [f.replace("\\", "/").lstrip("./") for f in (pre_localized_files or []) if f]
        self._pre_funcs = [fn.strip() for fn in (pre_localized_functions or []) if fn.strip()]

        self.run_artifacts_dir.mkdir(parents=True, exist_ok=True)
        self._events_path = self.run_artifacts_dir / "events.jsonl"
        self._recorder = EventRecorder(
            self.run_id,
            self._events_path,
            is_scripted_provider=bool(self.provider.is_scripted),
            on_event=on_event,
        )

        self._started_at = datetime.now(timezone.utc).isoformat()
        self._start_perf = time.perf_counter()
        self._tool_calls = 0
        self._model_calls = 0
        self._source_code_edits = 0
        self._input_tokens: int | None = None
        self._output_tokens: int | None = None
        self._total_tokens: int | None = None
        self._regression_failures = 0

        self._final_status = FinalStatus.INCONCLUSIVE
        self._status_reason = ""
        self._final_patch = ""
        self._root_cause_explanation = ""
        self._suspected_files: list[str] = []
        self._suspected_functions: list[str] = []
        self._visible_verification: VerificationSummary | None = None
        self._independent_verification: VerificationSummary | None = None
        self._reproduction_evidence_ref: str | None = None
        self._evidence_records: list[EvidenceRecord] = []

    def _accumulate_usage(self, usage: Any) -> None:
        if usage is None:
            return
        if getattr(usage, "input_tokens", None) is not None:
            self._input_tokens = (self._input_tokens or 0) + int(usage.input_tokens)
        if getattr(usage, "output_tokens", None) is not None:
            self._output_tokens = (self._output_tokens or 0) + int(usage.output_tokens)
        if getattr(usage, "total_tokens", None) is not None:
            self._total_tokens = (self._total_tokens or 0) + int(usage.total_tokens)
        elif self._input_tokens is not None or self._output_tokens is not None:
            self._total_tokens = (self._input_tokens or 0) + (self._output_tokens or 0)

    def _invoke_tool(self, tool_name: ToolName, args: dict[str, Any]) -> ToolResult:
        if self.run_control.is_cancelled:
            raise InterruptedError("Run cancelled by caller")
        if (time.perf_counter() - self._start_perf) > self.budget.max_wall_clock_seconds:
            raise TimeoutError("Wall-clock budget exceeded")
        if self._tool_calls >= self.budget.max_tool_calls:
            raise TimeoutError("Tool budget exceeded")
        self._tool_calls += 1
        return self.tool_executor.execute(tool_name, args)

    def _invoke_model(self, system_prompt: str, user_prompt: str, tag: str) -> ModelResponse:
        if self.run_control.is_cancelled:
            raise InterruptedError("Run cancelled by caller")
        if (time.perf_counter() - self._start_perf) > self.budget.max_wall_clock_seconds:
            raise TimeoutError("Wall-clock budget exceeded")
        if self._model_calls >= self.budget.max_model_calls:
            raise TimeoutError("Model call budget exceeded")
        if (
            self.budget.max_total_tokens is not None
            and (self._total_tokens or 0) >= self.budget.max_total_tokens
        ):
            raise TimeoutError("Total token budget exceeded")
        self._model_calls += 1
        try:
            resp = self.provider.complete_json(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                task_tag=tag,
                context_metadata={"case_id": self.case_id},
            )
        except ProviderError as exc:
            self._accumulate_usage(getattr(exc, "usage", None))
            can_retry = (
                not self.run_control.is_cancelled
                and self._model_calls < self.budget.max_model_calls
                and (time.perf_counter() - self._start_perf) <= self.budget.max_wall_clock_seconds
                and (
                    self.budget.max_total_tokens is None
                    or (self._total_tokens or 0) < self.budget.max_total_tokens
                )
            )
            if can_retry:
                self._model_calls += 1
                raw_tail = (exc.raw_content or "")[-1200:]
                resp = self.provider.complete_json(
                    system_prompt=system_prompt + "\nReturn ONLY one valid JSON object.",
                    user_prompt=f"{user_prompt}\n\nFix malformed JSON:\n{raw_tail}",
                    task_tag=tag,
                    context_metadata={"case_id": self.case_id, "json_retry": True},
                )
            else:
                raise
        self._accumulate_usage(resp.usage)
        return resp

    def _read_full_text(self, file_path: str) -> str:
        res = self._invoke_tool(ToolName.READ_FILE, {"file_path": file_path})
        if not res.succeeded:
            return ""
        raw = res.stdout
        if res.evidence_artifact_ref:
            try:
                art = self.tool_executor.get_artifact(res.evidence_artifact_ref)
                if art.raw_stdout:
                    raw = art.raw_stdout
            except Exception:
                pass
        return normalize_read_file_output(raw)

    def run(self) -> InvestigationReport:
        try:
            # Step 0: Reproduce failure & list files
            lf_res = self._invoke_tool(ToolName.LIST_FILES, {"directory": "."})
            raw_lf = lf_res.stdout
            if lf_res.evidence_artifact_ref:
                try:
                    art = self.tool_executor.get_artifact(lf_res.evidence_artifact_ref)
                    if art.raw_stdout:
                        raw_lf = art.raw_stdout
                except Exception:
                    pass
            all_files = parse_list_files_output(raw_lf)
            src_files = [f for f in all_files if f.endswith(".py") and not is_test_file_path(f)]

            repro_res = self._invoke_tool(
                ToolName.RUN_COMMAND,
                {
                    "argv": split_command_argv(self.reproduction_command),
                    "timeout_seconds": self.budget.command_timeout_seconds,
                },
            )
            self._reproduction_evidence_ref = repro_res.evidence_artifact_ref
            if repro_res.exit_status == 0:
                self._final_status = FinalStatus.UNREPRODUCIBLE
                self._status_reason = "Reproduction command exited with 0."
                return self._finalize()

            clean_repro = strip_benign_python_warnings(f"{repro_res.stdout}\n{repro_res.stderr}")
            ranked = rank_relevant_files(
                src_files,
                bug_report=self.bug_report,
                reproduction_command=self.reproduction_command,
                reproduction_output=clean_repro,
                limit=35,
            )

            # Read failing reproduction test (read-only spec, same access as other strategies)
            test_files = [f for f in all_files if is_test_file_path(f)]
            test_snippet = ""
            for tf in test_files:
                if Path(tf).name in self.reproduction_command or Path(tf).stem in self.reproduction_command:
                    if self._tool_calls + 6 < self.budget.max_tool_calls:
                        t_txt = self._read_full_text(tf)
                        _, c_syms = extract_candidate_symbols(self.bug_report, self.reproduction_command, clean_repro)
                        test_snippet = extract_focused_file_snippet(tf, t_txt, 1800, c_syms, clean_repro)
                    break

            # Stage 1a: File-level localization (use upstream pre-localized files if provided, else LLM select top-3)
            top_files: list[str] = [f for f in self._pre_files if f in src_files][:3]
            if not top_files:
                file_resp = self._invoke_model(
                    system_prompt=(
                        "You are Stage 1a (File Localization) of an automated debugging pipeline. "
                        "Select up to 3 non-test Python source files most likely to contain the root-cause bug. "
                        'Return JSON: {"suspicious_files": ["path/a.py", "path/b.py"]}.'
                    ),
                    user_prompt=(
                        f"Bug Report:\n{self.bug_report}\n\n"
                        + (f"Upstream Diagnostic Brief:\n{self.diagnostic_brief}\n\n" if self.diagnostic_brief else "")
                        + f"Reproduction Failure:\n{clean_repro[:2000]}\n\n"
                        + (f"Failing Test Spec:\n{test_snippet}\n\n" if test_snippet else "")
                        + f"Candidate Source Files:\n" + "\n".join(f"- {f}" for f in ranked[:35])
                    ),
                    tag="agentless_localize_files",
                )
                if isinstance(file_resp.parsed_json, dict):
                    raw_sf = file_resp.parsed_json.get("suspicious_files") or []
                    if isinstance(raw_sf, list):
                        for item in raw_sf:
                            s = str(item).replace("\\", "/").lstrip("./").strip()
                            if s in src_files and s not in top_files:
                                top_files.append(s)
                if not top_files:
                    top_files = ranked[:3]

            loaded_sources: dict[str, str] = {}
            for fp in top_files[:3]:
                txt = self._read_full_text(fp)
                if txt:
                    loaded_sources[fp] = txt

            # Stage 1b: Skeleton -> Function-level localization & diagnosis
            skeletons = "\n\n".join(
                extract_python_skeleton(fp, src) for fp, src in loaded_sources.items()
            )
            loc_resp = self._invoke_model(
                system_prompt=(
                    "You are Stage 1b (Function Localization & Root-Cause Diagnosis). "
                    "Identify the exact production file and function(s) responsible for the bug and explain the root cause. "
                    'Return JSON: {"target_file": "path/a.py", "target_functions": ["func_name"], "root_cause_diagnosis": "..."}.'
                ),
                user_prompt=(
                    f"Bug Report:\n{self.bug_report}\n\n"
                    + (f"Upstream Diagnostic Brief:\n{self.diagnostic_brief}\n\n" if self.diagnostic_brief else "")
                    + f"Reproduction Failure:\n{clean_repro[:1800]}\n\n"
                    + f"File Skeletons:\n{skeletons}"
                ),
                tag="agentless_localize_functions",
            )
            loc_json = loc_resp.parsed_json if isinstance(loc_resp.parsed_json, dict) else {}
            t_file = str(loc_json.get("target_file") or "").replace("\\", "/").lstrip("./").strip()
            if t_file not in loaded_sources:
                if t_file in src_files:
                    txt = self._read_full_text(t_file)
                    if txt:
                        loaded_sources[t_file] = txt
                else:
                    t_file = next(iter(loaded_sources.keys()), "")

            raw_fns = loc_json.get("target_functions") or self._pre_funcs
            t_funcs = [str(x).strip() for x in raw_fns if str(x).strip()] if isinstance(raw_fns, list) else list(self._pre_funcs)
            self._suspected_files = [t_file] if t_file else list(loaded_sources.keys())[:1]
            self._suspected_functions = t_funcs
            self._root_cause_explanation = str(loc_json.get("root_cause_diagnosis") or "").strip()

            # Stage 2 & 3: Patch synthesis + test filtering (up to max_repair_attempts)
            last_feedback = ""
            _, cand_syms = extract_candidate_symbols(self.bug_report, self.reproduction_command, clean_repro)
            focus_syms = list(dict.fromkeys([*t_funcs, *self._pre_funcs, *cand_syms]))

            for attempt in range(1, self.budget.max_repair_attempts + 1):
                if attempt > 1:
                    self._invoke_tool(ToolName.RESET_WORKSPACE, {"clean_probes": True})
                    self._final_patch = ""

                target_src = loaded_sources.get(t_file, "")
                focused_code = extract_focused_file_snippet(
                    t_file, target_src, max_chars=7000, focus_symbols=focus_syms, reproduction_output=clean_repro
                )
                # Also provide one secondary file window if multi-file contract bug
                sec_blocks: list[str] = [f"--- {t_file} ---\n{focused_code}"]
                for other_fp, other_src in loaded_sources.items():
                    if other_fp != t_file and len(sec_blocks) < 2:
                        sec_blocks.append(
                            f"--- {other_fp} ---\n"
                            + extract_focused_file_snippet(other_fp, other_src, max_chars=3000, focus_symbols=focus_syms)
                        )

                patch_resp = self._invoke_model(
                    system_prompt=(
                        "You are Stage 2 (Minimal Patch Generator). "
                        "Produce a minimal, general fix in production source code (NEVER modify test files). "
                        "Copy `old_text` verbatim from the shown file, or provide `target_function` + full `replacement_function_code` if replacing an entire function cleanly.\n"
                        'Return JSON: {"file_path": "path/a.py", "old_text": "...", "new_text": "...", '
                        '"target_function": "optional_func_name", "replacement_function_code": "optional_full_def", '
                        '"root_cause_explanation": "..."}.'
                    ),
                    user_prompt=(
                        f"Bug Report:\n{self.bug_report}\n\n"
                        + (f"Upstream Diagnostic Brief:\n{self.diagnostic_brief}\n\n" if self.diagnostic_brief else "")
                        + f"Localized Diagnosis: {self._root_cause_explanation}\n\n"
                        + f"Reproduction Failure:\n{clean_repro[:1600]}\n\n"
                        + (f"Failing Test Spec (Read-Only):\n{test_snippet}\n\n" if test_snippet else "")
                        + (f"Previous Patch Attempt Feedback:\n{last_feedback}\n\n" if last_feedback else "")
                        + "Source Windows:\n" + "\n\n".join(sec_blocks)
                    ),
                    tag="agentless_generate_patch",
                )
                p_json = patch_resp.parsed_json if isinstance(patch_resp.parsed_json, dict) else {}
                if p_json.get("root_cause_explanation"):
                    self._root_cause_explanation = str(p_json["root_cause_explanation"]).strip()

                fp_edit = str(p_json.get("file_path") or t_file).replace("\\", "/").lstrip("./").strip()
                if is_test_file_path(fp_edit):
                    last_feedback = f"Rejected edit to protected test file {fp_edit}."
                    continue

                old_txt = str(p_json.get("old_text") or "")
                new_txt = str(p_json.get("new_text") or "")
                apply_ok = False
                err_detail = ""

                if old_txt and old_txt != new_txt:
                    ap_res = self._invoke_tool(
                        ToolName.APPLY_PATCH,
                        {"file_path": fp_edit, "old_text": old_txt, "new_text": new_txt},
                    )
                    apply_ok = ap_res.succeeded
                    err_detail = ap_res.error_info or ap_res.stderr

                # Fallback: if `old_text` failed to match and `target_function` + `replacement_function_code` was provided
                if not apply_ok and p_json.get("target_function") and p_json.get("replacement_function_code"):
                    cur_src = loaded_sources.get(fp_edit) or self._read_full_text(fp_edit)
                    exact_fn_blk = extract_exact_function_block(cur_src, str(p_json["target_function"]))
                    repl_fn_blk = str(p_json["replacement_function_code"])
                    if exact_fn_blk and repl_fn_blk.strip() and exact_fn_blk.strip() != repl_fn_blk.strip():
                        if not repl_fn_blk.endswith("\n"):
                            repl_fn_blk += "\n"
                        ap_res = self._invoke_tool(
                            ToolName.APPLY_PATCH,
                            {"file_path": fp_edit, "old_text": exact_fn_blk, "new_text": repl_fn_blk},
                        )
                        apply_ok = ap_res.succeeded
                        err_detail = ap_res.error_info or ap_res.stderr

                if not apply_ok:
                    last_feedback = f"Patch failed to apply: {err_detail or 'missing/no-op old_text'}"
                    self._status_reason = last_feedback
                    continue

                self._source_code_edits += 1
                if fp_edit and fp_edit not in self._suspected_files:
                    self._suspected_files.insert(0, fp_edit)

                diff_res = self._invoke_tool(ToolName.INSPECT_GIT_DIFF, {})
                diff_text = diff_res.stdout if diff_res.stdout.strip() else self.tool_executor.snapshot_diff()
                if find_tampered_test_files(patch_payload=p_json, diff_text=diff_text):
                    self._invoke_tool(ToolName.RESET_WORKSPACE, {"clean_probes": True})
                    last_feedback = "Reverted patch touching protected test files."
                    continue

                self._final_patch = diff_text
                # Stage 3: Verify reproduction + visible tests
                ver_repro = self._invoke_tool(
                    ToolName.RUN_COMMAND,
                    {
                        "argv": split_command_argv(self.reproduction_command),
                        "timeout_seconds": self.budget.command_timeout_seconds,
                    },
                )
                if ver_repro.exit_status != 0:
                    last_feedback = f"Reproduction failed after patch:\n{ver_repro.stdout}\n{ver_repro.stderr}"[-1500:]
                    self._final_status = FinalStatus.FAILED_VERIFICATION
                    self._status_reason = "Reproduction command failed after Agentless patch."
                    continue

                if (
                    self.visible_test_command
                    and self.visible_test_command.strip()
                    and self.visible_test_command.strip() != self.reproduction_command.strip()
                ):
                    vis_res = self._invoke_tool(
                        ToolName.RUN_COMMAND,
                        {
                            "argv": split_command_argv(self.visible_test_command),
                            "timeout_seconds": self.budget.command_timeout_seconds,
                        },
                    )
                    self._visible_verification = VerificationSummary(
                        passed=vis_res.exit_status == 0,
                        command=self.visible_test_command,
                        exit_status=vis_res.exit_status,
                        stdout=vis_res.stdout,
                        stderr=vis_res.stderr,
                        duration_seconds=vis_res.duration_seconds,
                    )
                    if vis_res.exit_status != 0:
                        self._regression_failures += count_regression_failures(
                            f"{vis_res.stdout}\n{vis_res.stderr}", vis_res.exit_status
                        )
                        last_feedback = f"Visible suite failed:\n{vis_res.stdout}\n{vis_res.stderr}"[-1500:]
                        self._final_status = FinalStatus.FAILED_VERIFICATION
                        self._status_reason = "Visible test suite failed after Agentless patch."
                        continue
                else:
                    self._visible_verification = VerificationSummary(
                        passed=True,
                        command=self.reproduction_command,
                        exit_status=0,
                        stdout=ver_repro.stdout,
                        stderr=ver_repro.stderr,
                        duration_seconds=ver_repro.duration_seconds,
                    )

                (self.run_artifacts_dir / "final.patch").write_text(self._final_patch, encoding="utf-8")
                if self.independent_verifier is not None:
                    ind_ver = self.independent_verifier(self._final_patch, self.run_artifacts_dir)
                    self._independent_verification = ind_ver.model_copy(update={"is_independent": True})
                    if ind_ver.passed:
                        self._final_status = FinalStatus.VERIFIED_FIXED
                        self._status_reason = "Reproduction, visible tests, and independent clean-room verification all passed."
                    else:
                        self._regression_failures += max(1, ind_ver.regression_failures or 1)
                        self._final_status = FinalStatus.FAILED_VERIFICATION
                        self._status_reason = "Independent clean-room verification failed."
                    return self._finalize()
                self._final_status = FinalStatus.VISIBLE_TESTS_PASSED
                self._status_reason = "Visible tests passed."
                return self._finalize()

        except InterruptedError as exc:
            self.tool_executor.cleanup_probes()
            self._final_status = FinalStatus.CANCELLED
            self._status_reason = str(exc)
        except TimeoutError as exc:
            self.tool_executor.cleanup_probes()
            if self._final_status != FinalStatus.VERIFIED_FIXED:
                self._final_status = FinalStatus.INCONCLUSIVE
                self._status_reason = str(exc)
        except ProviderError as exc:
            self._final_status = FinalStatus.INFRASTRUCTURE_ERROR
            self._status_reason = f"Provider error: {exc}"
        return self._finalize()

    def _finalize(self) -> InvestigationReport:
        self.tool_executor.cleanup_probes()
        elapsed = round(max(0.0, time.perf_counter() - self._start_perf), 6)
        (self.run_artifacts_dir / "final.patch").write_text(self._final_patch, encoding="utf-8")
        metrics = RunMetrics(
            experiments_executed=0,
            tool_calls=self._tool_calls,
            model_calls=self._model_calls,
            source_code_edits=self._source_code_edits,
            time_to_supported_root_cause_seconds=None,
            total_duration_seconds=elapsed,
            input_tokens=self._input_tokens,
            output_tokens=self._output_tokens,
            total_tokens=self._total_tokens,
            regression_failures=self._regression_failures,
        )
        report = InvestigationReport(
            run_id=self.run_id,
            case_id=self.case_id,
            split=self.split,
            source_type=self.source_type,
            strategy=StrategyName.AGENTLESS,
            provider_kind=self.provider.provider_kind,
            model_name=self.provider.model_name,
            is_scripted_provider=bool(self.provider.is_scripted),
            bug_report=self.bug_report,
            reproduction_command=self.reproduction_command,
            started_at=self._started_at,
            completed_at=datetime.now(timezone.utc).isoformat(),
            final_status=self._final_status,
            status_reason=self._status_reason,
            reproduction_evidence_ref=self._reproduction_evidence_ref,
            hypotheses=[],
            experiments=[],
            evidence_records=self._evidence_records,
            supported_hypothesis_id=None,
            root_cause_explanation=self._root_cause_explanation,
            root_cause_evidence_refs=[self._reproduction_evidence_ref] if self._reproduction_evidence_ref else [],
            suspected_root_cause_files=self._suspected_files,
            suspected_root_cause_functions=self._suspected_functions,
            final_patch=self._final_patch,
            visible_verification=self._visible_verification,
            independent_verification=self._independent_verification,
            metrics=metrics,
            artifacts_dir=str(self.run_artifacts_dir),
            events_jsonl_path=str(self._events_path),
        )
        (self.run_artifacts_dir / "report.json").write_text(report.model_dump_json(indent=2), encoding="utf-8")
        return report
