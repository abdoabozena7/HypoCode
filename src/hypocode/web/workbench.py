"""Interactive browser workbench for HypoCode (live local server + zero-backend static HTML exporter)."""

from __future__ import annotations

import json
import shutil
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from hypocode.config import HypoCodeConfig
from hypocode.contracts import (
    InvestigationEvent,
    InvestigationReport,
    IsolationMode,
    ProviderKind,
    StrategyName,
)
from hypocode.engine.events import load_events_jsonl
from hypocode.evaluation import DatasetRepository
from hypocode.providers import discover_ollama_models, resolve_auto_provider_spec
from hypocode.runtime import load_benchmark_summaries, run_prepared_case


def _collect_recorded_runs(artifacts_dir: Path, max_runs: int = 36) -> list[dict[str, Any]]:
    """Collect recorded InvestigationReport + bounded event timeline summaries across runs and benchmarks."""
    report_paths: list[Path] = []
    runs_dir = artifacts_dir / "runs"
    if runs_dir.is_dir():
        report_paths.extend(runs_dir.glob("*/report.json"))
    benches_dir = artifacts_dir / "benchmarks"
    if benches_dir.is_dir():
        report_paths.extend(benches_dir.glob("*/runs/*/report.json"))

    records: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for rp in sorted(report_paths, key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            report = InvestigationReport.model_validate_json(rp.read_text(encoding="utf-8"))
        except Exception:
            continue
        if report.run_id in seen_ids:
            continue
        seen_ids.add(report.run_id)

        events_path = rp.parent / "events.jsonl"
        if not events_path.is_file():
            alt_events = rp.parent / "stage2_hypocode_investigation" / "events.jsonl"
            if alt_events.is_file():
                events_path = alt_events
        compact_events: list[dict[str, Any]] = []
        if events_path.is_file():
            try:
                raw_events = load_events_jsonl(events_path, as_replay=True)
                for ev in raw_events:
                    # Coalesce/skip per-line terminal_output stream noise so 100% of semantic
                    # FSM transitions through run_completed are preserved without truncation.
                    if ev.event_type.value == "terminal_output":
                        continue
                    pl = ev.payload or {}
                    delta: dict[str, Any] = {}
                    et = ev.event_type.value
                    if et in ("hypotheses_generated", "hypothesis_updated") and isinstance(pl.get("hypotheses"), list):
                        delta["hypotheses"] = pl["hypotheses"]
                    elif et == "experiments_planned":
                        exps_pl = pl.get("all_experiments") or pl.get("experiments")
                        if isinstance(exps_pl, list):
                            delta["experiments"] = exps_pl
                    elif et == "experiment_selected" and isinstance(pl.get("experiment"), dict):
                        delta["selected_experiment"] = pl["experiment"]
                    elif et == "evidence_recorded":
                        ev_obj = pl.get("evidence") if isinstance(pl.get("evidence"), dict) else {}
                        delta["evidence_update"] = {
                            "experiment_id": pl.get("experiment_id"),
                            "actual_outcome": pl.get("actual_outcome"),
                            "assertion_matched": pl.get("assertion_matched"),
                            "validity": pl.get("validity") or ev_obj.get("validity"),
                            "validity_reason": pl.get("validity_reason") or ev_obj.get("validity_reason", ""),
                            "executed_workspace_functions": pl.get("executed_workspace_functions") or [],
                            "failed": bool(pl.get("failed")),
                            "evidence_id": ev_obj.get("evidence_id"),
                        }
                    elif et == "repair_applied":
                        delta["patch"] = str(pl.get("patch", ""))
                    elif et == "verification_result" and isinstance(pl.get("verification"), dict):
                        v_obj = pl["verification"]
                        delta["verification"] = {
                            "kind": pl.get("kind"),
                            "passed": bool(v_obj.get("passed")),
                            "exit_status": v_obj.get("exit_status"),
                            "command": v_obj.get("command", ""),
                            "notes": v_obj.get("notes", ""),
                        }
                    elif et == "tool_called":
                        delta["tool_call"] = str(pl.get("tool_name", ""))
                    elif et == "run_completed":
                        delta["completed"] = True
                    compact_events.append(
                        {
                            "seq": ev.sequence,
                            "phase": ev.phase.value,
                            "type": et,
                            "message": ev.message[:320],
                            "timestamp": ev.timestamp,
                            "delta": delta,
                        }
                    )
            except Exception:
                compact_events = []

        # Also attach probe/evidence stdout excerpts from persisted RawEvidenceArtifacts
        evidence_outputs: dict[str, dict[str, Any]] = {}
        ev_dir = rp.parent / "evidence"
        for ev_rec in report.evidence_records:
            ref = ev_rec.artifact_ref
            if not ref:
                continue
            cand_file = Path(ref) if Path(ref).is_file() else (ev_dir / f"{ref}.json")
            if not cand_file.is_file() and ref.endswith(".json"):
                cand_file = ev_dir / ref
            if cand_file.is_file():
                try:
                    art_json = json.loads(cand_file.read_text(encoding="utf-8"))
                    evidence_outputs[ev_rec.evidence_id] = {
                        "tool_name": art_json.get("tool_name", ""),
                        "exit_status": art_json.get("exit_status", ev_rec.exit_status),
                        "stdout": str(art_json.get("raw_stdout", ""))[:2000],
                        "stderr": str(art_json.get("raw_stderr", ""))[:1200],
                    }
                except Exception:
                    continue

        records.append(
            {
                "run_id": report.run_id,
                "report": report.model_dump(mode="json"),
                "events": compact_events,
                "evidence_outputs": evidence_outputs,
            }
        )
        if len(records) >= max_runs:
            break

    # Prioritize live verified Escalated / HypoCode runs first so judges immediately see real causal investigations
    records.sort(
        key=lambda item: (
            1 if item["report"].get("is_scripted_provider") else 0,
            0 if item["report"].get("final_status") == "verified_fixed" else 1,
            0 if item["report"].get("strategy") in ("escalated", "hypocode") else 1,
            0 if item["report"].get("source_type") == "real_world" else 1,
            item["run_id"],
        )
    )
    return records


def _load_tournament_summaries(artifacts_dir: Path) -> list[dict[str, Any]]:
    """Load Cycle 4 budget-matched multi-arm tournament & GPU Joule summaries."""
    benches_dir = artifacts_dir / "benchmarks"
    if not benches_dir.is_dir():
        return []
    summaries: list[dict[str, Any]] = []
    for tp in sorted(benches_dir.glob("*/tournament_summary.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            summaries.append(json.loads(tp.read_text(encoding="utf-8")))
        except Exception:
            continue
    return summaries


def _load_selector_studies(artifacts_dir: Path) -> list[dict[str, Any]]:
    """Load Cycle 4–5 experiment-selection study summaries."""
    benches_dir = artifacts_dir / "benchmarks"
    if not benches_dir.is_dir():
        return []
    studies: list[dict[str, Any]] = []
    for sp in sorted(benches_dir.glob("*/natural_selector_summary.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            studies.append(json.loads(sp.read_text(encoding="utf-8")))
        except Exception:
            continue
    return studies


def build_workbench_bundle(config: HypoCodeConfig, *, live_server: bool = False) -> dict[str, Any]:
    """Assemble full JSON data bundle for the browser workbench."""
    repo = DatasetRepository(config.datasets_dir)
    cases = [c.model_dump(mode="json") for c in repo.list_cases()]
    benchmarks = [b.model_dump(mode="json") for b in load_benchmark_summaries(config.artifacts_dir)]
    tournaments = _load_tournament_summaries(config.artifacts_dir)
    selector_studies = _load_selector_studies(config.artifacts_dir)
    runs = _collect_recorded_runs(config.artifacts_dir, max_runs=56)
    ollama_models = discover_ollama_models(config.ollama_base_url, timeout_seconds=1.5) if live_server else []
    auto_kind, auto_model = (
        resolve_auto_provider_spec(config, probe_timeout_seconds=1.5)
        if live_server
        else (ProviderKind.SCRIPTED, "static-replay-bundle")
    )

    return {
        "live_server": live_server,
        "default_provider": auto_kind.value,
        "default_model": auto_model,
        "ollama_models": ollama_models,
        "cases": cases,
        "benchmarks": benchmarks,
        "tournaments": tournaments,
        "selector_studies": selector_studies,
        "runs": runs,
    }


_WORKBENCH_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>HypoCode — Autonomous Scientific Debugging Workbench</title>
  <style>
    :root {
      --bg: #070b14;
      --panel: #0f172a;
      --panel-alt: #131e35;
      --border: #1e293b;
      --text: #e2e8f0;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --green: #22c55e;
      --red: #ef4444;
      --amber: #f59e0b;
      --purple: #a855f7;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, sans-serif;
      line-height: 1.5;
    }
    header {
      background: linear-gradient(90deg, #0b1325 0%, #111c38 100%);
      border-bottom: 1px solid var(--border);
      padding: 16px 24px;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }
    .brand-title { font-size: 1.2rem; font-weight: 700; color: #f8fafc; letter-spacing: -0.01em; }
    .brand-sub { font-size: 0.84rem; color: var(--muted); }
    .mode-pill {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 5px 12px;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 700;
      letter-spacing: 0.02em;
    }
    .pill-live { background: rgba(34, 197, 94, 0.16); color: #86efac; border: 1px solid rgba(34, 197, 94, 0.4); }
    .pill-replay { background: rgba(56, 189, 248, 0.16); color: #7dd3fc; border: 1px solid rgba(56, 189, 248, 0.4); }
    .pill-scripted { background: rgba(245, 158, 11, 0.18); color: #fcd34d; border: 1px solid rgba(245, 158, 11, 0.45); }
    .pill-fail { background: rgba(239, 68, 68, 0.18); color: #fca5a5; border: 1px solid rgba(239, 68, 68, 0.45); }

    nav.top-tabs {
      display: flex;
      gap: 8px;
      padding: 10px 24px;
      background: #0a1020;
      border-bottom: 1px solid var(--border);
      overflow-x: auto;
    }
    nav.top-tabs button {
      background: transparent;
      color: var(--muted);
      border: 1px solid transparent;
      padding: 8px 16px;
      border-radius: 6px;
      font-weight: 600;
      cursor: pointer;
      font-size: 0.9rem;
    }
    nav.top-tabs button.active {
      background: var(--panel);
      color: var(--accent);
      border-color: var(--border);
    }

    main { max-width: 1440px; margin: 0 auto; padding: 20px 24px 48px; }
    .tab-view { display: none; }
    .tab-view.active { display: block; }

    .controls-bar {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 14px 16px;
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
      align-items: center;
      margin-bottom: 16px;
    }
    select, input, button.btn {
      background: #090e1a;
      color: var(--text);
      border: 1px solid #334155;
      border-radius: 6px;
      padding: 7px 11px;
      font-size: 0.86rem;
    }
    button.btn {
      cursor: pointer;
      font-weight: 600;
      background: #1e293b;
    }
    button.btn-primary {
      background: #0284c7;
      border-color: #38bdf8;
      color: #fff;
    }
    button.btn:disabled { opacity: 0.5; cursor: not-allowed; }

    .honesty-banner {
      padding: 10px 14px;
      border-radius: 8px;
      margin-bottom: 16px;
      font-size: 0.85rem;
      border-left: 4px solid var(--accent);
      background: var(--panel-alt);
      color: #cbd5e1;
    }
    .honesty-banner.scripted-warn {
      border-left-color: var(--amber);
      background: #2c1a06;
      color: #fde68a;
    }

    .grid-2 {
      display: grid;
      grid-template-columns: 1.05fr 0.95fr;
      gap: 16px;
    }
    @media (max-width: 980px) { .grid-2 { grid-template-columns: 1fr; } }

    .card {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 16px;
      margin-bottom: 16px;
    }
    .card h3 {
      margin: 0 0 10px;
      font-size: 0.96rem;
      color: #f8fafc;
      display: flex;
      justify-content: space-between;
      align-items: center;
    }
    .kpi-row {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(145px, 1fr));
      gap: 10px;
      margin-bottom: 16px;
    }
    .kpi {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 10px 12px;
    }
    .kpi .k-label { font-size: 0.73rem; color: var(--muted); text-transform: uppercase; }
    .kpi .k-val { font-size: 1.08rem; font-weight: 700; margin-top: 3px; font-family: ui-monospace, Consolas, monospace; }

    .hyp-item, .exp-item {
      background: var(--panel-alt);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 12px;
      margin-bottom: 10px;
    }
    .weight-track {
      height: 7px;
      background: #090d16;
      border-radius: 4px;
      overflow: hidden;
      margin: 7px 0;
    }
    .weight-fill { height: 100%; background: var(--accent); transition: width 0.25s ease; }
    pre, code {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 0.82rem;
    }
    pre {
      background: #060911;
      border: 1px solid #1e293b;
      border-radius: 6px;
      padding: 10px 12px;
      overflow-x: auto;
      white-space: pre-wrap;
      word-break: break-word;
      margin: 8px 0 0;
    }
    .diff-add { color: #86efac; }
    .diff-del { color: #fca5a5; }
    .diff-hdr { color: #7dd3fc; }

    table { width: 100%; border-collapse: collapse; font-size: 0.84rem; }
    th, td { padding: 9px 10px; border-bottom: 1px solid var(--border); text-align: left; vertical-align: top; }
    th { background: #141f38; color: #cbd5e1; font-weight: 600; }
    .step-timeline { max-height: 270px; overflow-y: auto; font-size: 0.82rem; }
    .step-row { padding: 5px 8px; border-bottom: 1px solid #172033; cursor: pointer; }
    .step-row.current { background: rgba(56, 189, 248, 0.15); border-left: 3px solid var(--accent); }
    .muted { color: var(--muted); font-size: 0.82rem; }
  </style>
</head>
<body>
  <header>
    <div>
      <div class="brand-title">HypoCode — Hypothesis-Driven Scientific Debugging Agent</div>
      <div class="brand-sub">AOU AI Summit 2026 Hackathon • Track: Agentic AI &amp; Autonomous Intelligent Systems • Theme: Sustainable Innovation</div>
    </div>
    <div id="server-mode-badge"></div>
  </header>

  <nav class="top-tabs" role="tablist">
    <button class="active" data-tab="view-inspector">1. Scientific Investigation Explorer</button>
    <button data-tab="view-benchmarks">2. Multi-Strategy Benchmarks &amp; Sustainability</button>
    <button data-tab="view-cases">3. 32-Case Dataset Catalog (Seeded + 5-Repo BugsInPy)</button>
    <button data-tab="view-live" id="tab-btn-live">4. Run Live Investigation</button>
  </nav>

  <main>
    <!-- TAB 1: INVESTIGATION EXPLORER -->
    <section id="view-inspector" class="tab-view active">
      <div class="controls-bar">
        <label for="run-select"><strong>Recorded Run:</strong></label>
        <select id="run-select" style="min-width:340px;"></select>
        <button class="btn" id="btn-step-prev">◀ Prev Event</button>
        <button class="btn" id="btn-step-play">▶ Play Timeline</button>
        <button class="btn" id="btn-step-next">Next Event ▶</button>
        <button class="btn" id="btn-step-end">Jump to Final Report ⏭</button>
        <span id="step-counter" class="muted"></span>
      </div>

      <div id="run-honesty-banner" class="honesty-banner"></div>
      <div id="run-kpis" class="kpi-row"></div>

      <div class="grid-2">
        <div>
          <div class="card">
            <h3><span>Bug Report &amp; Reproduction</span><span id="run-case-pill"></span></h3>
            <div id="bug-report-box" style="font-size:0.9rem;"></div>
            <div class="muted" id="repro-cmd-box" style="margin-top:6px;"></div>
          </div>

          <div class="card">
            <h3><span>Competing Hypotheses &amp; Approximate Decision Weights</span><span class="muted" id="entropy-pill">Includes open-world H_UNK</span></h3>
            <div class="muted" style="margin-bottom:8px;">Note: Weights are internal decision-theoretic quantities for ranking EIG/Cost, not calibrated probabilities of truth.</div>
            <div id="hypotheses-list"></div>
          </div>

          <div class="card">
            <h3><span>FSM Event Replay Timeline</span><span class="muted">Click any event</span></h3>
            <div id="timeline-list" class="step-timeline"></div>
          </div>
        </div>

        <div>
          <div class="card">
            <h3><span>Diagnostic Experiments (Ranked by Score = EIG / Cost)</span></h3>
            <div id="experiments-list"></div>
          </div>

          <div class="card">
            <h3><span>Verified Root-Cause Explanation &amp; Clean-Room Git Patch</span><span id="verify-badge"></span></h3>
            <div id="root-cause-box" style="font-size:0.88rem; margin-bottom:8px;"></div>
            <pre id="patch-box"></pre>
            <div id="verification-details" class="muted" style="margin-top:8px;"></div>
          </div>
        </div>
      </div>
    </section>

    <!-- TAB 2: BENCHMARKS & SUSTAINABILITY -->
    <section id="view-benchmarks" class="tab-view">
      <div class="card" id="tournaments-card" style="display:none;">
        <h3><span>Cycle 4–5 Adaptive Debugging, External Baseline (<code>mini-swe-agent</code>) &amp; GPU Energy Tournaments</span></h3>
        <div class="controls-bar" style="margin-bottom:10px;">
          <label for="tourn-select"><strong>Tournament Suite:</strong></label>
          <select id="tourn-select" style="min-width:360px;"></select>
          <span id="tourn-meta" class="muted"></span>
        </div>
        <p class="muted" style="margin-top:0;">
          Hard-budget-enforced comparisons across pinned external <code>SWE-agent/mini-swe-agent</code> (<code>04d809ce</code>), local 3-stage <code>agentless_direct_retry</code>, downstream diagnostic handoffs (<code>H3</code>), and adaptive escalation (<code>hypocode_escalated</code>) with direct <code>nvidia-smi</code> GPU power integration (Joules).
        </p>
        <div style="overflow-x:auto;"><table id="tourn-table"></table></div>
      </div>

      <div class="card" id="selectors-card" style="display:none;">
        <h3><span>Cycle 5 Snapshot-Forked Natural Candidate &amp; Validity-Gated Selection Study</span></h3>
        <p class="muted" style="margin-top:0;">
          Conditional post-snapshot comparison across 5 cases (<code>N=25</code> runs; excludes shared pre-fork snapshot capture tokens/Joules; tool durations calibrated at tool-class level). Isolates pre-execution static validity pruning + selection policy.
        </p>
        <div style="overflow-x:auto;"><table id="selectors-table"></table></div>
      </div>

      <div class="controls-bar">
        <label for="bench-select"><strong>Benchmark Suite:</strong></label>
        <select id="bench-select" style="min-width:340px;"></select>
        <span id="bench-meta" class="muted"></span>
      </div>
      <div id="bench-honesty-banner" class="honesty-banner"></div>

      <div class="card">
        <h3><span>Controlled Three-Strategy Comparison (Explicit Denominators)</span></h3>
        <div style="overflow-x:auto;"><table id="bench-rates-table"></table></div>
      </div>

      <div class="card">
        <h3><span>Sustainable AI &amp; Resource-Efficiency Accounting (All Attempted Runs Included)</span></h3>
        <p class="muted" style="margin-top:0;">
          Accounts for ALL runs (including failed and inconclusive attempts) rather than cherry-picking successful runs.
          Token reductions measure computational inference volume and local-hardware accessibility; they are NOT equated directly to physical energy or carbon emissions.
        </p>
        <div style="overflow-x:auto;"><table id="bench-efficiency-table"></table></div>
      </div>
    </section>

    <!-- TAB 3: DATASET CATALOG -->
    <section id="view-cases" class="tab-view">
      <div class="card">
        <h3><span>32 Reproducible Benchmark Cases (5 Dev Seeded • 10 Held-Out Seeded • 17 Held-Out Real-World BugsInPy)</span></h3>
        <p class="muted" style="margin-top:0;">
          Spans 5 real open-source Python repositories (<code>PySnooper</code>, <code>cookiecutter</code>, <code>youtube-dl</code>, <code>tqdm</code>, <code>black</code>) alongside 15 controlled seeded multi-module projects. Reference patches, root-cause ground truth, and hidden regression suites live strictly in <code>datasets/.evaluator_vault/</code> outside agent workspaces.
        </p>
        <div style="overflow-x:auto;"><table id="cases-table"></table></div>
      </div>
    </section>

    <!-- TAB 4: LIVE EXECUTION -->
    <section id="view-live" class="tab-view">
      <div class="card">
        <h3><span>Launch Live Autonomous Investigation</span></h3>
        <div id="live-unavailable-note" class="honesty-banner scripted-warn" style="display:none;">
          <strong>STATIC HOSTED DEMO BUNDLE:</strong> You are viewing the zero-backend static HTML export (safe for GitHub Pages / screening links without exposing untrusted code execution).
          All recorded runs in Tab 1 &amp; Tab 2 come from real persisted <code>events.jsonl</code> and <code>report.json</code> artifacts.
          To trigger new live runs in your browser, start locally with: <code>hypocode web --port 8765</code>.
        </div>
        <div id="live-form-box">
          <div class="controls-bar">
            <label>Case: <select id="live-case-select"></select></label>
            <label>Strategy:
              <select id="live-strategy-select">
                <option value="escalated">escalated (Fast Pass → Triggered Scientific Escalation)</option>
                <option value="hypocode">hypocode (Standalone EIG / Cost)</option>
                <option value="agentless">agentless (Agentless-Style Local Baseline)</option>
                <option value="hypothesis">hypothesis (LLM Selection)</option>
                <option value="conventional">conventional (Unstructured Loop)</option>
              </select>
            </label>
            <label>Provider:
              <select id="live-provider-select">
                <option value="auto">auto (Real LLM if available)</option>
                <option value="ollama">ollama (Local)</option>
                <option value="openai_compatible">openai_compatible</option>
                <option value="scripted">scripted (Deterministic Smoke Test)</option>
              </select>
            </label>
            <label>Model: <input id="live-model-input" value="" placeholder="auto / qwen2.5-coder:7b" /></label>
            <button class="btn btn-primary" id="btn-launch-live">🚀 Run Live Investigation</button>
          </div>
          <pre id="live-status-log">Ready. Select a case and click "Run Live Investigation" to execute inside a disposable Git sandbox + clean-room verifier.</pre>
        </div>
      </div>
    </section>
  </main>

  <script id="hypocode-bundle" type="application/json">__HYPOCODE_BUNDLE_JSON__</script>
  <script>
    const BUNDLE = JSON.parse(document.getElementById('hypocode-bundle').textContent);
    let currentRunIdx = 0;
    let currentStepIdx = -1;
    let playTimer = null;

    function esc(s) {
      return String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }
    function fmtNum(v, digits = 2, suffix = '') {
      if (v === null || v === undefined) return 'null';
      return (typeof v === 'number' ? v.toFixed(digits) : v) + suffix;
    }
    function fmtRate(rm) {
      if (!rm || rm.rate === null || rm.rate === undefined || !rm.denominator) {
        return `N/A (${rm?.numerator ?? 0}/${rm?.denominator ?? 0})`;
      }
      return `${(rm.rate * 100).toFixed(1)}% (${rm.numerator}/${rm.denominator})`;
    }
    function statusPill(status, scripted = false) {
      const s = String(status || '').toLowerCase();
      if (s === 'verified_fixed' || s === 'supported' || s === 'completed') {
        return `<span class="mode-pill pill-live">✓ ${esc(status)}</span>`;
      }
      if (s === 'visible_tests_passed' || s === 'investigating') {
        return `<span class="mode-pill pill-replay">● ${esc(status)}</span>`;
      }
      if (s === 'contradicted' || s === 'failed_verification' || s === 'infrastructure_error' || s === 'failed') {
        return `<span class="mode-pill pill-fail">✗ ${esc(status)}</span>`;
      }
      return `<span class="mode-pill pill-scripted">? ${esc(status || 'untested')}</span>`;
    }
    function colorDiff(diffText) {
      if (!diffText || !diffText.trim()) return '<span class="muted">(no source patch generated)</span>';
      return diffText.split('\\n').map(line => {
        if (line.startsWith('+++') || line.startsWith('---') || line.startsWith('@@') || line.startsWith('diff --git')) {
          return `<span class="diff-hdr">${esc(line)}</span>`;
        }
        if (line.startsWith('+')) return `<span class="diff-add">${esc(line)}</span>`;
        if (line.startsWith('-')) return `<span class="diff-del">${esc(line)}</span>`;
        return esc(line);
      }).join('\\n');
    }

    // Tabs
    document.querySelectorAll('nav.top-tabs button').forEach(btn => {
      btn.addEventListener('click', () => {
        document.querySelectorAll('nav.top-tabs button').forEach(b => b.classList.remove('active'));
        document.querySelectorAll('.tab-view').forEach(v => v.classList.remove('active'));
        btn.classList.add('active');
        document.getElementById(btn.dataset.tab).classList.add('active');
      });
    });

    function validityBadge(v) {
      const s = String(v || '').toLowerCase();
      if (s === 'valid_evidence') return '<span class="mode-pill pill-live" style="margin-left:6px;">✓ VALID EVIDENCE</span>';
      if (s === 'non_diagnostic') return '<span class="mode-pill pill-fail" style="margin-left:6px;">⚠ NON-DIAGNOSTIC (IGNORED)</span>';
      if (s === 'insufficient_evidence') return '<span class="mode-pill pill-scripted" style="margin-left:6px;">● INSUFFICIENT EVIDENCE</span>';
      if (s === 'execution_failed') return '<span class="mode-pill pill-fail" style="margin-left:6px;">✗ EXECUTION FAILED</span>';
      return '';
    }

    function initHeader() {
      const badge = document.getElementById('server-mode-badge');
      const liveTabBtn = document.getElementById('tab-btn-live');
      if (BUNDLE.live_server) {
        badge.innerHTML = `<span class="mode-pill pill-live">● LIVE LOCAL / CONTAINERIZED AGENT (${esc(BUNDLE.default_provider)} / ${esc(BUNDLE.default_model)})</span>`;
        document.getElementById('live-model-input').value = BUNDLE.default_model || '';
      } else {
        badge.innerHTML = `<span class="mode-pill pill-replay">◉ STATIC HISTORICAL REPLAY — NOT A LIVE SERVER AGENT (${BUNDLE.runs.length} recorded runs)</span>`;
        if (liveTabBtn) liveTabBtn.textContent = '4. Run Live Locally (CLI Instructions)';
        document.getElementById('live-unavailable-note').style.display = 'block';
        document.getElementById('btn-launch-live').disabled = true;
      }
    }

    function populateRuns() {
      const sel = document.getElementById('run-select');
      sel.innerHTML = '';
      BUNDLE.runs.forEach((item, idx) => {
        const r = item.report;
        const modeTag = r.is_scripted_provider ? '[SCRIPTED SMOKE]' : `[LIVE: ${r.model_name}]`;
        const opt = document.createElement('option');
        opt.value = String(idx);
        opt.textContent = `${modeTag} ${r.case_id} • ${r.strategy} → ${r.final_status.toUpperCase()} (${r.run_id.slice(0, 28)})`;
        sel.appendChild(opt);
      });
      sel.onchange = () => {
        stopPlay();
        currentRunIdx = Number(sel.value);
        const evLen = (BUNDLE.runs[currentRunIdx]?.events || []).length;
        currentStepIdx = evLen > 0 ? evLen - 1 : -1;
        renderCurrentRun();
      };
      if (BUNDLE.runs.length > 0) {
        currentRunIdx = 0;
        currentStepIdx = (BUNDLE.runs[0].events || []).length - 1;
        renderCurrentRun();
      }
    }

    function computeEntropyBits(hyps) {
      if (!Array.isArray(hyps) || !hyps.length) return null;
      let hBits = 0.0;
      let activeMass = 0.0;
      for (const h of hyps) {
        if (String(h.status || '').toLowerCase() === 'contradicted') continue;
        const w = Number(h.weight || 0);
        if (w > 0) activeMass += w;
      }
      if (activeMass <= 0) return 0.0;
      for (const h of hyps) {
        if (String(h.status || '').toLowerCase() === 'contradicted') continue;
        const p = Number(h.weight || 0) / activeMass;
        if (p > 1e-12) hBits -= p * Math.log2(p);
      }
      return hBits;
    }

    function reconstructState(entry, stepIdx) {
      const r = entry.report;
      const evs = entry.events || [];
      if (!evs.length || stepIdx < 0 || stepIdx >= evs.length - 1) {
        const finalHyps = r.hypotheses || [];
        return {
          isFinal: true,
          status: r.final_status,
          hypotheses: finalHyps,
          entropyBits: computeEntropyBits(finalHyps),
          experiments: r.experiments || [],
          patch: r.final_patch || '',
          rootCause: r.root_cause_explanation || '',
          rootRefs: r.root_cause_evidence_refs || [],
          statusReason: r.status_reason || '',
          visVer: r.visible_verification || null,
          indVer: r.independent_verification || null,
          expsExecuted: (r.metrics || {}).experiments_executed ?? 0,
          toolCalls: (r.metrics || {}).tool_calls ?? 0,
        };
      }

      let hyps = [];
      let expsMap = new Map();
      let selectedExpId = null;
      let patch = '';
      let visVer = null;
      let indVer = null;
      let toolCalls = 0;
      let expsExecuted = 0;

      for (let i = 0; i <= stepIdx; i++) {
        const ev = evs[i];
        const d = ev.delta || {};
        if (d.tool_call) {
          toolCalls++;
          if (d.tool_call === 'reset_workspace') {
            patch = '';
          }
          if (ev.phase === 'execute_experiment' && selectedExpId && expsMap.has(selectedExpId)) {
            const cur = expsMap.get(selectedExpId);
            if (cur.status === 'Selected' || cur.status === 'Planned') {
              expsMap.set(selectedExpId, { ...cur, status: 'Running' });
            }
          }
        }
        if (Array.isArray(d.hypotheses)) {
          hyps = d.hypotheses.map(h => ({ ...h }));
        }
        if (Array.isArray(d.experiments)) {
          d.experiments.forEach(e => expsMap.set(e.id, { ...e }));
        }
        if (d.selected_experiment && d.selected_experiment.id) {
          selectedExpId = d.selected_experiment.id;
          expsMap.set(selectedExpId, { ...d.selected_experiment, status: 'Selected' });
        }
        if (d.evidence_update && d.evidence_update.experiment_id) {
          const eid = d.evidence_update.experiment_id;
          expsExecuted++;
          if (expsMap.has(eid)) {
            const prev = expsMap.get(eid);
            expsMap.set(eid, {
              ...prev,
              status: d.evidence_update.failed ? 'Failed' : 'Completed',
              actual_outcome: d.evidence_update.actual_outcome || prev.actual_outcome,
              assertion_matched: d.evidence_update.assertion_matched !== undefined ? d.evidence_update.assertion_matched : prev.assertion_matched,
              validity: d.evidence_update.validity || prev.validity,
              validity_reason: d.evidence_update.validity_reason || prev.validity_reason,
              executed_workspace_functions: d.evidence_update.executed_workspace_functions?.length ? d.evidence_update.executed_workspace_functions : prev.executed_workspace_functions,
              evidence_ref: d.evidence_update.evidence_id || prev.evidence_ref,
            });
          }
          selectedExpId = null;
        }
        if (ev.phase === 'propose_repair' || d.completed) {
          for (const [eid, expObj] of expsMap.entries()) {
            if (expObj.status === 'Planned') {
              expsMap.set(eid, { ...expObj, status: 'Skipped' });
            }
          }
        }
        if (typeof d.patch === 'string') {
          patch = d.patch;
        }
        if (d.verification) {
          if (d.verification.kind === 'independent') indVer = d.verification;
          else visVer = d.verification;
        }
      }

      return {
        isFinal: false,
        status: `in_progress (${evs[stepIdx].phase})`,
        hypotheses: hyps,
        entropyBits: computeEntropyBits(hyps),
        experiments: Array.from(expsMap.values()),
        patch,
        rootCause: '',
        rootRefs: [],
        statusReason: `Replaying step ${stepIdx + 1}/${evs.length}: ${evs[stepIdx].message}`,
        visVer,
        indVer,
        expsExecuted,
        toolCalls,
      };
    }

    function renderCurrentRun() {
      const entry = BUNDLE.runs[currentRunIdx];
      if (!entry) return;
      const r = entry.report;
      const evs = entry.events || [];
      const activeEv = (currentStepIdx >= 0 && currentStepIdx < evs.length) ? evs[currentStepIdx] : null;
      const snap = reconstructState(entry, currentStepIdx);

      document.getElementById('step-counter').textContent = evs.length
        ? `Event ${currentStepIdx + 1} / ${evs.length} • Phase: ${activeEv ? activeEv.phase : r.final_status}`
        : 'Final Report Snapshot';

      const banner = document.getElementById('run-honesty-banner');
      if (r.is_scripted_provider) {
        banner.className = 'honesty-banner scripted-warn';
        banner.innerHTML = `<strong>[SCRIPTED TEST PROVIDER — is_scripted_provider=true]</strong> Deterministic smoke trace validating FSM &amp; clean-room verifier plumbing. Not counted as live AI performance.`;
      } else {
        banner.className = 'honesty-banner';
        banner.innerHTML = `<strong>[RECORDED LIVE MODEL EXECUTION — is_scripted_provider=false]</strong> Provider: <code>${esc(r.provider_kind)}</code> • Model: <code>${esc(r.model_name)}</code> • Strategy: <code>${esc(r.strategy)}</code> • Split: <code>${esc(r.split)} (${esc(r.source_type)})</code>`;
      }

      const m = r.metrics || {};
      const tokStr = (m.total_tokens !== null && m.total_tokens !== undefined)
        ? `${m.total_tokens.toLocaleString()} (${m.input_tokens ?? 0} in / ${m.output_tokens ?? 0} out)`
        : 'null (unavailable)';
      document.getElementById('run-kpis').innerHTML = `
        <div class="kpi"><div class="k-label">${snap.isFinal ? 'Final Status' : 'Replay Step Status'}</div><div class="k-val">${statusPill(snap.status)}</div></div>
        <div class="kpi"><div class="k-label">Experiments</div><div class="k-val">${snap.expsExecuted} / ${m.experiments_executed ?? 0}</div></div>
        <div class="kpi"><div class="k-label">Tool Calls (Step / Total)</div><div class="k-val">${snap.toolCalls} / ${m.tool_calls ?? 0}</div></div>
        <div class="kpi"><div class="k-label">Source Edits (Final)</div><div class="k-val">${m.source_code_edits ?? 0}</div></div>
        <div class="kpi"><div class="k-label">Total Duration</div><div class="k-val">${fmtNum(m.total_duration_seconds, 2, 's')}</div></div>
        <div class="kpi"><div class="k-label">Run Tokens</div><div class="k-val" style="font-size:0.86rem;">${esc(tokStr)}</div></div>
      `;

      document.getElementById('run-case-pill').innerHTML = `<code>${esc(r.case_id)}</code>`;
      document.getElementById('bug-report-box').textContent = r.bug_report || '';
      document.getElementById('repro-cmd-box').innerHTML = `Reproduction command: <code>${esc(r.reproduction_command)}</code>`;

      // Hypotheses (state at selected replay step)
      const hyps = snap.hypotheses || [];
      const entText = (snap.entropyBits !== null && snap.entropyBits !== undefined)
        ? `Shannon Entropy H = ${snap.entropyBits.toFixed(3)} bits • Includes open-world H_UNK`
        : 'Includes open-world H_UNK';
      document.getElementById('entropy-pill').textContent = entText;
      document.getElementById('hypotheses-list').innerHTML = hyps.length ? hyps.map(h => {
        const pct = Math.max(0, Math.min(100, (h.weight || 0) * 100));
        const supp = (h.supporting_observations || []).map(o => `<div style="color:#86efac;font-size:0.8rem;">+ ${esc(o)}</div>`).join('');
        const contra = (h.contradicting_observations || []).map(o => `<div style="color:#fca5a5;font-size:0.8rem;">− ${esc(o)}</div>`).join('');
        return `
          <div class="hyp-item">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
              <strong>${esc(h.id)} ${h.is_unknown_placeholder ? '(Open-World Unknown Placeholder)' : ''}</strong>
              <span>${statusPill(h.status)} <code style="margin-left:6px;">w=${fmtNum(h.weight, 3)}</code></span>
            </div>
            <div class="weight-track"><div class="weight-fill" style="width:${pct.toFixed(1)}%"></div></div>
            <div style="font-size:0.86rem;">${esc(h.description)}</div>
            ${(h.suspected_files || []).length ? `<div class="muted" style="margin-top:4px;">Files: <code>${esc(h.suspected_files.join(', '))}</code> • Functions: <code>${esc((h.suspected_functions || []).join(', '))}</code></div>` : ''}
            ${supp}${contra}
          </div>`;
      }).join('') : `<div class="muted">${r.strategy === 'conventional' ? 'Strategy A (`conventional`) executes without structured hypotheses or H_UNK tracking.' : 'No hypotheses formulated yet at this replay step (awaiting HYPOTHESIZE phase).'}</div>`;

      // Experiments (state at selected replay step)
      const exps = snap.experiments || [];
      const evOut = entry.evidence_outputs || {};
      document.getElementById('experiments-list').innerHTML = exps.length ? exps.map(e => {
        const rawOut = e.evidence_ref && evOut[e.evidence_ref] ? evOut[e.evidence_ref] : null;
        return `
          <div class="exp-item">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
              <strong>${esc(e.id)}: ${esc(e.title)}</strong>
              <span>${statusPill(e.status)}${validityBadge(e.validity)}</span>
            </div>
            <div class="muted" style="margin:4px 0;">
              EIG: <code>${fmtNum(e.expected_information_gain, 3)} bits</code> •
              Est. Cost: <code>${fmtNum(e.estimated_cost, 2)}</code> •
              Selection Score (EIG/Cost): <code>${fmtNum(e.selection_score, 3)}</code> •
              Tool: <code>${esc(e.tool_name)}</code>
            </div>
            <div style="font-size:0.84rem;"><strong>Tests:</strong> ${esc(e.what_is_tested)}</div>
            <div style="font-size:0.82rem;margin-top:3px;"><strong>Observable Check:</strong> <code>${esc(e.observable_check?.kind)}(${esc(e.observable_check?.value)})</code> → <code>${esc(e.actual_outcome || 'not yet executed at this step')}</code>${e.assertion_matched !== null && e.assertion_matched !== undefined ? ` (matched=${e.assertion_matched})` : ''}</div>
            ${e.validity_reason ? `<div class="muted" style="margin-top:3px;"><strong>Scientific Validity:</strong> ${esc(e.validity_reason)}</div>` : ''}
            ${(e.executed_workspace_functions || []).length ? `<div class="muted" style="margin-top:2px;"><strong>Runtime Traced Functions:</strong> <code>${esc(e.executed_workspace_functions.slice(0, 5).join(', '))}</code></div>` : ''}
            ${e.probe_code ? `<details style="margin-top:6px;"><summary class="muted" style="cursor:pointer;">View isolated probe code &amp; raw execution output</summary><pre>${esc(e.probe_code)}</pre>${rawOut ? `<pre>Exit=${rawOut.exit_status}\\nSTDOUT:\\n${esc(rawOut.stdout)}${rawOut.stderr ? '\\nSTDERR:\\n' + esc(rawOut.stderr) : ''}</pre>` : ''}</details>` : ''}
          </div>`;
      }).join('') : '<div class="muted">No diagnostic experiments planned yet at this replay step.</div>';

      // Root cause & patch (state at selected replay step)
      document.getElementById('root-cause-box').innerHTML = snap.rootCause
        ? `<strong>Diagnosis:</strong> ${esc(snap.rootCause)}<br><span class="muted">Evidence refs: <code>${esc(snap.rootRefs.join(', ') || 'none')}</code></span>`
        : `<span class="muted">${esc(snap.statusReason || 'Investigation in progress...')}</span>`;
      document.getElementById('patch-box').innerHTML = colorDiff(snap.patch || '');

      const ind = snap.indVer;
      const vis = snap.visVer;
      document.getElementById('verify-badge').innerHTML = ind
        ? (ind.passed ? '<span class="mode-pill pill-live">✓ Clean-Room Hidden Suite PASSED</span>' : '<span class="mode-pill pill-fail">✗ Clean-Room Suite FAILED</span>')
        : (vis && vis.passed ? '<span class="mode-pill pill-replay">● Visible Tests Passed</span>' : '');
      document.getElementById('verification-details').textContent = ind
        ? `Independent Verifier: ${ind.notes || ''} (${ind.command})`
        : (vis ? `Visible Tests: exit=${vis.exit_status} (${vis.command})` : 'Verification not yet executed at this step.');

      // Timeline
      const tl = document.getElementById('timeline-list');
      tl.innerHTML = evs.map((ev, idx) => `
        <div class="step-row ${idx === currentStepIdx ? 'current' : ''}" data-idx="${idx}">
          <code>#${ev.seq}</code> <strong>[${esc(ev.phase)}]</strong> ${esc(ev.message)}
        </div>
      `).join('');
      tl.querySelectorAll('.step-row').forEach(row => {
        row.onclick = () => {
          stopPlay();
          currentStepIdx = Number(row.dataset.idx);
          renderCurrentRun();
        };
      });
    }

    function stopPlay() {
      if (playTimer) { clearInterval(playTimer); playTimer = null; }
      document.getElementById('btn-step-play').textContent = '▶ Play Timeline';
    }
    document.getElementById('btn-step-prev').onclick = () => {
      stopPlay();
      if (currentStepIdx > 0) { currentStepIdx--; renderCurrentRun(); }
    };
    document.getElementById('btn-step-next').onclick = () => {
      stopPlay();
      const evs = BUNDLE.runs[currentRunIdx]?.events || [];
      if (currentStepIdx < evs.length - 1) { currentStepIdx++; renderCurrentRun(); }
    };
    document.getElementById('btn-step-end').onclick = () => {
      stopPlay();
      const evs = BUNDLE.runs[currentRunIdx]?.events || [];
      currentStepIdx = evs.length - 1;
      renderCurrentRun();
    };
    document.getElementById('btn-step-play').onclick = () => {
      if (playTimer) { stopPlay(); return; }
      const evs = BUNDLE.runs[currentRunIdx]?.events || [];
      if (!evs.length) return;
      if (currentStepIdx >= evs.length - 1) currentStepIdx = 0;
      document.getElementById('btn-step-play').textContent = '⏸ Pause';
      playTimer = setInterval(() => {
        if (currentStepIdx < evs.length - 1) {
          currentStepIdx++;
          renderCurrentRun();
        } else {
          stopPlay();
        }
      }, 380);
    };

    function populateBenchmarks() {
      const sel = document.getElementById('bench-select');
      sel.innerHTML = '';
      // Prefer live benchmarks with the highest total verified fixes first
      const sumFixes = (b) => (b.strategy_metrics || []).reduce((acc, sm) => acc + (sm.verified_repair_rate?.numerator || 0), 0);
      const sorted = [...BUNDLE.benchmarks].sort((a, b) => {
        if (a.is_scripted_smoke_benchmark !== b.is_scripted_smoke_benchmark) {
          return a.is_scripted_smoke_benchmark ? 1 : -1;
        }
        return sumFixes(b) - sumFixes(a);
      });
      BUNDLE.benchmarks = sorted;
      sorted.forEach((b, idx) => {
        const opt = document.createElement('option');
        opt.value = String(idx);
        const tag = b.is_scripted_smoke_benchmark ? '[SCRIPTED SMOKE]' : `[LIVE: ${b.model_name}]`;
        opt.textContent = `${tag} ${b.benchmark_id} • split=${b.split} • repeats=${b.repeats}`;
        sel.appendChild(opt);
      });
      sel.onchange = () => renderBenchmark(Number(sel.value));
      if (sorted.length > 0) renderBenchmark(0);
    }

    function renderBenchmark(idx) {
      const b = BUNDLE.benchmarks[idx];
      if (!b) return;
      document.getElementById('bench-meta').textContent = `Provider: ${b.provider_kind} / ${b.model_name} • Created: ${b.created_at}`;
      const banner = document.getElementById('bench-honesty-banner');
      if (b.is_scripted_smoke_benchmark) {
        banner.className = 'honesty-banner scripted-warn';
        banner.innerHTML = `<strong>[SCRIPTED SMOKE SUITE]</strong> Deterministic infrastructure check only — excluded from live model claims.`;
      } else {
        banner.className = 'honesty-banner';
        banner.innerHTML = `<strong>[LIVE EMPIRICAL BENCHMARK]</strong> ${esc(b.engineering_split_disclaimer || '')}`;
      }

      const sms = b.strategy_metrics || [];
      document.getElementById('bench-rates-table').innerHTML = `
        <thead><tr>
          <th>Strategy</th><th>Total</th><th>Eligible</th><th>Infra Err</th>
          <th>Verified Repair</th><th>Root-Cause Localized</th><th>Inconclusive</th>
          <th>Mean Exps</th><th>Mean Tools</th><th>Mean Model Calls</th><th>Mean Edits</th><th>Mean Time</th>
        </tr></thead>
        <tbody>${sms.map(sm => `
          <tr>
            <td><code>${esc(sm.strategy)}</code></td>
            <td>${sm.total_runs}</td>
            <td>${sm.eligible_runs_denominator}</td>
            <td>${sm.infrastructure_failures}</td>
            <td><strong>${fmtRate(sm.verified_repair_rate)}</strong></td>
            <td>${fmtRate(sm.root_cause_localization_rate)}</td>
            <td>${fmtRate(sm.inconclusive_rate)}</td>
            <td>${fmtNum(sm.mean_experiments)}</td>
            <td>${fmtNum(sm.mean_tool_calls)}</td>
            <td>${fmtNum(sm.mean_model_calls)}</td>
            <td>${fmtNum(sm.mean_source_code_edits)}</td>
            <td>${fmtNum(sm.mean_total_duration_seconds, 1, 's')}</td>
          </tr>`).join('')}
        </tbody>`;

      document.getElementById('bench-efficiency-table').innerHTML = `
        <thead><tr>
          <th>Strategy</th><th>Verified Fixes (All Runs)</th><th>Total Tokens (All Runs)</th>
          <th>Tokens / Verified Fix</th><th>Total Time (All Runs)</th><th>Seconds / Verified Fix</th>
          <th>Model Calls / Verified Fix</th><th>Wasted Edits (Unverified)</th>
        </tr></thead>
        <tbody>${sms.map(sm => {
          const allTok = sm.total_tokens_all_runs ?? ((sm.total_input_tokens !== null && sm.total_input_tokens !== undefined) ? (sm.total_input_tokens + (sm.total_output_tokens || 0)) : null);
          const fixes = sm.verified_repair_rate?.numerator ?? 0;
          const tokPerFix = sm.tokens_per_verified_repair ?? (fixes > 0 && allTok !== null ? allTok / fixes : null);
          return `
          <tr>
            <td><code>${esc(sm.strategy)}</code></td>
            <td><strong>${fixes} / ${sm.total_runs}</strong></td>
            <td>${allTok !== null ? allTok.toLocaleString() : 'null'}</td>
            <td><strong>${tokPerFix !== null ? Math.round(tokPerFix).toLocaleString() : 'N/A (0 fixes)'}</strong></td>
            <td>${fmtNum(sm.total_duration_all_runs_seconds || ((sm.mean_total_duration_seconds || 0) * sm.eligible_runs_denominator), 1, 's')}</td>
            <td>${sm.seconds_per_verified_repair !== null && sm.seconds_per_verified_repair !== undefined ? fmtNum(sm.seconds_per_verified_repair, 1, 's') : 'N/A'}</td>
            <td>${sm.model_calls_per_verified_repair !== null && sm.model_calls_per_verified_repair !== undefined ? fmtNum(sm.model_calls_per_verified_repair, 2) : 'N/A'}</td>
            <td>${sm.wasted_source_edits_unverified ?? 'N/A'}</td>
          </tr>`;
        }).join('')}
        </tbody>`;
    }

    function populateCases() {
      const cs = BUNDLE.cases || [];
      document.getElementById('cases-table').innerHTML = `
        <thead><tr><th>Case ID</th><th>Split</th><th>Source</th><th>Category</th><th>Title</th><th>Reproduction Command</th></tr></thead>
        <tbody>${cs.map(c => `
          <tr>
            <td><code>${esc(c.case_id)}</code></td>
            <td>${esc(c.split)}</td>
            <td><code>${esc(c.source_type)}</code></td>
            <td>${esc(c.category)}</td>
            <td><strong>${esc(c.title)}</strong><div class="muted">${esc(c.bug_report)}</div></td>
            <td><code>${esc(c.reproduction_command)}</code></td>
          </tr>`).join('')}
        </tbody>`;

      const liveCaseSel = document.getElementById('live-case-select');
      liveCaseSel.innerHTML = cs.map(c => `<option value="${esc(c.case_id)}">${esc(c.case_id)} (${esc(c.split)} / ${esc(c.source_type)}) — ${esc(c.title.slice(0, 55))}</option>`).join('');
    }

    document.getElementById('btn-launch-live').onclick = async () => {
      if (!BUNDLE.live_server) return;
      const btn = document.getElementById('btn-launch-live');
      const log = document.getElementById('live-status-log');
      const payload = {
        case_id: document.getElementById('live-case-select').value,
        strategy: document.getElementById('live-strategy-select').value,
        provider_kind: document.getElementById('live-provider-select').value,
        model_name: document.getElementById('live-model-input').value.trim(),
      };
      btn.disabled = true;
      log.textContent = `Running autonomous ${payload.strategy} investigation on ${payload.case_id} inside disposable Git workspace...`;
      try {
        const resp = await fetch('/api/run', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        const data = await resp.json();
        if (!resp.ok) {
          log.textContent = `Error: ${data.error || resp.statusText}`;
        } else {
          log.textContent = `Completed ${data.run_entry.report.run_id} -> ${data.run_entry.report.final_status.toUpperCase()}! Switching to Investigation Explorer...`;
          BUNDLE.runs.unshift(data.run_entry);
          populateRuns();
          document.querySelector('nav.top-tabs button[data-tab="view-inspector"]').click();
        }
      } catch (err) {
        log.textContent = `Request failed: ${err}`;
      } finally {
        btn.disabled = false;
      }
    };

    function populateTournaments() {
      const ts = BUNDLE.tournaments || [];
      if (!ts.length) return;
      document.getElementById('tournaments-card').style.display = 'block';
      const sel = document.getElementById('tourn-select');
      sel.innerHTML = '';
      ts.forEach((t, idx) => {
        const opt = document.createElement('option');
        opt.value = String(idx);
        opt.textContent = `[LIVE: ${t.model}] ${t.study_id} • N=${(t.cases || []).length} (${(t.cases || []).join(', ')})`;
        sel.appendChild(opt);
      });
      sel.onchange = () => renderTournament(Number(sel.value));
      renderTournament(0);
    }

    function renderTournament(idx) {
      const t = (BUNDLE.tournaments || [])[idx];
      if (!t) return;
      const b = t.budget || {};
      document.getElementById('tourn-meta').textContent = `Model: ${t.model} • Budget: max_model_calls=${b.max_model_calls}, max_tool_calls=${b.max_tool_calls}, wall=${b.max_wall_clock_seconds}s`;
      const aggs = t.aggregates || [];
      document.getElementById('tourn-table').innerHTML = `
        <thead><tr>
          <th>Arm</th><th>Verified Fixes</th><th>Patch Precision</th><th>Exact File</th>
          <th>Exact Function</th><th>Traced Supported Diag</th><th>Hidden Regressions</th>
          <th>Wasted Edits</th><th>Total Tokens</th><th>Tokens / Fix</th><th>Total GPU (J)</th><th>GPU J / Fix</th>
        </tr></thead>
        <tbody>${aggs.map(a => `
          <tr>
            <td><code>${esc(a.arm)}</code></td>
            <td><strong>${a.verified_fixes}/${a.runs} (${((a.verified_repair_rate || 0) * 100).toFixed(1)}%)</strong></td>
            <td>${a.patch_precision !== null && a.patch_precision !== undefined ? Math.round(a.patch_precision * 100) + '%' : 'N/A'}</td>
            <td>${((a.exact_file_localization_rate || 0) * 100).toFixed(1)}%</td>
            <td><strong>${((a.exact_function_localization_rate || 0) * 100).toFixed(1)}%</strong></td>
            <td><strong>${((a.causal_diagnosis_rate || 0) * 100).toFixed(1)}%</strong></td>
            <td>${a.hidden_regressions_introduced ?? 0}</td>
            <td>${a.wasted_unverified_edits ?? 0}</td>
            <td>${a.total_tokens !== null && a.total_tokens !== undefined ? a.total_tokens.toLocaleString() : 'N/A'}</td>
            <td><strong>${a.tokens_per_verified_fix ? Math.round(a.tokens_per_verified_fix).toLocaleString() : 'N/A'}</strong></td>
            <td>${a.total_gpu_joules !== null && a.total_gpu_joules !== undefined ? Math.round(a.total_gpu_joules).toLocaleString() + ' J' : 'N/A'}</td>
            <td><strong>${a.gpu_joules_per_verified_fix ? Math.round(a.gpu_joules_per_verified_fix).toLocaleString() + ' J' : 'N/A'}</strong></td>
          </tr>`).join('')}
        </tbody>`;
    }

    function populateSelectorStudies() {
      const ss = BUNDLE.selector_studies || [];
      if (!ss.length) return;
      document.getElementById('selectors-card').style.display = 'block';
      const s = ss[0];
      const aggs = s.aggregates || [];
      document.getElementById('selectors-table').innerHTML = `
        <thead><tr>
          <th>Policy</th><th>Verified Fixes</th><th>Supported Diag (Any Valid Tool)</th>
          <th>Valid Exps</th><th>Invalid/Skipped Exps</th><th>Wasted Edits</th>
          <th>Post-Fork Tokens</th><th>Tokens / Fix</th><th>Post-Fork GPU (J)</th><th>GPU J / Fix</th>
        </tr></thead>
        <tbody>${aggs.map(a => `
          <tr>
            <td><code>${esc(a.policy)}</code></td>
            <td><strong>${a.verified_fixes}/${a.runs} (${((a.verified_repair_rate || 0) * 100).toFixed(1)}%)</strong></td>
            <td>${((a.traced_causal_diagnosis_rate || 0) * 100).toFixed(1)}%</td>
            <td>${a.valid_evidence_experiments ?? 0}</td>
            <td>${a.unnecessary_invalid_experiments ?? 0}</td>
            <td>${a.wasted_edits ?? 0}</td>
            <td>${a.total_tokens !== null && a.total_tokens !== undefined ? a.total_tokens.toLocaleString() : 'N/A'}</td>
            <td><strong>${a.tokens_per_fix ? Math.round(a.tokens_per_fix).toLocaleString() : 'N/A'}</strong></td>
            <td>${a.total_gpu_joules !== null && a.total_gpu_joules !== undefined ? Math.round(a.total_gpu_joules).toLocaleString() + ' J' : 'N/A'}</td>
            <td><strong>${a.gpu_joules_per_fix ? Math.round(a.gpu_joules_per_fix).toLocaleString() + ' J' : 'N/A'}</strong></td>
          </tr>`).join('')}
        </tbody>`;
    }

    initHeader();
    populateRuns();
    populateTournaments();
    populateSelectorStudies();
    populateBenchmarks();
    populateCases();
  </script>
</body>
</html>
"""


def render_workbench_html(config: HypoCodeConfig, *, live_server: bool = False) -> str:
    """Render self-contained interactive workbench HTML with embedded artifact bundle."""
    bundle = build_workbench_bundle(config, live_server=live_server)
    safe_json = json.dumps(bundle).replace("</script>", "<\\/script>")
    return _WORKBENCH_HTML_TEMPLATE.replace("__HYPOCODE_BUNDLE_JSON__", safe_json)


def export_static_workbench(config: HypoCodeConfig, output_path: Path) -> Path:
    """Export a zero-backend static interactive workbench HTML file (ready for GitHub Pages / Netlify)."""
    resolved = Path(output_path).resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    html_doc = render_workbench_html(config, live_server=False)
    resolved.write_text(html_doc, encoding="utf-8")
    return resolved


def make_workbench_http_server(
    config: HypoCodeConfig,
    host: str = "127.0.0.1",
    port: int = 8765,
) -> ThreadingHTTPServer:
    """Create a ThreadingHTTPServer serving the interactive HypoCode browser workbench.

    Security Invariant (Goal 6): Python PEP 578 audit hooks (`subprocess_sandbox`) are only
    permitted for loopback developer bindings (`127.0.0.1` / `localhost` / `::1`). Exposing live
    code execution on any external/LAN interface strictly requires verified Docker container
    isolation (`IsolationMode.DOCKER_NONE_NET`).
    """
    normalized_host = host.strip().lower()
    is_loopback = normalized_host in {"127.0.0.1", "localhost", "::1"}
    if not is_loopback:
        if config.isolation_mode != IsolationMode.DOCKER_NONE_NET:
            raise ValueError(
                f"Refusing to bind live execution workbench to non-loopback host {host!r} with "
                f"isolation_mode={config.isolation_mode.value!r}. Python audit hooks alone are not a "
                "sufficient security boundary for external users; configure isolation_mode='docker_none_net'."
            )
        if shutil.which("docker") is None:
            raise ValueError(
                f"Refusing to bind live execution workbench to non-loopback host {host!r}: "
                "Docker CLI is not available to enforce container isolation."
            )
    run_lock = threading.Lock()

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            del format, args

        def _send_json(self, status: int, data: dict[str, Any]) -> None:
            raw = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path in ("/", "/index.html"):
                body = render_workbench_html(config, live_server=True).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if parsed.path == "/api/bundle":
                self._send_json(200, build_workbench_bundle(config, live_server=True))
                return
            if parsed.path == "/api/health":
                qs = parse_qs(parsed.query)
                self._send_json(200, {"ok": True, "live_server": True, "echo": qs.get("echo", [""])[0]})
                return
            self._send_json(404, {"error": "Not found"})

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path != "/api/run":
                self._send_json(404, {"error": "Not found"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(max(0, min(length, 65536))).decode("utf-8")
                req = json.loads(raw_body) if raw_body else {}
                case_id = str(req.get("case_id", "")).strip()
                strategy = StrategyName(str(req.get("strategy", "hypocode")).strip())
                prov_raw = str(req.get("provider_kind", "auto")).strip()
                prov_kind = ProviderKind(prov_raw)
                model_raw = str(req.get("model_name", "")).strip()

                overrides: dict[str, Any] = {"provider_kind": prov_kind}
                if model_raw:
                    overrides["model_name"] = model_raw
                run_cfg = config.model_copy(update=overrides)

                if not run_lock.acquire(blocking=False):
                    self._send_json(409, {"error": "Another live investigation is currently running."})
                    return
                try:
                    captured_events: list[InvestigationEvent] = []
                    report = run_prepared_case(
                        case_id=case_id,
                        config=run_cfg,
                        strategy=strategy,
                        on_event=captured_events.append,
                    )
                finally:
                    run_lock.release()

                run_entries = _collect_recorded_runs(config.artifacts_dir, max_runs=5)
                matched_entry = next(
                    (e for e in run_entries if e["run_id"] == report.run_id),
                    {
                        "run_id": report.run_id,
                        "report": report.model_dump(mode="json"),
                        "events": [
                            {
                                "seq": ev.sequence,
                                "phase": ev.phase.value,
                                "type": ev.event_type.value,
                                "message": ev.message[:320],
                                "timestamp": ev.timestamp,
                            }
                            for ev in captured_events
                            if ev.event_type.value != "terminal_output"
                        ],
                        "evidence_outputs": {},
                    },
                )
                self._send_json(200, {"ok": True, "run_entry": matched_entry})
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})

    return ThreadingHTTPServer((host, port), _Handler)


def serve_workbench(
    config: HypoCodeConfig,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    open_browser: bool = False,
) -> None:
    """Run the interactive browser workbench server until interrupted."""
    server = make_workbench_http_server(config, host=host, port=port)
    actual_port = server.server_address[1]
    url = f"http://{host}:{actual_port}/"
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
