"""Event-sourced UI state and run request models for the HypoCode Textual TUI."""

from __future__ import annotations

import shlex
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from pydantic import BaseModel, Field, PrivateAttr

from hypocode.contracts import (
    DatasetSourceType,
    DatasetSplit,
    EvidenceRecord,
    EvidenceRelation,
    EventType,
    ExperimentPlan,
    ExperimentStatus,
    FinalStatus,
    Hypothesis,
    HypothesisStatus,
    InvestigationEvent,
    InvestigationReport,
    ProviderKind,
    RunMetrics,
    StrategyName,
    ToolName,
    ToolResult,
    VerificationSummary,
    WorkflowPhase,
    utc_now_iso,
)

_COMMAND_TOOLS: frozenset[ToolName] = frozenset(
    {
        ToolName.RUN_COMMAND,
        ToolName.RUN_TESTS,
        ToolName.RUN_PROBE,
    }
)


def _parse_iso_seconds(start_iso: str | None, current_iso: str | None) -> float | None:
    if not start_iso or not current_iso:
        return None
    try:
        start_dt = datetime.fromisoformat(start_iso)
        curr_dt = datetime.fromisoformat(current_iso)
        delta = (curr_dt - start_dt).total_seconds()
        return max(0.0, delta)
    except ValueError:
        return None


def _format_command_from_call(tool_name: ToolName | str | None, arguments: dict[str, Any], payload: dict[str, Any]) -> str | None:
    explicit_cmd = payload.get("command") or arguments.get("command")
    if isinstance(explicit_cmd, str) and explicit_cmd.strip():
        return explicit_cmd.strip()
    if isinstance(explicit_cmd, list) and explicit_cmd:
        return shlex.join(str(part) for part in explicit_cmd)

    argv = payload.get("argv") or arguments.get("argv")
    if isinstance(argv, str) and argv.strip():
        return argv.strip()
    if isinstance(argv, list) and argv:
        return shlex.join(str(part) for part in argv)

    try:
        resolved_tool = ToolName(tool_name) if tool_name is not None else None
    except ValueError:
        resolved_tool = None

    if resolved_tool == ToolName.RUN_TESTS:
        parts = ["pytest"]
        target = arguments.get("target")
        if isinstance(target, str) and target.strip():
            parts.append(target.strip())
        extra_args = arguments.get("extra_args")
        if isinstance(extra_args, list):
            parts.extend(str(a) for a in extra_args if str(a).strip())
        return shlex.join(parts)

    if resolved_tool == ToolName.RUN_PROBE:
        probe_name = arguments.get("probe_name")
        if isinstance(probe_name, str) and probe_name.strip():
            clean_name = probe_name.strip()
            if not clean_name.endswith(".py"):
                clean_name = f"{clean_name}.py"
            parts = ["python", f".hypocode_probes/{clean_name}"]
            probe_args = arguments.get("args")
            if isinstance(probe_args, list):
                parts.extend(str(a) for a in probe_args)
            return shlex.join(parts)

    return None


class TuiRunRequest(BaseModel):
    """Validated user configuration for launching an interactive or scripted investigation."""

    case_id: str | None = None
    project_dir: Path | None = None
    bug_report: str
    reproduction_command: str
    visible_test_command: str = ""
    provider_kind: ProviderKind = ProviderKind.SCRIPTED
    model_name: str = "scripted-deterministic"
    strategy: StrategyName = StrategyName.HYPOCODE
    pause_between_actions: bool = False


