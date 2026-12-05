"""Cycle 4 Goal 5: Controlled Heterogeneous-Cost Experiment-Selection Study.

Addresses the Cycle 3 limitation where all candidate probes had uniform cost `0.35`.
Constructs realistic multi-tool candidate snapshots per case spanning a 30x execution-cost
range:
- Low-cost weak static check (`read_file` pattern check, cost=0.15, low EIG ~0.04 bits)
- Mid-cost sharp micro-probe (`run_probe` from live LLM snapshot, cost=0.35, high EIG ~0.40 bits)
- Expensive full-suite run (`run_tests` across `tests`, cost=4.80, marginally higher EIG ~0.44 bits)

Forks 5 policies (`damped_eig_cost`, `linear_eig_cost`, `eig_only`, `llm_selector`,
`cheapest_first`, `random` x2) from identical snapshots to test genuine ranking crossovers.
"""

from __future__ import annotations

import argparse
import json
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
from hypocode.evaluation.verifier import make_independent_verifier
from hypocode.providers import create_provider
from hypocode.tools.executor import WorkspaceToolExecutor
from hypocode.workspace.artifacts import ArtifactStore
from hypocode.workspace.manager import WorkspaceManager


def build_heterogeneous_snapshot(base_snap: dict[str, Any], case_id: str) -> dict[str, Any]:
    snap = json.loads(json.dumps(base_snap))
    hyps = [h for h in snap["hypotheses"] if not h.get("is_unknown_placeholder")]
    h_ids = [h["id"] for h in hyps]
    lead_h = hyps[0] if hyps else {"id": "H1", "suspected_files": [], "suspected_functions": []}
    lead_id = lead_h["id"]
    other_ids = [hid for hid in h_ids if hid != lead_id]
    lead_file = (lead_h.get("suspected_files") or [""])[0]
    lead_fn = (lead_h.get("suspected_functions") or ["def "])[0].split(".")[-1]

    exps: list[dict[str, Any]] = []
    # 1. Ultra-cheap weak static check (cost=0.15, weak discrimination 0.60 vs 0.48 -> EIG ~0.02 bits,
    #    but linear EIG/0.15 inflates its ratio!)
    if lead_file:
        weak_preds = {lead_id: {"pass_likelihood": 0.62, "expected_observation": "symbol present"}}
        for oid in other_ids:
            weak_preds[oid] = {"pass_likelihood": 0.48, "expected_observation": "symbol also present"}
        exps.append(
            {
                "id": "E_CHEAP_STATIC",
                "title": f"Quick header check of {lead_file}",
                "what_is_tested": f"Whether {lead_fn} exists in {lead_file}",
                "distinguishes_hypotheses": [lead_id, *other_ids],
                "predictions": weak_preds,
                "tool_name": "read_file",
                "tool_arguments": {"file_path": lead_file, "start_line": 1, "end_line": 60},
                "probe_code": None,
                "probe_name": None,
                "estimated_cost": 0.15,
                "required_preconditions": [],
                "temporarily_modifies_code": False,
                "observable_check": {"kind": "stdout_contains", "value": "def ", "case_sensitive": True},
                "observable_assertion": "File contains function definitions",
                "status": "Candidate",
            }
        )

    # 2. Live LLM-authored micro-probes (cost=0.35 - 0.45)
    for idx, orig in enumerate(snap.get("experiments", [])[:3], start=1):
        item = dict(orig)
        item["id"] = f"E_PROBE_{idx}"
        item["status"] = "Candidate"
        item["estimated_cost"] = round(0.35 + 0.05 * (idx - 1), 2)
        exps.append(item)

    # 3. High-cost full test-suite run (cost=4.80, marginally sharper predictions 0.94 vs 0.06 so
    #    cost-blind `eig_only` picks this slow/expensive action first!)
    heavy_preds = {lead_id: {"pass_likelihood": 0.94, "expected_observation": "suite fails on target"}}
    for oid in other_ids:
        heavy_preds[oid] = {"pass_likelihood": 0.06, "expected_observation": "different suite outcome"}
    exps.append(
        {
            "id": "E_HEAVY_SUITE",
            "title": f"Run full test suite for {case_id}",
            "what_is_tested": "Full test suite execution failure signature",
            "distinguishes_hypotheses": [lead_id, *other_ids],
            "predictions": heavy_preds,
            "tool_name": "run_tests",
            "tool_arguments": {"target": "", "extra_args": ["-q"]},
            "probe_code": None,
            "probe_name": None,
            "estimated_cost": 4.80,
            "required_preconditions": [],
            "temporarily_modifies_code": False,
            "observable_check": {"kind": "exit_nonzero", "value": "", "case_sensitive": True},
            "observable_assertion": "Suite exits non-zero on unpatched code",
            "status": "Candidate",
        }
    )
    snap["experiments"] = exps
    return snap


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=str, default="cache-001,config-001,integ-001,real-001,real-002")
    parser.add_argument("--model", type=str, default="qwen2.5-coder:7b")
    parser.add_argument("--study-id", type=str, default="c4_heterogeneous_cost_selectors")
    args = parser.parse_args(argv)

    root = find_repo_root()
    repo = DatasetRepository(root / "datasets")
    prev_snap_dir = root / "artifacts" / "benchmarks" / "c3_selector_isolation_qwen7b" / "snapshots"
    out_dir = root / "artifacts" / "benchmarks" / args.study_id
    snaps_out = out_dir / "snapshots"
    runs_out = out_dir / "runs"
    work_root = root / ".hypocode_tmp" / args.study_id
    snaps_out.mkdir(parents=True, exist_ok=True)
    runs_out.mkdir(parents=True, exist_ok=True)

    cfg = HypoCodeConfig.load(
        overrides={"provider_kind": "ollama", "model_name": args.model, "budget": InvestigationBudget(max_wall_clock_seconds=210.0)}
    )
    policies = [
        ("damped_eig_cost", "damped_eig_cost", 0),
        ("linear_eig_cost", "information_gain", 0),
        ("eig_only", "eig_only", 0),
        ("llm_selector", "llm", 0),
        ("cheapest_first", "cheapest_first", 0),
        ("random_s1", "random", 201),
        ("random_s2", "random", 202),
    ]

    case_ids = [c.strip() for c in args.cases.split(",") if c.strip()]
    records: list[dict[str, Any]] = []

    for cid in case_ids:
        base_file = prev_snap_dir / f"{cid}.json"
        if not base_file.is_file():
            from scripts.run_selector_isolation_study import capture_initial_snapshot

            base_snap = capture_initial_snapshot(cid, cfg, repo, snaps_out, work_root)
        else:
            base_snap = json.loads(base_file.read_text(encoding="utf-8"))

        het_snap = build_heterogeneous_snapshot(base_snap, cid)
        (snaps_out / f"{cid}_heterogeneous.json").write_text(json.dumps(het_snap, indent=2), encoding="utf-8")

        case = repo.get_case(cid)
        repo_path = repo.get_repo_path(case)

        for label, mode, rseed in policies:
            run_id = f"{args.study_id}_{cid}_{label}"
            rdir = runs_out / run_id
            rfile = rdir / "report.json"
            if rfile.is_file():
                from hypocode.contracts import InvestigationReport

                rep = InvestigationReport.model_validate_json(rfile.read_text(encoding="utf-8"))
            else:
                rdir.mkdir(parents=True, exist_ok=True)
                ws = WorkspaceManager(source_dir=repo_path, work_root=work_root, run_id=run_id)
                try:
                    store = ArtifactStore(rdir)
                    executor = WorkspaceToolExecutor(workspace_manager=ws, artifact_store=store, python_executable=sys.executable)
                    verifier = make_independent_verifier(case=case, datasets_dir=repo.datasets_dir, python_executable=sys.executable)
                    prov = create_provider(cfg)
                    rep = InvestigationController(
                        strategy=StrategyName.HYPOTHESIS if mode == "llm" else StrategyName.HYPOCODE,
                        selection_mode=mode,  # type: ignore[arg-type]
                        tool_executor=executor,
                        provider=prov,
                        bug_report=case.bug_report,
                        reproduction_command=case.reproduction_command,
                        visible_test_command=case.visible_test_command,
                        case_id=case.case_id,
                        split=case.split,
                        source_type=case.source_type,
                        budget=cfg.budget,
                        run_artifacts_dir=rdir,
                        run_id=run_id,
                        independent_verifier=verifier,
                        initial_snapshot=json.loads(json.dumps(het_snap)),
                        random_seed=rseed,
                    ).run()
                finally:
                    ws.cleanup()

            # Read exact first selected experiment ID from events.jsonl!
            first_sel = None
            ev_file = rdir / "events.jsonl"
            if ev_file.is_file():
                for ln in ev_file.read_text(encoding="utf-8").splitlines():
                    ev = json.loads(ln)
                    if ev.get("event_type") == "experiment_selected":
                        first_sel = (ev.get("payload") or {}).get("experiment", {}).get("id")
                        break

            exec_exps = [e for e in rep.experiments if e.status in (ExperimentStatus.COMPLETED, ExperimentStatus.FAILED)]
            incurred_cost = round(sum(e.estimated_cost for e in exec_exps), 2)
            valid_cnt = sum(1 for e in exec_exps if e.validity == ExperimentValidity.VALID_EVIDENCE)
            rec = {
                "case_id": cid,
                "policy": "random" if label.startswith("random_") else label,
                "run_label": label,
                "first_selected_id": first_sel,
                "final_status": rep.final_status.value,
                "verified_fixed": rep.final_status == FinalStatus.VERIFIED_FIXED,
                "supported": rep.supported_hypothesis_id is not None,
                "experiments_executed": rep.metrics.experiments_executed,
                "valid_evidence_count": valid_cnt,
                "incurred_experiment_cost_units": incurred_cost,
                "total_tokens": rep.metrics.total_tokens or 0,
                "duration_seconds": round(rep.metrics.total_duration_seconds, 2),
            }
            records.append(rec)
            print(
                f"[HetCost] {cid:10s} | {label:16s} | first={str(first_sel):14s} -> {rec['final_status']:18s} "
                f"| cost_u={incurred_cost:5.2f} | tok={rec['total_tokens']:5d} | {rec['duration_seconds']:.1f}s",
                flush=True,
            )

    groups: dict[str, list[dict[str, Any]]] = {}
    for r in records:
        groups.setdefault(r["policy"], []).append(r)

    agg: list[dict[str, Any]] = []
    for pol, rows in groups.items():
        n = len(rows)
        fixes = sum(1 for r in rows if r["verified_fixed"])
        supps = sum(1 for r in rows if r["supported"])
        tot_cost = round(sum(r["incurred_experiment_cost_units"] for r in rows), 2)
        tot_tok = sum(r["total_tokens"] for r in rows)
        tot_sec = round(sum(r["duration_seconds"] for r in rows), 1)
        first_dist: dict[str, int] = {}
        for r in rows:
            k = str(r["first_selected_id"])
            first_dist[k] = first_dist.get(k, 0) + 1
        agg.append(
            {
                "policy": pol,
                "runs": n,
                "verified_fixes": fixes,
                "verified_repair_rate": round(fixes / n, 4),
                "supported_diagnosis_rate": round(supps / n, 4),
                "mean_incurred_cost_units": round(tot_cost / n, 2),
                "cost_units_per_fix": round(tot_cost / fixes, 2) if fixes > 0 else None,
                "total_tokens": tot_tok,
                "tokens_per_fix": round(tot_tok / fixes, 1) if fixes > 0 else None,
                "seconds_per_fix": round(tot_sec / fixes, 1) if fixes > 0 else None,
                "first_choice_distribution": first_dist,
            }
        )

    (out_dir / "heterogeneous_cost_summary.json").write_text(
        json.dumps({"study_id": args.study_id, "aggregates": agg, "runs": records}, indent=2),
        encoding="utf-8",
    )
    md = [
        f"# Heterogeneous-Cost Experiment Selection Study (`{args.study_id}`)",
        "",
        "| Policy | Runs | Verified Fixes | Supported Diag | Mean Cost Units | Cost Units / Fix | Tokens / Fix | Secs / Fix | First-Choice Breakdown |",
        "| :--- | ---: | :---: | :---: | ---: | ---: | ---: | ---: | :--- |",
    ]
    for a in agg:
        cupf = f"{a['cost_units_per_fix']:.2f}" if a["cost_units_per_fix"] is not None else "N/A"
        tpf = f"{a['tokens_per_fix']:,.0f}" if a["tokens_per_fix"] is not None else "N/A"
        spf = f"{a['seconds_per_fix']:.1f}s" if a["seconds_per_fix"] is not None else "N/A"
        md.append(
            f"| `{a['policy']}` | {a['runs']} | **{a['verified_fixes']}/{a['runs']}** ({a['verified_repair_rate']*100:.0f}%) | "
            f"{a['supported_diagnosis_rate']*100:.0f}% | {a['mean_incurred_cost_units']:.2f} | **{cupf}** | "
            f"**{tpf}** | {spf} | `{a['first_choice_distribution']}` |"
        )
    (out_dir / "heterogeneous_cost_comparison.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved heterogeneous cost study to {out_dir}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
