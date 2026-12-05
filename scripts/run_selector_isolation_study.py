"""Cycle 3 Goal 3: Controlled Snapshot-Forked Selector Isolation Study.

Captures a single live `(hypotheses, candidate_experiments)` snapshot per case so candidate
generation variance is eliminated, then forks 5 selection policies (`eig_cost`, `eig_only`,
`llm`, `cheapest_first`, `random`) under identical workspaces, budgets, and clean-room verifiers.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

from hypocode.config import HypoCodeConfig, find_repo_root
from hypocode.contracts import (
    ExperimentStatus,
    ExperimentValidity,
    FinalStatus,
    InvestigationBudget,
    StrategyName,
)
from hypocode.engine.controller import InvestigationController
from hypocode.evaluation.datasets import DatasetRepository
from hypocode.evaluation.metrics import evaluate_root_cause_localization
from hypocode.evaluation.verifier import make_independent_verifier
from hypocode.providers import create_provider
from hypocode.tools.executor import WorkspaceToolExecutor
from hypocode.workspace.artifacts import ArtifactStore
from hypocode.workspace.manager import WorkspaceManager


def wilson_95_ci(successes: int, total: int) -> tuple[float, float]:
    """Compute 95% Wilson score confidence interval for a binomial proportion."""
    if total <= 0:
        return (0.0, 0.0)
    z = 1.959963984540054
    phat = successes / total
    denom = 1.0 + (z * z) / total
    center = (phat + (z * z) / (2.0 * total)) / denom
    half = (
        z
        * math.sqrt((phat * (1.0 - phat) + (z * z) / (4.0 * total)) / total)
        / denom
    )
    return (max(0.0, round(center - half, 4)), min(1.0, round(center + half, 4)))


def capture_initial_snapshot(
    case_id: str,
    config: HypoCodeConfig,
    repo: DatasetRepository,
    snapshots_dir: Path,
    work_root: Path,
) -> dict[str, Any]:
    snap_file = snapshots_dir / f"{case_id}.json"
    if snap_file.is_file():
        return json.loads(snap_file.read_text(encoding="utf-8"))

    case = repo.get_case(case_id)
    repo_path = repo.get_repo_path(case)
    snap_run_dir = snapshots_dir / f"_capture_{case_id}"
    snap_run_dir.mkdir(parents=True, exist_ok=True)

    ws = WorkspaceManager(source_dir=repo_path, work_root=work_root, run_id=f"snap_{case_id}")
    try:
        store = ArtifactStore(snap_run_dir)
        executor = WorkspaceToolExecutor(
            workspace_manager=ws,
            artifact_store=store,
            default_timeout_seconds=config.budget.command_timeout_seconds,
            python_executable=sys.executable,
        )
        provider = create_provider(config)
        captured: dict[str, Any] = {}

        def _on_ev(ev: Any) -> None:
            if ev.event_type.value == "hypotheses_generated" and "hypotheses" not in captured:
                captured["hypotheses"] = ev.payload.get("hypotheses", [])
            elif ev.event_type.value == "experiments_planned" and "experiments" not in captured:
                raw_exps = ev.payload.get("experiments", [])
                # Reset statuses to Candidate for clean forking
                for item in raw_exps:
                    item["status"] = ExperimentStatus.CANDIDATE.value
                captured["experiments"] = raw_exps

        # Run with max_experiments=0 after planning? Use max_experiments=1 and cancel right after planning!
        from hypocode.contracts import RunControl

        rc = RunControl()

        def _hook(ev: Any) -> None:
            _on_ev(ev)
            if "hypotheses" in captured and "experiments" in captured:
                rc.cancel()

        ctrl = InvestigationController(
            strategy=StrategyName.HYPOCODE,
            selection_mode="information_gain",
            tool_executor=executor,
            provider=provider,
            bug_report=case.bug_report,
            reproduction_command=case.reproduction_command,
            visible_test_command=case.visible_test_command,
            case_id=case.case_id,
            split=case.split,
            source_type=case.source_type,
            budget=config.budget,
            run_artifacts_dir=snap_run_dir,
            run_id=f"snap_{case_id}",
            run_control=rc,
            on_event=_hook,
        )
        ctrl.run()
        if "hypotheses" not in captured or "experiments" not in captured:
            raise RuntimeError(f"Failed to capture initial snapshot for {case_id}")
        snap_file.write_text(json.dumps(captured, indent=2), encoding="utf-8")
        return captured
    finally:
        ws.cleanup()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run controlled snapshot-forked selector isolation study.")
    parser.add_argument("--cases", type=str, required=True, help="Comma-separated case IDs")
    parser.add_argument("--model", type=str, default="qwen2.5-coder:7b")
    parser.add_argument("--study-id", type=str, default="cycle3_selector_isolation")
    parser.add_argument("--random-seeds", type=int, default=2, help="Seeds for random selector")
    args = parser.parse_args(argv)

    root = find_repo_root()
    config = HypoCodeConfig.load(
        overrides={
            "provider_kind": "ollama",
            "model_name": args.model,
            "budget": InvestigationBudget(max_wall_clock_seconds=240.0),
        }
    )
    repo = DatasetRepository(config.datasets_dir)
    out_dir = root / "artifacts" / "benchmarks" / args.study_id
    snapshots_dir = out_dir / "snapshots"
    runs_dir = out_dir / "runs"
    work_root = root / ".hypocode_tmp" / "selector_study"
    snapshots_dir.mkdir(parents=True, exist_ok=True)
    runs_dir.mkdir(parents=True, exist_ok=True)

    case_ids = [c.strip() for c in args.cases.split(",") if c.strip()]
    selectors: list[tuple[str, str, int]] = [
        ("hypocode_eig_cost", "information_gain", 0),
        ("eig_only_no_cost", "eig_only", 0),
        ("llm_selector", "llm", 0),
        ("cheapest_first", "cheapest_first", 0),
    ]
    for seed_idx in range(1, args.random_seeds + 1):
        selectors.append((f"random_s{seed_idx}", "random", 100 + seed_idx))

    records: list[dict[str, Any]] = []
    for cid in case_ids:
        print(f"[Snapshot] Capturing/loading frozen candidate snapshot for {cid}...", flush=True)
        snapshot = capture_initial_snapshot(cid, config, repo, snapshots_dir, work_root)
        case = repo.get_case(cid)
        eval_spec = repo.load_evaluator_spec(case)
        repo_path = repo.get_repo_path(case)

        for sel_label, sel_mode, rseed in selectors:
            run_id = f"{args.study_id}_{cid}_{sel_label}"
            run_art_dir = runs_dir / run_id
            rep_file = run_art_dir / "report.json"
            if rep_file.is_file():
                from hypocode.contracts import InvestigationReport

                report = InvestigationReport.model_validate_json(rep_file.read_text(encoding="utf-8"))
            else:
                run_art_dir.mkdir(parents=True, exist_ok=True)
                ws = WorkspaceManager(source_dir=repo_path, work_root=work_root, run_id=run_id)
                try:
                    store = ArtifactStore(run_art_dir)
                    executor = WorkspaceToolExecutor(
                        workspace_manager=ws,
                        artifact_store=store,
                        default_timeout_seconds=config.budget.command_timeout_seconds,
                        python_executable=sys.executable,
                    )
                    verifier = make_independent_verifier(
                        case=case,
                        datasets_dir=repo.datasets_dir,
                        python_executable=sys.executable,
                        timeout_seconds=60.0,
                    )
                    provider = create_provider(config)
                    ctrl = InvestigationController(
                        strategy=StrategyName.HYPOTHESIS if sel_mode == "llm" else StrategyName.HYPOCODE,
                        selection_mode=sel_mode,  # type: ignore[arg-type]
                        tool_executor=executor,
                        provider=provider,
                        bug_report=case.bug_report,
                        reproduction_command=case.reproduction_command,
                        visible_test_command=case.visible_test_command,
                        case_id=case.case_id,
                        split=case.split,
                        source_type=case.source_type,
                        budget=config.budget,
                        run_artifacts_dir=run_art_dir,
                        run_id=run_id,
                        independent_verifier=verifier,
                        initial_snapshot=json.loads(json.dumps(snapshot)),
                        random_seed=rseed,
                    )
                    report = ctrl.run()
                finally:
                    ws.cleanup()

            executed_exps = [
                e for e in report.experiments if e.status in (ExperimentStatus.COMPLETED, ExperimentStatus.FAILED)
            ]
            valid_exps = [e for e in executed_exps if e.validity == ExperimentValidity.VALID_EVIDENCE]
            loc_ok, loc_score = evaluate_root_cause_localization(report, eval_spec)
            rec = {
                "case_id": cid,
                "selector": sel_label if not sel_label.startswith("random_") else "random",
                "selector_run": sel_label,
                "selection_mode": sel_mode,
                "final_status": report.final_status.value,
                "verified_fixed": report.final_status == FinalStatus.VERIFIED_FIXED,
                "localized": loc_ok,
                "localization_score": loc_score,
                "experiments_executed": report.metrics.experiments_executed,
                "valid_evidence_experiments": len(valid_exps),
                "model_calls": report.metrics.model_calls,
                "tool_calls": report.metrics.tool_calls,
                "source_code_edits": report.metrics.source_code_edits,
                "wasted_edits": report.metrics.source_code_edits if report.final_status != FinalStatus.VERIFIED_FIXED else 0,
                "total_tokens": report.metrics.total_tokens or 0,
                "duration_seconds": report.metrics.total_duration_seconds,
                "first_selected_id": executed_exps[0].id if executed_exps else None,
            }
            records.append(rec)
            print(
                f"  -> {cid} | {sel_label:18s} | {rec['final_status']:18s} | exps={rec['experiments_executed']} "
                f"(valid={rec['valid_evidence_experiments']}) | tok={rec['total_tokens']} | {rec['duration_seconds']:.1f}s",
                flush=True,
            )

    # Aggregate by selector group
    groups: dict[str, list[dict[str, Any]]] = {}
    for r in records:
        groups.setdefault(r["selector"], []).append(r)

    summary_rows: list[dict[str, Any]] = []
    for sel_name, rows in groups.items():
        n = len(rows)
        fixes = sum(1 for r in rows if r["verified_fixed"])
        locs = sum(1 for r in rows if r["localized"])
        ci_lo, ci_hi = wilson_95_ci(fixes, n)
        tot_exps = sum(r["experiments_executed"] for r in rows)
        tot_valid = sum(r["valid_evidence_experiments"] for r in rows)
        tot_tok = sum(r["total_tokens"] for r in rows)
        tot_sec = sum(r["duration_seconds"] for r in rows)
        tot_wasted = sum(r["wasted_edits"] for r in rows)
        summary_rows.append(
            {
                "selector": sel_name,
                "runs": n,
                "verified_fixes": fixes,
                "verified_repair_rate": round(fixes / n, 4),
                "wilson_95_ci": [ci_lo, ci_hi],
                "localized_rate": round(locs / n, 4),
                "mean_experiments": round(tot_exps / n, 2),
                "valid_evidence_rate": round(tot_valid / max(1, tot_exps), 4),
                "total_tokens_all_runs": tot_tok,
                "tokens_per_verified_fix": round(tot_tok / fixes, 1) if fixes > 0 else None,
                "seconds_per_verified_fix": round(tot_sec / fixes, 2) if fixes > 0 else None,
                "wasted_unverified_edits": tot_wasted,
            }
        )

    summary_obj = {
        "study_id": args.study_id,
        "model": args.model,
        "cases": case_ids,
        "selector_aggregates": summary_rows,
        "per_run_records": records,
    }
    (out_dir / "selector_study_summary.json").write_text(json.dumps(summary_obj, indent=2), encoding="utf-8")

    md_lines = [
        f"# Controlled Snapshot-Forked Selector Isolation Study (`{args.study_id}`)",
        "",
        f"- **Model**: `ollama / {args.model}`",
        f"- **Cases Forked from Identical Snapshots**: `{', '.join(case_ids)}`",
        "- **Control Invariant**: Every selector starts from the exact same `(hypotheses, candidate_experiments)` JSON snapshot per case, isolating selection policy from candidate-generation randomness.",
        "",
        "| Selector Policy | Runs | Verified Repair (95% Wilson CI) | Localized | Mean Exps | Valid Evidence Rate | Total Tokens | Tokens / Verified Fix | Secs / Fix | Wasted Edits |",
        "| :--- | ---: | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for s in summary_rows:
        ci = s["wilson_95_ci"]
        tpf = f"{s['tokens_per_verified_fix']:.0f}" if s["tokens_per_verified_fix"] is not None else "N/A (0 fixes)"
        spf = f"{s['seconds_per_verified_fix']:.1f}s" if s["seconds_per_verified_fix"] is not None else "N/A"
        md_lines.append(
            f"| `{s['selector']}` | {s['runs']} | **{s['verified_repair_rate']*100:.1f}%** ({s['verified_fixes']}/{s['runs']}, CI `[{ci[0]*100:.1f}%, {ci[1]*100:.1f}%]`) | "
            f"{s['localized_rate']*100:.1f}% | {s['mean_experiments']:.2f} | {s['valid_evidence_rate']*100:.1f}% | "
            f"{s['total_tokens_all_runs']:,} | {tpf} | {spf} | {s['wasted_unverified_edits']} |"
        )
    (out_dir / "selector_comparison.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(f"Saved selector isolation study to {out_dir}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
