"""Explicit 11-state scientific debugging controller shared by Strategies B and C."""

from __future__ import annotations

import json
import os
import re
import shlex
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Literal

from hypocode.contracts import (
    DatasetSourceType,
    DatasetSplit,
    EventCallback,
    EventType,
    EvidenceRecord,
    ExperimentPlan,
    ExperimentStatus,
    FinalStatus,
    Hypothesis,
    HypothesisStatus,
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
from hypocode.engine.events import EventRecorder
from hypocode.engine.evidence import evaluate_observable_check, update_hypotheses_with_evidence
from hypocode.engine.experiments import (
    mark_remaining_candidates_skipped,
    parse_candidate_experiments,
)
from hypocode.engine.hypotheses import (
    build_hypotheses_from_payload,
    find_supported_hypothesis,
    should_revise_hypotheses,
)
from hypocode.engine.information_gain import rank_experiments, score_experiment
from hypocode.providers.base import ProviderError

SelectionMode = Literal["information_gain", "llm"]

_LINE_NUMBER_PREFIX_RE = re.compile(r"^\s*(\d+)\s*(?:\||:|\t) ?(.*)$")
_DIFF_FILE_RE = re.compile(r"^(?:diff --git a/(.+?) b/(.+?)|\+\+\+ b/(.+?)|--- a/(.+?))$")
_PYTEST_FAILED_COUNT_RE = re.compile(r"(\d+)\s+failed\b", re.IGNORECASE)
_TRACEBACK_PATH_RE = re.compile(r'File "([^"]+\.py)"')


class _CancelledRunError(Exception):
    """Raised internally when RunControl signals cancellation."""


class _BudgetExhaustedError(Exception):
    """Raised internally when a bounded investigation budget is reached."""


class _BlockedEnvironmentError(Exception):
    """Raised internally when execution isolation or environment prerequisites are blocked."""


def split_command_argv(command: str) -> list[str]:
    """Parse a command string into an argument vector without shell expansion."""
    stripped = command.strip()
    if not stripped:
        return []
    if os.name == "nt":
        parts = shlex.split(stripped, posix=False)
        cleaned: list[str] = []
        for token in parts:
            if len(token) >= 2 and token[0] == token[-1] and token[0] in ("'", '"'):
                cleaned.append(token[1:-1])
            else:
                cleaned.append(token)
        return cleaned
    return shlex.split(stripped, posix=True)


def is_test_file_path(file_path: str) -> bool:
    """Return True if ``file_path`` refers to a Python test module, conftest, or test directory."""
    norm = file_path.strip().replace("\\", "/").lstrip("./")
    if not norm:
        return False
    p = PurePosixPath(norm)
    name = p.name
    lower_parts = {part.lower() for part in p.parts[:-1]}
    if lower_parts & {"tests", "test", "hidden_tests"}:
        return True
    return (
        (name.startswith("test_") and name.endswith(".py"))
        or name.endswith("_test.py")
        or name == "conftest.py"
    )


def extract_diff_paths(diff_text: str) -> list[str]:
    """Extract modified or deleted relative file paths from a unified git diff."""
    paths: set[str] = set()
    for line in diff_text.splitlines():
        m = _DIFF_FILE_RE.match(line.strip())
        if not m:
            continue
        for group in m.groups():
            if group and group != "/dev/null":
                paths.add(group.strip().replace("\\", "/").lstrip("./"))
    return sorted(paths)


def find_tampered_test_files(
    patch_payload: dict[str, Any] | None = None,
    affected_files: list[str] | None = None,
    diff_text: str = "",
) -> list[str]:
    """Identify any test files targeted or mutated by a proposed repair patch."""
    candidates: set[str] = set()
    if isinstance(patch_payload, dict):
        fp = patch_payload.get("file_path")
        if isinstance(fp, str) and fp.strip():
            candidates.add(fp.strip())
        patches = patch_payload.get("patches")
        if isinstance(patches, list):
            for item in patches:
                if isinstance(item, dict) and isinstance(item.get("file_path"), str):
                    candidates.add(item["file_path"].strip())
        udiff = patch_payload.get("unified_diff")
        if isinstance(udiff, str) and udiff.strip():
            candidates.update(extract_diff_paths(udiff))

    for af in affected_files or []:
        if isinstance(af, str) and af.strip():
            candidates.add(af.strip())

    if diff_text:
        candidates.update(extract_diff_paths(diff_text))

    return sorted(
        {
            p.replace("\\", "/").lstrip("./")
            for p in candidates
            if is_test_file_path(p)
        }
    )


def normalize_read_file_output(stdout: str) -> str:
    """Strip sequential line-number prefixes from ``read_file`` output when present."""
    if not stdout:
        return ""
    raw_lines = stdout.splitlines()
    non_empty_checked = 0
    expected_num: int | None = None
    stripped_lines: list[str] = []

    for line in raw_lines:
        if not line.strip():
            stripped_lines.append(line)
            if expected_num is not None:
                expected_num += 1
            continue
        m = _LINE_NUMBER_PREFIX_RE.match(line)
        if not m:
            return stdout
        num = int(m.group(1))
        if expected_num is not None and num != expected_num:
            return stdout
        expected_num = num + 1
        non_empty_checked += 1
        stripped_lines.append(m.group(2))

    if non_empty_checked == 0:
        return stdout
    trailing_newline = "\n" if stdout.endswith("\n") else ""
    return "\n".join(stripped_lines) + trailing_newline


def parse_list_files_output(stdout: str) -> list[str]:
    """Parse relative workspace file paths from ``list_files`` stdout."""
    text = (stdout or "").strip()
    if not text:
        return []
    if text.startswith("[") or text.startswith("{"):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return [
                    str(x).replace("\\", "/").lstrip("./")
                    for x in parsed
                    if isinstance(x, str) and not str(x).endswith("/")
                ]
            if isinstance(parsed, dict) and isinstance(parsed.get("files"), list):
                return [
                    str(x).replace("\\", "/").lstrip("./")
                    for x in parsed["files"]
                    if isinstance(x, str) and not str(x).endswith("/")
                ]
        except json.JSONDecodeError:
            pass

    files: list[str] = []
    for raw_line in text.splitlines():
        item = raw_line.strip().lstrip("-* ").strip()
        if not item or item.endswith("/") or item.startswith("#"):
            continue
        norm = item.replace("\\", "/").lstrip("./")
        if norm and (" " not in norm or norm.endswith(".py")):
            files.append(norm)
    return files


def count_regression_failures(output_text: str, exit_status: int) -> int:
    """Extract failure count from pytest/unittest output or default to 1 on non-zero exit."""
    if exit_status == 0:
        return 0
    m = _PYTEST_FAILED_COUNT_RE.search(output_text or "")
    if m:
        return max(1, int(m.group(1)))
    return 1


class InvestigationController:
    """11-state finite-state controller for scientific hypothesis-driven debugging."""

    def __init__(
        self,
        *,
        strategy: StrategyName,
        selection_mode: SelectionMode,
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
    ) -> None:
        self.strategy = strategy
        self.selection_mode: SelectionMode = selection_mode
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

        # Tracked investigation artifacts & state
        self._file_list: list[str] = []
        self._workspace_files: dict[str, str] = {}
        self._reproduction_output: str = ""
        self._reproduction_evidence_ref: str | None = None
        self._hypotheses: list[Hypothesis] = []
        self._experiments: list[ExperimentPlan] = []
        self._evidence_records: list[EvidenceRecord] = []
        self._selected_experiment_id: str | None = None
        self._last_experiment_result: ToolResult | None = None
        self._revision_round: int = 0
        self._repair_attempts: int = 0
        self._failed_patches: list[dict[str, Any]] = []
        self._last_verification_feedback: str = ""

        # Final outcomes & metrics
        self._final_status: FinalStatus = FinalStatus.INCONCLUSIVE
        self._status_reason: str = ""
        self._final_patch: str = ""
        self._root_cause_explanation: str = ""
        self._suspected_files: list[str] = []
        self._suspected_functions: list[str] = []
        self._visible_verification: VerificationSummary | None = None
        self._independent_verification: VerificationSummary | None = None

        self._experiments_executed: int = 0
        self._tool_calls: int = 0
        self._model_calls: int = 0
        self._source_code_edits: int = 0
        self._time_to_supported_seconds: float | None = None
        self._input_tokens: int | None = None
        self._output_tokens: int | None = None
        self._total_tokens: int | None = None
        self._estimated_cost_usd: float | None = None
        self._regression_failures: int = 0

    def run(self) -> InvestigationReport:
        """Execute the 11-state finite-state investigation loop until ``REPORT``."""
        self._started_at = datetime.now(timezone.utc).isoformat()
        self._start_perf = time.perf_counter()

        try:
            while self._phase != WorkflowPhase.REPORT:
                self._checkpoint()
                self._check_wall_and_token_budget()

                if self._phase == WorkflowPhase.INITIALIZE:
                    self._handle_initialize()
                elif self._phase == WorkflowPhase.REPRODUCE:
                    self._handle_reproduce()
                elif self._phase == WorkflowPhase.HYPOTHESIZE:
                    self._handle_hypothesize()
                elif self._phase == WorkflowPhase.PLAN_EXPERIMENTS:
                    self._handle_plan_experiments()
                elif self._phase == WorkflowPhase.SELECT_EXPERIMENT:
                    self._handle_select_experiment()
                elif self._phase == WorkflowPhase.EXECUTE:
                    self._handle_execute()
                elif self._phase == WorkflowPhase.UPDATE_EVIDENCE:
                    self._handle_update_evidence()
                elif self._phase == WorkflowPhase.DECIDE:
                    self._handle_decide()
                elif self._phase == WorkflowPhase.REPAIR:
                    self._handle_repair()
                elif self._phase == WorkflowPhase.VERIFY:
                    self._handle_verify()
                else:
                    self._transition(WorkflowPhase.REPORT)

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
            self._experiments = mark_remaining_candidates_skipped(self._experiments)
            if self._repair_attempts > 0 and self._visible_verification is not None and not self._visible_verification.passed:
                self._final_status = FinalStatus.FAILED_VERIFICATION
            elif self._repair_attempts > 0 and self._independent_verification is not None and not self._independent_verification.passed:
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

        return self._handle_report()

    # ------------------------------------------------------------------
    # FSM State Handlers
    # ------------------------------------------------------------------

    def _handle_initialize(self) -> None:
        self._recorder.emit(
            WorkflowPhase.INITIALIZE,
            EventType.RUN_STARTED,
            f"Starting {self.strategy.value} investigation for {self.case_id}.",
            {
                "strategy": self.strategy.value,
                "selection_mode": self.selection_mode,
                "case_id": self.case_id,
                "split": self.split.value,
                "provider_kind": self.provider.provider_kind.value,
                "model_name": self.provider.model_name,
                "is_scripted_provider": bool(self.provider.is_scripted),
                "bug_report": self.bug_report,
                "reproduction_command": self.reproduction_command,
            },
        )
        self._transition(WorkflowPhase.REPRODUCE)

    def _handle_reproduce(self) -> None:
        list_res = self._invoke_tool(
            ToolName.LIST_FILES,
            {"directory": ".", "pattern": "*", "max_depth": 4},
        )
        if list_res.error_info and list_res.error_info.lower().startswith("blocked"):
            raise _BlockedEnvironmentError(list_res.error_info)
        self._file_list = parse_list_files_output(list_res.stdout)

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
            summary=(
                f"Reproduction command exited with status {repro_res.exit_status}."
            ),
            artifact_ref=repro_res.evidence_artifact_ref,
            invocation_id=repro_res.invocation_id,
            exit_status=repro_res.exit_status,
            observed_outcome=(
                "reproduced_failure" if repro_res.exit_status != 0 else "unreproducible_zero_exit"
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
                else "Reproduction command succeeded (exit=0); bug is unreproducible."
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
            self._transition(WorkflowPhase.REPORT)
            return

        # Pre-read relevant source files when tool budget comfortably allows.
        self._preload_relevant_source_files()
        self._transition(WorkflowPhase.HYPOTHESIZE)

    def _handle_hypothesize(self) -> None:
        system_prompt = (
            "You are HypoCode's scientific root-cause hypothesis generator. "
            "Propose up to 3 competing, falsifiable root-cause hypotheses in JSON format: "
            '{"hypotheses": [{"id": "H1", "description": "...", '
            '"suspected_files": ["..."], "suspected_functions": ["..."]}]}.'
        )
        user_prompt = self._build_hypothesize_prompt()
        meta = self._build_context_metadata()

        resp = self._invoke_model(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            task_tag="generate_hypotheses",
            context_metadata=meta,
        )
        assert resp.parsed_json is not None

        self._hypotheses = build_hypotheses_from_payload(
            resp.parsed_json,
            existing_hypotheses=self._hypotheses if self._revision_round > 0 else None,
            revision_round=self._revision_round,
            max_concrete=3,
        )
        self._recorder.emit(
            WorkflowPhase.HYPOTHESIZE,
            EventType.HYPOTHESES_GENERATED,
            f"Formulated {len(self._hypotheses)} hypotheses (revision_round={self._revision_round}).",
            {
                "revision_round": self._revision_round,
                "hypotheses": [h.model_dump(mode="json") for h in self._hypotheses],
            },
        )
        self._transition(WorkflowPhase.PLAN_EXPERIMENTS)

    def _handle_plan_experiments(self) -> None:
        if not self._can_run_another_experiment() or self._model_calls >= self.budget.max_model_calls:
            self._transition(WorkflowPhase.DECIDE)
            return

        system_prompt = (
            "You are HypoCode's diagnostic experiment planner. "
            "Propose 2 to 3 concise, low-cost, falsifiable experiments in JSON format. "
            "Prefer Python probes (`tool_name: 'run_probe'` with non-empty executable Python string in `probe_code` "
            "that imports workspace modules and prints a clear marker string) or `search_code` / `read_file` / `run_tests`. "
            "Schema:\n"
            '{"experiments": [{"title": "...", "what_is_tested": "...", '
            '"distinguishes_hypotheses": ["H1", "H2"], '
            '"predictions": {"H1": {"pass_likelihood": 0.9, "expected_observation": "..."}, '
            '"H2": {"pass_likelihood": 0.1, "expected_observation": "..."}}, '
            '"tool_name": "run_probe", '
            '"tool_arguments": {}, '
            '"probe_code": "from pkg.mod import fn\\nprint(\'MATCH\' if ... else \'MISS\')", '
            '"estimated_cost": 0.4, '
            '"temporarily_modifies_code": false, '
            '"observable_check": {"kind": "stdout_contains", "value": "MATCH", "case_sensitive": true}, '
            '"observable_assertion": "Probe prints MATCH"}]}'
        )
        user_prompt = self._build_plan_experiments_prompt()
        meta = self._build_context_metadata()

        resp = self._invoke_model(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            task_tag="plan_experiments",
            context_metadata=meta,
        )
        assert resp.parsed_json is not None

        new_candidates = parse_candidate_experiments(
            resp.parsed_json,
            hypotheses=self._hypotheses,
            existing_experiments=self._experiments,
            max_candidates=5,
        )
        # Pre-populate EIG telemetry on candidates so UI/reports inspect scores cleanly.
        scored_new = [score_experiment(exp, self._hypotheses) for exp in new_candidates]
        self._experiments.extend(scored_new)

        self._recorder.emit(
            WorkflowPhase.PLAN_EXPERIMENTS,
            EventType.EXPERIMENTS_PLANNED,
            f"Planned {len(scored_new)} candidate experiments.",
            {
                "experiments": [e.model_dump(mode="json") for e in scored_new],
                "all_experiments": [e.model_dump(mode="json") for e in self._experiments],
            },
        )

        if not scored_new:
            self._transition(WorkflowPhase.DECIDE)
        else:
            self._transition(WorkflowPhase.SELECT_EXPERIMENT)

    def _handle_select_experiment(self) -> None:
        candidates = [e for e in self._experiments if e.status == ExperimentStatus.CANDIDATE]
        if not candidates or not self._can_run_another_experiment():
            self._transition(WorkflowPhase.DECIDE)
            return

        if self.selection_mode == "information_gain":
            ranked = rank_experiments(self._experiments, self._hypotheses)
            for scored in ranked:
                self._replace_experiment(scored)
            selected = ranked[0]
        else:
            # Strategy B: LLM selects which candidate experiment to run next.
            for cand in candidates:
                self._replace_experiment(score_experiment(cand, self._hypotheses))
            refreshed_candidates = [
                e for e in self._experiments if e.status == ExperimentStatus.CANDIDATE
            ]
            system_prompt = (
                "Select the single most helpful diagnostic experiment from the candidate list. "
                'Return JSON: {"selected_experiment_id": "E1", "rationale": "..."}.'
            )
            user_prompt = self._build_select_experiment_prompt(refreshed_candidates)
            meta = self._build_context_metadata()
            meta["candidate_experiments"] = [
                c.model_dump(mode="json") for c in refreshed_candidates
            ]
            resp = self._invoke_model(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                task_tag="select_experiment",
                context_metadata=meta,
            )
            chosen_id = ""
            if isinstance(resp.parsed_json, dict):
                chosen_id = str(
                    resp.parsed_json.get("selected_experiment_id")
                    or resp.parsed_json.get("experiment_id")
                    or resp.parsed_json.get("id")
                    or ""
                ).strip()
            selected = next(
                (c for c in refreshed_candidates if c.id == chosen_id),
                refreshed_candidates[0],
            )

        selected = selected.model_copy(update={"status": ExperimentStatus.SELECTED})
        self._replace_experiment(selected)
        self._selected_experiment_id = selected.id

        self._recorder.emit(
            WorkflowPhase.SELECT_EXPERIMENT,
            EventType.EXPERIMENT_SELECTED,
            (
                f"Selected experiment {selected.id} ({selected.title}) via {self.selection_mode} "
                f"[score={selected.selection_score or 0.0:.3f}, EIG={selected.expected_information_gain or 0.0:.3f}]."
            ),
            {
                "experiment": selected.model_dump(mode="json"),
                "selection_mode": self.selection_mode,
            },
        )
        self._transition(WorkflowPhase.EXECUTE)

    def _handle_execute(self) -> None:
        selected = self._get_selected_experiment()
        if selected is None:
            self._transition(WorkflowPhase.DECIDE)
            return

        running_exp = selected.model_copy(update={"status": ExperimentStatus.RUNNING})
        self._replace_experiment(running_exp)
        self._experiments_executed += 1

        needs_workspace_restore = bool(
            running_exp.temporarily_modifies_code
            or running_exp.tool_name == ToolName.APPLY_PATCH
        )

        try:
            if running_exp.probe_code:
                if self._tool_calls + 2 > self.budget.max_tool_calls:
                    raise _BudgetExhaustedError(
                        "Tool call budget insufficient to create and execute diagnostic probe."
                    )
                probe_name = (
                    running_exp.probe_name
                    or f"probe_{running_exp.id.lower()}"
                ).removesuffix(".py")
                create_res = self._invoke_tool(
                    ToolName.CREATE_PROBE,
                    {
                        "probe_name": probe_name,
                        "python_code": running_exp.probe_code,
                        "description": running_exp.title,
                    },
                )
                if create_res.succeeded:
                    run_args: dict[str, Any] = {"probe_name": probe_name}
                    if isinstance(running_exp.tool_arguments.get("args"), list):
                        run_args["args"] = running_exp.tool_arguments["args"]
                    if running_exp.tool_arguments.get("timeout_seconds") is not None:
                        run_args["timeout_seconds"] = running_exp.tool_arguments["timeout_seconds"]
                    else:
                        run_args["timeout_seconds"] = self.budget.command_timeout_seconds
                    exec_res = self._invoke_tool(ToolName.RUN_PROBE, run_args)
                else:
                    exec_res = create_res
            else:
                exec_res = self._invoke_tool(
                    running_exp.tool_name,
                    running_exp.tool_arguments,
                )
                if (
                    running_exp.tool_name == ToolName.READ_FILE
                    and exec_res.succeeded
                    and isinstance(running_exp.tool_arguments.get("file_path"), str)
                ):
                    rel = running_exp.tool_arguments["file_path"].replace("\\", "/").lstrip("./")
                    start_ln = int(running_exp.tool_arguments.get("start_line", 1) or 1)
                    if start_ln == 1 and running_exp.tool_arguments.get("end_line") is None:
                        self._workspace_files[rel] = normalize_read_file_output(exec_res.stdout)
                    elif rel not in self._workspace_files:
                        self._workspace_files[rel] = normalize_read_file_output(exec_res.stdout)
        finally:
            if needs_workspace_restore:
                # Immediately restore tracked source files so experiments never contaminate repairs.
                self.tool_executor.execute(
                    ToolName.RESET_WORKSPACE,
                    {"clean_probes": False},
                )

        self._last_experiment_result = exec_res
        self._transition(WorkflowPhase.UPDATE_EVIDENCE)

    def _handle_update_evidence(self) -> None:
        selected = self._get_selected_experiment()
        exec_res = self._last_experiment_result
        if selected is None or exec_res is None:
            self._transition(WorkflowPhase.DECIDE)
            return

        check_target = exec_res
        if exec_res.evidence_artifact_ref:
            try:
                raw_art = self.tool_executor.get_artifact(exec_res.evidence_artifact_ref)
                if raw_art is not None:
                    check_target = exec_res.model_copy(
                        update={"stdout": raw_art.raw_stdout, "stderr": raw_art.raw_stderr}
                    )
            except Exception:
                pass
        matched, outcome_label = evaluate_observable_check(selected.observable_check, check_target)
        ev_id = f"EV-{len(self._evidence_records) + 1:03d}"

        evidence_record = EvidenceRecord(
            evidence_id=ev_id,
            experiment_id=selected.id,
            stage=WorkflowPhase.UPDATE_EVIDENCE,
            summary=(
                f"Experiment {selected.id} ({selected.title}) -> {outcome_label} "
                f"(exit={exec_res.exit_status})"
            ),
            artifact_ref=exec_res.evidence_artifact_ref,
            invocation_id=exec_res.invocation_id,
            exit_status=exec_res.exit_status,
            observed_outcome=outcome_label,
        )

        self._hypotheses = update_hypotheses_with_evidence(
            self._hypotheses,
            selected,
            matched,
            evidence_record,
        )
        self._evidence_records.append(evidence_record)

        completed_exp = selected.model_copy(
            update={
                "status": ExperimentStatus.FAILED if matched is None else ExperimentStatus.COMPLETED,
                "assertion_matched": matched,
                "actual_outcome": f"{outcome_label} (exit={exec_res.exit_status})",
                "evidence_ref": ev_id,
            }
        )
        self._replace_experiment(completed_exp)
        self._selected_experiment_id = None
        self._last_experiment_result = None

        supported = find_supported_hypothesis(self._hypotheses)
        if supported is not None and self._time_to_supported_seconds is None:
            self._time_to_supported_seconds = round(time.perf_counter() - self._start_perf, 6)

        self._recorder.emit(
            WorkflowPhase.UPDATE_EVIDENCE,
            EventType.EVIDENCE_RECORDED,
            f"Recorded {ev_id} for {completed_exp.id}: {outcome_label} (matched={matched}).",
            {
                "evidence": evidence_record.model_dump(mode="json"),
                "assertion_matched": matched,
                "failed": matched is None,
                "actual_outcome": completed_exp.actual_outcome,
                "outcome_label": outcome_label,
                "experiment_id": completed_exp.id,
            },
        )
        self._recorder.emit(
            WorkflowPhase.UPDATE_EVIDENCE,
            EventType.HYPOTHESIS_UPDATED,
            (
                f"Updated hypothesis weights; supported={supported.id}."
                if supported is not None
                else "Updated hypothesis weights from deterministic evidence check."
            ),
            {
                "hypotheses": [h.model_dump(mode="json") for h in self._hypotheses],
                "supported_hypothesis_id": supported.id if supported else None,
            },
        )
        self._transition(WorkflowPhase.DECIDE)

    def _handle_decide(self) -> None:
        supported = find_supported_hypothesis(self._hypotheses)
        if supported is not None:
            if (
                self._repair_attempts < self.budget.max_repair_attempts
                and self._model_calls < self.budget.max_model_calls
                and self._tool_calls < self.budget.max_tool_calls
            ):
                self._experiments = mark_remaining_candidates_skipped(self._experiments)
                self._transition(WorkflowPhase.REPAIR)
                return
            self._experiments = mark_remaining_candidates_skipped(self._experiments)
            self._final_status = FinalStatus.INCONCLUSIVE
            self._status_reason = (
                f"Hypothesis {supported.id} supported, but insufficient budget remained for repair."
            )
            self._transition(WorkflowPhase.REPORT)
            return

        # Bounded hypothesis revision check (at most budget.max_revision_rounds, default 1).
        if should_revise_hypotheses(
            self._hypotheses,
            self._revision_round,
            self.budget.max_revision_rounds,
        ):
            if (
                self._can_run_another_experiment()
                and self._model_calls < self.budget.max_model_calls
            ):
                self._experiments = mark_remaining_candidates_skipped(self._experiments)
                self._revision_round += 1
                self._transition(WorkflowPhase.HYPOTHESIZE)
                return

        # If all concrete hypotheses are contradicted and no revision rounds remain, stop honestly.
        concrete_active = [
            h
            for h in self._hypotheses
            if not h.is_unknown_placeholder and h.status != HypothesisStatus.CONTRADICTED
        ]
        if not concrete_active:
            self._experiments = mark_remaining_candidates_skipped(self._experiments)
            self._final_status = FinalStatus.INCONCLUSIVE
            self._status_reason = (
                "All concrete root-cause hypotheses were contradicted and revision budget was exhausted."
            )
            self._transition(WorkflowPhase.REPORT)
            return

        # Continue experimenting if budget permits.
        if self._can_run_another_experiment():
            candidates = [e for e in self._experiments if e.status == ExperimentStatus.CANDIDATE]
            if self.selection_mode == "information_gain" and candidates:
                ranked = rank_experiments(self._experiments, self._hypotheses)
                if ranked and (ranked[0].expected_information_gain or 0.0) > 0.0:
                    self._transition(WorkflowPhase.SELECT_EXPERIMENT)
                    return
                if self._model_calls < self.budget.max_model_calls:
                    self._experiments = mark_remaining_candidates_skipped(self._experiments)
                    self._transition(WorkflowPhase.PLAN_EXPERIMENTS)
                    return
                if ranked:
                    self._transition(WorkflowPhase.SELECT_EXPERIMENT)
                    return
            elif self.selection_mode == "llm" and candidates:
                if self._model_calls < self.budget.max_model_calls:
                    self._transition(WorkflowPhase.SELECT_EXPERIMENT)
                    return

            if self._model_calls < self.budget.max_model_calls:
                self._transition(WorkflowPhase.PLAN_EXPERIMENTS)
                return

        # Investigation budget exhausted without a supported root-cause hypothesis.
        self._experiments = mark_remaining_candidates_skipped(self._experiments)
        self._final_status = FinalStatus.INCONCLUSIVE
        self._status_reason = (
            "Investigation budget exhausted without supporting a root-cause hypothesis."
        )
        self._transition(WorkflowPhase.REPORT)

    def _handle_repair(self) -> None:
        # Always purge diagnostic probes before preparing or applying any repair.
        self.tool_executor.cleanup_probes()

        if self._repair_attempts >= self.budget.max_repair_attempts:
            self._final_status = FinalStatus.FAILED_VERIFICATION
            self._status_reason = "Maximum repair attempts exhausted."
            self._transition(WorkflowPhase.REPORT)
            return

        if self._repair_attempts > 0:
            # Restore clean baseline before attempting an updated patch.
            self._invoke_tool(ToolName.RESET_WORKSPACE, {"clean_probes": True})
            self._final_patch = ""

        self._repair_attempts += 1
        supported = find_supported_hypothesis(self._hypotheses)
        if supported is not None:
            self._ensure_files_loaded(supported.suspected_files)

        system_prompt = (
            "You are HypoCode's minimal targeted repair generator. "
            "Based strictly on the supported root-cause hypothesis and observed file contents, "
            "produce a minimal patch that fixes the root cause WITHOUT modifying any test files. "
            'Return JSON: {"file_path": "path/to/module.py", "old_text": "...", "new_text": "...", '
            '"root_cause_explanation": "...", "suspected_files": ["..."], "suspected_functions": ["..."]}.'
        )
        user_prompt = self._build_repair_prompt(supported)
        meta = self._build_context_metadata()
        if supported is not None:
            meta["supported_hypothesis"] = supported.model_dump(mode="json")

        resp = self._invoke_model(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            task_tag="propose_repair",
            context_metadata=meta,
        )
        patch_payload = resp.parsed_json if isinstance(resp.parsed_json, dict) else {}

        self._update_root_cause_metadata(patch_payload, supported)

        # Pre-apply anti-test-tampering check.
        tampered_pre = find_tampered_test_files(patch_payload=patch_payload)
        if tampered_pre:
            self._record_failed_patch(
                patch_payload,
                f"Rejected patch targeting protected test file(s): {', '.join(tampered_pre)}",
            )
            self._retry_repair_or_fail(
                f"Repair attempt {self._repair_attempts} rejected for modifying test files: {', '.join(tampered_pre)}."
            )
            return

        apply_ok, affected_files, apply_err = self._apply_repair_payload(patch_payload)
        if not apply_ok:
            self._record_failed_patch(patch_payload, apply_err)
            self._retry_repair_or_fail(
                f"Repair attempt {self._repair_attempts} failed to apply cleanly: {apply_err}"
            )
            return

        diff_res = self._invoke_tool(ToolName.INSPECT_GIT_DIFF, {})
        diff_text = diff_res.stdout if diff_res.stdout.strip() else self.tool_executor.snapshot_diff()

        # Post-apply anti-test-tampering check against actual git diff & affected_files.
        tampered_post = find_tampered_test_files(
            patch_payload=patch_payload,
            affected_files=affected_files,
            diff_text=diff_text,
        )
        if tampered_post:
            self._invoke_tool(ToolName.RESET_WORKSPACE, {"clean_probes": True})
            self._final_patch = ""
            self._record_failed_patch(
                patch_payload,
                f"Post-patch diff modified test file(s): {', '.join(tampered_post)}",
            )
            self._retry_repair_or_fail(
                f"Repair attempt {self._repair_attempts} reverted because diff touched test files: {', '.join(tampered_post)}."
            )
            return

        if not diff_text.strip():
            self._record_failed_patch(patch_payload, "Resulting git diff was empty.")
            self._retry_repair_or_fail(
                f"Repair attempt {self._repair_attempts} produced an empty git diff."
            )
            return

        self._final_patch = diff_text
        self._recorder.emit(
            WorkflowPhase.REPAIR,
            EventType.REPAIR_APPLIED,
            f"Applied minimal repair patch (attempt {self._repair_attempts}).",
            {
                "attempt": self._repair_attempts,
                "affected_files": affected_files,
                "patch": diff_text,
            },
        )
        self._transition(WorkflowPhase.VERIFY)

    def _handle_verify(self) -> None:
        self.tool_executor.cleanup_probes()

        # 1. Verify reproduction command passes.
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
                f"Reproduction command still failed (exit={repro_ver.exit_status}):\n"
                f"{repro_ver.stdout}\n{repro_ver.stderr}"
            )
            self._retry_repair_or_fail("Reproduction command failed after applying repair patch.")
            return

        # 2. Verify full visible test command if distinct from reproduction_command.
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
                self._retry_repair_or_fail("Visible regression test suite failed after repair.")
                return
        else:
            self._visible_verification = repro_ver

        # Persist current final.patch prior to invoking independent clean-room verifier.
        (self.run_artifacts_dir / "final.patch").write_text(self._final_patch, encoding="utf-8")

        # 3. Independent clean-room verification (if provided) vs local project visible-only pass.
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
                self._transition(WorkflowPhase.REPORT)
                return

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
                "Independent regression verification failed on edge/regression cases; "
                "ensure the repair addresses the general root cause rather than overfitting."
            )
            self._retry_repair_or_fail("Independent clean-room verification failed.")
            return

        self._final_status = FinalStatus.VISIBLE_TESTS_PASSED
        self._status_reason = (
            "Reproduction and visible project tests passed (no independent verifier configured)."
        )
        self._transition(WorkflowPhase.REPORT)

    def _handle_report(self) -> InvestigationReport:
        self.tool_executor.cleanup_probes()
        completed_at = datetime.now(timezone.utc).isoformat()
        total_duration = max(0.0, time.perf_counter() - self._start_perf)

        patch_path = self.run_artifacts_dir / "final.patch"
        patch_path.write_text(self._final_patch, encoding="utf-8")

        supported = find_supported_hypothesis(self._hypotheses)
        if supported is not None:
            if not self._root_cause_explanation:
                self._root_cause_explanation = supported.description
            if not self._suspected_files:
                self._suspected_files = list(supported.suspected_files)
            if not self._suspected_functions:
                self._suspected_functions = list(supported.suspected_functions)
            root_cause_refs = list(supported.evidence_refs)
        else:
            root_cause_refs = []

        if self._reproduction_evidence_ref and self._reproduction_evidence_ref not in root_cause_refs and supported is not None:
            root_cause_refs.insert(0, self._reproduction_evidence_ref)

        metrics = RunMetrics(
            experiments_executed=self._experiments_executed,
            tool_calls=self._tool_calls,
            model_calls=self._model_calls,
            source_code_edits=self._source_code_edits,
            time_to_supported_root_cause_seconds=self._time_to_supported_seconds,
            total_duration_seconds=round(total_duration, 6),
            input_tokens=self._input_tokens,
            output_tokens=self._output_tokens,
            total_tokens=self._total_tokens,
            estimated_cost_usd=self._estimated_cost_usd,
            regression_failures=self._regression_failures,
        )

        report = InvestigationReport(
            run_id=self.run_id,
            case_id=self.case_id,
            split=self.split,
            source_type=self.source_type,
            strategy=self.strategy,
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
            hypotheses=self._hypotheses,
            experiments=self._experiments,
            evidence_records=self._evidence_records,
            supported_hypothesis_id=supported.id if supported else None,
            root_cause_explanation=self._root_cause_explanation,
            root_cause_evidence_refs=root_cause_refs,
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
                "supported_hypothesis_id": report.supported_hypothesis_id,
                "report": report.model_dump(mode="json"),
            },
        )

        report_path = self.run_artifacts_dir / "report.json"
        report_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        return report

    # ------------------------------------------------------------------
    # Internal Helpers
    # ------------------------------------------------------------------

    def _transition(self, next_phase: WorkflowPhase) -> None:
        if self._phase == next_phase:
            return
        prev = self._phase
        self._phase = next_phase
        self._recorder.emit(
            next_phase,
            EventType.PHASE_CHANGED,
            f"Transitioned {prev.value} -> {next_phase.value}.",
            {
                "from_phase": prev.value,
                "to_phase": next_phase.value,
                "phase": next_phase.value,
                "revision_round": self._revision_round,
            },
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
                f"Wall-clock budget of {self.budget.max_wall_clock_seconds}s exceeded ({elapsed:.2f}s)."
            )
        if (
            self.budget.max_total_tokens is not None
            and self._total_tokens is not None
            and self._total_tokens >= self.budget.max_total_tokens
        ):
            raise _BudgetExhaustedError(
                f"Token budget of {self.budget.max_total_tokens} tokens exhausted ({self._total_tokens})."
            )

    def _can_run_another_experiment(self) -> bool:
        if self._experiments_executed >= self.budget.max_experiments:
            return False
        if self._tool_calls >= self.budget.max_tool_calls:
            return False
        if (time.perf_counter() - self._start_perf) > self.budget.max_wall_clock_seconds:
            return False
        if (
            self.budget.max_total_tokens is not None
            and self._total_tokens is not None
            and self._total_tokens >= self.budget.max_total_tokens
        ):
            return False
        return True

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

        if not streamed_any and tool_name in (
            ToolName.RUN_COMMAND,
            ToolName.RUN_TESTS,
            ToolName.RUN_PROBE,
        ):
            combined_stream = "\n".join(x for x in (result.stdout, result.stderr) if x)
            if combined_stream:
                self._recorder.emit(
                    self._phase,
                    EventType.TERMINAL_OUTPUT,
                    combined_stream[:2000],
                    {
                        "chunk": combined_stream[:2000],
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

        self._model_calls += 1
        response = self.provider.complete_json(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            task_tag=task_tag,
            context_metadata=context_metadata,
        )

        if response.usage.input_tokens is not None:
            self._input_tokens = (self._input_tokens or 0) + response.usage.input_tokens
        if response.usage.output_tokens is not None:
            self._output_tokens = (self._output_tokens or 0) + response.usage.output_tokens
        if response.usage.total_tokens is not None:
            self._total_tokens = (self._total_tokens or 0) + response.usage.total_tokens
        elif (
            response.usage.input_tokens is not None
            and response.usage.output_tokens is not None
        ):
            self._total_tokens = (
                (self._total_tokens or 0)
                + response.usage.input_tokens
                + response.usage.output_tokens
            )
        if response.usage.estimated_cost_usd is not None:
            self._estimated_cost_usd = (
                (self._estimated_cost_usd or 0.0) + response.usage.estimated_cost_usd
            )

        if response.parsed_json is None:
            raise ProviderError(
                f"Provider returned None parsed_json for task_tag={task_tag!r}.",
                provider_kind=self.provider.provider_kind,
                raw_content=response.content,
            )
        return response

    def _preload_relevant_source_files(self) -> None:
        remaining_tools = self.budget.max_tool_calls - self._tool_calls
        if remaining_tools <= 6:
            return
        max_preload = min(6, max(0, (remaining_tools - 5) // 2))
        if max_preload <= 0:
            return

        py_sources = [p for p in self._file_list if p.endswith(".py") and not is_test_file_path(p)]
        if not py_sources:
            return

        prioritized: list[str] = []
        for tb_path in _TRACEBACK_PATH_RE.findall(self._reproduction_output):
            norm_tb = tb_path.replace("\\", "/")
            for known in py_sources:
                if (
                    norm_tb.endswith(known)
                    or PurePosixPath(norm_tb).name == PurePosixPath(known).name
                ) and known not in prioritized:
                    prioritized.append(known)

        for src in py_sources:
            if src not in prioritized:
                prioritized.append(src)

        for target in prioritized[:max_preload]:
            res = self._invoke_tool(ToolName.READ_FILE, {"file_path": target})
            if res.succeeded:
                self._workspace_files[target] = normalize_read_file_output(res.stdout)

    def _ensure_files_loaded(self, file_paths: list[str]) -> None:
        for raw_path in file_paths:
            norm = raw_path.replace("\\", "/").lstrip("./")
            if not norm or norm in self._workspace_files or is_test_file_path(norm):
                continue
            if self._tool_calls + 3 >= self.budget.max_tool_calls:
                break
            res = self._invoke_tool(ToolName.READ_FILE, {"file_path": norm})
            if res.succeeded:
                self._workspace_files[norm] = normalize_read_file_output(res.stdout)

    def _apply_repair_payload(
        self,
        patch_payload: dict[str, Any],
    ) -> tuple[bool, list[str], str]:
        patch_specs: list[dict[str, Any]] = []
        if isinstance(patch_payload.get("patches"), list):
            patch_specs = [p for p in patch_payload["patches"] if isinstance(p, dict)]
        else:
            patch_specs = [patch_payload]

        all_affected: list[str] = []
        for spec in patch_specs:
            args: dict[str, Any] = {}
            if isinstance(spec.get("unified_diff"), str) and spec["unified_diff"].strip():
                args["unified_diff"] = spec["unified_diff"]
                if isinstance(spec.get("file_path"), str) and spec["file_path"].strip():
                    args["file_path"] = spec["file_path"].strip()
            elif isinstance(spec.get("file_path"), str) and spec["file_path"].strip():
                args["file_path"] = spec["file_path"].strip()
                if isinstance(spec.get("edits"), list) and spec["edits"]:
                    edits_list = [
                        PatchEdit(
                            old_text=str(e.get("old_text", "")),
                            new_text=str(e.get("new_text", "")),
                        ).model_dump()
                        for e in spec["edits"]
                        if isinstance(e, dict) and str(e.get("old_text", "")) != ""
                    ]
                    if not edits_list:
                        return (False, all_affected, "Empty 'edits' list in repair proposal.")
                    args["edits"] = edits_list
                elif isinstance(spec.get("old_text"), str) and spec["old_text"] != "":
                    args["old_text"] = spec["old_text"]
                    args["new_text"] = str(spec.get("new_text", ""))
                else:
                    return (False, all_affected, "Repair proposal missing non-empty old_text/edits/unified_diff.")
            else:
                return (False, all_affected, "Repair proposal missing target file_path or unified_diff.")

            res = self._invoke_tool(ToolName.APPLY_PATCH, args)
            if not res.succeeded:
                err_msg = res.error_info or res.stderr or f"apply_patch exited with {res.exit_status}"
                return (False, all_affected, err_msg)
            self._source_code_edits += 1
            for af in res.affected_files:
                if af not in all_affected:
                    all_affected.append(af)

        return (True, all_affected, "")

    def _record_failed_patch(self, patch_payload: dict[str, Any], reason: str) -> None:
        entry = dict(patch_payload)
        entry["failure_reason"] = reason
        self._failed_patches.append(entry)
        self._last_verification_feedback = reason

    def _retry_repair_or_fail(self, failure_reason: str) -> None:
        if (
            self._repair_attempts < self.budget.max_repair_attempts
            and self._model_calls < self.budget.max_model_calls
            and self._tool_calls + 2 <= self.budget.max_tool_calls
        ):
            self._transition(WorkflowPhase.REPAIR)
        else:
            self._final_status = FinalStatus.FAILED_VERIFICATION
            self._status_reason = failure_reason
            self._transition(WorkflowPhase.REPORT)

    def _update_root_cause_metadata(
        self,
        patch_payload: dict[str, Any],
        supported: Hypothesis | None,
    ) -> None:
        expl = str(patch_payload.get("root_cause_explanation", "") or "").strip()
        if expl:
            self._root_cause_explanation = expl
        elif supported is not None and not self._root_cause_explanation:
            self._root_cause_explanation = supported.description

        raw_files = patch_payload.get("suspected_files")
        if isinstance(raw_files, list) and raw_files:
            self._suspected_files = [str(f).strip() for f in raw_files if str(f).strip()]
        elif isinstance(patch_payload.get("file_path"), str) and patch_payload["file_path"].strip():
            self._suspected_files = [patch_payload["file_path"].strip()]
        elif supported is not None and supported.suspected_files:
            self._suspected_files = list(supported.suspected_files)

        raw_funcs = patch_payload.get("suspected_functions")
        if isinstance(raw_funcs, list) and raw_funcs:
            self._suspected_functions = [str(fn).strip() for fn in raw_funcs if str(fn).strip()]
        elif supported is not None and supported.suspected_functions:
            self._suspected_functions = list(supported.suspected_functions)

    def _replace_experiment(self, updated_exp: ExperimentPlan) -> None:
        for idx, existing in enumerate(self._experiments):
            if existing.id == updated_exp.id:
                self._experiments[idx] = updated_exp
                return
        self._experiments.append(updated_exp)

    def _get_selected_experiment(self) -> ExperimentPlan | None:
        if self._selected_experiment_id is None:
            return None
        return next(
            (e for e in self._experiments if e.id == self._selected_experiment_id),
            None,
        )

    # ------------------------------------------------------------------
    # Prompt & Metadata Builders
    # ------------------------------------------------------------------

    def _build_context_metadata(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "strategy": self.strategy.value,
            "selection_mode": self.selection_mode,
            "revision_round": self._revision_round,
            "repair_attempts": self._repair_attempts,
            "bug_report": self.bug_report,
            "reproduction_command": self.reproduction_command,
            "reproduction_output": self._reproduction_output,
            "file_list": list(self._file_list),
            "workspace_files": dict(self._workspace_files),
            "existing_hypotheses": [h.model_dump(mode="json") for h in self._hypotheses],
            "hypotheses": [h.model_dump(mode="json") for h in self._hypotheses],
            "experiments": [e.model_dump(mode="json") for e in self._experiments],
            "evidence_records": [ev.model_dump(mode="json") for ev in self._evidence_records],
            "failed_patches": list(self._failed_patches),
            "last_verification_feedback": self._last_verification_feedback,
        }

    def _format_workspace_files_block(self, max_chars_per_file: int = 4000) -> str:
        if not self._workspace_files:
            return "(no source files read yet)"
        sections: list[str] = []
        for path, content in sorted(self._workspace_files.items()):
            snippet = content[:max_chars_per_file]
            sections.append(f"--- {path} ---\n{snippet}")
        return "\n\n".join(sections)

    def _build_hypothesize_prompt(self) -> str:
        prior_block = ""
        if self._hypotheses:
            prior_lines = [
                f"- {h.id} [{h.status.value}, w={h.weight:.2f}]: {h.description} "
                f"(contra={len(h.contradicting_observations)}, supp={len(h.supporting_observations)})"
                for h in self._hypotheses
            ]
            prior_block = "\nPrior Hypotheses (revise away from contradicted causes):\n" + "\n".join(prior_lines)

        return (
            f"Case ID: {self.case_id}\n"
            f"Revision Round: {self._revision_round}\n"
            f"Bug Report:\n{self.bug_report}\n\n"
            f"Reproduction Command: {self.reproduction_command}\n"
            f"Reproduction Output:\n{self._reproduction_output[:3000]}\n\n"
            f"Workspace Files: {', '.join(self._file_list[:40])}\n\n"
            f"Visible Source Contents:\n{self._format_workspace_files_block()}\n"
            f"{prior_block}"
        )

    def _build_plan_experiments_prompt(self) -> str:
        hyp_lines = [
            f"- {h.id} [{h.status.value}, weight={h.weight:.3f}]: {h.description} "
            f"(files={h.suspected_files}, funcs={h.suspected_functions})"
            for h in self._hypotheses
            if h.status != HypothesisStatus.CONTRADICTED
        ]
        ev_lines = [
            f"- {ev.evidence_id}: {ev.summary}"
            for ev in self._evidence_records[-8:]
        ]
        return (
            f"Bug Report:\n{self.bug_report}\n\n"
            f"Active Hypotheses:\n" + "\n".join(hyp_lines) + "\n\n"
            f"Recorded Evidence:\n" + ("\n".join(ev_lines) if ev_lines else "(none)") + "\n\n"
            f"Workspace Files: {', '.join(self._file_list[:40])}\n\n"
            f"Visible Source Contents:\n{self._format_workspace_files_block(max_chars_per_file=2500)}\n"
        )

    def _build_select_experiment_prompt(self, candidates: list[ExperimentPlan]) -> str:
        hyp_lines = [
            f"- {h.id} [{h.status.value}, weight={h.weight:.3f}]: {h.description}"
            for h in self._hypotheses
            if h.status != HypothesisStatus.CONTRADICTED
        ]
        cand_lines = [
            f"- {c.id}: {c.title} | tool={c.tool_name.value} | cost={c.estimated_cost} | tests={c.what_is_tested}"
            for c in candidates
        ]
        return (
            "Active Hypotheses:\n"
            + "\n".join(hyp_lines)
            + "\n\nCandidate Experiments:\n"
            + "\n".join(cand_lines)
        )

    def _build_repair_prompt(self, supported: Hypothesis | None) -> str:
        supp_desc = (
            f"{supported.id}: {supported.description} "
            f"(files={supported.suspected_files}, funcs={supported.suspected_functions})"
            if supported is not None
            else "Supported root cause from evidence"
        )
        feedback = (
            f"\nPrevious Repair Attempt Feedback:\n{self._last_verification_feedback}\n"
            if self._last_verification_feedback
            else ""
        )
        return (
            f"Bug Report:\n{self.bug_report}\n\n"
            f"Supported Root-Cause Hypothesis:\n{supp_desc}\n\n"
            f"Reproduction Failure:\n{self._reproduction_output[:2500]}\n"
            f"{feedback}\n"
            f"Exact Current Source Files:\n{self._format_workspace_files_block(max_chars_per_file=8000)}\n"
        )
