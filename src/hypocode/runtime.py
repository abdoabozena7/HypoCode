"""Integrated runtime coordinator wiring workspaces, tools, providers, strategies, evaluation, and TUI."""

from __future__ import annotations

import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from hypocode.config import HypoCodeConfig, find_repo_root
from hypocode.contracts import (
    BenchmarkSuiteSummary,
    CaseManifest,
    DatasetSourceType,
    DatasetSplit,
    EventCallback,
    FinalStatus,
    InvestigationEvent,
    InvestigationReport,
    ProviderKind,
    RawEvidenceArtifact,
    RunControl,
    RunMetrics,
    StrategyName,
    utc_now_iso,
)
from hypocode.engine.events import load_events_jsonl
from hypocode.evaluation import DatasetRepository, make_independent_verifier
from hypocode.providers import create_provider
from hypocode.strategies import execute_strategy_run
from hypocode.tui.state import TuiRunRequest
from hypocode.tools import WorkspaceToolExecutor
from hypocode.workspace import ArtifactStore, WorkspaceManager


def generate_run_id(prefix: str = "run", label: str = "") -> str:
    """Generate a sortable, collision-resistant run ID."""
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    short = uuid.uuid4().hex[:8]
    if label:
        safe_label = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in label)
        return f"{prefix}_{safe_label}_{ts}_{short}"
    return f"{prefix}_{ts}_{short}"


def run_prepared_case(
    *,
    case_id: str,
    config: HypoCodeConfig,
    strategy: StrategyName = StrategyName.HYPOCODE,
    run_id: str | None = None,
    run_control: RunControl | None = None,
    on_event: EventCallback | None = None,
    python_executable: str | None = None,
    keep_workspace: bool = False,
) -> InvestigationReport:
    """Execute a full isolated investigation on a prepared dataset case."""
    dataset_repo = DatasetRepository(config.datasets_dir)
    case = dataset_repo.get_case(case_id)
    resolved_run_id = run_id or generate_run_id("run", f"{case.case_id}_{strategy.value}")
    run_artifacts_dir = (config.artifacts_dir / "runs" / resolved_run_id).resolve()
    run_artifacts_dir.mkdir(parents=True, exist_ok=True)

    provider = create_provider(config)

    if not case.is_prepared or not dataset_repo.get_repo_path(case).is_dir():
        now = utc_now_iso()
        reason = case.blocker_reason or f"Case {case.case_id} repository is not prepared."
        blocked_report = InvestigationReport(
            run_id=resolved_run_id,
            case_id=case.case_id,
            split=case.split,
            source_type=case.source_type,
            strategy=strategy,
            provider_kind=provider.provider_kind,
            model_name=provider.model_name,
            is_scripted_provider=provider.is_scripted,
            bug_report=case.bug_report,
            reproduction_command=case.reproduction_command,
            started_at=now,
            completed_at=now,
            final_status=FinalStatus.BLOCKED,
            status_reason=reason,
            metrics=RunMetrics(),
            artifacts_dir=str(run_artifacts_dir),
            events_jsonl_path=str(run_artifacts_dir / "events.jsonl"),
        )
        (run_artifacts_dir / "report.json").write_text(
            blocked_report.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )
        return blocked_report

    repo_root = find_repo_root(config.datasets_dir)
    work_root = (repo_root / ".hypocode_tmp" / "run_workspaces").resolve()
    ws_manager = WorkspaceManager(
        source_dir=dataset_repo.get_repo_path(case),
        work_root=work_root,
        run_id=resolved_run_id,
    )
    try:
        artifact_store = ArtifactStore(run_artifacts_dir)
        raw_img = str(case.external_metadata.get("docker_image", "hypocode-sandbox:py312"))
        docker_img = (
            "hypocode-sandbox:py312"
            if raw_img in ("python:3.8-slim", "python:3.11-slim")
            else raw_img
        )
        tool_executor = WorkspaceToolExecutor(
            workspace_manager=ws_manager,
            artifact_store=artifact_store,
            default_timeout_seconds=config.budget.command_timeout_seconds,
            isolation_mode=config.isolation_mode,
            block_network_in_subprocesses=True,
            python_executable=python_executable or sys.executable,
            docker_image=docker_img,
        )
        verifier = make_independent_verifier(
            case=case,
            datasets_dir=dataset_repo.datasets_dir,
            python_executable=python_executable or sys.executable,
            timeout_seconds=max(config.budget.command_timeout_seconds, 60.0),
            isolation_mode=config.isolation_mode,
        )
        return execute_strategy_run(
            strategy=strategy,
            tool_executor=tool_executor,
            provider=provider,
            bug_report=case.bug_report,
            reproduction_command=case.reproduction_command,
            visible_test_command=case.visible_test_command,
            case_id=case.case_id,
            split=case.split,
            source_type=case.source_type,
            budget=config.budget,
            run_artifacts_dir=run_artifacts_dir,
            run_id=resolved_run_id,
            run_control=run_control,
            on_event=on_event,
            independent_verifier=verifier,
        )
    finally:
        if not keep_workspace:
            ws_manager.cleanup()


