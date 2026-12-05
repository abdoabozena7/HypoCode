"""Multi-strategy benchmark runner with clean-room workspace resets and multi-format exporters."""

from __future__ import annotations

import csv
import hashlib
import inspect
import json
import platform
import subprocess
import uuid
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from hypocode.config import find_repo_root
from hypocode.contracts import (
    BenchmarkCaseResult,
    BenchmarkSuiteSummary,
    CaseManifest,
    DatasetSplit,
    EvaluatorSpec,
    FinalStatus,
    InvestigationBudget,
    InvestigationReport,
    IsolationMode,
    ModelProviderProtocol,
    ProviderKind,
    RateMetric,
    StrategyName,
    utc_now_iso,
)
from hypocode.evaluation.datasets import DatasetRepository
from hypocode.evaluation.html_report import generate_html_report
from hypocode.evaluation.metrics import build_case_result, build_suite_summary
from hypocode.evaluation.verifier import make_independent_verifier, verify_case_independently
from hypocode.strategies.runner import execute_strategy_run
from hypocode.tools.executor import WorkspaceToolExecutor
from hypocode.workspace.artifacts import ArtifactStore
from hypocode.workspace.manager import WorkspaceManager

CSV_COLUMNS: tuple[str, ...] = (
    "benchmark_id",
    "run_id",
    "case_id",
    "category",
    "split",
    "source_type",
    "strategy",
    "repeat_index",
    "provider_kind",
    "model_name",
    "is_scripted_provider",
    "final_status",
    "verified_fixed",
    "visible_tests_passed",
    "root_cause_localized",
    "localization_score",
    "experiments_executed",
    "tool_calls",
    "model_calls",
    "source_code_edits",
    "time_to_supported_root_cause_seconds",
    "total_duration_seconds",
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "estimated_cost_usd",
    "regression_failures",
    "is_inconclusive",
    "is_infrastructure_failure",
    "is_blocked",
    "report_path",
    "events_path",
    "notes",
)


def _fmt_md_rate(metric: RateMetric) -> str:
    if metric.rate is None or metric.denominator == 0:
        return f"N/A ({metric.numerator}/{metric.denominator})"
    return f"{metric.rate * 100.0:.1f}% ({metric.numerator}/{metric.denominator})"


def _fmt_md_num(val: float | int | None, suffix: str = "") -> str:
    if val is None:
        return "null"
    if isinstance(val, int):
        return f"{val}{suffix}"
    return f"{val:.2f}{suffix}"


