"""Canonical data contracts, enumerations, runtime controls, and protocols for HypoCode."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Protocol, runtime_checkable

from pydantic import BaseModel, Field, model_validator


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


class WorkflowPhase(str, Enum):
    INITIALIZE = "INITIALIZE"
    REPRODUCE = "REPRODUCE"
    HYPOTHESIZE = "HYPOTHESIZE"
    PLAN_EXPERIMENTS = "PLAN_EXPERIMENTS"
    SELECT_EXPERIMENT = "SELECT_EXPERIMENT"
    EXECUTE = "EXECUTE"
    UPDATE_EVIDENCE = "UPDATE_EVIDENCE"
    DECIDE = "DECIDE"
    REPAIR = "REPAIR"
    VERIFY = "VERIFY"
    REPORT = "REPORT"


class HypothesisStatus(str, Enum):
    UNTESTED = "Untested"
    INVESTIGATING = "Investigating"
    SUPPORTED = "Supported"
    CONTRADICTED = "Contradicted"
    INCONCLUSIVE = "Inconclusive"


class ExperimentStatus(str, Enum):
    CANDIDATE = "Candidate"
    SELECTED = "Selected"
    RUNNING = "Running"
    COMPLETED = "Completed"
    FAILED = "Failed"
    SKIPPED = "Skipped"


class ExperimentValidity(str, Enum):
    UNEXECUTED = "unexecuted"
    EXECUTION_FAILED = "execution_failed"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    NON_DIAGNOSTIC = "non_diagnostic"
    VALID_EVIDENCE = "valid_evidence"


class EvidenceRelation(str, Enum):
    SUPPORTING = "supporting"
    CONTRADICTING = "contradicting"
    INCONCLUSIVE = "inconclusive"


class ObservableCheckKind(str, Enum):
    EXIT_ZERO = "exit_zero"
    EXIT_NONZERO = "exit_nonzero"
    STDOUT_CONTAINS = "stdout_contains"
    STDOUT_NOT_CONTAINS = "stdout_not_contains"
    STDERR_CONTAINS = "stderr_contains"
    STDOUT_REGEX = "stdout_regex"


class FinalStatus(str, Enum):
    VERIFIED_FIXED = "verified_fixed"
    VISIBLE_TESTS_PASSED = "visible_tests_passed"
    UNREPRODUCIBLE = "unreproducible"
    FAILED_VERIFICATION = "failed_verification"
    INCONCLUSIVE = "inconclusive"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"
    INFRASTRUCTURE_ERROR = "infrastructure_error"


class StrategyName(str, Enum):
    CONVENTIONAL = "conventional"
    HYPOTHESIS = "hypothesis"
    HYPOCODE = "hypocode"
    AGENTLESS = "agentless"
    ESCALATED = "escalated"


class ProviderKind(str, Enum):
    AUTO = "auto"
    OLLAMA = "ollama"
    OPENAI_COMPATIBLE = "openai_compatible"
    SCRIPTED = "scripted"


class DatasetSplit(str, Enum):
    DEVELOPMENT = "development"
    HELDOUT = "heldout"
    LOCAL = "local"


class DatasetSourceType(str, Enum):
    SEEDED = "seeded"
    REAL_WORLD = "real_world"
    USER_PROJECT = "user_project"


class IsolationMode(str, Enum):
    SUBPROCESS_SANDBOX = "subprocess_sandbox"
    DOCKER_NONE_NET = "docker_none_net"


class ToolName(str, Enum):
    LIST_FILES = "list_files"
    READ_FILE = "read_file"
    SEARCH_CODE = "search_code"
    APPLY_PATCH = "apply_patch"
    RUN_COMMAND = "run_command"
    RUN_TESTS = "run_tests"
    INSPECT_GIT_DIFF = "inspect_git_diff"
    CREATE_PROBE = "create_probe"
    RUN_PROBE = "run_probe"
    RESET_WORKSPACE = "reset_workspace"
    COLLECT_ENVIRONMENT_INFO = "collect_environment_info"


class EventType(str, Enum):
    RUN_STARTED = "run_started"
    PHASE_CHANGED = "phase_changed"
    BUG_REPRODUCED = "bug_reproduced"
    HYPOTHESES_GENERATED = "hypotheses_generated"
    HYPOTHESIS_UPDATED = "hypothesis_updated"
    EXPERIMENTS_PLANNED = "experiments_planned"
    EXPERIMENT_SELECTED = "experiment_selected"
    TOOL_CALLED = "tool_called"
    TERMINAL_OUTPUT = "terminal_output"
    TOOL_COMPLETED = "tool_completed"
    EVIDENCE_RECORDED = "evidence_recorded"
    REPAIR_APPLIED = "repair_applied"
    VERIFICATION_RESULT = "verification_result"
    PAUSED = "paused"
    RESUMED = "resumed"
    RUN_COMPLETED = "run_completed"
    RUN_ERROR = "run_error"


class PatchEdit(BaseModel):
    """Exact search-and-replace block within a single workspace file."""

    old_text: str
    new_text: str


class ToolResult(BaseModel):
    """Structured result returned by every HypoCode tool invocation."""

    invocation_id: str
    tool_name: ToolName
    validated_arguments: dict[str, Any] = Field(default_factory=dict)
    exit_status: int
    stdout: str = ""
    stderr: str = ""
    duration_seconds: float = Field(ge=0.0)
    affected_files: list[str] = Field(default_factory=list)
    error_info: str | None = None
    execution_trace: dict[str, Any] | None = None
    evidence_artifact_ref: str
    timestamp: str = Field(default_factory=utc_now_iso)

    @property
    def succeeded(self) -> bool:
        return self.exit_status == 0 and self.error_info is None


class RawEvidenceArtifact(BaseModel):
    """Complete, untruncated execution artifact persisted on disk separate from prompt context."""

    artifact_id: str
    invocation_id: str
    tool_name: ToolName
    validated_arguments: dict[str, Any] = Field(default_factory=dict)
    exit_status: int
    raw_stdout: str = ""
    raw_stderr: str = ""
    stdout_truncated_in_context: bool = False
    stderr_truncated_in_context: bool = False
    duration_seconds: float = Field(ge=0.0)
    affected_files: list[str] = Field(default_factory=list)
    git_diff_after: str | None = None
    error_info: str | None = None
    execution_trace: dict[str, Any] | None = None
    created_at: str = Field(default_factory=utc_now_iso)


class ObservableCheck(BaseModel):
    """Deterministic observable check evaluated against real ToolResult outputs."""

    kind: ObservableCheckKind = ObservableCheckKind.EXIT_ZERO
    value: str = ""
    case_sensitive: bool = True


class OutcomePrediction(BaseModel):
    """Approximate internal estimate of observable assertion match likelihood under a hypothesis."""

    pass_likelihood: float = Field(ge=0.0, le=1.0)
    expected_observation: str = ""


class Hypothesis(BaseModel):
    """A competing root-cause hypothesis tracked by the scientific reasoning engine."""

    id: str
    description: str
    suspected_files: list[str] = Field(default_factory=list)
    suspected_functions: list[str] = Field(default_factory=list)
    supporting_observations: list[str] = Field(default_factory=list)
    contradicting_observations: list[str] = Field(default_factory=list)
    initial_rank: int = Field(ge=1)
    weight: float = Field(default=0.25, ge=0.0, le=1.0)
    status: HypothesisStatus = HypothesisStatus.UNTESTED
    evidence_refs: list[str] = Field(default_factory=list)
    is_unknown_placeholder: bool = False
    revision_round: int = 0


class ExperimentPlan(BaseModel):
    """Controlled diagnostic experiment distinguishing competing hypotheses."""

    id: str
    title: str
    what_is_tested: str
    distinguishes_hypotheses: list[str] = Field(default_factory=list)
    predictions: dict[str, OutcomePrediction] = Field(default_factory=dict)
    tool_name: ToolName
    tool_arguments: dict[str, Any] = Field(default_factory=dict)
    probe_code: str | None = None
    probe_name: str | None = None
    estimated_cost: float = Field(default=1.0, gt=0.0)
    required_preconditions: list[str] = Field(default_factory=list)
    temporarily_modifies_code: bool = False
    observable_check: ObservableCheck = Field(default_factory=ObservableCheck)
    observable_assertion: str = "exit_status == 0"
    current_entropy: float | None = None
    expected_remaining_entropy: float | None = None
    expected_information_gain: float | None = None
    selection_score: float | None = None
    status: ExperimentStatus = ExperimentStatus.CANDIDATE
    validity: ExperimentValidity = ExperimentValidity.UNEXECUTED
    validity_reason: str = ""
    executed_workspace_files: list[str] = Field(default_factory=list)
    executed_workspace_functions: list[str] = Field(default_factory=list)
    actual_outcome: str | None = None
    assertion_matched: bool | None = None
    evidence_ref: str | None = None


class EvidenceRecord(BaseModel):
    """Recorded execution observation linked to a persisted raw artifact."""

    evidence_id: str
    experiment_id: str | None = None
    stage: WorkflowPhase
    summary: str
    artifact_ref: str
    invocation_id: str
    exit_status: int
    observed_outcome: str
    validity: ExperimentValidity = ExperimentValidity.VALID_EVIDENCE
    validity_reason: str = ""
    hypothesis_impacts: dict[str, EvidenceRelation] = Field(default_factory=dict)
    timestamp: str = Field(default_factory=utc_now_iso)


class TokenUsage(BaseModel):
    """Token usage reported by a provider; None indicates unavailable (never fabricated)."""

    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    estimated_cost_usd: float | None = None


class ModelResponse(BaseModel):
    """Response from a model provider."""

    content: str
    parsed_json: dict[str, Any] | list[Any] | None = None
    provider_kind: ProviderKind
    model_name: str
    is_scripted: bool = False
    usage: TokenUsage = Field(default_factory=TokenUsage)
    latency_seconds: float = Field(default=0.0, ge=0.0)

    @model_validator(mode="after")
    def _enforce_scripted_flag(self) -> "ModelResponse":
        if self.provider_kind == ProviderKind.SCRIPTED:
            self.is_scripted = True
        return self


class InvestigationBudget(BaseModel):
    """Bounded resource limits applied identically across strategies."""

    max_model_calls: int = Field(default=20, ge=1)
    max_tool_calls: int = Field(default=35, ge=1)
    max_experiments: int = Field(default=6, ge=0)
    max_repair_attempts: int = Field(default=2, ge=1)
    max_revision_rounds: int = Field(default=1, ge=0)
    max_wall_clock_seconds: float = Field(default=180.0, gt=0.0)
    max_total_tokens: int | None = None
    command_timeout_seconds: float = Field(default=30.0, gt=0.0)


class VerificationSummary(BaseModel):
    """Summary of visible or independent verification test execution."""

    passed: bool
    command: str
    exit_status: int
    stdout: str = ""
    stderr: str = ""
    duration_seconds: float = 0.0
    artifact_ref: str | None = None
    is_independent: bool = False
    regression_failures: int = 0
    notes: str | None = None


class RunMetrics(BaseModel):
    """Per-run empirical measurements."""

    experiments_executed: int = 0
    tool_calls: int = 0
    model_calls: int = 0
    source_code_edits: int = 0
    time_to_supported_root_cause_seconds: float | None = None
    total_duration_seconds: float = 0.0
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    estimated_cost_usd: float | None = None
    regression_failures: int = 0


class InvestigationEvent(BaseModel):
    """Single JSONL event emitted by the runtime engine and consumed by TUI / Replay."""

    event_id: str
    run_id: str
    sequence: int
    timestamp: str = Field(default_factory=utc_now_iso)
    phase: WorkflowPhase
    event_type: EventType
    is_replay: bool = False
    is_scripted_provider: bool = False
    message: str
    payload: dict[str, Any] = Field(default_factory=dict)


class InvestigationReport(BaseModel):
    """Complete machine-readable investigation report written at the end of every run."""

    run_id: str
    case_id: str
    split: DatasetSplit = DatasetSplit.LOCAL
    source_type: DatasetSourceType = DatasetSourceType.USER_PROJECT
    strategy: StrategyName
    provider_kind: ProviderKind
    model_name: str
    is_scripted_provider: bool
    bug_report: str
    reproduction_command: str
    started_at: str
    completed_at: str
    final_status: FinalStatus
    status_reason: str = ""
    reproduction_evidence_ref: str | None = None
    hypotheses: list[Hypothesis] = Field(default_factory=list)
    experiments: list[ExperimentPlan] = Field(default_factory=list)
    evidence_records: list[EvidenceRecord] = Field(default_factory=list)
    supported_hypothesis_id: str | None = None
    root_cause_explanation: str = ""
    root_cause_evidence_refs: list[str] = Field(default_factory=list)
    suspected_root_cause_files: list[str] = Field(default_factory=list)
    suspected_root_cause_functions: list[str] = Field(default_factory=list)
    final_patch: str = ""
    visible_verification: VerificationSummary | None = None
    independent_verification: VerificationSummary | None = None
    metrics: RunMetrics = Field(default_factory=RunMetrics)
    artifacts_dir: str = ""
    events_jsonl_path: str = ""

    @model_validator(mode="after")
    def _enforce_scripted_provider_consistency(self) -> "InvestigationReport":
        if self.provider_kind == ProviderKind.SCRIPTED:
            self.is_scripted_provider = True
        return self


class CaseManifest(BaseModel):
    """Public dataset case metadata (contains NO ground-truth answers or hidden tests)."""

    case_id: str
    title: str
    category: str
    split: DatasetSplit
    source_type: DatasetSourceType
    bug_report: str
    repo_relpath: str
    reproduction_command: str
    visible_test_command: str
    python_requirement: str = ">=3.11"
    requires_third_party_isolation: bool = False
    is_prepared: bool = True
    blocker_reason: str | None = None
    external_metadata: dict[str, Any] = Field(default_factory=dict)


class EvaluatorSpec(BaseModel):
    """Evaluator-only ground truth stored strictly inside datasets/.evaluator_vault/."""

    case_id: str
    known_root_cause: str
    root_cause_files: list[str] = Field(default_factory=list)
    root_cause_functions: list[str] = Field(default_factory=list)
    root_cause_keywords: list[str] = Field(default_factory=list)
    reference_patch_relpath: str
    independent_test_relpath: str
    independent_test_command: str


class BenchmarkCaseResult(BaseModel):
    """Single run outcome recorded during benchmark execution."""

    benchmark_id: str
    run_id: str
    case_id: str
    category: str
    split: DatasetSplit
    source_type: DatasetSourceType
    strategy: StrategyName
    repeat_index: int = 1
    provider_kind: ProviderKind
    model_name: str
    is_scripted_provider: bool
    final_status: FinalStatus
    verified_fixed: bool
    visible_tests_passed: bool
    root_cause_localized: bool
    localization_score: float = Field(default=0.0, ge=0.0, le=1.0)
    experiments_executed: int = 0
    tool_calls: int = 0
    model_calls: int = 0
    source_code_edits: int = 0
    time_to_supported_root_cause_seconds: float | None = None
    total_duration_seconds: float = 0.0
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    estimated_cost_usd: float | None = None
    regression_failures: int = 0
    is_inconclusive: bool = False
    is_infrastructure_failure: bool = False
    is_blocked: bool = False
    report_path: str = ""
    events_path: str = ""
    notes: str = ""


class RateMetric(BaseModel):
    """Rate metric with explicit numerator and denominator."""

    numerator: int
    denominator: int
    rate: float | None


class StrategyAggregateMetrics(BaseModel):
    """Aggregated evaluation metrics for one strategy across a benchmark split."""

    strategy: StrategyName
    provider_kind: ProviderKind
    model_name: str
    is_scripted_provider: bool
    total_runs: int
    eligible_runs_denominator: int
    blocked_runs: int
    infrastructure_failures: int
    verified_repair_rate: RateMetric
    root_cause_localization_rate: RateMetric
    inconclusive_rate: RateMetric
    regression_failure_rate: RateMetric
    mean_experiments: float | None = None
    mean_tool_calls: float | None = None
    mean_model_calls: float | None = None
    mean_source_code_edits: float | None = None
    mean_time_to_supported_root_cause_seconds: float | None = None
    mean_total_duration_seconds: float | None = None
    total_input_tokens: int | None = None
    total_output_tokens: int | None = None
    runs_with_token_usage: int = 0
    # Goal D: Total resource accounting across ALL attempted runs (including failed/inconclusive)
    total_tokens_all_runs: int | None = None
    total_duration_all_runs_seconds: float = 0.0
    total_model_calls_all_runs: int = 0
    total_source_edits_all_runs: int = 0
    wasted_source_edits_unverified: int = 0
    tokens_per_verified_repair: float | None = None
    seconds_per_verified_repair: float | None = None
    model_calls_per_verified_repair: float | None = None
    cost_usd_per_verified_repair: float | None = None


class BenchmarkSuiteSummary(BaseModel):
    """Top-level benchmark summary written to metrics.json."""

    benchmark_id: str
    created_at: str = Field(default_factory=utc_now_iso)
    split: DatasetSplit
    repeats: int
    provider_kind: ProviderKind
    model_name: str
    is_scripted_smoke_benchmark: bool
    engineering_split_disclaimer: str = (
        "Development/held-out is an engineering evaluation split and does not guarantee "
        "that a pretrained model never encountered public bugs during training."
    )
    strategy_metrics: list[StrategyAggregateMetrics] = Field(default_factory=list)


class RunControl:
    """Thread-safe controller supporting Start, Pause-between-actions, Step, Resume, and Cancel."""

    def __init__(self, pause_between_actions: bool = False) -> None:
        self._pause_between_actions = pause_between_actions
        self._resume_event = threading.Event()
        if not pause_between_actions:
            self._resume_event.set()
        self._cancel_event = threading.Event()
        self._step_once_lock = threading.Lock()
        self._step_credit = False

    @property
    def pause_between_actions(self) -> bool:
        return self._pause_between_actions

    def set_pause_between_actions(self, enabled: bool) -> None:
        self._pause_between_actions = enabled
        if enabled:
            self._resume_event.clear()
        else:
            self._resume_event.set()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    @property
    def is_paused(self) -> bool:
        return not self._resume_event.is_set() and not self._cancel_event.is_set()

    def pause(self) -> None:
        self._resume_event.clear()

    def resume(self) -> None:
        self._pause_between_actions = False
        self._resume_event.set()

    def step_once(self) -> None:
        with self._step_once_lock:
            self._step_credit = True
            self._resume_event.set()

    def cancel(self) -> None:
        self._cancel_event.set()
        self._resume_event.set()

    def checkpoint(
        self,
        on_paused: Callable[[], None] | None = None,
        on_resumed: Callable[[], None] | None = None,
        poll_interval: float = 0.05,
    ) -> bool:
        """Block if paused; return False if cancelled, True to continue."""
        if self._cancel_event.is_set():
            return False
        if self._pause_between_actions:
            with self._step_once_lock:
                if not self._step_credit:
                    self._resume_event.clear()
        if not self._resume_event.is_set():
            if on_paused is not None:
                on_paused()
            while not self._resume_event.wait(timeout=poll_interval):
                if self._cancel_event.is_set():
                    return False
            if self._cancel_event.is_set():
                return False
            with self._step_once_lock:
                if self._step_credit:
                    self._step_credit = False
                    if self._pause_between_actions:
                        self._resume_event.clear()
            if on_resumed is not None:
                on_resumed()
        return not self._cancel_event.is_set()


OutputChunkCallback = Callable[[str], None]
EventCallback = Callable[[InvestigationEvent], None]
IndependentVerifierCallback = Callable[[str, Path], VerificationSummary]


@runtime_checkable
class ToolExecutorProtocol(Protocol):
    """Protocol implemented by Worker A's WorkspaceToolExecutor."""

    @property
    def workspace_path(self) -> Path: ...

    @property
    def artifacts_dir(self) -> Path: ...

    def execute(
        self,
        tool_name: ToolName | str,
        arguments: dict[str, Any] | None = None,
        on_output_chunk: OutputChunkCallback | None = None,
    ) -> ToolResult: ...

    def get_artifact(self, artifact_ref: str) -> RawEvidenceArtifact: ...

    def cleanup_probes(self) -> list[str]: ...

    def snapshot_diff(self) -> str: ...


@runtime_checkable
class ModelProviderProtocol(Protocol):
    """Protocol implemented by Worker B's model providers."""

    @property
    def provider_kind(self) -> ProviderKind: ...

    @property
    def model_name(self) -> str: ...

    @property
    def is_scripted(self) -> bool: ...

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        task_tag: str,
        context_metadata: dict[str, Any] | None = None,
    ) -> ModelResponse: ...
