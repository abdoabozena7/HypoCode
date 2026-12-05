"""Strategy A: Conventional inspect -> edit -> run_tests coding agent without hypotheses or EIG."""

from __future__ import annotations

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
    PatchEdit,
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
    _BlockedEnvironmentError,
    _BudgetExhaustedError,
    _CancelledRunError,
    count_regression_failures,
    extract_candidate_symbols,
    extract_focused_file_snippet,
    find_tampered_test_files,
    is_test_file_path,
    normalize_read_file_output,
    parse_list_files_output,
    rank_relevant_files,
    split_command_argv,
)
from hypocode.engine.experiments import normalize_tool_arguments
from hypocode.engine.events import EventRecorder
from hypocode.providers.base import ProviderError


class ConventionalAgentRunner:
    """Strategy A baseline runner using an unstructured inspect -> edit -> verify loop.

    Shares the exact same workspace tool executor, model provider, budgets, RunControl,
    EventRecorder, anti-test-tampering enforcement, and clean-room verification pipeline
    as Strategies B and C, without structured hypotheses or candidate EIG scoring.
    """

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
    ) -> None:
        self.tool_executor = tool_executor
        self.provider = provider
        self.bug_report = bug_report
        self.diagnostic_brief = diagnostic_brief.strip()
        self._pre_localized_files = list(pre_localized_files or [])
        self.reproduction_command = reproduction_command
        self.visible_test_command = visible_test_command
        self.case_id = case_id
        self.split = split
        self.source_type = source_type
        self.budget = budget or InvestigationBudget()
        self.run_artifacts_dir = Path(run_artifacts_dir)
        self.run_id = run_id or f"run-{uuid.uuid4().hex[:10]}"
        self.run_control = run_control or RunControl()
        self.independent_verifier = independent_verifier

        self.run_artifacts_dir.mkdir(parents=True, exist_ok=True)
        self._events_path = self.run_artifacts_dir / "events.jsonl"
        self._recorder = EventRecorder(
            self.run_id,
            self._events_path,
            is_scripted_provider=bool(self.provider.is_scripted),
            on_event=on_event,
        )

        self._phase: WorkflowPhase = WorkflowPhase.INITIALIZE
        self._started_at: str = datetime.now(timezone.utc).isoformat()
        self._start_perf: float = time.perf_counter()

        self._file_list: list[str] = []
        self._workspace_files: dict[str, str] = {}
        self._reproduction_output: str = ""
        self._reproduction_evidence_ref: str | None = None
        self._evidence_records: list[EvidenceRecord] = []
        self._action_history: list[str] = []
        self._failed_patches: list[dict[str, Any]] = []
        self._last_verification_feedback: str = ""

        self._repair_attempts: int = 0
        self._has_unverified_patch: bool = False
        self._final_patch: str = ""
        self._root_cause_explanation: str = ""
        self._suspected_files: list[str] = []
        self._suspected_functions: list[str] = []
        self._visible_verification: VerificationSummary | None = None
        self._independent_verification: VerificationSummary | None = None
        self._final_status: FinalStatus = FinalStatus.INCONCLUSIVE
        self._status_reason: str = ""

        self._tool_calls: int = 0
        self._model_calls: int = 0
        self._source_code_edits: int = 0
        self._input_tokens: int | None = None
        self._output_tokens: int | None = None
        self._total_tokens: int | None = None
        self._estimated_cost_usd: float | None = None
        self._regression_failures: int = 0

    def run(self) -> InvestigationReport:
        """Execute Strategy A conventional debugging loop."""
        self._started_at = datetime.now(timezone.utc).isoformat()
        self._start_perf = time.perf_counter()

        try:
            self._checkpoint()
            self._recorder.emit(
                WorkflowPhase.INITIALIZE,
                EventType.RUN_STARTED,
                f"Starting conventional investigation for {self.case_id}.",
                {
                    "strategy": StrategyName.CONVENTIONAL.value,
                    "case_id": self.case_id,
                    "split": self.split.value,
                    "provider_kind": self.provider.provider_kind.value,
                    "model_name": self.provider.model_name,
                    "is_scripted_provider": bool(self.provider.is_scripted),
                    "bug_report": self.bug_report,
                    "reproduction_command": self.reproduction_command,
                },
            )

            # Stage 1: Reproduce reported failure.
            self._transition(WorkflowPhase.REPRODUCE)
            if not self._reproduce_bug():
                self._transition(WorkflowPhase.REPORT)
                return self._write_report()

            # Conventional inspect -> edit -> verify loop.
            self._transition(WorkflowPhase.EXECUTE)
            self._run_conventional_loop()

        except _CancelledRunError as exc:
            self.tool_executor.cleanup_probes()
            self._final_status = FinalStatus.CANCELLED
            self._status_reason = str(exc)
            self._transition(WorkflowPhase.REPORT)
        except _BlockedEnvironmentError as exc:
            self.tool_executor.cleanup_probes()
            self._final_status = FinalStatus.BLOCKED
            self._status_reason = str(exc)
            self._transition(WorkflowPhase.REPORT)
        except _BudgetExhaustedError as exc:
            self.tool_executor.cleanup_probes()
            if (
                self._repair_attempts > 0
                and self._visible_verification is not None
                and not self._visible_verification.passed
            ) or (
                self._repair_attempts > 0
                and self._independent_verification is not None
                and not self._independent_verification.passed
            ):
                self._final_status = FinalStatus.FAILED_VERIFICATION
            else:
                self._final_status = FinalStatus.INCONCLUSIVE
            self._status_reason = str(exc)
            self._transition(WorkflowPhase.REPORT)
        except ProviderError as exc:
            self.tool_executor.cleanup_probes()
            self._recorder.emit(
                self._phase,
                EventType.RUN_ERROR,
                f"Provider infrastructure error: {exc}",
                {"error": str(exc), "phase": self._phase.value},
            )
            self._final_status = FinalStatus.INFRASTRUCTURE_ERROR
            self._status_reason = f"Provider error in {self._phase.value}: {exc}"
            self._transition(WorkflowPhase.REPORT)
        except Exception as exc:
            self.tool_executor.cleanup_probes()
            self._recorder.emit(
                self._phase,
                EventType.RUN_ERROR,
                f"Unexpected runtime error: {exc}",
                {"error": str(exc), "phase": self._phase.value},
            )
            self._final_status = FinalStatus.INFRASTRUCTURE_ERROR
            self._status_reason = f"Unexpected infrastructure error in {self._phase.value}: {exc}"
            self._transition(WorkflowPhase.REPORT)

        return self._write_report()

    def _read_untruncated_text(self, res: ToolResult) -> str:
        raw_text = res.stdout
        if res.evidence_artifact_ref:
            try:
                art = self.tool_executor.get_artifact(res.evidence_artifact_ref)
                if art.raw_stdout:
                    raw_text = art.raw_stdout
            except Exception:
                pass
        return normalize_read_file_output(raw_text)

    def _reproduce_bug(self) -> bool:
        list_res = self._invoke_tool(
            ToolName.LIST_FILES,
            {"directory": ".", "pattern": "*", "max_depth": 4},
        )
        if list_res.error_info and list_res.error_info.lower().startswith("blocked"):
            raise _BlockedEnvironmentError(list_res.error_info)
        list_raw = self._read_untruncated_text(list_res) if list_res.evidence_artifact_ref else list_res.stdout
        self._file_list = parse_list_files_output(list_raw or list_res.stdout)

        repro_res = self._invoke_tool(
            ToolName.RUN_COMMAND,
            {
                "argv": split_command_argv(self.reproduction_command),
                "timeout_seconds": self.budget.command_timeout_seconds,
            },
        )
        if repro_res.error_info and repro_res.error_info.lower().startswith("blocked"):
            raise _BlockedEnvironmentError(repro_res.error_info)

        self._reproduction_evidence_ref = repro_res.evidence_artifact_ref
        self._reproduction_output = (
            f"STDOUT:\n{repro_res.stdout}\nSTDERR:\n{repro_res.stderr}".strip()
        )
        repro_ev = EvidenceRecord(
            evidence_id="EV-REPRO",
            experiment_id=None,
            stage=WorkflowPhase.REPRODUCE,
            summary=f"Reproduction command exited with status {repro_res.exit_status}.",
            artifact_ref=repro_res.evidence_artifact_ref,
            invocation_id=repro_res.invocation_id,
            exit_status=repro_res.exit_status,
            observed_outcome=(
                "reproduced_failure"
                if repro_res.exit_status != 0
                else "unreproducible_zero_exit"
            ),
        )
        self._evidence_records.append(repro_ev)

        reproduced = repro_res.exit_status != 0
        self._recorder.emit(
            WorkflowPhase.REPRODUCE,
            EventType.BUG_REPRODUCED,
            (
                f"Failure reproduced (exit={repro_res.exit_status})."
                if reproduced
                else "Reproduction command exited 0; bug is unreproducible."
            ),
            {
                "reproduced": reproduced,
                "exit_status": repro_res.exit_status,
                "artifact_ref": repro_res.evidence_artifact_ref,
                "reproduction_evidence_ref": repro_res.evidence_artifact_ref,
                "evidence": repro_ev.model_dump(mode="json"),
                "tool_result": repro_res.model_dump(mode="json"),
                "stdout": repro_res.stdout,
                "stderr": repro_res.stderr,
            },
        )

        if not reproduced:
            self._final_status = FinalStatus.UNREPRODUCIBLE
            self._status_reason = (
                "Reproduction command exited with status 0; reported bug could not be reproduced."
            )
            return False
        return True

    def _run_conventional_loop(self) -> None:
        while (
            self._model_calls < self.budget.max_model_calls
            and self._tool_calls < self.budget.max_tool_calls
        ):
            self._checkpoint()
            self._check_wall_and_token_budget()

            system_prompt = (
                "You are a conventional Python debugging agent. "
                "Read relevant source files first (`read_file` with `{\"file_path\": \"...\"}`), "
                "then propose a minimal code patch (`apply_patch`, never editing test files), and verify tests. "
                "Return JSON with exactly one action:\n"
                '1) {"action": "tool", "tool_name": "read_file", "arguments": {"file_path": "pkg/mod.py"}, "thought": "..."}\n'
                '   (other tools: search_code {"pattern": "..."}, list_files {"directory": "."}, run_tests {"target": "..."}, inspect_git_diff {})\n'
                '2) {"action": "apply_patch", "file_path": "pkg/mod.py", "old_text": "...", "new_text": "...", '
                '"ready_to_verify": true, "root_cause_explanation": "...", '
                '"suspected_files": ["pkg/mod.py"], "suspected_functions": ["fn_name"]}\n'
                '3) {"action": "verify"}\n'
                '4) {"action": "finish"}'
            )
            user_prompt = self._build_step_prompt()
            meta = self._build_context_metadata()

            resp = self._invoke_model(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                task_tag="conventional_step",
                context_metadata=meta,
            )
            step = resp.parsed_json if isinstance(resp.parsed_json, dict) else {}
            action = str(step.get("action") or step.get("tool_name") or "").strip().lower()

            if action in ("finish", "done", "stop"):
                if self._has_unverified_patch and self._final_patch.strip():
                    if self._verify_current_patch():
                        self._transition(WorkflowPhase.REPORT)
                        return
                break

            if action == "verify":
                if self._final_patch.strip():
                    if self._verify_current_patch():
                        self._transition(WorkflowPhase.REPORT)
                        return
                    if self._repair_attempts >= self.budget.max_repair_attempts:
                        self._final_status = FinalStatus.FAILED_VERIFICATION
                        self._transition(WorkflowPhase.REPORT)
                        return
                    continue
                self._action_history.append("Requested verify with no applied patch.")
                continue

            if action == "apply_patch" or (
                action == "tool"
                and str(step.get("tool_name", "")).strip().lower() == ToolName.APPLY_PATCH.value
            ):
                patch_spec = (
                    step.get("arguments")
                    if action == "tool" and isinstance(step.get("arguments"), dict)
                    else step
                )
                patch_done = self._handle_patch_step(patch_spec)
                if patch_done:
                    self._transition(WorkflowPhase.REPORT)
                    return
                if self._repair_attempts >= self.budget.max_repair_attempts:
                    self._final_status = FinalStatus.FAILED_VERIFICATION
                    self._transition(WorkflowPhase.REPORT)
                    return
                continue

            # Diagnostic/inspection tool step
            raw_tool = str(step.get("tool_name") if action == "tool" else action).strip().lower()
            tool_member = next((m for m in ToolName if m.value == raw_tool), None)
            if tool_member is None:
                self._action_history.append(f"Ignored unknown action/tool: {action!r}")
                continue

            raw_args = step.get("arguments")
            if not isinstance(raw_args, dict):
                raw_args = step.get("tool_arguments") if isinstance(step.get("tool_arguments"), dict) else {}
            raw_args = normalize_tool_arguments(tool_member, raw_args)

            self._transition(WorkflowPhase.EXECUTE)
            res = self._invoke_tool(tool_member, raw_args)
            if (
                tool_member == ToolName.READ_FILE
                and res.succeeded
                and isinstance(raw_args.get("file_path"), str)
            ):
                rel = raw_args["file_path"].replace("\\", "/").lstrip("./")
                start_ln = int(raw_args.get("start_line", 1) or 1)
                end_ln = raw_args.get("end_line")
                full_txt = self._read_untruncated_text(res)
                if not is_test_file_path(rel):
                    if start_ln == 1 and end_ln is None:
                        self._workspace_files[rel] = full_txt
                    elif rel not in self._workspace_files:
                        self._workspace_files[rel] = full_txt
                    elif full_txt.strip() and len(self._workspace_files[rel]) > 4500:
                        self._workspace_files[f"{rel} (lines {start_ln}-{end_ln or 'EOF'})"] = full_txt
                elif rel not in self._workspace_files:
                    self._workspace_files[rel] = full_txt

            ev_id = f"EV-{len(self._evidence_records) + 1:03d}"
            self._evidence_records.append(
                EvidenceRecord(
                    evidence_id=ev_id,
                    experiment_id=None,
                    stage=WorkflowPhase.EXECUTE,
                    summary=f"Tool {tool_member.value} exited with status {res.exit_status}.",
                    artifact_ref=res.evidence_artifact_ref,
                    invocation_id=res.invocation_id,
                    exit_status=res.exit_status,
                    observed_outcome="succeeded" if res.succeeded else "non_zero_or_error",
                )
            )
            snippet = (res.stdout or res.stderr or "")[:400].replace("\n", " ")
            self._action_history.append(
                f"{tool_member.value}({raw_args}) -> exit={res.exit_status}: {snippet}"
            )

        # Loop exited without verified fix.
        if self._has_unverified_patch and self._final_patch.strip() and self._tool_calls < self.budget.max_tool_calls:
            if self._verify_current_patch():
                self._transition(WorkflowPhase.REPORT)
                return

        if (
            self._repair_attempts > 0
            and (
                (self._visible_verification is not None and not self._visible_verification.passed)
                or (self._independent_verification is not None and not self._independent_verification.passed)
            )
        ):
            self._final_status = FinalStatus.FAILED_VERIFICATION
            if not self._status_reason:
                self._status_reason = "Verification failed after conventional repair attempts."
        else:
            self._final_status = FinalStatus.INCONCLUSIVE
            if not self._status_reason:
                self._status_reason = (
                    "Conventional agent exhausted loop without achieving a verified repair."
                )
        self._transition(WorkflowPhase.REPORT)

    def _handle_patch_step(self, patch_payload: dict[str, Any]) -> bool:
        """Apply a conventional patch and optionally run VERIFY. Returns True if terminal success reached."""
        self._transition(WorkflowPhase.REPAIR)
        self.tool_executor.cleanup_probes()

        if self._repair_attempts >= self.budget.max_repair_attempts:
            self._status_reason = "Maximum repair attempts exhausted."
            return False

        if self._repair_attempts > 0 and not self._has_unverified_patch:
            self._invoke_tool(ToolName.RESET_WORKSPACE, {"clean_probes": True})
            self._final_patch = ""

        self._repair_attempts += 1

        expl = str(patch_payload.get("root_cause_explanation", "") or "").strip()
        if expl:
            self._root_cause_explanation = expl
        if isinstance(patch_payload.get("suspected_files"), list) and patch_payload["suspected_files"]:
            self._suspected_files = [str(f) for f in patch_payload["suspected_files"] if str(f).strip()]
        elif isinstance(patch_payload.get("file_path"), str) and patch_payload["file_path"].strip():
            self._suspected_files = [patch_payload["file_path"].strip()]
        if isinstance(patch_payload.get("suspected_functions"), list) and patch_payload["suspected_functions"]:
            self._suspected_functions = [str(f) for f in patch_payload["suspected_functions"] if str(f).strip()]

        tampered_pre = find_tampered_test_files(patch_payload=patch_payload)
        if tampered_pre:
            msg = f"Rejected patch targeting test file(s): {', '.join(tampered_pre)}"
            self._failed_patches.append({**patch_payload, "failure_reason": msg})
            self._last_verification_feedback = msg
            self._action_history.append(msg)
            self._status_reason = msg
            return False

        apply_args: dict[str, Any] = {}
        if isinstance(patch_payload.get("unified_diff"), str) and patch_payload["unified_diff"].strip():
            apply_args["unified_diff"] = patch_payload["unified_diff"]
            if isinstance(patch_payload.get("file_path"), str) and patch_payload["file_path"].strip():
                apply_args["file_path"] = patch_payload["file_path"].strip()
        elif isinstance(patch_payload.get("file_path"), str) and patch_payload["file_path"].strip():
            apply_args["file_path"] = patch_payload["file_path"].strip()
            if isinstance(patch_payload.get("edits"), list) and patch_payload["edits"]:
                apply_args["edits"] = [
                    PatchEdit(
                        old_text=str(e.get("old_text", "")),
                        new_text=str(e.get("new_text", "")),
                    ).model_dump()
                    for e in patch_payload["edits"]
                    if isinstance(e, dict) and str(e.get("old_text", "")) != ""
                ]
            elif isinstance(patch_payload.get("old_text"), str) and patch_payload["old_text"] != "":
                apply_args["old_text"] = patch_payload["old_text"]
                apply_args["new_text"] = str(patch_payload.get("new_text", ""))
            else:
                msg = "apply_patch missing non-empty old_text/edits/unified_diff."
                self._failed_patches.append({**patch_payload, "failure_reason": msg})
                self._last_verification_feedback = msg
                self._action_history.append(msg)
                self._status_reason = msg
                return False
        else:
            msg = "apply_patch missing file_path or unified_diff."
            self._failed_patches.append({**patch_payload, "failure_reason": msg})
            self._last_verification_feedback = msg
            self._action_history.append(msg)
            self._status_reason = msg
            return False

        apply_res = self._invoke_tool(ToolName.APPLY_PATCH, apply_args)
        if not apply_res.succeeded:
            msg = apply_res.error_info or apply_res.stderr or f"apply_patch failed (exit={apply_res.exit_status})"
            self._failed_patches.append({**patch_payload, "failure_reason": msg})
            self._last_verification_feedback = msg
            self._action_history.append(msg)
            self._status_reason = msg
            return False

        self._source_code_edits += 1
        diff_res = self._invoke_tool(ToolName.INSPECT_GIT_DIFF, {})
        diff_text = diff_res.stdout if diff_res.stdout.strip() else self.tool_executor.snapshot_diff()

        tampered_post = find_tampered_test_files(
            patch_payload=patch_payload,
            affected_files=apply_res.affected_files,
            diff_text=diff_text,
        )
        if tampered_post:
            self._invoke_tool(ToolName.RESET_WORKSPACE, {"clean_probes": True})
            self._final_patch = ""
            self._has_unverified_patch = False
            msg = f"Reverted patch because diff modified test file(s): {', '.join(tampered_post)}"
            self._failed_patches.append({**patch_payload, "failure_reason": msg})
            self._last_verification_feedback = msg
            self._action_history.append(msg)
            self._status_reason = msg
            return False

        if not diff_text.strip():
            msg = "Patch produced empty git diff."
            self._failed_patches.append({**patch_payload, "failure_reason": msg})
            self._last_verification_feedback = msg
            self._action_history.append(msg)
            self._status_reason = msg
            return False

        self._final_patch = diff_text
        self._has_unverified_patch = True
        self._recorder.emit(
            WorkflowPhase.REPAIR,
            EventType.REPAIR_APPLIED,
            f"Applied conventional patch (attempt {self._repair_attempts}).",
            {
                "attempt": self._repair_attempts,
                "affected_files": apply_res.affected_files,
                "patch": diff_text,
            },
        )
        self._action_history.append(
            f"Applied patch to {apply_res.affected_files or [patch_payload.get('file_path', '')]}."
        )

        ready_to_verify = bool(patch_payload.get("ready_to_verify", True))
        if ready_to_verify:
            if self._verify_current_patch():
                return True
            # Verification failed — record patch as failed and reset if another attempt remains.
            self._failed_patches.append(
                {**patch_payload, "failure_reason": self._last_verification_feedback}
            )
            if (
                self._repair_attempts < self.budget.max_repair_attempts
                and self._tool_calls < self.budget.max_tool_calls
            ):
                self._invoke_tool(ToolName.RESET_WORKSPACE, {"clean_probes": True})
                self._final_patch = ""
                self._has_unverified_patch = False
        return False

    def _verify_current_patch(self) -> bool:
        self._transition(WorkflowPhase.VERIFY)
        self._has_unverified_patch = False
        self.tool_executor.cleanup_probes()

        repro_res = self._invoke_tool(
            ToolName.RUN_COMMAND,
            {
                "argv": split_command_argv(self.reproduction_command),
                "timeout_seconds": self.budget.command_timeout_seconds,
            },
        )
        repro_ver = VerificationSummary(
            passed=repro_res.exit_status == 0,
            command=self.reproduction_command,
            exit_status=repro_res.exit_status,
            stdout=repro_res.stdout,
            stderr=repro_res.stderr,
            duration_seconds=repro_res.duration_seconds,
            artifact_ref=repro_res.evidence_artifact_ref,
            is_independent=False,
            regression_failures=count_regression_failures(
                f"{repro_res.stdout}\n{repro_res.stderr}",
                repro_res.exit_status,
            ),
        )
        self._recorder.emit(
            WorkflowPhase.VERIFY,
            EventType.VERIFICATION_RESULT,
            f"Reproduction verification {'passed' if repro_ver.passed else 'failed'} (exit={repro_ver.exit_status}).",
            {"kind": "reproduction", "verification": repro_ver.model_dump(mode="json")},
        )
        if not repro_ver.passed:
            self._visible_verification = repro_ver
            self._last_verification_feedback = (
                f"Reproduction command failed (exit={repro_ver.exit_status}):\n"
                f"{repro_ver.stdout}\n{repro_ver.stderr}"
            )
            self._status_reason = "Reproduction command failed after conventional patch."
            return False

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
            reg_fails = count_regression_failures(
                f"{vis_res.stdout}\n{vis_res.stderr}",
                vis_res.exit_status,
            )
            vis_ver = VerificationSummary(
                passed=vis_res.exit_status == 0,
                command=self.visible_test_command,
                exit_status=vis_res.exit_status,
                stdout=vis_res.stdout,
                stderr=vis_res.stderr,
                duration_seconds=vis_res.duration_seconds,
                artifact_ref=vis_res.evidence_artifact_ref,
                is_independent=False,
                regression_failures=reg_fails,
            )
            self._visible_verification = vis_ver
            self._recorder.emit(
                WorkflowPhase.VERIFY,
                EventType.VERIFICATION_RESULT,
                f"Visible test suite {'passed' if vis_ver.passed else 'failed'} (exit={vis_ver.exit_status}).",
                {"kind": "visible_tests", "verification": vis_ver.model_dump(mode="json")},
            )
            if not vis_ver.passed:
                self._regression_failures += reg_fails
                self._last_verification_feedback = (
                    f"Visible test suite failed (exit={vis_ver.exit_status}):\n"
                    f"{vis_ver.stdout}\n{vis_ver.stderr}"
                )
                self._status_reason = "Visible test suite failed after conventional patch."
                return False
        else:
            self._visible_verification = repro_ver

        (self.run_artifacts_dir / "final.patch").write_text(self._final_patch, encoding="utf-8")

        if self.independent_verifier is not None:
            ind_ver = self.independent_verifier(self._final_patch, self.run_artifacts_dir)
            ind_ver = ind_ver.model_copy(update={"is_independent": True})
            self._independent_verification = ind_ver
            self._recorder.emit(
                WorkflowPhase.VERIFY,
                EventType.VERIFICATION_RESULT,
                f"Independent clean-room verification {'passed' if ind_ver.passed else 'failed'} (exit={ind_ver.exit_status}).",
                {"kind": "independent", "verification": ind_ver.model_dump(mode="json")},
            )
            if ind_ver.passed:
                self._final_status = FinalStatus.VERIFIED_FIXED
                self._status_reason = (
                    "Reproduction, visible tests, and independent clean-room verification all passed."
                )
                return True

            ind_reg_fails = max(
                1,
                ind_ver.regression_failures
                or count_regression_failures(
                    f"{ind_ver.stdout}\n{ind_ver.stderr}",
                    ind_ver.exit_status,
                ),
            )
            self._regression_failures += ind_reg_fails
            self._last_verification_feedback = (
                "Independent regression verification failed; fix the underlying root cause broadly."
            )
            self._status_reason = "Independent clean-room verification failed."
            return False

        self._final_status = FinalStatus.VISIBLE_TESTS_PASSED
        self._status_reason = (
            "Reproduction and visible project tests passed (no independent verifier configured)."
        )
        return True

    def _write_report(self) -> InvestigationReport:
        self.tool_executor.cleanup_probes()
        completed_at = datetime.now(timezone.utc).isoformat()
        total_duration = max(0.0, time.perf_counter() - self._start_perf)

        (self.run_artifacts_dir / "final.patch").write_text(self._final_patch, encoding="utf-8")

        metrics = RunMetrics(
            experiments_executed=0,
            tool_calls=self._tool_calls,
            model_calls=self._model_calls,
            source_code_edits=self._source_code_edits,
            time_to_supported_root_cause_seconds=None,
            total_duration_seconds=round(total_duration, 6),
            input_tokens=self._input_tokens,
            output_tokens=self._output_tokens,
            total_tokens=self._total_tokens,
            estimated_cost_usd=self._estimated_cost_usd,
            regression_failures=self._regression_failures,
        )

        evidence_refs = (
            [self._reproduction_evidence_ref] if self._reproduction_evidence_ref else []
        )

        report = InvestigationReport(
            run_id=self.run_id,
            case_id=self.case_id,
            split=self.split,
            source_type=self.source_type,
            strategy=StrategyName.CONVENTIONAL,
            provider_kind=self.provider.provider_kind,
            model_name=self.provider.model_name,
            is_scripted_provider=bool(self.provider.is_scripted),
            bug_report=self.bug_report,
            reproduction_command=self.reproduction_command,
            started_at=self._started_at,
            completed_at=completed_at,
            final_status=self._final_status,
            status_reason=self._status_reason,
            reproduction_evidence_ref=self._reproduction_evidence_ref,
            hypotheses=[],
            experiments=[],
            evidence_records=self._evidence_records,
            supported_hypothesis_id=None,
            root_cause_explanation=self._root_cause_explanation,
            root_cause_evidence_refs=evidence_refs,
            suspected_root_cause_files=self._suspected_files,
            suspected_root_cause_functions=self._suspected_functions,
            final_patch=self._final_patch,
            visible_verification=self._visible_verification,
            independent_verification=self._independent_verification,
            metrics=metrics,
            artifacts_dir=str(self.run_artifacts_dir),
            events_jsonl_path=str(self._events_path),
        )

        self._recorder.emit(
            WorkflowPhase.REPORT,
            EventType.RUN_COMPLETED,
            f"Run completed with status '{self._final_status.value}'.",
            {
                "final_status": self._final_status.value,
                "status_reason": self._status_reason,
                "final_patch": self._final_patch,
                "root_cause_explanation": self._root_cause_explanation,
                "total_duration_seconds": metrics.total_duration_seconds,
                "metrics": metrics.model_dump(mode="json"),
                "report": report.model_dump(mode="json"),
            },
        )

        (self.run_artifacts_dir / "report.json").write_text(
            report.model_dump_json(indent=2),
            encoding="utf-8",
        )
        return report

    def _transition(self, next_phase: WorkflowPhase) -> None:
        if self._phase == next_phase:
            return
        prev = self._phase
        self._phase = next_phase
        self._recorder.emit(
            next_phase,
            EventType.PHASE_CHANGED,
            f"Transitioned {prev.value} -> {next_phase.value}.",
            {"from_phase": prev.value, "to_phase": next_phase.value, "phase": next_phase.value},
        )

    def _checkpoint(self) -> None:
        ok = self.run_control.checkpoint(
            on_paused=lambda: self._recorder.emit(
                self._phase,
                EventType.PAUSED,
                f"Investigation paused in phase {self._phase.value}.",
                {"phase": self._phase.value},
            ),
            on_resumed=lambda: self._recorder.emit(
                self._phase,
                EventType.RESUMED,
                f"Investigation resumed in phase {self._phase.value}.",
                {"phase": self._phase.value},
            ),
        )
        if not ok:
            raise _CancelledRunError("Investigation cancelled via RunControl.")

    def _check_wall_and_token_budget(self) -> None:
        elapsed = time.perf_counter() - self._start_perf
        if elapsed > self.budget.max_wall_clock_seconds:
            raise _BudgetExhaustedError(
                f"Wall-clock budget of {self.budget.max_wall_clock_seconds}s exceeded."
            )
        if (
            self.budget.max_total_tokens is not None
            and self._total_tokens is not None
            and self._total_tokens >= self.budget.max_total_tokens
        ):
            raise _BudgetExhaustedError(
                f"Token budget of {self.budget.max_total_tokens} tokens exhausted."
            )

    def _invoke_tool(
        self,
        tool_name: ToolName,
        arguments: dict[str, Any] | None = None,
    ) -> ToolResult:
        self._checkpoint()
        self._check_wall_and_token_budget()
        if self._tool_calls >= self.budget.max_tool_calls:
            raise _BudgetExhaustedError(
                f"Tool call budget of {self.budget.max_tool_calls} calls exhausted."
            )
        args = dict(arguments or {})
        rem_wall = self.budget.max_wall_clock_seconds - (time.perf_counter() - self._start_perf)
        if rem_wall <= 0.0:
            raise _BudgetExhaustedError(
                f"Wall-clock budget of {self.budget.max_wall_clock_seconds}s exhausted."
            )
        if tool_name in (ToolName.RUN_COMMAND, ToolName.RUN_TESTS, ToolName.RUN_PROBE):
            cur_to = float(args.get("timeout_seconds") or self.budget.command_timeout_seconds)
            args["timeout_seconds"] = min(cur_to, rem_wall)
        self._tool_calls += 1
        self._recorder.emit(
            self._phase,
            EventType.TOOL_CALLED,
            f"Invoking tool {tool_name.value}.",
            {"tool_name": tool_name.value, "arguments": args, "phase": self._phase.value},
        )

        streamed_any = False

        def _on_chunk(chunk: str) -> None:
            nonlocal streamed_any
            if chunk:
                streamed_any = True
                self._recorder.emit(
                    self._phase,
                    EventType.TERMINAL_OUTPUT,
                    chunk,
                    {"chunk": chunk, "tool_name": tool_name.value},
                )

        result = self.tool_executor.execute(tool_name, args, on_output_chunk=_on_chunk)
        if not streamed_any and tool_name in (ToolName.RUN_COMMAND, ToolName.RUN_TESTS):
            combined = "\n".join(x for x in (result.stdout, result.stderr) if x)
            if combined:
                self._recorder.emit(
                    self._phase,
                    EventType.TERMINAL_OUTPUT,
                    combined[:2000],
                    {
                        "chunk": combined[:2000],
                        "tool_name": tool_name.value,
                        "invocation_id": result.invocation_id,
                    },
                )

        self._recorder.emit(
            self._phase,
            EventType.TOOL_COMPLETED,
            f"Tool {tool_name.value} completed (exit={result.exit_status}).",
            {
                "tool_result": result.model_dump(mode="json"),
                "invocation_id": result.invocation_id,
                "tool_name": tool_name.value,
                "exit_status": result.exit_status,
                "duration_seconds": result.duration_seconds,
                "artifact_ref": result.evidence_artifact_ref,
                "evidence_artifact_ref": result.evidence_artifact_ref,
                "affected_files": result.affected_files,
                "error_info": result.error_info,
            },
        )
        return result

    def _accumulate_usage(self, usage: Any) -> None:
        if usage is None:
            return
        if usage.input_tokens is not None:
            self._input_tokens = (self._input_tokens or 0) + usage.input_tokens
        if usage.output_tokens is not None:
            self._output_tokens = (self._output_tokens or 0) + usage.output_tokens
        if usage.total_tokens is not None:
            self._total_tokens = (self._total_tokens or 0) + usage.total_tokens
        elif usage.input_tokens is not None and usage.output_tokens is not None:
            self._total_tokens = (
                (self._total_tokens or 0) + usage.input_tokens + usage.output_tokens
            )
        if usage.estimated_cost_usd is not None:
            self._estimated_cost_usd = (
                (self._estimated_cost_usd or 0.0) + usage.estimated_cost_usd
            )

    def _invoke_model(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        task_tag: str,
        context_metadata: dict[str, Any] | None = None,
    ) -> ModelResponse:
        self._checkpoint()
        self._check_wall_and_token_budget()
        if self._model_calls >= self.budget.max_model_calls:
            raise _BudgetExhaustedError(
                f"Model call budget of {self.budget.max_model_calls} calls exhausted."
            )
        rem_wall = self.budget.max_wall_clock_seconds - (time.perf_counter() - self._start_perf)
        if rem_wall <= 0.0:
            raise _BudgetExhaustedError(
                f"Wall-clock budget of {self.budget.max_wall_clock_seconds}s exhausted."
            )
        self._model_calls += 1
        effective_meta = dict(context_metadata or {})
        prior_to = effective_meta.get("timeout_seconds")
        effective_meta["timeout_seconds"] = min(float(prior_to), rem_wall) if prior_to is not None else rem_wall
        try:
            response = self.provider.complete_json(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                task_tag=task_tag,
                context_metadata=effective_meta,
            )
        except ProviderError as exc:
            self._accumulate_usage(getattr(exc, "usage", None))
            err_low = str(exc).lower()
            if "timed out" in err_low and (time.perf_counter() - self._start_perf) >= self.budget.max_wall_clock_seconds - 1.5:
                raise _BudgetExhaustedError("Wall-clock budget exceeded during model call.") from exc
            is_json_format_err = (
                "parse valid json" in err_low
                or "empty response content" in err_low
                or "expected json object" in err_low
            )
            rem_after = self.budget.max_wall_clock_seconds - (time.perf_counter() - self._start_perf)
            if (
                not self.provider.is_scripted
                and is_json_format_err
                and self._model_calls < self.budget.max_model_calls
                and rem_after > 2.0
            ):
                self._model_calls += 1
                retry_meta = dict(effective_meta)
                retry_meta["timeout_seconds"] = rem_after
                repair_prompt = (
                    f"{user_prompt}\n\n"
                    "IMPORTANT: Your previous output could not be parsed as JSON. "
                    "Respond ONLY with a single valid JSON object matching one of the allowed actions."
                )
                try:
                    response = self.provider.complete_json(
                        system_prompt=system_prompt,
                        user_prompt=repair_prompt,
                        task_tag=task_tag,
                        context_metadata=retry_meta,
                    )
                except ProviderError as retry_exc:
                    self._accumulate_usage(getattr(retry_exc, "usage", None))
                    if "timed out" in str(retry_exc).lower() and (time.perf_counter() - self._start_perf) >= self.budget.max_wall_clock_seconds - 1.5:
                        raise _BudgetExhaustedError("Wall-clock budget exceeded during JSON retry.") from retry_exc
                    raise
            else:
                raise
        self._accumulate_usage(response.usage)
        if response.parsed_json is None:
            raise ProviderError(
                f"Provider returned None parsed_json for task_tag={task_tag!r}.",
                provider_kind=self.provider.provider_kind,
                raw_content=response.content,
            )
        return response

    def _build_context_metadata(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "strategy": StrategyName.CONVENTIONAL.value,
            "bug_report": self.bug_report,
            "reproduction_command": self.reproduction_command,
            "reproduction_output": self._reproduction_output,
            "file_list": list(self._file_list),
            "workspace_files": dict(self._workspace_files),
            "action_history": list(self._action_history),
            "failed_patches": list(self._failed_patches),
            "has_unverified_patch": self._has_unverified_patch,
            "last_verification_feedback": self._last_verification_feedback,
            "repair_attempts": self._repair_attempts,
        }

    def _build_step_prompt(self) -> str:
        _, cand_syms = extract_candidate_symbols(
            bug_report=self.bug_report,
            reproduction_command=self.reproduction_command,
            reproduction_output=self._reproduction_output,
        )
        ranked_files = rank_relevant_files(
            self._file_list,
            bug_report=self.bug_report,
            reproduction_command=self.reproduction_command,
            reproduction_output=self._reproduction_output,
            limit=40,
        )
        extra_note = (
            f" (+{len(self._file_list) - len(ranked_files)} more files)"
            if len(self._file_list) > len(ranked_files)
            else ""
        )
        files_block = "\n\n"
        ordered_ws_paths: list[str] = []
        for rf in ranked_files:
            if rf in self._workspace_files and rf not in ordered_ws_paths:
                ordered_ws_paths.append(rf)
        for p in sorted(self._workspace_files.keys()):
            if p not in ordered_ws_paths:
                ordered_ws_paths.append(p)

        rendered_sections: list[str] = []
        used_chars = 0
        total_budget = 12000
        for idx_p, p in enumerate(ordered_ws_paths):
            rem = total_budget - used_chars
            if rem < 500:
                break
            per_file_cap = min(5000 if idx_p < 2 else 2200, rem)
            snip = extract_focused_file_snippet(
                path=p.split(" (lines ", 1)[0],
                content=self._workspace_files[p],
                max_chars=per_file_cap,
                focus_symbols=cand_syms,
                reproduction_output=self._reproduction_output,
            )
            sec = f"--- {p} ---\n{snip}"
            rendered_sections.append(sec)
            used_chars += len(sec)
        files_block = "\n\n".join(rendered_sections) or "(no files read yet)"
        history_block = "\n".join(f"- {h}" for h in self._action_history[-10:]) or "(none)"
        feedback_block = (
            f"\nLast Verification / Patch Feedback:\n{self._last_verification_feedback}\n"
            if self._last_verification_feedback
            else ""
        )
        diag_block = (
            f"\nStructured Upstream Diagnostic Investigation Brief:\n{self.diagnostic_brief}\n"
            if self.diagnostic_brief
            else ""
        )
        return (
            f"Bug Report:\n{self.bug_report}\n"
            f"{diag_block}\n"
            f"Reproduction Command: {self.reproduction_command}\n"
            f"Reproduction Output:\n{self._reproduction_output[:2500]}\n\n"
            f"Workspace Files (Ranked): {', '.join(ranked_files)}{extra_note}\n\n"
            f"Read File Contents:\n{files_block}\n\n"
            f"Previous Actions:\n{history_block}\n"
            f"{feedback_block}"
        )