def run_local_project(
    *,
    project_dir: Path,
    bug_report: str,
    reproduction_command: str,
    visible_test_command: str | None = None,
    config: HypoCodeConfig,
    strategy: StrategyName = StrategyName.HYPOCODE,
    run_id: str | None = None,
    run_control: RunControl | None = None,
    on_event: EventCallback | None = None,
    python_executable: str | None = None,
    keep_workspace: bool = False,
) -> InvestigationReport:
    """Execute an isolated investigation on a local Python directory without modifying the original repo."""
    resolved_project = Path(project_dir).resolve()
    if not resolved_project.is_dir():
        raise FileNotFoundError(f"Local project directory does not exist: {resolved_project}")

    case_label = resolved_project.name or "local-project"
    resolved_run_id = run_id or generate_run_id("run", f"{case_label}_{strategy.value}")
    run_artifacts_dir = (config.artifacts_dir / "runs" / resolved_run_id).resolve()
    run_artifacts_dir.mkdir(parents=True, exist_ok=True)

    provider = create_provider(config)
    repo_root = find_repo_root()
    work_root = (repo_root / ".hypocode_tmp" / "run_workspaces").resolve()

    ws_manager = WorkspaceManager(
        source_dir=resolved_project,
        work_root=work_root,
        run_id=resolved_run_id,
    )
    try:
        artifact_store = ArtifactStore(run_artifacts_dir)
        tool_executor = WorkspaceToolExecutor(
            workspace_manager=ws_manager,
            artifact_store=artifact_store,
            default_timeout_seconds=config.budget.command_timeout_seconds,
            isolation_mode=config.isolation_mode,
            block_network_in_subprocesses=True,
            python_executable=python_executable or sys.executable,
        )
        # Note: independent_verifier is None for ordinary local projects so success is
        # honestly reported as VISIBLE_TESTS_PASSED rather than VERIFIED_FIXED.
        return execute_strategy_run(
            strategy=strategy,
            tool_executor=tool_executor,
            provider=provider,
            bug_report=bug_report,
            reproduction_command=reproduction_command,
            visible_test_command=visible_test_command or reproduction_command,
            case_id=case_label,
            split=DatasetSplit.LOCAL,
            source_type=DatasetSourceType.USER_PROJECT,
            budget=config.budget,
            run_artifacts_dir=run_artifacts_dir,
            run_id=resolved_run_id,
            run_control=run_control,
            on_event=on_event,
            independent_verifier=None,
        )
    finally:
        if not keep_workspace:
            ws_manager.cleanup()


