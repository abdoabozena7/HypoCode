"""Command-line interface for HypoCode."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from rich.tree import Tree as RichTree

from hypocode import __version__
from hypocode.config import HypoCodeConfig
from hypocode.contracts import (
    DatasetSplit,
    FinalStatus,
    InvestigationEvent,
    InvestigationReport,
    ProviderKind,
    RunControl,
    StrategyName,
)
from hypocode.evaluation import BenchmarkRunner, DatasetRepository, prepare_all_datasets
from hypocode.providers import create_provider
from hypocode.runtime import (
    load_benchmark_summaries,
    load_replay_bundle,
    make_tui_artifact_loader,
    make_tui_run_launcher,
    run_local_project,
    run_prepared_case,
)
from hypocode.tui import HypoCodeApp


def _parse_strategies(raw: str) -> list[StrategyName]:
    cleaned = raw.strip().lower()
    if cleaned in ("all", "*"):
        return [StrategyName.CONVENTIONAL, StrategyName.HYPOTHESIS, StrategyName.HYPOCODE]
    parts = [p.strip() for p in cleaned.split(",") if p.strip()]
    if not parts:
        raise ValueError("At least one strategy must be specified.")
    return [StrategyName(p) for p in parts]


def _status_style(status: str) -> str:
    low = status.lower()
    if low in ("verified_fixed", "visible_tests_passed", "supported", "completed", "ready"):
        return "bold green"
    if low in ("contradicted", "failed", "failed_verification", "infrastructure_error"):
        return "bold red"
    if low in ("inconclusive", "blocked", "unreproducible", "cancelled"):
        return "bold yellow"
    if low in ("investigating", "running", "selected"):
        return "bold cyan"
    return "dim"


def _render_report_to_console(console: Console, report: InvestigationReport) -> None:
    mode_note = (
        "[bold yellow][SCRIPTED PROVIDER -- Deterministic Test/Smoke Mode][/bold yellow]\n"
        if report.is_scripted_provider
        else ""
    )
    status_style = _status_style(report.final_status.value)
    header = (
        f"{mode_note}"
        f"[bold]Run ID:[/bold] {escape(report.run_id)}\n"
        f"[bold]Case:[/bold] {escape(report.case_id)} ({report.split.value} / {report.source_type.value})\n"
        f"[bold]Strategy:[/bold] {report.strategy.value}\n"
        f"[bold]Provider / Model:[/bold] {report.provider_kind.value} / {escape(report.model_name)}\n"
        f"[bold]Final Status:[/bold] [{status_style}]{report.final_status.value.upper()}[/{status_style}]"
    )
    if report.status_reason:
        header += f"\n[bold]Reason:[/bold] {escape(report.status_reason)}"
    console.print(Panel(header, title="HypoCode Investigation Summary", border_style="blue"))

    if report.hypotheses:
        root = RichTree(f"[bold]Bug:[/bold] {escape(report.bug_report[:110])}")
        exps_by_hyp: dict[str, list] = {h.id: [] for h in report.hypotheses}
        for exp in report.experiments:
            for hid in exp.distinguishes_hypotheses:
                if hid in exps_by_hyp:
                    exps_by_hyp[hid].append(exp)
        for hyp in report.hypotheses:
            h_style = _status_style(hyp.status.value)
            h_node = root.add(
                f"[{h_style}]{escape(hyp.id)}[/{h_style}] (w={hyp.weight:.3f}): {escape(hyp.description)}"
            )
            for exp in exps_by_hyp.get(hyp.id, []):
                eig = f"{exp.expected_information_gain:.3f}" if exp.expected_information_gain is not None else "n/a"
                score = f"{exp.selection_score:.3f}" if exp.selection_score is not None else "n/a"
                e_node = h_node.add(
                    escape(
                        f"{exp.id}: {exp.title} [score={score}, EIG={eig}, cost={exp.estimated_cost:.2f}] -> {exp.status.value}"
                    )
                )
                if exp.actual_outcome:
                    e_node.add(escape(f"Evidence ({exp.evidence_ref or 'n/a'}): {exp.actual_outcome}"))
            h_node.add(f"Status: [{h_style}]{hyp.status.value.upper()}[/{h_style}]")

        if report.final_patch.strip():
            rep_node = root.add("[bold]Targeted repair[/bold]")
            rep_node.add("Patch applied and verified via Git diff")
            if report.visible_verification is not None:
                v_ok = "PASSED" if report.visible_verification.passed else "FAILED"
                rep_node.add(f"Visible tests: {v_ok} ({report.visible_verification.command})")
            if report.independent_verification is not None:
                i_ok = "PASSED" if report.independent_verification.passed else "FAILED"
                rep_node.add(f"Independent clean-room verification: {i_ok}")
        console.print(root)

    if report.root_cause_explanation:
        console.print(
            Panel(
                f"{report.root_cause_explanation}\n"
                f"Evidence refs: {', '.join(report.root_cause_evidence_refs) or 'none'}",
                title="Root-Cause Explanation",
                border_style="green" if report.final_status in (FinalStatus.VERIFIED_FIXED, FinalStatus.VISIBLE_TESTS_PASSED) else "yellow",
            )
        )

    if report.final_patch.strip():
        console.print(
            Panel(
                Syntax(report.final_patch.rstrip(), "diff", theme="monokai", word_wrap=True),
                title="Final Git Patch",
                border_style="cyan",
            )
        )

    m = report.metrics
    metrics_table = Table(title="Execution Metrics", show_header=True, header_style="bold")
    metrics_table.add_column("Experiments", justify="right")
    metrics_table.add_column("Tool Calls", justify="right")
    metrics_table.add_column("Model Calls", justify="right")
    metrics_table.add_column("Edits", justify="right")
    metrics_table.add_column("Duration (s)", justify="right")
    metrics_table.add_column("Tokens (In/Out)", justify="right")
    metrics_table.add_column("Artifacts Dir")
    tok_str = (
        f"{m.input_tokens}/{m.output_tokens}"
        if m.input_tokens is not None or m.output_tokens is not None
        else "null (unavailable)"
    )
    metrics_table.add_row(
        str(m.experiments_executed),
        str(m.tool_calls),
        str(m.model_calls),
        str(m.source_code_edits),
        f"{m.total_duration_seconds:.2f}",
        tok_str,
        report.artifacts_dir,
    )
    console.print(metrics_table)


def _cmd_tui(args: argparse.Namespace, config: HypoCodeConfig, _console: Console) -> int:
    dataset_repo = DatasetRepository(config.datasets_dir)
    cases = dataset_repo.list_cases()
    summaries = load_benchmark_summaries(config.artifacts_dir)
    initial_strategy = StrategyName(args.strategy) if args.strategy else StrategyName.HYPOCODE
    project_dir = Path(args.project).resolve() if args.project else None

    app = HypoCodeApp(
        config=config,
        available_cases=cases,
        initial_case_id=args.case,
        initial_project_dir=project_dir,
        initial_strategy=initial_strategy,
        run_launcher=make_tui_run_launcher(config),
        benchmark_summaries=summaries,
        artifact_loader=make_tui_artifact_loader(config.artifacts_dir),
    )
    app.run()
    return 0


def _cmd_datasets_prepare(args: argparse.Namespace, config: HypoCodeConfig, console: Console) -> int:
    summary = prepare_all_datasets(
        datasets_dir=config.datasets_dir,
        python_executable=sys.executable,
        include_real_world=not args.skip_real_world,
        verify_seeded_patches=True,
        timeout_seconds=args.timeout,
    )
    if args.json:
        console.print_json(json.dumps(summary))
    else:
        console.print(
            Panel(
                f"Seeded prepared: [bold green]{summary['seeded_prepared']}/{summary['seeded_total']}[/bold green]\n"
                f"Real-world BugsInPy prepared: [bold cyan]{summary['real_world_prepared']}/{summary['real_world_total']}[/bold cyan] "
                f"(blocked: {summary['real_world_blocked']})\n"
                f"Evaluator vault isolation clean: [bold green]{summary['vault_isolation_clean']}[/bold green]",
                title="Dataset Preparation Summary",
                border_style="green" if summary["vault_isolation_clean"] else "red",
            )
        )
    return 0 if summary["seeded_prepared"] == summary["seeded_total"] else 1


def _cmd_datasets_list(args: argparse.Namespace, config: HypoCodeConfig, console: Console) -> int:
    repo = DatasetRepository(config.datasets_dir)
    cases = repo.list_cases(split=args.split)
    if args.json:
        console.print_json(json.dumps([c.model_dump(mode="json") for c in cases]))
        return 0

    table = Table(title=f"HypoCode Datasets ({len(cases)} cases)", header_style="bold")
    table.add_column("Case ID", style="cyan", no_wrap=True)
    table.add_column("Split")
    table.add_column("Source")
    table.add_column("Category")
    table.add_column("Prepared")
    table.add_column("Title / Blocker")

    for c in cases:
        prep_label = "[green]READY[/green]" if c.is_prepared else "[yellow]BLOCKED[/yellow]"
        desc = c.title if c.is_prepared else f"{c.title} -- [dim]{c.blocker_reason}[/dim]"
        table.add_row(
            c.case_id,
            c.split.value,
            c.source_type.value,
            c.category,
            prep_label,
            desc,
        )
    console.print(table)
    return 0


def _cmd_run(args: argparse.Namespace, config: HypoCodeConfig, console: Console) -> int:
    if not args.case and not args.project:
        console.print("[bold red]Error:[/bold red] Specify either `--case CASE_ID` or `--project PATH`.")
        return 2

    strategy = StrategyName(args.strategy)
    run_control = RunControl(pause_between_actions=args.pause_between_actions)

    def _live_event(ev: InvestigationEvent) -> None:
        if args.quiet:
            return
        if ev.event_type.value in (
            "phase_changed",
            "bug_reproduced",
            "experiment_selected",
            "evidence_recorded",
            "repair_applied",
            "verification_result",
        ):
            console.print(f"[dim][{ev.phase.value}][/dim] {escape(ev.message)}")

    if args.case:
        report = run_prepared_case(
            case_id=args.case,
            config=config,
            strategy=strategy,
            run_control=run_control,
            on_event=_live_event,
        )
    else:
        if not args.bug_report or not args.test_cmd:
            console.print(
                "[bold red]Error:[/bold red] Local `--project` runs require `--bug-report` and `--test-cmd`."
            )
            return 2
        report = run_local_project(
            project_dir=Path(args.project),
            bug_report=args.bug_report,
            reproduction_command=args.test_cmd,
            visible_test_command=args.visible_test_cmd or args.test_cmd,
            config=config,
            strategy=strategy,
            run_control=run_control,
            on_event=_live_event,
        )

    if args.export_patch and report.final_patch:
        out_patch = Path(args.export_patch).resolve()
        out_patch.parent.mkdir(parents=True, exist_ok=True)
        out_patch.write_text(report.final_patch, encoding="utf-8")

    if args.export_report:
        out_rep = Path(args.export_report).resolve()
        out_rep.parent.mkdir(parents=True, exist_ok=True)
        out_rep.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")

    if args.json:
        console.print_json(report.model_dump_json())
    else:
        _render_report_to_console(console, report)

    if report.final_status in (FinalStatus.VERIFIED_FIXED, FinalStatus.VISIBLE_TESTS_PASSED):
        return 0
    return 1


def _cmd_benchmark(args: argparse.Namespace, config: HypoCodeConfig, console: Console) -> int:
    split = DatasetSplit(args.split)
    strategies = _parse_strategies(args.strategies)
    repo = DatasetRepository(config.datasets_dir)

    selected_cases = None
    if args.cases:
        wanted = [cid.strip() for cid in args.cases.split(",") if cid.strip()]
        selected_cases = [repo.get_case(cid) for cid in wanted]

    out_dir = Path(args.output_dir).resolve() if args.output_dir else None

    def _provider_factory(_strategy: StrategyName, _case, _repeat: int):
        return create_provider(config)

    runner = BenchmarkRunner(
        dataset_repo=repo,
        output_dir=out_dir,
        provider_factory=_provider_factory,
        strategies=strategies,
        repeats=args.repeats,
        budget=config.budget,
        isolation_mode=config.isolation_mode,
        python_executable=sys.executable,
        benchmark_id=args.benchmark_id,
    )
    summary, results = runner.run(cases=selected_cases, split=split)

    if args.json:
        console.print_json(summary.model_dump_json())
        return 0

    if summary.is_scripted_smoke_benchmark:
        console.print(
            Panel(
                "[bold yellow]SCRIPTED SMOKE BENCHMARK[/bold yellow]\n"
                "Executed with deterministic ScriptedProvider (`is_scripted_provider=True`). "
                "Validates end-to-end execution, workspace resets, and clean-room evaluation; "
                "not a live language-model capability claim.",
                border_style="yellow",
            )
        )

    table = Table(
        title=f"Benchmark {summary.benchmark_id} -- Split: {summary.split.value} (repeats={summary.repeats})",
        header_style="bold",
    )
    table.add_column("Strategy", style="cyan")
    table.add_column("Verified Repair", justify="right")
    table.add_column("Root-Cause Localized", justify="right")
    table.add_column("Mean Exps", justify="right")
    table.add_column("Mean Tools", justify="right")
    table.add_column("Mean Edits", justify="right")
    table.add_column("Blocked / Infra", justify="right")

    for sm in summary.strategy_metrics:
        vr = sm.verified_repair_rate
        vr_str = f"{(vr.rate or 0.0) * 100:.1f}% ({vr.numerator}/{vr.denominator})" if vr.denominator else "N/A (0/0)"
        loc = sm.root_cause_localization_rate
        loc_str = f"{(loc.rate or 0.0) * 100:.1f}% ({loc.numerator}/{loc.denominator})" if loc.denominator else "N/A (0/0)"
        table.add_row(
            sm.strategy.value,
            vr_str,
            loc_str,
            f"{sm.mean_experiments:.2f}" if sm.mean_experiments is not None else "null",
            f"{sm.mean_tool_calls:.2f}" if sm.mean_tool_calls is not None else "null",
            f"{sm.mean_source_code_edits:.2f}" if sm.mean_source_code_edits is not None else "null",
            f"{sm.blocked_runs} / {sm.infrastructure_failures}",
        )
    console.print(table)
    console.print(f"[bold]Benchmark artifacts written to:[/bold] {runner.output_dir}")
    for fname in ("results.json", "results.csv", "metrics.json", "comparison.md", "report.html"):
        console.print(f"  - {runner.output_dir / fname}")
    del results
    return 0


def _cmd_replay(args: argparse.Namespace, config: HypoCodeConfig, console: Console) -> int:
    run_dir, events, report = load_replay_bundle(args.run, config.artifacts_dir)

    if args.summary or args.json:
        payload = {
            "mode": "replay",
            "is_replay": True,
            "run_dir": str(run_dir),
            "event_count": len(events),
            "phases_visited": [ev.phase.value for ev in events if ev.event_type.value == "phase_changed"],
            "report": report.model_dump(mode="json") if report is not None else None,
        }
        if args.json:
            console.print_json(json.dumps(payload))
        else:
            console.print(
                Panel(
                    f"[bold yellow][REPLAY MODE][/bold yellow]\n"
                    f"Loaded [bold]{len(events)}[/bold] recorded events from `{run_dir}`",
                    border_style="yellow",
                )
            )
            if report is not None:
                _render_report_to_console(console, report)
        return 0

    dataset_repo = DatasetRepository(config.datasets_dir)
    app = HypoCodeApp(
        config=config,
        available_cases=dataset_repo.list_cases(),
        run_launcher=make_tui_run_launcher(config),
        replay_events=events,
        replay_report=report,
        benchmark_summaries=load_benchmark_summaries(config.artifacts_dir),
        artifact_loader=make_tui_artifact_loader(config.artifacts_dir),
    )
    app.run()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hypocode",
        description="HypoCode — Autonomous Hypothesis-Driven Scientific Debugging Agent",
    )
    parser.add_argument("--version", action="version", version=f"hypocode {__version__}")
    parser.add_argument("--config", type=Path, default=None, help="Optional path to hypocode.toml")
    parser.add_argument(
        "--provider",
        choices=[p.value for p in ProviderKind],
        default=None,
        help="Override model provider (scripted | ollama | openai_compatible)",
    )
    parser.add_argument("--model", type=str, default=None, help="Override model identifier")
    parser.add_argument("--artifacts-dir", type=Path, default=None, help="Override artifacts directory")

    sub = parser.add_subparsers(dest="command")

    # hypocode tui
    p_tui = sub.add_parser("tui", help="Launch interactive Textual terminal UI")
    p_tui.add_argument("--case", type=str, default=None, help="Pre-select a dataset case ID")
    p_tui.add_argument("--project", type=str, default=None, help="Pre-fill a local Python project directory")
    p_tui.add_argument(
        "--strategy",
        choices=[s.value for s in StrategyName],
        default=StrategyName.HYPOCODE.value,
        help="Initial debugging strategy",
    )

    # hypocode datasets {prepare,list}
    p_ds = sub.add_parser("datasets", help="Prepare and inspect debugging datasets")
    ds_sub = p_ds.add_subparsers(dest="datasets_cmd", required=True)

    p_ds_prep = ds_sub.add_parser("prepare", help="Validate seeded bugs and prepare BugsInPy cases")
    p_ds_prep.add_argument("--skip-real-world", action="store_true", help="Skip external GitHub BugsInPy checkout")
    p_ds_prep.add_argument("--timeout", type=float, default=90.0, help="Per-case command timeout (s)")
    p_ds_prep.add_argument("--json", action="store_true", help="Emit JSON output")

    p_ds_list = ds_sub.add_parser("list", help="List available development and held-out cases")
    p_ds_list.add_argument(
        "--split",
        choices=[DatasetSplit.DEVELOPMENT.value, DatasetSplit.HELDOUT.value],
        default=None,
        help="Filter by dataset split",
    )
    p_ds_list.add_argument("--json", action="store_true", help="Emit JSON output")

    # hypocode run
    p_run = sub.add_parser("run", help="Run a debugging investigation on a case or local project")
    p_run.add_argument("--case", type=str, default=None, help="Prepared benchmark case ID (e.g. cache-001)")
    p_run.add_argument("--project", type=str, default=None, help="Local Python project path")
    p_run.add_argument("--bug-report", type=str, default=None, help="Bug report for local project runs")
    p_run.add_argument("--test-cmd", type=str, default=None, help="Reproduction test command for local runs")
    p_run.add_argument("--visible-test-cmd", type=str, default=None, help="Full visible test suite command")
    p_run.add_argument(
        "--strategy",
        choices=[s.value for s in StrategyName],
        default=StrategyName.HYPOCODE.value,
        help="Debugging strategy (conventional | hypothesis | hypocode)",
    )
    p_run.add_argument("--pause-between-actions", action="store_true", help="Initialize RunControl in step/pause mode")
    p_run.add_argument("--export-patch", type=str, default=None, help="Write final Git patch to file path")
    p_run.add_argument("--export-report", type=str, default=None, help="Write JSON report to file path")
    p_run.add_argument("--quiet", action="store_true", help="Suppress live phase progress lines")
    p_run.add_argument("--json", action="store_true", help="Emit machine-readable InvestigationReport JSON")

    # hypocode benchmark
    p_bench = sub.add_parser("benchmark", help="Run multi-strategy evaluation benchmark")
    p_bench.add_argument(
        "--split",
        choices=[DatasetSplit.DEVELOPMENT.value, DatasetSplit.HELDOUT.value],
        default=DatasetSplit.DEVELOPMENT.value,
        help="Dataset split to evaluate",
    )
    p_bench.add_argument(
        "--strategies",
        type=str,
        default="all",
        help="Comma-separated strategies or 'all' (conventional,hypothesis,hypocode)",
    )
    p_bench.add_argument("--repeats", type=int, default=1, help="Repeated runs per case and strategy")
    p_bench.add_argument("--cases", type=str, default=None, help="Optional comma-separated subset of case IDs")
    p_bench.add_argument("--benchmark-id", type=str, default=None, help="Explicit benchmark run identifier")
    p_bench.add_argument("--output-dir", type=str, default=None, help="Custom benchmark output directory")
    p_bench.add_argument("--json", action="store_true", help="Emit BenchmarkSuiteSummary JSON")

    # hypocode replay
    p_rep = sub.add_parser("replay", help="Replay a previously recorded investigation run")
    p_rep.add_argument("--run", required=True, type=str, help="Run ID or path to recorded run directory")
    p_rep.add_argument(
        "--summary",
        action="store_true",
        help="Render replay summary in terminal instead of opening interactive TUI",
    )
    p_rep.add_argument("--json", action="store_true", help="Emit replay metadata and report JSON")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    console = Console()

    if not args.command:
        parser.print_help()
        return 0

    overrides: dict[str, object] = {}
    if args.provider:
        overrides["provider_kind"] = ProviderKind(args.provider)
    if args.model:
        overrides["model_name"] = args.model
    if args.artifacts_dir:
        overrides["artifacts_dir"] = Path(args.artifacts_dir).resolve()

    config = HypoCodeConfig.load(config_path=args.config, overrides=overrides)

    if args.command == "tui":
        return _cmd_tui(args, config, console)
    if args.command == "datasets":
        if args.datasets_cmd == "prepare":
            return _cmd_datasets_prepare(args, config, console)
        if args.datasets_cmd == "list":
            return _cmd_datasets_list(args, config, console)
    if args.command == "run":
        return _cmd_run(args, config, console)
    if args.command == "benchmark":
        return _cmd_benchmark(args, config, console)
    if args.command == "replay":
        return _cmd_replay(args, config, console)

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