class TuiInvestigationState(BaseModel):
    """Event-sourced UI state reconstructed identically for live execution and replay mode."""

    is_replay: bool = False
    is_scripted: bool = False
    run_id: str = ""
    project_label: str = "Not configured"
    model_name: str = "scripted-deterministic"
    case_id: str | None = None
    strategy: StrategyName = StrategyName.HYPOCODE
    current_phase: WorkflowPhase = WorkflowPhase.INITIALIZE
    started_at: str | None = None
    elapsed_seconds: float = 0.0
    bug_report: str = ""
    hypotheses: dict[str, Hypothesis] = Field(default_factory=dict)
    experiments: dict[str, ExperimentPlan] = Field(default_factory=dict)
    evidence_records: dict[str, EvidenceRecord] = Field(default_factory=dict)
    tool_results: dict[str, ToolResult] = Field(default_factory=dict)
    terminal_lines: list[str] = Field(default_factory=list)
    current_patch: str = ""
    verification_results: list[VerificationSummary] = Field(default_factory=list)
    final_status: FinalStatus | None = None

    # Additional UI tracking fields (with safe defaults)
    provider_kind: ProviderKind = ProviderKind.SCRIPTED
    reproduction_command: str = ""
    visible_test_command: str = ""
    is_running: bool = False
    is_paused: bool = False
    status_reason: str = ""
    error_message: str | None = None
    selected_experiment_id: str | None = None
    supported_hypothesis_id: str | None = None
    root_cause_explanation: str = ""
    reproduction_evidence_ref: str | None = None
    repair_applied_count: int = 0
    tool_call_count: int = 0
    events_processed: int = 0
    last_event_message: str = ""

    _logged_command_invocations: set[str] = PrivateAttr(default_factory=set)
    _streamed_output_invocations: set[str] = PrivateAttr(default_factory=set)

    def reset_for_request(self, request: TuiRunRequest, *, is_replay: bool = False) -> None:
        """Reset all investigation state prior to starting a fresh run."""
        if request.project_dir is not None:
            proj_label = str(request.project_dir)
        elif request.case_id:
            proj_label = f"case:{request.case_id}"
        else:
            proj_label = "Workspace"

        self.is_replay = is_replay
        self.is_scripted = request.provider_kind == ProviderKind.SCRIPTED
        self.provider_kind = request.provider_kind
        self.run_id = ""
        self.project_label = proj_label
        self.model_name = request.model_name
        self.case_id = request.case_id
        self.strategy = request.strategy
        self.current_phase = WorkflowPhase.INITIALIZE
        self.started_at = utc_now_iso()
        self.elapsed_seconds = 0.0
        self.bug_report = request.bug_report
        self.reproduction_command = request.reproduction_command
        self.visible_test_command = request.visible_test_command
        self.hypotheses.clear()
        self.experiments.clear()
        self.evidence_records.clear()
        self.tool_results.clear()
        self.terminal_lines.clear()
        self.current_patch = ""
        self.verification_results.clear()
        self.final_status = None
        self.is_running = not is_replay
        self.is_paused = request.pause_between_actions and not is_replay
        self.status_reason = ""
        self.error_message = None
        self.selected_experiment_id = None
        self.supported_hypothesis_id = None
        self.root_cause_explanation = ""
        self.reproduction_evidence_ref = None
        self.repair_applied_count = 0
        self.tool_call_count = 0
        self.events_processed = 0
        self.last_event_message = ""
        self._logged_command_invocations.clear()
        self._streamed_output_invocations.clear()

    def clear_for_replay(self) -> None:
        """Clear accumulated state while preserving replay mode prior to stepping."""
        self.is_replay = True
        self.is_scripted = False
        self.current_phase = WorkflowPhase.INITIALIZE
        self.elapsed_seconds = 0.0
        self.hypotheses.clear()
        self.experiments.clear()
        self.evidence_records.clear()
        self.tool_results.clear()
        self.terminal_lines.clear()
        self.current_patch = ""
        self.verification_results.clear()
        self.final_status = None
        self.is_running = False
        self.is_paused = False
        self.status_reason = ""
        self.error_message = None
        self.selected_experiment_id = None
        self.supported_hypothesis_id = None
        self.root_cause_explanation = ""
        self.reproduction_evidence_ref = None
        self.repair_applied_count = 0
        self.tool_call_count = 0
        self.events_processed = 0
        self.last_event_message = ""
        self._logged_command_invocations.clear()
        self._streamed_output_invocations.clear()

    @classmethod
    def from_events(
        cls,
        events: Iterable[InvestigationEvent],
        report: InvestigationReport | None = None,
        *,
        is_replay: bool = True,
    ) -> "TuiInvestigationState":
        """Reconstruct full investigation UI state from recorded events and optional report."""
        state = cls(is_replay=is_replay)
        for event in events:
            state.apply_event(event)
        if report is not None:
            state.apply_report(report)
        if is_replay:
            state.is_replay = True
            state.is_running = False
        return state

    def _append_terminal_lines(self, lines: Iterable[str], collector: list[str]) -> None:
        for line in lines:
            self.terminal_lines.append(line)
            collector.append(line)

    def _append_raw_output_block(self, text: str, collector: list[str], *, prefix: str = "") -> None:
        if not text:
            return
        raw_lines = text.splitlines()
        if not raw_lines and text.strip():
            raw_lines = [text]
        for line in raw_lines:
            formatted = f"{prefix}{line}" if prefix else line
            self.terminal_lines.append(formatted)
            collector.append(formatted)

    def apply_event(self, event: InvestigationEvent) -> list[str]:
        """Apply a single InvestigationEvent to state and return newly appended terminal lines."""
        added_lines: list[str] = []
        payload = event.payload or {}

        self.events_processed += 1
        self.last_event_message = event.message
        if event.run_id:
            self.run_id = event.run_id
        self.current_phase = event.phase
        if event.is_replay:
            self.is_replay = True
        if event.is_scripted_provider:
            self.is_scripted = True

        if self.started_at is None and event.timestamp:
            self.started_at = event.timestamp
        computed_elapsed = _parse_iso_seconds(self.started_at, event.timestamp)
        if computed_elapsed is not None and (self.is_replay or computed_elapsed > self.elapsed_seconds):
            self.elapsed_seconds = computed_elapsed

        etype = event.event_type

        if etype == EventType.RUN_STARTED:
            self.is_running = not self.is_replay
            self.is_paused = False
            if isinstance(payload.get("started_at"), str):
                self.started_at = payload["started_at"]
            elif event.timestamp:
                self.started_at = event.timestamp
            if payload.get("case_id"):
                self.case_id = str(payload["case_id"])
            for proj_key in ("project_label", "project_dir", "workspace_path", "repo_relpath"):
                if payload.get(proj_key):
                    self.project_label = str(payload[proj_key])
                    break
            if payload.get("model_name"):
                self.model_name = str(payload["model_name"])
            if payload.get("provider_kind"):
                try:
                    self.provider_kind = ProviderKind(payload["provider_kind"])
                    self.is_scripted = self.provider_kind == ProviderKind.SCRIPTED
                except ValueError:
                    pass
            if "is_scripted_provider" in payload and isinstance(payload["is_scripted_provider"], bool):
                self.is_scripted = payload["is_scripted_provider"]
            elif "is_scripted" in payload and isinstance(payload["is_scripted"], bool):
                self.is_scripted = payload["is_scripted"]
            if payload.get("strategy"):
                try:
                    self.strategy = StrategyName(payload["strategy"])
                except ValueError:
                    pass
            if isinstance(payload.get("bug_report"), str) and payload["bug_report"]:
                self.bug_report = payload["bug_report"]
            if isinstance(payload.get("reproduction_command"), str) and payload["reproduction_command"]:
                self.reproduction_command = payload["reproduction_command"]

        elif etype == EventType.PHASE_CHANGED:
            raw_phase = payload.get("phase") or payload.get("new_phase")
            if raw_phase:
                try:
                    self.current_phase = WorkflowPhase(raw_phase)
                except ValueError:
                    pass

        elif etype == EventType.BUG_REPRODUCED:
            ev_ref = payload.get("reproduction_evidence_ref") or payload.get("evidence_ref")
            if isinstance(ev_ref, str) and ev_ref:
                self.reproduction_evidence_ref = ev_ref
            if isinstance(payload.get("evidence"), dict):
                ev = EvidenceRecord.model_validate(payload["evidence"])
                self.evidence_records[ev.evidence_id] = ev
                if not self.reproduction_evidence_ref:
                    self.reproduction_evidence_ref = ev.evidence_id
            if isinstance(payload.get("tool_result"), dict):
                tr = ToolResult.model_validate(payload["tool_result"])
                self.tool_results[tr.invocation_id] = tr

        elif etype == EventType.HYPOTHESES_GENERATED:
            raw_list = payload.get("hypotheses")
            if isinstance(raw_list, list):
                for item in raw_list:
                    hyp = Hypothesis.model_validate(item)
                    self.hypotheses[hyp.id] = hyp
                    if hyp.status == HypothesisStatus.SUPPORTED:
                        self.supported_hypothesis_id = hyp.id
            elif isinstance(payload.get("hypothesis"), dict):
                hyp = Hypothesis.model_validate(payload["hypothesis"])
                self.hypotheses[hyp.id] = hyp
                if hyp.status == HypothesisStatus.SUPPORTED:
                    self.supported_hypothesis_id = hyp.id

        elif etype == EventType.HYPOTHESIS_UPDATED:
            if isinstance(payload.get("hypotheses"), list):
                for item in payload["hypotheses"]:
                    hyp = Hypothesis.model_validate(item)
                    self.hypotheses[hyp.id] = hyp
                    if hyp.status == HypothesisStatus.SUPPORTED:
                        self.supported_hypothesis_id = hyp.id
            elif isinstance(payload.get("hypothesis"), dict):
                hyp = Hypothesis.model_validate(payload["hypothesis"])
                self.hypotheses[hyp.id] = hyp
                if hyp.status == HypothesisStatus.SUPPORTED:
                    self.supported_hypothesis_id = hyp.id
            elif "id" in payload and "description" in payload and "initial_rank" in payload:
                hyp = Hypothesis.model_validate(payload)
                self.hypotheses[hyp.id] = hyp
                if hyp.status == HypothesisStatus.SUPPORTED:
                    self.supported_hypothesis_id = hyp.id
            else:
                hid = payload.get("hypothesis_id") or payload.get("id")
                if isinstance(hid, str) and hid in self.hypotheses:
                    existing = self.hypotheses[hid]
                    updated_data = existing.model_dump()
                    for field_name in (
                        "description",
                        "suspected_files",
                        "suspected_functions",
                        "supporting_observations",
                        "contradicting_observations",
                        "weight",
                        "status",
                        "evidence_refs",
                        "revision_round",
                    ):
                        if field_name in payload and payload[field_name] is not None:
                            updated_data[field_name] = payload[field_name]
                    hyp = Hypothesis.model_validate(updated_data)
                    self.hypotheses[hid] = hyp
                    if hyp.status == HypothesisStatus.SUPPORTED:
                        self.supported_hypothesis_id = hid
                if isinstance(payload.get("weights"), dict):
                    for wh_id, w_val in payload["weights"].items():
                        if wh_id in self.hypotheses:
                            self.hypotheses[wh_id].weight = float(w_val)
                if isinstance(payload.get("statuses"), dict):
                    for sh_id, st_val in payload["statuses"].items():
                        if sh_id in self.hypotheses:
                            self.hypotheses[sh_id].status = HypothesisStatus(st_val)
                            if self.hypotheses[sh_id].status == HypothesisStatus.SUPPORTED:
                                self.supported_hypothesis_id = sh_id

        elif etype == EventType.EXPERIMENTS_PLANNED:
            raw_exps = payload.get("experiments")
            if isinstance(raw_exps, list):
                for item in raw_exps:
                    exp = ExperimentPlan.model_validate(item)
                    self.experiments[exp.id] = exp
            elif isinstance(payload.get("experiment"), dict):
                exp = ExperimentPlan.model_validate(payload["experiment"])
                self.experiments[exp.id] = exp

        elif etype == EventType.EXPERIMENT_SELECTED:
            exp_obj: ExperimentPlan | None = None
            if isinstance(payload.get("experiment"), dict):
                exp_obj = ExperimentPlan.model_validate(payload["experiment"])
                if exp_obj.status == ExperimentStatus.CANDIDATE:
                    exp_obj.status = ExperimentStatus.SELECTED
                self.experiments[exp_obj.id] = exp_obj
                self.selected_experiment_id = exp_obj.id
            else:
                exp_id = payload.get("experiment_id") or payload.get("selected_id") or payload.get("id")
                if isinstance(exp_id, str):
                    self.selected_experiment_id = exp_id
                    if exp_id in self.experiments:
                        target_exp = self.experiments[exp_id]
                        if target_exp.status == ExperimentStatus.CANDIDATE:
                            target_exp.status = ExperimentStatus.SELECTED
                        for metric_key in (
                            "current_entropy",
                            "expected_remaining_entropy",
                            "expected_information_gain",
                            "selection_score",
                            "estimated_cost",
                        ):
                            if payload.get(metric_key) is not None:
                                setattr(target_exp, metric_key, float(payload[metric_key]))

            sel_exp = exp_obj or (
                self.experiments.get(self.selected_experiment_id) if self.selected_experiment_id else None
            )
            if sel_exp is not None:
                for hid in sel_exp.distinguishes_hypotheses:
                    if hid in self.hypotheses and self.hypotheses[hid].status == HypothesisStatus.UNTESTED:
                        self.hypotheses[hid].status = HypothesisStatus.INVESTIGATING

        elif etype == EventType.TOOL_CALLED:
            self.tool_call_count += 1
            exp_id = payload.get("experiment_id") or self.selected_experiment_id
            if isinstance(exp_id, str) and exp_id in self.experiments and self.current_phase == WorkflowPhase.EXECUTE:
                if self.experiments[exp_id].status in (ExperimentStatus.CANDIDATE, ExperimentStatus.SELECTED):
                    self.experiments[exp_id].status = ExperimentStatus.RUNNING

            tool_name = payload.get("tool_name")
            args = payload.get("arguments") or payload.get("validated_arguments") or {}
            if not isinstance(args, dict):
                args = {}
            cmd_line = _format_command_from_call(tool_name, args, payload)
            if cmd_line:
                inv_id = payload.get("invocation_id")
                if isinstance(inv_id, str) and inv_id:
                    self._logged_command_invocations.add(inv_id)
                self._append_terminal_lines([f"$ {cmd_line}"], added_lines)

        elif etype == EventType.TERMINAL_OUTPUT:
            inv_id = payload.get("invocation_id")
            if isinstance(inv_id, str) and inv_id:
                self._streamed_output_invocations.add(inv_id)
            if isinstance(payload.get("command"), str) and payload["command"].strip():
                cmd_header = f"$ {payload['command'].strip()}"
                if not self.terminal_lines or self.terminal_lines[-1] != cmd_header:
                    self._append_terminal_lines([cmd_header], added_lines)

            text_val: str | None = None
            for key in ("chunk", "output", "stdout", "stderr", "line", "text"):
                if isinstance(payload.get(key), str):
                    text_val = payload[key]
                    break
            if text_val is None and event.message:
                text_val = event.message
            if text_val:
                stream_name = str(payload.get("stream", "")).lower()
                prefix = "[stderr] " if stream_name == "stderr" else ""
                self._append_raw_output_block(text_val, added_lines, prefix=prefix)

        elif etype == EventType.TOOL_COMPLETED:
            tr_data = payload.get("tool_result") or payload.get("result") or payload
            if isinstance(tr_data, dict) and "invocation_id" in tr_data and "tool_name" in tr_data:
                tr = ToolResult.model_validate(tr_data)
                self.tool_results[tr.invocation_id] = tr
                if self.tool_call_count < len(self.tool_results):
                    self.tool_call_count = len(self.tool_results)

                was_logged_cmd = tr.invocation_id in self._logged_command_invocations
                is_cmd_tool = tr.tool_name in _COMMAND_TOOLS
                if is_cmd_tool and not was_logged_cmd:
                    cmd_str = _format_command_from_call(tr.tool_name, tr.validated_arguments, payload)
                    if cmd_str:
                        self._logged_command_invocations.add(tr.invocation_id)
                        self._append_terminal_lines([f"$ {cmd_str}"], added_lines)
                        was_logged_cmd = True

                if was_logged_cmd or is_cmd_tool:
                    if tr.invocation_id not in self._streamed_output_invocations:
                        if tr.stdout:
                            self._append_raw_output_block(tr.stdout, added_lines)
                        if tr.stderr:
                            self._append_raw_output_block(tr.stderr, added_lines, prefix="[stderr] ")
                    self._append_terminal_lines(
                        [f"[exit_status={tr.exit_status} | {tr.duration_seconds:.2f}s]"],
                        added_lines,
                    )

                if tr.tool_name == ToolName.INSPECT_GIT_DIFF and tr.stdout.strip():
                    if "diff --git" in tr.stdout or tr.stdout.lstrip().startswith("---"):
                        self.current_patch = tr.stdout
                elif tr.tool_name == ToolName.APPLY_PATCH:
                    diff_val = payload.get("git_diff") or payload.get("diff") or payload.get("patch")
                    if isinstance(diff_val, str) and diff_val.strip():
                        self.current_patch = diff_val
                    elif "diff --git" in tr.stdout or tr.stdout.lstrip().startswith("---"):
                        self.current_patch = tr.stdout
                elif tr.tool_name == ToolName.RESET_WORKSPACE and tr.succeeded:
                    self.current_patch = ""

        elif etype == EventType.EVIDENCE_RECORDED:
            ev_data = payload.get("evidence") or payload.get("evidence_record") or payload
            if isinstance(ev_data, dict) and "evidence_id" in ev_data:
                ev = EvidenceRecord.model_validate(ev_data)
                self.evidence_records[ev.evidence_id] = ev
                if ev.stage == WorkflowPhase.REPRODUCE and not self.reproduction_evidence_ref:
                    self.reproduction_evidence_ref = ev.evidence_id

                if ev.experiment_id and ev.experiment_id in self.experiments:
                    exp = self.experiments[ev.experiment_id]
                    if exp.status in (
                        ExperimentStatus.CANDIDATE,
                        ExperimentStatus.SELECTED,
                        ExperimentStatus.RUNNING,
                    ):
                        exp.status = (
                            ExperimentStatus.COMPLETED
                            if payload.get("failed") is not True
                            else ExperimentStatus.FAILED
                        )
                    if not exp.actual_outcome:
                        exp.actual_outcome = str(payload.get("actual_outcome") or ev.observed_outcome)
                    if not exp.evidence_ref:
                        exp.evidence_ref = ev.evidence_id
                    if "assertion_matched" in payload and payload["assertion_matched"] is not None:
                        exp.assertion_matched = bool(payload["assertion_matched"])

                for hid, _rel in ev.hypothesis_impacts.items():
                    if hid in self.hypotheses and ev.evidence_id not in self.hypotheses[hid].evidence_refs:
                        self.hypotheses[hid].evidence_refs.append(ev.evidence_id)

        elif etype == EventType.REPAIR_APPLIED:
            self.repair_applied_count += 1
            for patch_key in ("patch", "diff", "unified_diff", "final_patch", "git_diff"):
                val = payload.get(patch_key)
                if isinstance(val, str) and val.strip():
                    self.current_patch = val
                    break
            if isinstance(payload.get("tool_result"), dict):
                tr = ToolResult.model_validate(payload["tool_result"])
                self.tool_results[tr.invocation_id] = tr

        elif etype == EventType.VERIFICATION_RESULT:
            summaries_to_add: list[VerificationSummary] = []
            if isinstance(payload.get("verification"), dict):
                summaries_to_add.append(VerificationSummary.model_validate(payload["verification"]))
            elif isinstance(payload.get("summary"), dict):
                summaries_to_add.append(VerificationSummary.model_validate(payload["summary"]))
            else:
                if isinstance(payload.get("visible_verification"), dict):
                    summaries_to_add.append(VerificationSummary.model_validate(payload["visible_verification"]))
                if isinstance(payload.get("independent_verification"), dict):
                    summaries_to_add.append(VerificationSummary.model_validate(payload["independent_verification"]))
                if not summaries_to_add and "passed" in payload and "command" in payload and "exit_status" in payload:
                    summaries_to_add.append(VerificationSummary.model_validate(payload))

            known_artifact_refs = {tr.evidence_artifact_ref for tr in self.tool_results.values()}
            for vs in summaries_to_add:
                self.verification_results.append(vs)
                already_logged = bool(vs.artifact_ref and vs.artifact_ref in known_artifact_refs)
                cmd_line = f"$ {vs.command.strip()}" if vs.command.strip() else ""
                if cmd_line and not already_logged:
                    if cmd_line not in self.terminal_lines[-4:]:
                        self._append_terminal_lines([cmd_line], added_lines)
                        if vs.stdout:
                            self._append_raw_output_block(vs.stdout, added_lines)
                        if vs.stderr:
                            self._append_raw_output_block(vs.stderr, added_lines, prefix="[stderr] ")
                        self._append_terminal_lines(
                            [f"[exit_status={vs.exit_status} | {vs.duration_seconds:.2f}s]"],
                            added_lines,
                        )

        elif etype == EventType.PAUSED:
            self.is_paused = True

        elif etype == EventType.RESUMED:
            self.is_paused = False

        elif etype == EventType.RUN_COMPLETED:
            self.is_running = False
            self.is_paused = False
            if payload.get("final_status"):
                try:
                    self.final_status = FinalStatus(payload["final_status"])
                except ValueError:
                    pass
            if isinstance(payload.get("status_reason"), str):
                self.status_reason = payload["status_reason"]
            if isinstance(payload.get("final_patch"), str) and payload["final_patch"].strip():
                self.current_patch = payload["final_patch"]
            if isinstance(payload.get("root_cause_explanation"), str) and payload["root_cause_explanation"]:
                self.root_cause_explanation = payload["root_cause_explanation"]
            if isinstance(payload.get("supported_hypothesis_id"), str):
                self.supported_hypothesis_id = payload["supported_hypothesis_id"]
            for dur_key in ("elapsed_seconds", "total_duration_seconds"):
                if isinstance(payload.get(dur_key), (int, float)):
                    self.elapsed_seconds = max(self.elapsed_seconds, float(payload[dur_key]))
            if isinstance(payload.get("report"), dict):
                added_lines.extend(self.apply_report(InvestigationReport.model_validate(payload["report"])))

        elif etype == EventType.RUN_ERROR:
            self.is_running = False
            self.is_paused = False
            self.error_message = str(payload.get("error") or event.message)
            if payload.get("final_status"):
                try:
                    self.final_status = FinalStatus(payload["final_status"])
                except ValueError:
                    self.final_status = FinalStatus.INFRASTRUCTURE_ERROR
            elif self.final_status is None:
                self.final_status = FinalStatus.INFRASTRUCTURE_ERROR

        return added_lines

    def apply_report(self, report: InvestigationReport) -> list[str]:
        """Reconcile final InvestigationReport fields into state."""
        added_lines: list[str] = []
        if report.run_id:
            self.run_id = report.run_id
        if report.case_id:
            self.case_id = report.case_id
            if self.project_label == "Not configured":
                self.project_label = f"case:{report.case_id}"
        self.strategy = report.strategy
        self.provider_kind = report.provider_kind
        self.model_name = report.model_name
        self.is_scripted = bool(report.is_scripted_provider or report.provider_kind == ProviderKind.SCRIPTED)
        if report.bug_report:
            self.bug_report = report.bug_report
        if report.reproduction_command:
            self.reproduction_command = report.reproduction_command
        if report.started_at and not self.started_at:
            self.started_at = report.started_at
        if report.metrics.total_duration_seconds > 0:
            self.elapsed_seconds = max(self.elapsed_seconds, report.metrics.total_duration_seconds)
        else:
            dur = _parse_iso_seconds(report.started_at, report.completed_at)
            if dur is not None:
                self.elapsed_seconds = max(self.elapsed_seconds, dur)

        self.final_status = report.final_status
        self.current_phase = WorkflowPhase.REPORT
        self.is_running = False
        self.is_paused = False
        if report.status_reason:
            self.status_reason = report.status_reason
        if report.reproduction_evidence_ref:
            self.reproduction_evidence_ref = report.reproduction_evidence_ref
        if report.supported_hypothesis_id:
            self.supported_hypothesis_id = report.supported_hypothesis_id
        if report.root_cause_explanation:
            self.root_cause_explanation = report.root_cause_explanation

        for hyp in report.hypotheses:
            self.hypotheses[hyp.id] = hyp
            if hyp.status == HypothesisStatus.SUPPORTED and not self.supported_hypothesis_id:
                self.supported_hypothesis_id = hyp.id

        for exp in report.experiments:
            self.experiments[exp.id] = exp

        for ev in report.evidence_records:
            self.evidence_records[ev.evidence_id] = ev

        if report.final_patch:
            self.current_patch = report.final_patch

        existing_cmds = {(v.command, v.is_independent, v.exit_status) for v in self.verification_results}
        for vs in (report.visible_verification, report.independent_verification):
            if vs is not None:
                sig = (vs.command, vs.is_independent, vs.exit_status)
                if sig not in existing_cmds:
                    self.verification_results.append(vs)
                    existing_cmds.add(sig)

        if report.metrics.tool_calls > self.tool_call_count:
            self.tool_call_count = report.metrics.tool_calls

        return added_lines

    def hypothesis_counts(self) -> dict[HypothesisStatus, int]:
        """Count current hypotheses by status."""
        counts: dict[HypothesisStatus, int] = {status: 0 for status in HypothesisStatus}
        for hyp in self.hypotheses.values():
            counts[hyp.status] = counts.get(hyp.status, 0) + 1
        return counts

    def completed_experiment_count(self) -> int:
        """Return count of executed (completed or failed) experiments."""
        return sum(
            1
            for exp in self.experiments.values()
            if exp.status in (ExperimentStatus.COMPLETED, ExperimentStatus.FAILED)
        )

    def to_report(self) -> InvestigationReport:
        """Synthesize a valid InvestigationReport snapshot from current UI state."""
        now_iso = utc_now_iso()
        visible_ver: VerificationSummary | None = None
        indep_ver: VerificationSummary | None = None
        for vs in self.verification_results:
            if vs.is_independent:
                indep_ver = vs
            else:
                visible_ver = vs

        supported_hyp = (
            self.hypotheses.get(self.supported_hypothesis_id) if self.supported_hypothesis_id else None
        )
        suspected_files = list(supported_hyp.suspected_files) if supported_hyp else []
        suspected_funcs = list(supported_hyp.suspected_functions) if supported_hyp else []
        rc_refs = list(supported_hyp.evidence_refs) if supported_hyp else []

        return InvestigationReport(
            run_id=self.run_id or "tui_export",
            case_id=self.case_id or "custom_project",
            split=DatasetSplit.LOCAL,
            source_type=DatasetSourceType.USER_PROJECT,
            strategy=self.strategy,
            provider_kind=self.provider_kind,
            model_name=self.model_name,
            is_scripted_provider=self.is_scripted or self.provider_kind == ProviderKind.SCRIPTED,
            bug_report=self.bug_report or "Unspecified bug report",
            reproduction_command=self.reproduction_command or "pytest",
            started_at=self.started_at or now_iso,
            completed_at=now_iso,
            final_status=self.final_status or FinalStatus.INCONCLUSIVE,
            status_reason=self.status_reason or self.error_message or "",
            reproduction_evidence_ref=self.reproduction_evidence_ref,
            hypotheses=list(self.hypotheses.values()),
            experiments=list(self.experiments.values()),
            evidence_records=list(self.evidence_records.values()),
            supported_hypothesis_id=self.supported_hypothesis_id,
            root_cause_explanation=self.root_cause_explanation,
            root_cause_evidence_refs=rc_refs,
            suspected_root_cause_files=suspected_files,
            suspected_root_cause_functions=suspected_funcs,
            final_patch=self.current_patch,
            visible_verification=visible_ver,
            independent_verification=indep_ver,
            metrics=RunMetrics(
                experiments_executed=self.completed_experiment_count(),
                tool_calls=max(self.tool_call_count, len(self.tool_results)),
                source_code_edits=max(self.repair_applied_count, 1 if self.current_patch else 0),
                total_duration_seconds=self.elapsed_seconds,
            ),
        )