def resolve_run_directory(run_ref: str, artifacts_dir: Path) -> Path:
    """Locate a run directory from a RUN_ID or path under runs/ or benchmarks/*/runs/."""
    candidate_path = Path(run_ref)
    if candidate_path.is_dir() and (candidate_path / "events.jsonl").is_file():
        return candidate_path.resolve()
    if candidate_path.is_file() and candidate_path.name == "events.jsonl":
        return candidate_path.parent.resolve()

    direct = artifacts_dir / "runs" / run_ref
    if direct.is_dir():
        return direct.resolve()

    benchmarks_dir = artifacts_dir / "benchmarks"
    if benchmarks_dir.is_dir():
        for bench_dir in sorted(benchmarks_dir.iterdir(), reverse=True):
            sub_run = bench_dir / "runs" / run_ref
            if sub_run.is_dir():
                return sub_run.resolve()

    # Prefix match fallback if user passed short RUN_ID prefix
    runs_root = artifacts_dir / "runs"
    if runs_root.is_dir():
        matches = [d for d in runs_root.iterdir() if d.is_dir() and d.name.startswith(run_ref)]
        if len(matches) == 1:
            return matches[0].resolve()

    raise FileNotFoundError(
        f"Could not find recorded investigation run '{run_ref}' under {artifacts_dir}."
    )


def load_replay_bundle(
    run_ref: str,
    artifacts_dir: Path,
) -> tuple[Path, list[InvestigationEvent], InvestigationReport | None]:
    """Load recorded JSONL events (marked is_replay=True) and optional report.json."""
    run_dir = resolve_run_directory(run_ref, artifacts_dir)
    events_path = run_dir / "events.jsonl"
    if not events_path.is_file():
        raise FileNotFoundError(f"Missing events.jsonl in {run_dir}")
    events = load_events_jsonl(events_path, as_replay=True)

    report: InvestigationReport | None = None
    report_path = run_dir / "report.json"
    if report_path.is_file():
        report = InvestigationReport.model_validate_json(report_path.read_text(encoding="utf-8"))
    return run_dir, events, report


def load_benchmark_summaries(artifacts_dir: Path) -> list[BenchmarkSuiteSummary]:
    """Load all recorded BenchmarkSuiteSummary (metrics.json) files under artifacts/benchmarks/."""
    benchmarks_dir = artifacts_dir / "benchmarks"
    if not benchmarks_dir.is_dir():
        return []
    summaries: list[BenchmarkSuiteSummary] = []
    for metrics_path in sorted(benchmarks_dir.glob("*/metrics.json"), reverse=True):
        try:
            summaries.append(
                BenchmarkSuiteSummary.model_validate_json(
                    metrics_path.read_text(encoding="utf-8")
                )
            )
        except Exception:
            continue
    return summaries


def make_tui_run_launcher(
    base_config: HypoCodeConfig,
) -> Callable[[TuiRunRequest, RunControl, EventCallback], InvestigationReport]:
    """Create the background callback invoked by HypoCodeApp when the user starts an investigation."""

    def _launch(
        request: TuiRunRequest,
        run_control: RunControl,
        on_event: EventCallback,
    ) -> InvestigationReport:
        run_cfg = base_config.model_copy(
            update={
                "provider_kind": request.provider_kind,
                "model_name": request.model_name,
            }
        )
        if request.case_id and not request.project_dir:
            return run_prepared_case(
                case_id=request.case_id,
                config=run_cfg,
                strategy=request.strategy,
                run_control=run_control,
                on_event=on_event,
            )
        if request.project_dir is not None:
            return run_local_project(
                project_dir=request.project_dir,
                bug_report=request.bug_report,
                reproduction_command=request.reproduction_command,
                visible_test_command=request.visible_test_command or request.reproduction_command,
                config=run_cfg,
                strategy=request.strategy,
                run_control=run_control,
                on_event=on_event,
            )
        raise ValueError("Either a prepared case_id or a local project_dir must be specified.")

    return _launch


def make_tui_artifact_loader(
    artifacts_dir: Path,
) -> Callable[[str, str], RawEvidenceArtifact | None]:
    """Create raw artifact lookup callback `(run_id, artifact_ref) -> RawEvidenceArtifact | None`."""

    def _load(run_id: str, artifact_ref: str) -> RawEvidenceArtifact | None:
        if not artifact_ref:
            return None
        direct = Path(artifact_ref)
        if direct.is_file():
            try:
                return RawEvidenceArtifact.model_validate_json(
                    direct.read_text(encoding="utf-8")
                )
            except Exception:
                return None

        if run_id:
            try:
                run_dir = resolve_run_directory(run_id, artifacts_dir)
                store = ArtifactStore(run_dir)
                return store.load(artifact_ref)
            except Exception:
                pass
        return None

    return _load
