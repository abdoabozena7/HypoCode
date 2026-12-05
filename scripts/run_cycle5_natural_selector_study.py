"""Cycle 5 Goal 5: Natural Model-Generated Candidate & Empirical-Cost Selector Study.

Replaces Cycle 4's human-authored crossover snapshot with:
1. **100% Model-Generated Candidates & Predictions**: Live LLM generates 5 diverse candidate
   diagnostic actions across tool types (`read_file`/`search_code`, `run_probe`, `run_tests`/`run_command`)
   from the real reproduced workspace state, parsed via `parse_candidate_experiments` (`H_UNK = 0.50` neutral).
2. **Empirically Measured Tool Resource Costs**: Runs a live timing calibration pass per repository
   measuring actual wall-clock execution seconds for each tool class (`read_file`, `search_code`,
   `run_probe`, `run_command`, `run_tests`) and assigns `estimated_cost = measured_seconds`.
3. **5 Comparable Forked Selection Methodologies** (with `nvidia-smi` GPU Joule telemetry):
   - `validity_gated_eig_cost`: Static pre-execution `_validate_probe_ast` filter + `EIG / Empirical_Sec`
   - `eig_per_empirical_sec`: Standard `EIG / Empirical_Sec` (`information_gain`)
   - `eig_only`: Cost-blind `EIG`
   - `cheapest_first`: Lowest `Empirical_Sec` first
   - `llm_selector`: Full-information LLM selector (`StrategyName.HYPOTHESIS`)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

from hypocode.config import HypoCodeConfig, find_repo_root
from hypocode.contracts import (
    CaseManifest,
    ExperimentPlan,
    ExperimentStatus,
    ExperimentValidity,
    FinalStatus,
    Hypothesis,
    InvestigationBudget,
    InvestigationReport,
    ObservableCheckKind,
    RunControl,
    StrategyName,
    ToolName,
)
from hypocode.engine.controller import InvestigationController
from hypocode.engine.evidence import _OBSERVATIONAL_READ_TOOLS, _validate_probe_ast
from hypocode.engine.experiments import parse_candidate_experiments
from hypocode.evaluation.datasets import DatasetRepository
from hypocode.evaluation.verifier import make_independent_verifier
from hypocode.providers import create_provider
from hypocode.tools.executor import WorkspaceToolExecutor
from hypocode.workspace.artifacts import ArtifactStore
from hypocode.workspace.manager import WorkspaceManager

sys.path.insert(0, str(find_repo_root()))
from scripts.run_cycle5_consolidated_eval import (  # noqa: E402
    RawCsvGpuSampler,
    compute_engine_fingerprint,
    strict_diagnosis_metrics,
)


def measure_empirical_tool_seconds(executor: WorkspaceToolExecutor, case: CaseManifest, sample_file: str) -> dict[str, float]:
    """Empirically measure median wall-clock execution duration (seconds) per tool in this repo."""
    timings: dict[str, list[float]] = {
        "read_file": [],
        "search_code": [],
        "run_probe": [],
        "run_command": [],
        "run_tests": [],
    }
    for _ in range(2):
        t0 = time.perf_counter()
        executor.execute(ToolName.READ_FILE, {"file_path": sample_file, "start_line": 1, "end_line": 80})
        timings["read_file"].append(time.perf_counter() - t0)

        t0 = time.perf_counter()
        executor.execute(ToolName.SEARCH_CODE, {"pattern": "def "})
        timings["search_code"].append(time.perf_counter() - t0)

    executor.execute(ToolName.CREATE_PROBE, {"probe_name": "_cal_probe", "python_code": "print('cal_ok')\n"})
    for _ in range(2):
        t0 = time.perf_counter()
        executor.execute(ToolName.RUN_PROBE, {"probe_name": "_cal_probe"})
        timings["run_probe"].append(time.perf_counter() - t0)
    executor.cleanup_probes()

    t0 = time.perf_counter()
    from hypocode.engine.controller import split_command_argv

    executor.execute(ToolName.RUN_COMMAND, {"argv": split_command_argv(case.reproduction_command), "timeout_seconds": 25.0})
    timings["run_command"].append(time.perf_counter() - t0)

    t0 = time.perf_counter()
    executor.execute(ToolName.RUN_TESTS, {"target": "tests", "extra_args": ["-q"], "timeout_seconds": 25.0})
    timings["run_tests"].append(time.perf_counter() - t0)

    emp = {k: round(max(0.05, statistics.median(v)), 4) for k, v in timings.items() if v}
    emp["list_files"] = emp.get("read_file", 0.05)
    emp["inspect_git_diff"] = emp.get("read_file", 0.05)
    emp["collect_environment_info"] = emp.get("run_probe", 0.40)
    return emp


def capture_natural_mixed_snapshot(
    *,
    case: CaseManifest,
    cfg: HypoCodeConfig,
    repo: DatasetRepository,
    snaps_dir: Path,
    work_root: Path,
) -> dict[str, Any]:
    snap_file = snaps_dir / f"{case.case_id}_natural.json"
    if snap_file.is_file():
        return json.loads(snap_file.read_text(encoding="utf-8"))

    repo_path = repo.get_repo_path(case)
    cap_dir = snaps_dir / f"_cap_{case.case_id}"
    cap_dir.mkdir(parents=True, exist_ok=True)
    short_id = f"ns_{hashlib.sha1(case.case_id.encode('utf-8')).hexdigest()[:8]}"
    ws = WorkspaceManager(source_dir=repo_path, work_root=work_root, run_id=short_id)
    try:
        store = ArtifactStore(cap_dir)
        executor = WorkspaceToolExecutor(workspace_manager=ws, artifact_store=store, python_executable=sys.executable)
        provider = create_provider(cfg)

        # Step 1: Run controller ONLY through HYPOTHESIZE to obtain natural workspace context & hypotheses!
        captured: dict[str, Any] = {}
        rc = RunControl()

        def _hook(ev: Any) -> None:
            if ev.event_type.value == "hypotheses_generated" and "hypotheses" not in captured:
                captured["hypotheses"] = ev.payload.get("hypotheses", [])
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
            budget=cfg.budget,
            run_artifacts_dir=cap_dir,
            run_id=f"cap_{case.case_id}",
            run_control=rc,
            on_event=_hook,
        )
        ctrl.run()

        hyps_models = [Hypothesis.model_validate(h) for h in captured["hypotheses"]]
        sample_fp = next(iter(ctrl._workspace_files.keys()), "README.md")
        emp_seconds = measure_empirical_tool_seconds(executor, case, sample_fp)

        # Step 2: Prompt LIVE LLM naturally for 5 diverse diagnostic candidates spanning cheap static
        # inspection (`read_file`/`search_code`), isolated micro-probes (`run_probe`), and test runs (`run_tests`).
        hyp_summary = "\n".join(
            f"- {h.id} (w={h.weight:.2f}): {h.description} [files={h.suspected_files}, funcs={h.suspected_functions}]"
            for h in hyps_models
            if not h.is_unknown_placeholder
        )
        files_block = ctrl._format_workspace_files_block(max_chars_per_file=2800)
        plan_resp = provider.complete_json(
            system_prompt=(
                "You are a scientific debugging planner. Propose 5 candidate diagnostic experiments to "
                "discriminate the competing hypotheses below, naturally spanning different tool types:\n"
                "- at least 1 static code/pattern check (`search_code` or `read_file` with `stdout_contains`),\n"
                "- at least 2-3 isolated Python behavioral micro-probes (`run_probe` with `probe_code` importing "
                "project functions and printing a distinct sentinel ONLY if the specific hypothesis bug manifests),\n"
                "- at least 1 test execution action (`run_tests` or `run_command`).\n"
                'Return JSON: {"experiments": [{"id": "E1", "title": "...", "what_is_tested": "...", '
                '"tool_name": "run_probe|search_code|read_file|run_tests", "tool_arguments": {}, '
                '"probe_code": "optional python script for run_probe", '
                '"observable_check": {"kind": "stdout_contains|exit_zero|exit_nonzero", "value": "..."}, '
                '"predictions": {"H1": {"pass_likelihood": 0.9, "expected_observation": "..."}, '
                '"H2": {"pass_likelihood": 0.1, "expected_observation": "..."}}}]}'
            ),
            user_prompt=(
                f"Bug Report:\n{case.bug_report}\n\n"
                f"Reproduction Command: `{case.reproduction_command}`\n"
                f"Reproduction Output:\n{ctrl._reproduction_output[:1600]}\n\n"
                f"Active Hypotheses:\n{hyp_summary}\n\n"
                f"Workspace Source Snippets:\n{files_block}"
            ),
            task_tag="natural_mixed_plan_experiments",
            context_metadata={"case_id": case.case_id, "timeout_seconds": 120.0},
        )
        parsed_exps = parse_candidate_experiments(
            plan_resp.parsed_json,
            hypotheses=hyps_models,
            max_candidates=5,
        )
        # Stamp each LLM-generated candidate with the empirically measured tool execution time (seconds)!
        grounded_exps: list[dict[str, Any]] = []
        for exp in parsed_exps:
            emp_c = emp_seconds.get(exp.tool_name.value, 0.45)
            upd = exp.model_copy(update={"estimated_cost": emp_c, "status": ExperimentStatus.CANDIDATE})
            grounded_exps.append(upd.model_dump(mode="json"))

        snap_data = {
            "case_id": case.case_id,
            "model": cfg.model_name,
            "empirical_tool_seconds": emp_seconds,
            "reproduction_output": ctrl._reproduction_output,
            "reproduction_evidence_ref": ctrl._reproduction_evidence_ref,
            "workspace_files": ctrl._workspace_files,
            "hypotheses": captured["hypotheses"],
            "experiments": grounded_exps,
        }
        snap_file.write_text(json.dumps(snap_data, indent=2), encoding="utf-8")
        return snap_data
    finally:
        ws.cleanup()


def apply_validity_pre_gate(snap: dict[str, Any]) -> dict[str, Any]:
    """Static zero-cost pre-execution filter penalizing AST-non-diagnostic candidates (`validity_gated_eig_cost`)."""
    cloned = json.loads(json.dumps(snap))
    exps = [ExperimentPlan.model_validate(x) for x in cloned.get("experiments", [])]
    valid_flags: list[bool] = []
    for e in exps:
        bad = False
        if e.tool_name in _OBSERVATIONAL_READ_TOOLS and e.observable_check.kind in (
            ObservableCheckKind.EXIT_ZERO,
            ObservableCheckKind.EXIT_NONZERO,
        ):
            bad = True
        elif e.probe_code:
            issue = _validate_probe_ast(e.probe_code, e.observable_check, require_project_interaction=True)
            if issue is not None:
                bad = True
        valid_flags.append(not bad)

    # Only filter out statically bad candidates if at least one statically valid candidate exists!
    if any(valid_flags) and not all(valid_flags):
        kept = [raw for raw, ok in zip(cloned["experiments"], valid_flags) if ok]
        cloned["experiments"] = kept
    return cloned


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Cycle 5 Goal 5 natural model-generated selector study.")
    parser.add_argument("--cases", type=str, default="cache-001,config-001,integ-001,real-001,real-002")
    parser.add_argument("--model", type=str, default="qwen2.5-coder:7b")
    parser.add_argument("--study-id", type=str, default="c5_natural_selector_study_qwen7b")
    args = parser.parse_args(argv)

    root = find_repo_root()
    repo = DatasetRepository(root / "datasets")
    out_dir = root / "artifacts" / "benchmarks" / args.study_id
    snaps_dir = out_dir / "snapshots"
    runs_dir = out_dir / "runs"
    work_root = root / ".hypocode_tmp" / args.study_id
    snaps_dir.mkdir(parents=True, exist_ok=True)
    runs_dir.mkdir(parents=True, exist_ok=True)

    budget = InvestigationBudget(
        max_model_calls=14,
        max_tool_calls=28,
        max_experiments=4,
        max_repair_attempts=2,
        max_revision_rounds=0,
        max_wall_clock_seconds=180.0,
    )
    cfg = HypoCodeConfig.load(overrides={"provider_kind": "ollama", "model_name": args.model, "budget": budget})
    engine_fp = compute_engine_fingerprint(root)

    policies = [
        ("validity_gated_eig_cost", "information_gain", True),
        ("eig_per_empirical_sec", "information_gain", False),
        ("eig_only", "eig_only", False),
        ("cheapest_first", "cheapest_first", False),
        ("llm_selector", "llm", False),
    ]

    case_ids = [c.strip() for c in args.cases.split(",") if c.strip()]
    rows: list[dict[str, Any]] = []

    for cid in case_ids:
        case = repo.get_case(cid)
        spec = repo.load_evaluator_spec(case)
        snap = capture_natural_mixed_snapshot(
            case=case, cfg=cfg, repo=repo, snaps_dir=snaps_dir, work_root=work_root
        )
        repo_path = repo.get_repo_path(case)

        for pol_name, sel_mode, pre_gate in policies:
            run_id = f"{args.study_id}_{cid}_{pol_name}"
            rdir = runs_dir / run_id
            res_json = rdir / "selector_result.json"
            if res_json.is_file():
                cached = json.loads(res_json.read_text(encoding="utf-8"))
                if cached.get("engine_sha256") == engine_fp["engine_sha256"]:
                    rows.append(cached)
                    continue

            rdir.mkdir(parents=True, exist_ok=True)
            eff_snap = apply_validity_pre_gate(snap) if pre_gate else json.loads(json.dumps(snap))
            sampler = RawCsvGpuSampler(rdir / "power_samples.csv", interval_seconds=0.5)
            short_ws = f"s_{hashlib.sha1(run_id.encode('utf-8')).hexdigest()[:10]}"
            ws = WorkspaceManager(source_dir=repo_path, work_root=work_root, run_id=short_ws)
            sampler.start()
            try:
                store = ArtifactStore(rdir)
                executor = WorkspaceToolExecutor(workspace_manager=ws, artifact_store=store, python_executable=sys.executable)
                verifier = make_independent_verifier(case=case, datasets_dir=repo.datasets_dir, python_executable=sys.executable)
                prov = create_provider(cfg)
                rep: InvestigationReport = InvestigationController(
                    strategy=StrategyName.HYPOTHESIS if sel_mode == "llm" else StrategyName.HYPOCODE,
                    selection_mode=sel_mode,  # type: ignore[arg-type]
                    tool_executor=executor,
                    provider=prov,
                    bug_report=case.bug_report,
                    reproduction_command=case.reproduction_command,
                    visible_test_command=case.visible_test_command,
                    case_id=case.case_id,
                    split=case.split,
                    source_type=case.source_type,
                    budget=budget,
                    run_artifacts_dir=rdir,
                    run_id=run_id,
                    independent_verifier=verifier,
                    initial_snapshot=eff_snap,
                ).run()
            finally:
                gpu_stats = sampler.stop_and_save()
                ws.cleanup()

            first_sel = None
            ev_path = rdir / "events.jsonl"
            if ev_path.is_file():
                for ln in ev_path.read_text(encoding="utf-8").splitlines():
                    ev = json.loads(ln)
                    if ev.get("event_type") == "experiment_selected":
                        first_sel = (ev.get("payload") or {}).get("experiment", {}).get("id")
                        break

            exec_exps = [e for e in rep.experiments if e.status in (ExperimentStatus.COMPLETED, ExperimentStatus.FAILED)]
            valid_cnt = sum(1 for e in exec_exps if e.validity == ExperimentValidity.VALID_EVIDENCE)
            non_diag_cnt = sum(1 for e in exec_exps if e.validity != ExperimentValidity.VALID_EVIDENCE)
            diag_m = strict_diagnosis_metrics(rep, spec)
            verified = rep.final_status == FinalStatus.VERIFIED_FIXED

            rec = {
                "case_id": cid,
                "policy": pol_name,
                "engine_sha256": engine_fp["engine_sha256"],
                "first_selected_id": first_sel,
                "final_status": rep.final_status.value,
                "verified_fixed": verified,
                "traced_supported_diagnosis": diag_m["traced_supported_probe_hit"],
                "exact_func_hit": diag_m["exact_func_hit"],
                "experiments_executed": rep.metrics.experiments_executed,
                "valid_evidence_count": valid_cnt,
                "unnecessary_invalid_experiments": non_diag_cnt,
                "wasted_edits": 0 if verified else rep.metrics.source_code_edits,
                "incurred_empirical_tool_seconds": round(sum(e.estimated_cost for e in exec_exps), 3),
                "total_tokens": rep.metrics.total_tokens or 0,
                "duration_seconds": round(rep.metrics.total_duration_seconds, 2),
                **gpu_stats,
            }
            res_json.write_text(json.dumps(rec, indent=2), encoding="utf-8")
            rows.append(rec)
            print(
                f"[NatSel] {cid:10s} | {pol_name:24s} | 1st={str(first_sel):4s} -> {rec['final_status']:19s} "
                f"| valid_ev={valid_cnt}/{rep.metrics.experiments_executed} | tok={rec['total_tokens']:5d} "
                f"| GPU={gpu_stats['gpu_energy_joules']} J | {rec['duration_seconds']:.1f}s",
                flush=True,
            )

    agg: list[dict[str, Any]] = []
    for pol_name, _, _ in policies:
        sub = [r for r in rows if r["policy"] == pol_name]
        n = len(sub)
        fixes = sum(1 for r in sub if r["verified_fixed"])
        tot_tok = sum(r["total_tokens"] for r in sub)
        tot_j = round(sum(r["gpu_energy_joules"] or 0.0 for r in sub), 2)
        tot_dur = round(sum(r["duration_seconds"] for r in sub), 2)
        agg.append(
            {
                "policy": pol_name,
                "runs": n,
                "verified_fixes": fixes,
                "verified_repair_rate": round(fixes / n, 4) if n else 0.0,
                "traced_causal_diagnosis_rate": round(sum(1 for r in sub if r["traced_supported_diagnosis"]) / n, 4) if n else 0.0,
                "valid_evidence_experiments": sum(r["valid_evidence_count"] for r in sub),
                "unnecessary_invalid_experiments": sum(r["unnecessary_invalid_experiments"] for r in sub),
                "wasted_edits": sum(r["wasted_edits"] for r in sub),
                "total_tokens": tot_tok,
                "tokens_per_fix": round(tot_tok / fixes, 1) if fixes else None,
                "total_duration_seconds": tot_dur,
                "total_gpu_joules": tot_j,
                "gpu_joules_per_fix": round(tot_j / fixes, 1) if fixes else None,
            }
        )

    out_summary = {
        "study_id": args.study_id,
        "model": args.model,
        "provenance": engine_fp,
        "cases": case_ids,
        "aggregates": agg,
        "runs": rows,
    }
    (out_dir / "natural_selector_summary.json").write_text(json.dumps(out_summary, indent=2), encoding="utf-8")

    md = [
        f"# Cycle 5 Goal 5: Natural Model-Generated & Empirical-Cost Selector Study (`{args.study_id}`)",
        "",
        f"- **Model**: `ollama / {args.model}` | **Engine SHA-256**: `{engine_fp['engine_sha256'][:16]}...`",
        "- **Protocol**: 100% LLM-generated candidate experiments & predictions + empirically measured tool durations (seconds) per repository.",
        "",
        "| Policy | Verified Fixes | Traced Causal Diag | Valid Exps | Unnecessary/Invalid Exps | Wasted Edits | Total Tokens | Tokens / Fix | Total GPU (J) | GPU J / Fix |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: |",
    ]
    for a in agg:
        tpf = f"{a['tokens_per_fix']:,.0f}" if a["tokens_per_fix"] else "N/A"
        jpf = f"{a['gpu_joules_per_fix']:,.0f} J" if a["gpu_joules_per_fix"] else "N/A"
        md.append(
            f"| `{a['policy']}` | **{a['verified_fixes']}/{a['runs']}** ({a['verified_repair_rate'] * 100:.1f}%) | "
            f"**{a['traced_causal_diagnosis_rate'] * 100:.1f}%** | {a['valid_evidence_experiments']} | "
            f"{a['unnecessary_invalid_experiments']} | {a['wasted_edits']} | "
            f"{a['total_tokens']:,} | **{tpf}** | {a['total_gpu_joules']:,.0f} J | **{jpf}** |"
        )
    (out_dir / "natural_selector_comparison.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved natural selector study to {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