def generate_comparison_markdown(
    summary: BenchmarkSuiteSummary,
    results: Sequence[BenchmarkCaseResult],
) -> str:
    """Render honest Markdown comparison summary for ``comparison.md``."""
    lines: list[str] = [
        f"# HypoCode Benchmark Comparison (`{summary.benchmark_id}`)",
        "",
    ]
    if summary.is_scripted_smoke_benchmark:
        lines.extend(
            [
                "> **WARNING — SCRIPTED SMOKE BENCHMARK (`is_scripted_smoke_benchmark=True`)**",
                "> Executed with deterministic `ScriptedProvider`. These figures verify runtime",
                "> state transitions, workspace resets, and clean-room evaluation infrastructure only;",
                "> they do **not** represent live frontier/local model empirical accuracy.",
                "",
            ]
        )

    lines.extend(
        [
            f"- **Split**: `{summary.split.value}`",
            f"- **Provider / Model**: `{summary.provider_kind.value}` / `{summary.model_name}`",
            f"- **Repeats per Case**: `{summary.repeats}`",
            f"- **Created At**: `{summary.created_at}`",
            f"- **Disclaimer**: {summary.engineering_split_disclaimer}",
            "",
            "## Strategy Aggregate Metrics",
            "",
            "| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |",
            "| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
    )

    for sm in summary.strategy_metrics:
        tok_str = f"{_fmt_md_num(sm.total_input_tokens)} / {_fmt_md_num(sm.total_output_tokens)}"
        lines.append(
            f"| `{sm.strategy.value}` | {sm.total_runs} | {sm.eligible_runs_denominator} | "
            f"{sm.blocked_runs} | {sm.infrastructure_failures} | "
            f"{_fmt_md_rate(sm.verified_repair_rate)} | "
            f"{_fmt_md_rate(sm.root_cause_localization_rate)} | "
            f"{_fmt_md_rate(sm.inconclusive_rate)} | "
            f"{_fmt_md_rate(sm.regression_failure_rate)} | "
            f"{_fmt_md_num(sm.mean_experiments)} | "
            f"{_fmt_md_num(sm.mean_tool_calls)} | "
            f"{_fmt_md_num(sm.mean_model_calls)} | "
            f"{_fmt_md_num(sm.mean_source_code_edits)} | "
            f"{_fmt_md_num(sm.mean_time_to_supported_root_cause_seconds, 's')} | "
            f"{_fmt_md_num(sm.mean_total_duration_seconds, 's')} | "
            f"{tok_str} |"
        )

    lines.extend(
        [
            "",
            "## Resource Efficiency & Sustainability Accounting (All Attempted Runs Included)",
            "",
            "| Strategy | Verified Fixes | Total Tokens (All Runs) | Tokens / Verified Fix | Total Time (All Runs) | Seconds / Verified Fix | Model Calls / Verified Fix | Wasted Edits (Unverified Runs) |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for sm in summary.strategy_metrics:
        lines.append(
            f"| `{sm.strategy.value}` | {sm.verified_repair_rate.numerator}/{sm.total_runs} | "
            f"{_fmt_md_num(sm.total_tokens_all_runs)} | "
            f"{_fmt_md_num(sm.tokens_per_verified_repair)} | "
            f"{_fmt_md_num(sm.total_duration_all_runs_seconds, 's')} | "
            f"{_fmt_md_num(sm.seconds_per_verified_repair, 's')} | "
            f"{_fmt_md_num(sm.model_calls_per_verified_repair)} | "
            f"{sm.wasted_source_edits_unverified} |"
        )

    lines.extend(
        [
            "",
            "## Per-Case Results",
            "",
            "| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |",
            "| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |",
        ]
    )
    for res in results:
        safe_notes = res.notes.replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| `{res.case_id}` | `{res.category}` | `{res.strategy.value}` | {res.repeat_index} | "
            f"`{res.final_status.value}` | `{res.verified_fixed}` | "
            f"`{res.root_cause_localized}` ({res.localization_score:.2f}) | "
            f"{res.experiments_executed} | {res.tool_calls} | {res.source_code_edits} | {safe_notes} |"
        )

    lines.append("")
    return "\n".join(lines)


def _invoke_case_callback(
    callback: Callable[..., InvestigationReport],
    context: dict[str, Any],
) -> InvestigationReport:
    """Dispatch ``run_single_case`` supporting flexible keyword or positional signatures."""
    sig = inspect.signature(callback)
    params = list(sig.parameters.values())

    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params):
        return callback(**context)

    if params and all(p.name in context for p in params):
        kwargs = {p.name: context[p.name] for p in params}
        return callback(**kwargs)

    positional_order = [
        context["case"],
        context["strategy"],
        context["workspace_path"],
        context["run_artifacts_dir"],
        context["repeat_index"],
    ]
    pos_params = [
        p
        for p in params
        if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    return callback(*positional_order[: len(pos_params)])


class BenchmarkRunner:
    """Executes multi-strategy debugging benchmarks with strict per-run workspace isolation."""

    def __init__(
        self,
        dataset_repo: DatasetRepository | None = None,
        output_dir: Path | str | None = None,
        provider: ModelProviderProtocol | None = None,
        provider_factory: Callable[[StrategyName, CaseManifest, int], ModelProviderProtocol] | None = None,
        strategies: Sequence[StrategyName | str] | None = None,
        repeats: int = 1,
        budget: InvestigationBudget | None = None,
        isolation_mode: IsolationMode = IsolationMode.SUBPROCESS_SANDBOX,
        python_executable: str | None = None,
        work_root: Path | str | None = None,
        benchmark_id: str | None = None,
        run_single_case: Callable[..., InvestigationReport] | None = None,
    ) -> None:
        if repeats < 1:
            raise ValueError("repeats must be >= 1")

        self.dataset_repo = dataset_repo or DatasetRepository()
        self.benchmark_id = benchmark_id or f"bench_{uuid.uuid4().hex[:10]}"
        repo_root = find_repo_root(self.dataset_repo.datasets_dir)
        self.output_dir = (
            Path(output_dir).resolve()
            if output_dir is not None
            else (repo_root / "artifacts" / "benchmarks" / self.benchmark_id).resolve()
        )
        self.provider = provider
        self.provider_factory = provider_factory
        self.strategies: list[StrategyName] = (
            [s if isinstance(s, StrategyName) else StrategyName(str(s)) for s in strategies]
            if strategies is not None
            else [StrategyName.CONVENTIONAL, StrategyName.HYPOTHESIS, StrategyName.HYPOCODE]
        )
        self.repeats = repeats
        self.budget = budget or InvestigationBudget()
        self.isolation_mode = isolation_mode
        self.python_executable = python_executable
        self.work_root = (
            Path(work_root).resolve()
            if work_root is not None
            else (repo_root / ".hypocode_tmp" / "benchmark_workspaces").resolve()
        )
        self._run_single_case = run_single_case

    def _resolve_provider(
        self,
        strategy: StrategyName,
        case: CaseManifest,
        repeat_index: int,
    ) -> ModelProviderProtocol | None:
        if self.provider_factory is not None:
            return self.provider_factory(strategy, case, repeat_index)
        return self.provider

    def _default_run_single_case(
        self,
        *,
        case: CaseManifest,
        strategy: StrategyName,
        tool_executor: WorkspaceToolExecutor,
        provider: ModelProviderProtocol | None,
        run_id: str,
        run_artifacts_dir: Path,
        budget: InvestigationBudget,
        independent_verifier: Callable[[str, Path], Any],
        **_extra: Any,
    ) -> InvestigationReport:
        if provider is None:
            raise ValueError(
                "BenchmarkRunner requires either a 'provider'/'provider_factory' or a custom 'run_single_case' callback."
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
            budget=budget,
            run_artifacts_dir=run_artifacts_dir,
            run_id=run_id,
            independent_verifier=independent_verifier,
        )

    def _load_optional_evaluator_spec(self, case: CaseManifest) -> EvaluatorSpec | None:
        try:
            return self.dataset_repo.load_evaluator_spec(case)
        except FileNotFoundError:
            return None

    def _build_provenance_manifest(
        self,
        *,
        split: DatasetSplit,
        case_ids: list[str],
        provider_kind: ProviderKind,
        model_name: str,
        is_scripted: bool,
    ) -> dict[str, Any]:
        src_root = (find_repo_root() / "src" / "hypocode").resolve()
        hasher = hashlib.sha256()
        if src_root.is_dir():
            for py_file in sorted(src_root.rglob("*.py")):
                rel = py_file.relative_to(src_root).as_posix()
                hasher.update(rel.encode("utf-8"))
                hasher.update(b"\0")
                hasher.update(py_file.read_bytes())
                hasher.update(b"\0")
        code_fp = hasher.hexdigest()[:16]

        git_head = "unknown"
        git_dirty = False
        try:
            repo_root = find_repo_root()
            head_proc = subprocess.run(
                ["git", "--no-pager", "rev-parse", "HEAD"],
                cwd=repo_root,
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if head_proc.returncode == 0:
                git_head = head_proc.stdout.strip()
            status_proc = subprocess.run(
                ["git", "--no-pager", "status", "--porcelain", "--", "src/"],
                cwd=repo_root,
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if status_proc.returncode == 0:
                git_dirty = bool(status_proc.stdout.strip())
        except Exception:
            pass

        return {
            "benchmark_id": self.benchmark_id,
            "recorded_at": utc_now_iso(),
            "code_fingerprint": code_fp,
            "git_head": git_head,
            "git_src_dirty": git_dirty,
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "split": split.value,
            "case_ids": case_ids,
            "strategies": [s.value for s in self.strategies],
            "repeats": self.repeats,
            "provider_kind": provider_kind.value,
            "model_name": model_name,
            "is_scripted_provider": is_scripted,
            "isolation_mode": self.isolation_mode.value,
            "budget": self.budget.model_dump(mode="json"),
        }

    def run(
        self,
        cases: Sequence[CaseManifest] | None = None,
        split: DatasetSplit | str = DatasetSplit.DEVELOPMENT,
        run_single_case: Callable[..., InvestigationReport] | None = None,
        resume_existing: bool = False,
    ) -> tuple[BenchmarkSuiteSummary, list[BenchmarkCaseResult]]:
        """Execute benchmark across all selected cases, strategies, and repeats and write all 5 artifacts."""
        resolved_split = split if isinstance(split, DatasetSplit) else DatasetSplit(str(split))
        target_cases = list(cases) if cases is not None else self.dataset_repo.load_split(resolved_split)
        if target_cases and cases is not None:
            resolved_split = target_cases[0].split

        runner_fn = run_single_case or self._run_single_case or self._default_run_single_case
        self.output_dir.mkdir(parents=True, exist_ok=True)
        runs_base_dir = self.output_dir / "runs"
        runs_base_dir.mkdir(parents=True, exist_ok=True)

        results: list[BenchmarkCaseResult] = []

        sample_prov = (
            self._resolve_provider(self.strategies[0], target_cases[0], 1)
            if (self.provider is None and self.strategies and target_cases)
            else self.provider
        )
        default_prov_kind = (
            sample_prov.provider_kind if sample_prov is not None else ProviderKind.SCRIPTED
        )
        default_model_name = (
            sample_prov.model_name if sample_prov is not None else "scripted-deterministic"
        )
        default_is_scripted = (
            sample_prov.is_scripted
            if sample_prov is not None
            else (default_prov_kind == ProviderKind.SCRIPTED)
        )

        provenance = self._build_provenance_manifest(
            split=resolved_split,
            case_ids=[c.case_id for c in target_cases],
            provider_kind=default_prov_kind,
            model_name=default_model_name,
            is_scripted=default_is_scripted,
        )
        provenance_file = self.output_dir / "provenance.json"
        if resume_existing and provenance_file.is_file():
            try:
                prev_prov = json.loads(provenance_file.read_text(encoding="utf-8"))
                for key in ("code_fingerprint", "provider_kind", "model_name", "budget"):
                    if prev_prov.get(key) != provenance.get(key):
                        raise ValueError(
                            f"Cannot --resume into '{self.output_dir}': provenance mismatch on "
                            f"'{key}' ({prev_prov.get(key)!r} != {provenance.get(key)!r}). "
                            "Use a fresh --benchmark-id to avoid mixing experimental conditions."
                        )
            except ValueError:
                raise
            except Exception:
                pass
        provenance_file.write_text(json.dumps(provenance, indent=2), encoding="utf-8")

        for case in target_cases:
            evaluator_spec = self._load_optional_evaluator_spec(case)
            repo_path = self.dataset_repo.get_repo_path(case)

            for strategy in self.strategies:
                for repeat_idx in range(1, self.repeats + 1):
                    run_id = f"{self.benchmark_id}_{case.case_id}_{strategy.value}_r{repeat_idx}"
                    run_artifacts_dir = (runs_base_dir / run_id).resolve()
                    run_artifacts_dir.mkdir(parents=True, exist_ok=True)

                    existing_report_file = run_artifacts_dir / "report.json"
                    if resume_existing and existing_report_file.is_file():
                        try:
                            cached_report = InvestigationReport.model_validate_json(
                                existing_report_file.read_text(encoding="utf-8")
                            )
                            events_file = run_artifacts_dir / "events.jsonl"
                            results.append(
                                build_case_result(
                                    benchmark_id=self.benchmark_id,
                                    case=case,
                                    strategy=strategy,
                                    repeat_index=repeat_idx,
                                    report=cached_report,
                                    evaluator_spec=evaluator_spec,
                                    report_path=str(existing_report_file),
                                    events_path=str(events_file) if events_file.is_file() else "",
                                )
                            )
                            continue
                        except Exception:
                            pass

                    active_provider = self._resolve_provider(strategy, case, repeat_idx)
                    prov_kind = (
                        active_provider.provider_kind
                        if active_provider is not None
                        else default_prov_kind
                    )
                    mod_name = (
                        active_provider.model_name
                        if active_provider is not None
                        else default_model_name
                    )
                    is_scripted = (
                        active_provider.is_scripted
                        if active_provider is not None
                        else default_is_scripted
                    )

                    if not case.is_prepared or not repo_path.is_dir():
                        blocker_msg = (
                            case.blocker_reason
                            or f"Repository directory not prepared at {repo_path}"
                        )
                        results.append(
                            BenchmarkCaseResult(
                                benchmark_id=self.benchmark_id,
                                run_id=run_id,
                                case_id=case.case_id,
                                category=case.category,
                                split=case.split,
                                source_type=case.source_type,
                                strategy=strategy,
                                repeat_index=repeat_idx,
                                provider_kind=prov_kind,
                                model_name=mod_name,
                                is_scripted_provider=is_scripted,
                                final_status=FinalStatus.BLOCKED,
                                verified_fixed=False,
                                visible_tests_passed=False,
                                root_cause_localized=False,
                                localization_score=0.0,
                                is_blocked=True,
                                notes=blocker_msg,
                            )
                        )
                        continue

                    ws_manager: WorkspaceManager | None = None
                    try:
                        ws_manager = WorkspaceManager(
                            source_dir=repo_path,
                            work_root=self.work_root,
                            run_id=run_id,
                        )
                        artifact_store = ArtifactStore(run_artifacts_dir)
                        raw_img = str(
                            case.external_metadata.get("docker_image", "hypocode-sandbox:py312")
                        )
                        docker_img = (
                            "hypocode-sandbox:py312"
                            if raw_img in ("python:3.8-slim", "python:3.11-slim")
                            else raw_img
                        )
                        tool_executor = WorkspaceToolExecutor(
                            workspace_manager=ws_manager,
                            artifact_store=artifact_store,
                            default_timeout_seconds=self.budget.command_timeout_seconds,
                            isolation_mode=self.isolation_mode,
                            block_network_in_subprocesses=True,
                            python_executable=self.python_executable,
                            docker_image=docker_img,
                        )
                        verifier_cb = make_independent_verifier(
                            case=case,
                            datasets_dir=self.dataset_repo.datasets_dir,
                            python_executable=self.python_executable,
                            timeout_seconds=max(self.budget.command_timeout_seconds, 60.0),
                            isolation_mode=self.isolation_mode,
                        )

                        call_context: dict[str, Any] = {
                            "case": case,
                            "strategy": strategy,
                            "repeat_index": repeat_idx,
                            "workspace_path": ws_manager.workspace_path,
                            "workspace_manager": ws_manager,
                            "tool_executor": tool_executor,
                            "provider": active_provider,
                            "run_id": run_id,
                            "run_artifacts_dir": run_artifacts_dir,
                            "budget": self.budget,
                            "independent_verifier": verifier_cb,
                        }

                        report = _invoke_case_callback(runner_fn, call_context)

                        # Ensure clean-room independent verification runs if a patch was produced
                        # by a custom callback that did not invoke verifier_cb directly.
                        if (
                            report.independent_verification is None
                            and evaluator_spec is not None
                            and report.final_patch.strip()
                            and report.final_status
                            not in (FinalStatus.BLOCKED, FinalStatus.INFRASTRUCTURE_ERROR)
                        ):
                            ind_summary = verify_case_independently(
                                case=case,
                                datasets_dir=self.dataset_repo.datasets_dir,
                                final_patch=report.final_patch,
                                python_executable=self.python_executable,
                                timeout_seconds=max(self.budget.command_timeout_seconds, 60.0),
                                run_artifacts_dir=run_artifacts_dir,
                                isolation_mode=self.isolation_mode,
                            )
                            new_status = (
                                FinalStatus.VERIFIED_FIXED
                                if ind_summary.passed
                                else FinalStatus.FAILED_VERIFICATION
                            )
                            report = report.model_copy(
                                update={
                                    "independent_verification": ind_summary,
                                    "final_status": new_status,
                                }
                            )

                        report_file = run_artifacts_dir / "report.json"
                        if not report_file.is_file():
                            report_file.write_text(
                                report.model_dump_json(indent=2), encoding="utf-8"
                            )
                        events_file = run_artifacts_dir / "events.jsonl"
                        events_path_str = (
                            report.events_jsonl_path
                            or (str(events_file) if events_file.is_file() else "")
                        )

                        case_result = build_case_result(
                            benchmark_id=self.benchmark_id,
                            case=case,
                            strategy=strategy,
                            repeat_index=repeat_idx,
                            report=report,
                            evaluator_spec=evaluator_spec,
                            report_path=str(report_file),
                            events_path=events_path_str,
                        )
                        results.append(case_result)
                    except Exception as exc:
                        err_msg = f"{type(exc).__name__}: {exc}"
                        results.append(
                            BenchmarkCaseResult(
                                benchmark_id=self.benchmark_id,
                                run_id=run_id,
                                case_id=case.case_id,
                                category=case.category,
                                split=case.split,
                                source_type=case.source_type,
                                strategy=strategy,
                                repeat_index=repeat_idx,
                                provider_kind=prov_kind,
                                model_name=mod_name,
                                is_scripted_provider=is_scripted,
                                final_status=FinalStatus.INFRASTRUCTURE_ERROR,
                                verified_fixed=False,
                                visible_tests_passed=False,
                                root_cause_localized=False,
                                localization_score=0.0,
                                is_infrastructure_failure=True,
                                notes=err_msg,
                            )
                        )
                    finally:
                        if ws_manager is not None:
                            ws_manager.cleanup()
                        if results:
                            interim_summary = build_suite_summary(
                                benchmark_id=self.benchmark_id,
                                split=resolved_split,
                                repeats=self.repeats,
                                provider_kind=results[0].provider_kind,
                                model_name=results[0].model_name,
                                results=results,
                                strategies=self.strategies,
                            )
                            self._write_outputs(interim_summary, results)

        observed_prov = results[0].provider_kind if results else default_prov_kind
        observed_model = results[0].model_name if results else default_model_name

        summary = build_suite_summary(
            benchmark_id=self.benchmark_id,
            split=resolved_split,
            repeats=self.repeats,
            provider_kind=observed_prov,
            model_name=observed_model,
            results=results,
            strategies=self.strategies,
        )
        self._write_outputs(summary, results)
        return summary, results

    def _write_outputs(
        self,
        summary: BenchmarkSuiteSummary,
        results: Sequence[BenchmarkCaseResult],
    ) -> None:
        self.output_dir.mkdir(parents=True, exist_ok=True)

        # 1. results.json
        results_json_path = self.output_dir / "results.json"
        results_payload = [r.model_dump(mode="json") for r in results]
        results_json_path.write_text(
            json.dumps(results_payload, indent=2) + "\n", encoding="utf-8"
        )

        # 2. results.csv
        results_csv_path = self.output_dir / "results.csv"
        with results_csv_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(CSV_COLUMNS))
            writer.writeheader()
            for item in results_payload:
                row = {
                    col: ("" if item.get(col) is None else item.get(col))
                    for col in CSV_COLUMNS
                }
                writer.writerow(row)

        # 3. metrics.json
        metrics_json_path = self.output_dir / "metrics.json"
        metrics_json_path.write_text(summary.model_dump_json(indent=2) + "\n", encoding="utf-8")

        # 4. comparison.md
        comparison_md_path = self.output_dir / "comparison.md"
        comparison_md_path.write_text(
            generate_comparison_markdown(summary, results), encoding="utf-8"
        )

        # 5. report.html
        generate_html_report(summary, results, output_path=self.output_dir / "report.html")
