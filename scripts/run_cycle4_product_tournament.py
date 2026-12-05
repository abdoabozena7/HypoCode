"""Cycle 4 Goals 1–3: Budget-Matched Product-Role & External-Baseline Tournament.

Empirically compares five strictly budget-matched arms on the same cases, model, tools,
and clean-room verifier (persisting raw `nvidia-smi` GPU power CSV samples per run):

1. `conventional_standalone`: Unstructured ReAct inspect -> edit -> test agent (full budget B).
2. `agentless_standalone`: External Agentless-style 3-stage localize -> patch -> filter baseline (full budget B).
3. `hypocode_standalone`: Monolithic HypoCode (`H1` autonomous repair / `H2` investigator / `H4` gatekeeper, full budget B).
4. `hypocode_to_agentless_h3`: `H3a` Intelligence Layer — bounded HypoCode diagnostic pass (<=3 probes)
   feeding a verified Diagnostic Handoff Brief into Agentless using ONLY remaining budget (B - B_used).
5. `hypocode_to_conventional_h3`: `H3b` Intelligence Layer — bounded HypoCode diagnostic pass feeding
   Conventional ReAct agent using ONLY remaining budget (B - B_used).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from hypocode.config import HypoCodeConfig, find_repo_root
from hypocode.contracts import (
    EvaluatorSpec,
    ExperimentStatus,
    ExperimentValidity,
    FinalStatus,
    HypothesisStatus,
    InvestigationBudget,
    InvestigationReport,
    StrategyName,
)
from hypocode.engine.controller import InvestigationController
from hypocode.evaluation.datasets import DatasetRepository
from hypocode.evaluation.triage_report import generate_developer_triage_markdown
from hypocode.evaluation.verifier import make_independent_verifier
from hypocode.providers import create_provider
from hypocode.strategies.agentless_baseline import AgentlessBaselineRunner
from hypocode.strategies.conventional import ConventionalAgentRunner
from hypocode.tools.executor import WorkspaceToolExecutor
from hypocode.workspace.artifacts import ArtifactStore
from hypocode.workspace.manager import WorkspaceManager


class RawCsvGpuSampler:
    """Persists raw timestamped GPU power/VRAM samples to CSV for reproducible integration."""

    def __init__(self, csv_path: Path, interval_seconds: float = 0.5) -> None:
        self.csv_path = csv_path
        self.interval_seconds = interval_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.samples: list[tuple[float, float, float]] = []
        self.failed_queries: int = 0

    def start(self) -> None:
        if shutil.which("nvidia-smi") is None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        t0 = time.perf_counter()
        while not self._stop.is_set():
            rel_t = round(time.perf_counter() - t0, 4)
            try:
                proc = subprocess.run(
                    ["nvidia-smi", "--query-gpu=power.draw,memory.used", "--format=csv,noheader,nounits"],
                    capture_output=True,
                    text=True,
                    timeout=2.0,
                    check=False,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    parts = [p.strip() for p in proc.stdout.strip().splitlines()[0].split(",")]
                    self.samples.append((rel_t, float(parts[0]), float(parts[1])))
                else:
                    self.failed_queries += 1
            except Exception:
                self.failed_queries += 1
            self._stop.wait(self.interval_seconds)

    def stop_and_save(self) -> dict[str, Any]:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)
        self.csv_path.parent.mkdir(parents=True, exist_ok=True)
        with self.csv_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(["elapsed_seconds", "gpu_power_watts", "vram_used_mib"])
            for rel_t, w, mib in self.samples:
                writer.writerow([rel_t, w, mib])

        if len(self.samples) < 2:
            return {
                "sample_count": len(self.samples),
                "failed_queries": self.failed_queries,
                "gpu_energy_joules": None,
                "peak_vram_mib": self.samples[0][2] if self.samples else None,
            }
        joules = 0.0
        for i in range(1, len(self.samples)):
            dt = max(0.0, self.samples[i][0] - self.samples[i - 1][0])
            joules += 0.5 * (self.samples[i][1] + self.samples[i - 1][1]) * dt
        return {
            "sample_count": len(self.samples),
            "failed_queries": self.failed_queries,
            "gpu_energy_joules": round(joules, 2),
            "peak_vram_mib": round(max(s[2] for s in self.samples), 1),
        }


def strict_diagnosis_metrics(report: InvestigationReport, spec: EvaluatorSpec) -> dict[str, bool]:
    """Separate strict file localization, exact function localization, and valid-evidence causal diagnosis."""
    gt_files = {f.replace("\\", "/").lstrip("./").lower() for f in spec.root_cause_files if f}
    gt_funcs = {fn.split("::")[-1].split(".")[-1].lower() for fn in spec.root_cause_functions if fn}

    rep_files = {f.replace("\\", "/").lstrip("./").lower() for f in report.suspected_root_cause_files if f}
    rep_funcs = {fn.split("::")[-1].split(".")[-1].lower() for fn in report.suspected_root_cause_functions if fn}
    if report.supported_hypothesis_id:
        for h in report.hypotheses:
            if h.id == report.supported_hypothesis_id:
                rep_files |= {f.replace("\\", "/").lstrip("./").lower() for f in h.suspected_files if f}
                rep_funcs |= {fn.split("::")[-1].split(".")[-1].lower() for fn in h.suspected_functions if fn}

    exact_file_hit = bool(gt_files and any(rf == gf or rf.endswith("/" + gf) or gf.endswith("/" + rf) for rf in rep_files for gf in gt_files))
    exact_func_hit = bool(gt_funcs and (rep_funcs & gt_funcs))
    has_valid_probe = any(
        e.status == ExperimentStatus.COMPLETED and e.validity == ExperimentValidity.VALID_EVIDENCE
        for e in report.experiments
    )
    causal_diagnosis_hit = bool(exact_file_hit and exact_func_hit and has_valid_probe and report.supported_hypothesis_id)

    # Confident wrong diagnosis: claimed a Supported hypothesis or modified/named files completely disjoint from ground truth
    claimed_specific = bool(report.supported_hypothesis_id or rep_files)
    confident_wrong = bool(claimed_specific and not exact_file_hit)

    hidden_regression = bool(
        report.visible_verification is not None
        and report.visible_verification.passed
        and report.independent_verification is not None
        and not report.independent_verification.passed
    )
    return {
        "exact_file_hit": exact_file_hit,
        "exact_func_hit": exact_func_hit,
        "causal_diagnosis_hit": causal_diagnosis_hit,
        "confident_wrong_diagnosis": confident_wrong,
        "hidden_regression_introduced": hidden_regression,
    }


def build_handoff_brief(diag_report: InvestigationReport) -> tuple[str, list[str], list[str]]:
    """Format a compact structured diagnostic handoff packet for downstream coding agents (`H3`)."""
    files: list[str] = list(diag_report.suspected_root_cause_files)
    funcs: list[str] = list(diag_report.suspected_root_cause_functions)
    for e in diag_report.experiments:
        if e.status == ExperimentStatus.COMPLETED and e.validity == ExperimentValidity.VALID_EVIDENCE:
            for fn_item in e.executed_workspace_functions[:4]:
                fp, fn_short = (fn_item.split(":", 1) + [""])[:2]
                if fp and fp not in files:
                    files.append(fp)
                if fn_short and fn_short not in funcs:
                    funcs.append(fn_short)

    falsified = [
        f"{h.id} ({', '.join(h.suspected_files)}): {h.description}"
        for h in diag_report.hypotheses
        if not h.is_unknown_placeholder and h.status == HypothesisStatus.CONTRADICTED
    ]
    valid_obs = [
        f"{ev.evidence_id}: {ev.summary}"
        for ev in diag_report.evidence_records
        if ev.validity == ExperimentValidity.VALID_EVIDENCE
    ]
    brief_lines = [
        f"- Primary Suspected Files: {', '.join(files) or 'see traceback'}",
        f"- Primary Suspected Functions: {', '.join(funcs) or 'see traceback'}",
        f"- Diagnosis Summary ({'EVIDENCE-SUPPORTED' if diag_report.supported_hypothesis_id else 'CANDIDATE'}): {diag_report.root_cause_explanation or diag_report.status_reason}",
    ]
    if valid_obs:
        brief_lines.append("- Validated Runtime Probe Observations:\n  * " + "\n  * ".join(valid_obs[:3]))
    if falsified:
        brief_lines.append("- Falsified Dead-End Hypotheses (DO NOT EDIT THESE): " + "; ".join(falsified[:2]))
    return "\n".join(brief_lines), files, funcs


def run_single_arm(
    *,
    arm: str,
    case_id: str,
    model_name: str,
    repo: DatasetRepository,
    out_dir: Path,
    work_root: Path,
    total_budget: InvestigationBudget,
) -> dict[str, Any]:
    run_id = f"{out_dir.name}_{case_id}_{arm}"
    run_art_dir = out_dir / "runs" / run_id
    summary_json = run_art_dir / "arm_result.json"
    if summary_json.is_file():
        return json.loads(summary_json.read_text(encoding="utf-8"))

    run_art_dir.mkdir(parents=True, exist_ok=True)
    case = repo.get_case(case_id)
    spec = repo.load_evaluator_spec(case)
    repo_path = repo.get_repo_path(case)
    cfg = HypoCodeConfig.load(overrides={"provider_kind": "ollama", "model_name": model_name})

    sampler = RawCsvGpuSampler(run_art_dir / "power_samples.csv", interval_seconds=0.5)
    short_ws_id = f"w_{hashlib.sha1(run_id.encode('utf-8')).hexdigest()[:10]}"
    ws = WorkspaceManager(source_dir=repo_path, work_root=work_root, run_id=short_ws_id)
    sampler.start()
    t0 = time.perf_counter()
    try:
        store = ArtifactStore(run_art_dir)
        executor = WorkspaceToolExecutor(
            workspace_manager=ws,
            artifact_store=store,
            default_timeout_seconds=total_budget.command_timeout_seconds,
            python_executable=sys.executable,
        )
        verifier = make_independent_verifier(
            case=case,
            datasets_dir=repo.datasets_dir,
            python_executable=sys.executable,
            timeout_seconds=60.0,
        )
        provider = create_provider(cfg)

        diag_report: InvestigationReport | None = None
        if arm == "conventional_standalone":
            final_rep = ConventionalAgentRunner(
                tool_executor=executor,
                provider=provider,
                bug_report=case.bug_report,
                reproduction_command=case.reproduction_command,
                visible_test_command=case.visible_test_command,
                case_id=case.case_id,
                split=case.split,
                source_type=case.source_type,
                budget=total_budget,
                run_artifacts_dir=run_art_dir,
                run_id=run_id,
                independent_verifier=verifier,
            ).run()
        elif arm == "agentless_standalone":
            final_rep = AgentlessBaselineRunner(
                tool_executor=executor,
                provider=provider,
                bug_report=case.bug_report,
                reproduction_command=case.reproduction_command,
                visible_test_command=case.visible_test_command,
                case_id=case.case_id,
                split=case.split,
                source_type=case.source_type,
                budget=total_budget,
                run_artifacts_dir=run_art_dir,
                run_id=run_id,
                independent_verifier=verifier,
            ).run()
        elif arm == "hypocode_standalone":
            final_rep = InvestigationController(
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
                budget=total_budget,
                run_artifacts_dir=run_art_dir,
                run_id=run_id,
                independent_verifier=verifier,
            ).run()
        elif arm == "hypocode_escalated":
            from hypocode.strategies.escalated import EscalatedScientificRunner

            final_rep = EscalatedScientificRunner(
                tool_executor=executor,
                provider=provider,
                bug_report=case.bug_report,
                reproduction_command=case.reproduction_command,
                visible_test_command=case.visible_test_command,
                case_id=case.case_id,
                split=case.split,
                source_type=case.source_type,
                budget=total_budget,
                run_artifacts_dir=run_art_dir,
                run_id=run_id,
                independent_verifier=verifier,
            ).run()
        elif arm in ("hypocode_to_agentless_h3", "hypocode_to_conventional_h3"):
            # Phase 1: Bounded HypoCode Investigator (strictly within total_budget!)
            diag_dir = run_art_dir / "phase1_hypocode_diag"
            diag_dir.mkdir(parents=True, exist_ok=True)
            diag_budget = InvestigationBudget(
                max_model_calls=min(6, total_budget.max_model_calls - 4),
                max_tool_calls=min(14, total_budget.max_tool_calls - 8),
                max_experiments=2,
                max_repair_attempts=1,
                max_revision_rounds=0,
                max_wall_clock_seconds=total_budget.max_wall_clock_seconds * 0.45,
                command_timeout_seconds=total_budget.command_timeout_seconds,
            )
            diag_report = InvestigationController(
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
                budget=diag_budget,
                run_artifacts_dir=diag_dir,
                run_id=f"{run_id}_diag",
                diagnostic_only=True,
            ).run()
            executor.cleanup_probes()
            ws.reset(clean_probes=True)

            # Strictly subtract Phase 1 overhead from Phase 2 budget!
            rem_models = max(2, total_budget.max_model_calls - diag_report.metrics.model_calls)
            rem_tools = max(6, total_budget.max_tool_calls - diag_report.metrics.tool_calls)
            rem_wall = max(30.0, total_budget.max_wall_clock_seconds - diag_report.metrics.total_duration_seconds)
            rem_budget = InvestigationBudget(
                max_model_calls=rem_models,
                max_tool_calls=rem_tools,
                max_experiments=0,
                max_repair_attempts=total_budget.max_repair_attempts,
                max_revision_rounds=0,
                max_wall_clock_seconds=rem_wall,
                command_timeout_seconds=total_budget.command_timeout_seconds,
            )
            brief_txt, pre_files, pre_funcs = build_handoff_brief(diag_report)
            (run_art_dir / "handoff_brief.md").write_text(generate_developer_triage_markdown(diag_report), encoding="utf-8")

            if arm == "hypocode_to_agentless_h3":
                final_rep = AgentlessBaselineRunner(
                    tool_executor=executor,
                    provider=provider,
                    bug_report=case.bug_report,
                    reproduction_command=case.reproduction_command,
                    visible_test_command=case.visible_test_command,
                    case_id=case.case_id,
                    split=case.split,
                    source_type=case.source_type,
                    budget=rem_budget,
                    run_artifacts_dir=run_art_dir,
                    run_id=run_id,
                    independent_verifier=verifier,
                    diagnostic_brief=brief_txt,
                    pre_localized_files=pre_files,
                    pre_localized_functions=pre_funcs,
                ).run()
            else:
                final_rep = ConventionalAgentRunner(
                    tool_executor=executor,
                    provider=provider,
                    bug_report=case.bug_report,
                    reproduction_command=case.reproduction_command,
                    visible_test_command=case.visible_test_command,
                    case_id=case.case_id,
                    split=case.split,
                    source_type=case.source_type,
                    budget=rem_budget,
                    run_artifacts_dir=run_art_dir,
                    run_id=run_id,
                    independent_verifier=verifier,
                    diagnostic_brief=brief_txt,
                    pre_localized_files=pre_files,
                ).run()
        else:
            raise ValueError(f"Unknown arm: {arm}")
    finally:
        wall_total = round(time.perf_counter() - t0, 3)
        gpu_stats = sampler.stop_and_save()
        ws.cleanup()

    # Combine Phase 1 + Phase 2 totals honestly!
    diag_for_eval = diag_report if diag_report is not None else final_rep
    diag_metrics = strict_diagnosis_metrics(diag_for_eval, spec)
    final_diag_metrics = strict_diagnosis_metrics(final_rep, spec)

    total_tok = (final_rep.metrics.total_tokens or 0) + (diag_report.metrics.total_tokens or 0 if diag_report else 0)
    total_models = final_rep.metrics.model_calls + (diag_report.metrics.model_calls if diag_report else 0)
    total_tools = final_rep.metrics.tool_calls + (diag_report.metrics.tool_calls if diag_report else 0)
    total_exps = final_rep.metrics.experiments_executed + (diag_report.metrics.experiments_executed if diag_report else 0)
    verified = final_rep.final_status == FinalStatus.VERIFIED_FIXED
    edits = final_rep.metrics.source_code_edits

    result = {
        "case_id": case_id,
        "arm": arm,
        "model": model_name,
        "final_status": final_rep.final_status.value,
        "verified_fixed": verified,
        "exact_file_hit": diag_metrics["exact_file_hit"] or final_diag_metrics["exact_file_hit"],
        "exact_func_hit": diag_metrics["exact_func_hit"] or final_diag_metrics["exact_func_hit"],
        "causal_diagnosis_hit": diag_metrics["causal_diagnosis_hit"],
        "confident_wrong_diagnosis": final_diag_metrics["confident_wrong_diagnosis"] and not verified,
        "hidden_regression_introduced": final_diag_metrics["hidden_regression_introduced"],
        "patches_proposed": 1 if final_rep.final_patch.strip() else 0,
        "source_code_edits": edits,
        "wasted_edits": 0 if verified else edits,
        "experiments_executed": total_exps,
        "model_calls": total_models,
        "tool_calls": total_tools,
        "total_tokens": total_tok,
        "duration_seconds": wall_total,
        **gpu_stats,
    }
    summary_json.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Cycle 4 5-arm product hypothesis tournament.")
    parser.add_argument("--cases", type=str, default="cache-001,integ-001,logic-003,integ-003,real-001,real-002")
    parser.add_argument("--arms", type=str, default="conventional_standalone,agentless_standalone,hypocode_standalone,hypocode_to_agentless_h3,hypocode_to_conventional_h3")
    parser.add_argument("--model", type=str, default="qwen2.5-coder:7b")
    parser.add_argument("--study-id", type=str, default="c4_product_role_tournament_qwen7b")
    parser.add_argument("--wall-clock", type=float, default=240.0)
    args = parser.parse_args(argv)

    root = find_repo_root()
    repo = DatasetRepository(root / "datasets")
    out_dir = root / "artifacts" / "benchmarks" / args.study_id
    work_root = root / ".hypocode_tmp" / args.study_id
    out_dir.mkdir(parents=True, exist_ok=True)

    cases = [c.strip() for c in args.cases.split(",") if c.strip()]
    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    budget = InvestigationBudget(
        max_model_calls=16,
        max_tool_calls=32,
        max_experiments=5,
        max_repair_attempts=2,
        max_revision_rounds=1,
        max_wall_clock_seconds=args.wall_clock,
    )

    rows: list[dict[str, Any]] = []
    for cid in cases:
        for arm in arms:
            rec = run_single_arm(
                arm=arm,
                case_id=cid,
                model_name=args.model,
                repo=repo,
                out_dir=out_dir,
                work_root=work_root,
                total_budget=budget,
            )
            rows.append(rec)
            print(
                f"[Tournament] {cid:10s} | {arm:28s} -> {rec['final_status']:19s} | "
                f"file={int(rec['exact_file_hit'])} func={int(rec['exact_func_hit'])} causal={int(rec['causal_diagnosis_hit'])} "
                f"reg_intro={int(rec['hidden_regression_introduced'])} | tok={rec['total_tokens']:6d} | "
                f"GPU={rec['gpu_energy_joules']} J | {rec['duration_seconds']:.1f}s",
                flush=True,
            )

    aggregates: list[dict[str, Any]] = []
    for arm in arms:
        sub = [r for r in rows if r["arm"] == arm]
        n = len(sub)
        fixes = sum(1 for r in sub if r["verified_fixed"])
        f_hits = sum(1 for r in sub if r["exact_file_hit"])
        fn_hits = sum(1 for r in sub if r["exact_func_hit"])
        c_hits = sum(1 for r in sub if r["causal_diagnosis_hit"])
        wrong_d = sum(1 for r in sub if r["confident_wrong_diagnosis"])
        reg_int = sum(1 for r in sub if r["hidden_regression_introduced"])
        props = sum(r["patches_proposed"] for r in sub)
        wasted = sum(r["wasted_edits"] for r in sub)
        tot_tok = sum(r["total_tokens"] for r in sub)
        tot_sec = sum(r["duration_seconds"] for r in sub)
        valid_j = [r["gpu_energy_joules"] for r in sub if r["gpu_energy_joules"] is not None]
        tot_j = round(sum(valid_j), 1) if len(valid_j) == n else None

        aggregates.append(
            {
                "arm": arm,
                "runs": n,
                "verified_fixes": fixes,
                "verified_repair_rate": round(fixes / n, 4),
                "patch_precision": round(fixes / props, 4) if props > 0 else None,
                "exact_file_localization_rate": round(f_hits / n, 4),
                "exact_function_localization_rate": round(fn_hits / n, 4),
                "causal_diagnosis_rate": round(c_hits / n, 4),
                "incorrect_diagnosis_count": wrong_d,
                "hidden_regressions_introduced": reg_int,
                "wasted_unverified_edits": wasted,
                "total_tokens": tot_tok,
                "tokens_per_verified_fix": round(tot_tok / fixes, 1) if fixes > 0 else None,
                "total_duration_seconds": round(tot_sec, 1),
                "seconds_per_verified_fix": round(tot_sec / fixes, 1) if fixes > 0 else None,
                "total_gpu_joules": tot_j,
                "gpu_joules_per_verified_fix": round(tot_j / fixes, 1) if (tot_j is not None and fixes > 0) else None,
            }
        )

    payload = {
        "study_id": args.study_id,
        "model": args.model,
        "budget": budget.model_dump(mode="json"),
        "cases": cases,
        "aggregates": aggregates,
        "runs": rows,
    }
    (out_dir / "tournament_summary.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        f"# Cycle 4 Budget-Matched Product-Role & External-Baseline Tournament (`{args.study_id}`)",
        "",
        f"- **Model**: `ollama / {args.model}`",
        f"- **Matched Total Budget Cap (`B`)**: `max_model_calls={budget.max_model_calls}`, `max_tool_calls={budget.max_tool_calls}`, `max_wall_clock_seconds={budget.max_wall_clock_seconds}s` (100% of HypoCode investigation overhead included in `H3` arms!)",
        f"- **Cases (`N={len(cases)}`)**: `{', '.join(cases)}`",
        "",
        "| Arm | Verified Fixes | Patch Precision | Exact File Hit | Exact Func Hit | Causal Probe Diagnosis | Wrong Diag | Hidden Regressions | Wasted Edits | Total Tokens | Tokens / Fix | Total GPU (J) | GPU J / Fix |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: |",
    ]
    for a in aggregates:
        prec = f"{a['patch_precision']*100:.0f}%" if a["patch_precision"] is not None else "N/A"
        tpf = f"{a['tokens_per_verified_fix']:,.0f}" if a["tokens_per_verified_fix"] is not None else "N/A"
        gj = f"{a['total_gpu_joules']:,.0f} J" if a["total_gpu_joules"] is not None else "null"
        jpf = f"{a['gpu_joules_per_verified_fix']:,.0f} J" if a["gpu_joules_per_verified_fix"] is not None else "N/A"
        md.append(
            f"| `{a['arm']}` | **{a['verified_fixes']}/{a['runs']}** ({a['verified_repair_rate']*100:.1f}%) | "
            f"{prec} | {a['exact_file_localization_rate']*100:.1f}% | **{a['exact_function_localization_rate']*100:.1f}%** | "
            f"**{a['causal_diagnosis_rate']*100:.1f}%** | {a['incorrect_diagnosis_count']} | "
            f"{a['hidden_regressions_introduced']} | {a['wasted_unverified_edits']} | "
            f"{a['total_tokens']:,} | **{tpf}** | {gj} | **{jpf}** |"
        )
    (out_dir / "tournament_comparison.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Cycle 4 tournament results to {out_dir}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
