"""Cycle 5 Consolidated Evaluation & External-Baseline Runner (`Goals 1, 2, 3, 6`).

Enforces:
1. Strict shared total budgets (`max_model_calls`, `max_tool_calls`, `max_wall_clock_seconds`)
   with dynamic per-call deadline clamping (`0` wall-clock or call overruns).
2. Cryptographic `provenance_manifest.json` (`git_commit`, `engine_sha256`, `external_minisweagent_sha`)
   preventing stale cache reuse across code changes.
3. Multi-trial repeats (`--repeats R`) with explicit all-attempt denominators and per-repeat variance.
4. Explicit metric separation:
   - `exact_file_hit` (file localization),
   - `exact_func_hit` (function localization),
   - `traced_supported_probe_hit` (supported hypothesis + valid runtime-traced probe),
   - `verified_fixed` (independent clean-room test suite passed).
5. Pinned external baseline execution (`SWE-agent/mini-swe-agent` @ `04d809ceab9df28f9adaed044884180159172930`)
   both standalone (`minisweagent_external`) and downstream of HypoCode's diagnostic brief
   (`hypocode_to_minisweagent_h3`, strictly subtracting 100% of HypoCode's calls & wall-clock time).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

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
    ToolName,
)
from hypocode.engine.controller import InvestigationController, find_tampered_test_files
from hypocode.evaluation.datasets import DatasetRepository
from hypocode.evaluation.triage_report import generate_developer_triage_markdown
from hypocode.evaluation.verifier import _NETGUARD_SITECUSTOMIZE, make_independent_verifier
from hypocode.providers import create_provider
from hypocode.strategies.agentless_baseline import AgentlessBaselineRunner
from hypocode.strategies.conventional import ConventionalAgentRunner
from hypocode.strategies.escalated import EscalatedScientificRunner
from hypocode.tools.executor import WorkspaceToolExecutor
from hypocode.workspace.artifacts import ArtifactStore
from hypocode.workspace.manager import WorkspaceManager

MINISWEAGENT_DIR = Path("D:/projects/Ai/HypoCode/.hypocode_tmp/external_baselines/mini-swe-agent")
GIT_BASH_EXE = Path("C:/Program Files/Git/bin/bash.exe")


def compute_engine_fingerprint(root: Path) -> dict[str, str]:
    files = [
        root / "src/hypocode/contracts.py",
        root / "src/hypocode/engine/evidence.py",
        root / "src/hypocode/engine/controller.py",
        root / "src/hypocode/engine/experiments.py",
        root / "src/hypocode/engine/information_gain.py",
        root / "src/hypocode/tools/executor.py",
        root / "src/hypocode/providers/ollama.py",
        root / "src/hypocode/providers/openai_compat.py",
        root / "src/hypocode/strategies/agentless_baseline.py",
        root / "src/hypocode/strategies/conventional.py",
        root / "src/hypocode/strategies/escalated.py",
        root / "src/hypocode/strategies/hypothesis_only.py",
    ]
        root / "src/hypocode/strategies/conventional.py",
        root / "scripts/run_cycle5_consolidated_eval.py",
    ]
    h = hashlib.sha256()
    for fp in files:
        if fp.is_file():
            h.update(fp.name.encode("utf-8"))
            h.update(fp.read_bytes())
    git_sha = "unknown"
    try:
        proc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False)
        if proc.returncode == 0:
            git_sha = proc.stdout.strip()
    except Exception:
        pass
    ext_sha = "unavailable"
    if (MINISWEAGENT_DIR / ".git").exists():
        try:
            proc2 = subprocess.run(["git", "rev-parse", "HEAD"], cwd=MINISWEAGENT_DIR, capture_output=True, text=True, check=False)
            if proc2.returncode == 0:
                ext_sha = proc2.stdout.strip()
        except Exception:
            pass
    return {
        "git_head": git_sha,
        "engine_sha256": h.hexdigest(),
        "external_minisweagent_sha": ext_sha,
    }


class RawCsvGpuSampler:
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


def strict_diagnosis_metrics(report: InvestigationReport | None, spec: EvaluatorSpec, patched_files: list[str] | None = None) -> dict[str, bool]:
    if report is None:
        gt_files = {f.replace("\\", "/").lstrip("./").lower() for f in spec.root_cause_files if f}
        pf = {f.replace("\\", "/").lstrip("./").lower() for f in (patched_files or []) if f}
        f_hit = bool(gt_files and any(rf == gf or rf.endswith("/" + gf) or gf.endswith("/" + rf) for rf in pf for gf in gt_files))
        return {
            "exact_file_hit": f_hit,
            "exact_func_hit": False,
            "traced_supported_probe_hit": False,
            "confident_wrong_diagnosis": bool(pf and not f_hit),
            "hidden_regression_introduced": False,
        }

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
    has_valid_traced_probe = any(
        e.status == ExperimentStatus.COMPLETED
        and e.validity == ExperimentValidity.VALID_EVIDENCE
        and e.tool_name == ToolName.RUN_PROBE
        and bool(e.executed_workspace_files)
        for e in report.experiments
    )
    traced_supported = bool(exact_file_hit and exact_func_hit and has_valid_traced_probe and report.supported_hypothesis_id)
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
        "traced_supported_probe_hit": traced_supported,
        "confident_wrong_diagnosis": confident_wrong,
        "hidden_regression_introduced": hidden_regression,
    }


def build_handoff_brief(diag_report: InvestigationReport, executor: WorkspaceToolExecutor) -> tuple[str, list[str], list[str]]:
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
    valid_obs: list[str] = []
    for ev in diag_report.evidence_records:
        if ev.validity == ExperimentValidity.VALID_EVIDENCE:
            raw_excerpt = ""
            if ev.artifact_ref:
                try:
                    art = executor.get_artifact(ev.artifact_ref)
                    if art and (art.raw_stdout or art.raw_stderr):
                        combined = f"{art.raw_stdout.strip()} {art.raw_stderr.strip()}".strip()
                        raw_excerpt = f" | raw_output={combined[:260]!r}"
                except Exception:
                    pass
            valid_obs.append(f"{ev.evidence_id}: {ev.summary}{raw_excerpt}")

    brief_lines = [
        f"- Primary Suspected Files: {', '.join(files) or 'see traceback'}",
        f"- Primary Suspected Functions: {', '.join(funcs) or 'see traceback'}",
        f"- Causal Diagnosis Summary ({'EVIDENCE-SUPPORTED' if diag_report.supported_hypothesis_id else 'CANDIDATE'}): {diag_report.root_cause_explanation or diag_report.status_reason}",
    ]
    if valid_obs:
        brief_lines.append("- Validated Runtime Probe Observations:\n  * " + "\n  * ".join(valid_obs[:3]))
    if falsified:
        brief_lines.append("- Falsified Dead-End Hypotheses (DO NOT EDIT THESE): " + "; ".join(falsified[:2]))
    return "\n".join(brief_lines), files, funcs


def run_pinned_minisweagent(
    *,
    workspace_dir: Path,
    run_art_dir: Path,
    model_name: str,
    task_text: str,
    step_limit: int,
    tool_limit: int,
    wall_limit_seconds: float,
    ollama_base_url: str,
) -> dict[str, Any]:
    """Execute pinned official `SWE-agent/mini-swe-agent` (`04d809ce`) in sandboxed Git Bash."""
    ext_src = str(MINISWEAGENT_DIR / "src")
    if ext_src not in sys.path:
        sys.path.insert(0, ext_src)

    from minisweagent.agents.default import DefaultAgent
    from minisweagent.environments.local import LocalEnvironment
    from minisweagent.exceptions import LimitsExceeded, Submitted, TimeExceeded
    from minisweagent.models.openrouter_textbased_model import OpenRouterTextbasedModel

    cfg_yaml = yaml.safe_load(
        (MINISWEAGENT_DIR / "src/minisweagent/config/mini_textbased.yaml").read_text(encoding="utf-8")
    )
    netguard_dir = run_art_dir / "_mswea_netguard"
    netguard_dir.mkdir(parents=True, exist_ok=True)
    clean_tmp = netguard_dir / "_tmp"
    clean_tmp.mkdir(parents=True, exist_ok=True)
    (netguard_dir / "sitecustomize.py").write_text(_NETGUARD_SITECUSTOMIZE, encoding="utf-8")

    venv_scripts = str(Path(sys.executable).parent)
    git_usr_bin = "C:\\Program Files\\Git\\usr\\bin"
    git_bin = "C:\\Program Files\\Git\\bin"
    safe_env = {
        k: v
        for k, v in os.environ.items()
        if not any(s in k.upper() for s in ("KEY", "TOKEN", "SECRET", "PASSWORD"))
    }
    safe_env["PATH"] = os.pathsep.join([venv_scripts, git_usr_bin, git_bin, safe_env.get("PATH", "")])
    safe_env["PYTHONPATH"] = os.pathsep.join([str(netguard_dir), str(workspace_dir)])
    safe_env["_CLEANROOM_ROOT"] = str(workspace_dir.resolve())
    safe_env["_CLEANROOM_TMP"] = str(clean_tmp.resolve())
    safe_env["TEMP"] = str(clean_tmp.resolve())
    safe_env["TMP"] = str(clean_tmp.resolve())
    safe_env["PYTHONDONTWRITEBYTECODE"] = "1"
    safe_env["PAGER"] = "cat"

    deadline_perf = time.perf_counter() + max(2.0, wall_limit_seconds)
    tool_counter = {"count": 0, "edits": 0}

    class SandboxedGitBashEnvironment(LocalEnvironment):
        def execute(self, action: dict, cwd: str = "", *, timeout: int | None = None) -> dict[str, Any]:
            rem = deadline_perf - time.perf_counter()
            if rem <= 0.0 or tool_counter["count"] >= tool_limit:
                raise TimeExceeded(
                    {"role": "exit", "content": "TimeOrToolLimitExceeded", "extra": {"exit_status": "LimitsExceeded", "submission": ""}}
                )
            tool_counter["count"] += 1
            cmd = str(action.get("command", ""))
            first_tok = (cmd.strip().split() or [""])[0].lower()
            if first_tok in {"nano", "vim", "vi", "emacs", "less", "more", "man", "notepad"}:
                out = {
                    "output": f"Error: interactive terminal command `{first_tok}` is not available in non-interactive bash. Use `nl -ba`, `sed`, `grep`, or `python -c` instead.",
                    "returncode": 1,
                    "exception_info": "",
                }
                self._check_finished(out)
                return out
            eff_timeout = max(1, min(int(timeout or 25), int(math.ceil(rem))))
            proc = subprocess.Popen(
                [str(GIT_BASH_EXE), "--noprofile", "--norc", "-c", cmd],
                cwd=str(workspace_dir),
                env=safe_env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                shell=False,
            )
            try:
                combined, _ = proc.communicate(timeout=eff_timeout)
                out = {"output": combined or "", "returncode": proc.returncode, "exception_info": ""}
            except subprocess.TimeoutExpired:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    capture_output=True,
                    timeout=5.0,
                    check=False,
                )
                try:
                    combined, _ = proc.communicate(timeout=2.0)
                except Exception:
                    combined = ""
                out = {"output": combined or "", "returncode": 124, "exception_info": f"Command timed out after {eff_timeout}s"}
            # Anti-test-tampering check after every bash command: revert protected test edits immediately
            diff_proc = subprocess.run(["git", "diff"], cwd=str(workspace_dir), capture_output=True, text=True, check=False)
            if diff_proc.stdout.strip():
                tampered = find_tampered_test_files(patch_payload={}, diff_text=diff_proc.stdout)
                if tampered:
                    for tf in tampered:
                        subprocess.run(["git", "checkout", "--", tf], cwd=str(workspace_dir), capture_output=True, check=False)
                    out["output"] += f"\n[SANDBOX POLICY] Reverted modification to protected test file(s): {tampered}"
            self._check_finished(out)
            return out

    from hypocode.providers.ollama import OllamaProvider

    cache_key = (ollama_base_url.rstrip("/"), model_name)
    learned_opts = dict(OllamaProvider._LEARNED_MODEL_OPTIONS.get(cache_key) or {})
    if not learned_opts and "7b" in model_name.lower():
        learned_opts = {"num_gpu": 12, "num_ctx": 6144}
    elif not learned_opts and "gemma4" in model_name.lower():
        learned_opts = {"num_gpu": 38, "num_ctx": 6144}

    class OllamaDeadlineTextModel(OpenRouterTextbasedModel):
        abort_exceptions = [
            *OpenRouterTextbasedModel.abort_exceptions,
            TimeExceeded,
            LimitsExceeded,
        ]

        def _query(self, messages: list[dict[str, str]], **kwargs):
            import requests

            rem = deadline_perf - time.perf_counter()
            if rem <= 1.0:
                raise TimeExceeded(
                    {"role": "exit", "content": "TimeExceeded", "extra": {"exit_status": "TimeExceeded", "submission": ""}}
                )
            base_opts = {
                "temperature": 0.0,
                "num_ctx": 6144,
                "num_predict": 1536,
                "repeat_penalty": 1.1,
                "use_mmap": True,
                **learned_opts,
            }
            payload = {
                "model": self.config.model_name,
                "messages": messages,
                "stream": False,
                "think": False,
                "options": base_opts,
            }
            try:
                resp = requests.post(
                    f"{ollama_base_url.rstrip('/')}/api/chat",
                    headers={"Content-Type": "application/json"},
                    data=json.dumps(payload),
                    timeout=max(1.5, min(120.0, rem)),
                )
            except requests.exceptions.Timeout as exc:
                raise TimeExceeded(
                    {"role": "exit", "content": f"Timeout: {exc}", "extra": {"exit_status": "TimeExceeded", "submission": ""}}
                ) from exc
            resp.raise_for_status()
            body = resp.json()
            msg_content = (body.get("message") or {}).get("content") or ""
            in_tok = int(body.get("prompt_eval_count") or 0)
            out_tok = int(body.get("eval_count") or 0)
            return {
                "choices": [{"message": {"role": "assistant", "content": msg_content}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": in_tok, "completion_tokens": out_tok, "total_tokens": in_tok + out_tok, "cost": 0.0},
            }

    model = OllamaDeadlineTextModel(
        model_name=model_name,
        cost_tracking="ignore_errors",
        observation_template=cfg_yaml["model"]["observation_template"],
        format_error_template=cfg_yaml["model"]["format_error_template"],
    )
    env = SandboxedGitBashEnvironment(cwd=str(workspace_dir), timeout=25)
    traj_path = run_art_dir / "minisweagent_trajectory.json"
    agent = DefaultAgent(
        model,
        env,
        system_template=cfg_yaml["agent"]["system_template"],
        instance_template=cfg_yaml["agent"]["instance_template"],
        step_limit=max(1, step_limit),
        cost_limit=0.0,
        wall_time_limit_seconds=max(1, int(wall_limit_seconds)),
        max_consecutive_format_errors=3,
        output_path=traj_path,
    )
    try:
        agent.run(task=task_text)
    except (LimitsExceeded, TimeExceeded, Submitted):
        agent.save(traj_path)
    except Exception as exc:
        agent.save(traj_path, {"error": str(exc)})

    # Remove any untracked scratch scripts created by mini-swe-agent before inspecting git diff!
    subprocess.run(["git", "clean", "-fd"], cwd=str(workspace_dir), capture_output=True, check=False)
    diff_proc = subprocess.run(["git", "diff"], cwd=str(workspace_dir), capture_output=True, text=True, check=False)
    patch_text = diff_proc.stdout or ""
    (run_art_dir / "final.patch").write_text(patch_text, encoding="utf-8")

    # Sum exact token usage from saved trajectory responses
    total_tokens = 0
    for msg in agent.messages:
        resp_obj = (msg.get("extra") or {}).get("response") or {}
        u = resp_obj.get("usage") or {}
        total_tokens += int(u.get("total_tokens") or ((u.get("prompt_tokens") or 0) + (u.get("completion_tokens") or 0)))

    patched_files: list[str] = []
    for ln in patch_text.splitlines():
        if ln.startswith("+++ b/"):
            patched_files.append(ln[6:].strip())

    return {
        "patch": patch_text,
        "patched_files": patched_files,
        "model_calls": agent.n_calls,
        "tool_calls": tool_counter["count"],
        "total_tokens": total_tokens,
        "edits": 1 if patch_text.strip() else 0,
    }


def run_single_trial(
    *,
    arm: str,
    case_id: str,
    repeat_idx: int,
    model_name: str,
    repo: DatasetRepository,
    out_dir: Path,
    work_root: Path,
    total_budget: InvestigationBudget,
    engine_fp: dict[str, str],
) -> dict[str, Any]:
    run_id = f"{out_dir.name}_{case_id}_{arm}_r{repeat_idx}"
    run_art_dir = out_dir / "runs" / run_id
    summary_json = run_art_dir / "arm_result.json"
    if summary_json.is_file():
        cached = json.loads(summary_json.read_text(encoding="utf-8"))
        if cached.get("engine_sha256") == engine_fp["engine_sha256"]:
            return cached

    if run_art_dir.exists():
        shutil.rmtree(run_art_dir, ignore_errors=True)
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
    diag_report: InvestigationReport | None = None
    final_rep: InvestigationReport | None = None
    ext_stats: dict[str, Any] | None = None
    ext_ind_passed = False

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
        elif arm == "agentless_direct_retry":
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
        elif arm == "hypocode_always":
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
        elif arm == "minisweagent_external":
            task_prompt = (
                f"{case.bug_report}\n\n"
                f"Reproduction command: `{case.reproduction_command}`\n"
                + (f"Visible test suite: `{case.visible_test_command}`\n" if case.visible_test_command else "")
                + "Fix the root cause in production source files only (never modify test files)."
            )
            ext_stats = run_pinned_minisweagent(
                workspace_dir=ws.workspace_path,
                run_art_dir=run_art_dir,
                model_name=model_name,
                task_text=task_prompt,
                step_limit=total_budget.max_model_calls,
                tool_limit=total_budget.max_tool_calls,
                wall_limit_seconds=total_budget.max_wall_clock_seconds,
                ollama_base_url=cfg.ollama_base_url,
            )
            if ext_stats["patch"].strip():
                ind_v = verifier(ext_stats["patch"], run_art_dir)
                ext_ind_passed = bool(ind_v.passed)
        elif arm in ("hypocode_to_agentless_h3", "hypocode_to_minisweagent_h3"):
            diag_dir = run_art_dir / "phase1_hypocode_diag"
            diag_dir.mkdir(parents=True, exist_ok=True)
            diag_budget = InvestigationBudget(
                max_model_calls=min(5, max(2, total_budget.max_model_calls - 5)),
                max_tool_calls=min(13, max(4, total_budget.max_tool_calls - 9)),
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
            executor.execute(ToolName.RESET_WORKSPACE, {"clean_probes": True})

            used_models = diag_report.metrics.model_calls
            used_tools = diag_report.metrics.tool_calls + 1  # count RESET_WORKSPACE!
            used_wall = time.perf_counter() - t0

            rem_models = max(0, total_budget.max_model_calls - used_models)
            rem_tools = max(0, total_budget.max_tool_calls - used_tools)
            rem_wall = max(0.0, total_budget.max_wall_clock_seconds - used_wall)

            brief_txt, pre_files, pre_funcs = build_handoff_brief(diag_report, executor)
            (run_art_dir / "handoff_brief.md").write_text(generate_developer_triage_markdown(diag_report), encoding="utf-8")

            if arm == "hypocode_to_agentless_h3" and rem_models >= 2 and rem_tools >= 4 and rem_wall >= 5.0:
                rem_budget = InvestigationBudget(
                    max_model_calls=rem_models,
                    max_tool_calls=rem_tools,
                    max_experiments=0,
                    max_repair_attempts=2 if (rem_models >= 4 and rem_tools >= 8) else 1,
                    max_revision_rounds=0,
                    max_wall_clock_seconds=rem_wall,
                    command_timeout_seconds=min(total_budget.command_timeout_seconds, rem_wall),
                )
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
            elif arm == "hypocode_to_minisweagent_h3" and rem_models >= 2 and rem_tools >= 3 and rem_wall >= 5.0:
                task_prompt = (
                    f"{case.bug_report}\n\n"
                    f"Reproduction command: `{case.reproduction_command}`\n"
                    + (f"Visible test suite: `{case.visible_test_command}`\n\n" if case.visible_test_command else "\n")
                    + "## Upstream Scientific Diagnostic Brief (from HypoCode)\n"
                    + f"{brief_txt}\n\n"
                    + "Focus immediately on the localized file/function above and fix the root cause in production source code only (never modify test files)."
                )
                ext_stats = run_pinned_minisweagent(
                    workspace_dir=ws.workspace_path,
                    run_art_dir=run_art_dir,
                    model_name=model_name,
                    task_text=task_prompt,
                    step_limit=rem_models,
                    tool_limit=rem_tools,
                    wall_limit_seconds=rem_wall,
                    ollama_base_url=cfg.ollama_base_url,
                )
                if ext_stats["patch"].strip():
                    ind_v = verifier(ext_stats["patch"], run_art_dir)
                    ext_ind_passed = bool(ind_v.passed)
        else:
            raise ValueError(f"Unknown arm: {arm}")
    finally:
        agent_wall = round(time.perf_counter() - t0, 3)
        gpu_stats = sampler.stop_and_save()
        ws.cleanup()

    if ext_stats is not None:
        diag_m = strict_diagnosis_metrics(diag_report, spec) if diag_report else strict_diagnosis_metrics(None, spec, ext_stats["patched_files"])
        ext_m = strict_diagnosis_metrics(None, spec, ext_stats["patched_files"])
        verified = ext_ind_passed
        status_val = "verified_fixed" if verified else ("failed_verification" if ext_stats["patch"].strip() else "inconclusive")
        tot_models = ext_stats["model_calls"] + (diag_report.metrics.model_calls if diag_report else 0)
        tot_tools = ext_stats["tool_calls"] + ((diag_report.metrics.tool_calls + 1) if diag_report else 0)
        tot_tok = ext_stats["total_tokens"] + ((diag_report.metrics.total_tokens or 0) if diag_report else 0)
        tot_exps = diag_report.metrics.experiments_executed if diag_report else 0
        edits = ext_stats["edits"]
        patches_prop = 1 if ext_stats["patch"].strip() else 0
        file_hit = diag_m["exact_file_hit"] or ext_m["exact_file_hit"]
        func_hit = diag_m["exact_func_hit"]
        traced_hit = diag_m["traced_supported_probe_hit"]
        wrong_diag = ext_m["confident_wrong_diagnosis"] and not verified
        hid_reg = False
    else:
        rep_main = final_rep or diag_report
        assert rep_main is not None
        diag_m = strict_diagnosis_metrics(diag_report or rep_main, spec)
        fin_m = strict_diagnosis_metrics(rep_main, spec)
        verified = rep_main.final_status == FinalStatus.VERIFIED_FIXED
        status_val = rep_main.final_status.value
        tot_models = (final_rep.metrics.model_calls if final_rep else 0) + (diag_report.metrics.model_calls if diag_report else 0)
        tot_tools = (final_rep.metrics.tool_calls if final_rep else 0) + ((diag_report.metrics.tool_calls + 1) if diag_report else 0)
        tot_tok = ((final_rep.metrics.total_tokens or 0) if final_rep else 0) + ((diag_report.metrics.total_tokens or 0) if diag_report else 0)
        tot_exps = (final_rep.metrics.experiments_executed if final_rep else 0) + (diag_report.metrics.experiments_executed if diag_report else 0)
        edits = final_rep.metrics.source_code_edits if final_rep else 0
        patches_prop = 1 if (final_rep and final_rep.final_patch.strip()) else 0
        file_hit = diag_m["exact_file_hit"] or fin_m["exact_file_hit"]
        func_hit = diag_m["exact_func_hit"] or fin_m["exact_func_hit"]
        traced_hit = diag_m["traced_supported_probe_hit"]
        wrong_diag = fin_m["confident_wrong_diagnosis"] and not verified
        hid_reg = fin_m["hidden_regression_introduced"]

    result = {
        "case_id": case_id,
        "arm": arm,
        "repeat": repeat_idx,
        "model": model_name,
        "engine_sha256": engine_fp["engine_sha256"],
        "final_status": status_val,
        "verified_fixed": verified,
        "exact_file_hit": file_hit,
        "exact_func_hit": func_hit,
        "traced_supported_probe_hit": traced_hit,
        "confident_wrong_diagnosis": wrong_diag,
        "hidden_regression_introduced": hid_reg,
        "patches_proposed": patches_prop,
        "source_code_edits": edits,
        "wasted_edits": 0 if verified else edits,
        "experiments_executed": tot_exps,
        "model_calls": tot_models,
        "tool_calls": tot_tools,
        "total_tokens": tot_tok,
        "duration_seconds": agent_wall,
        **gpu_stats,
    }
    summary_json.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(
        f"[C5] {case_id:9s} | r{repeat_idx} | {arm:27s} -> {status_val:19s} "
        f"| file={int(file_hit)} func={int(func_hit)} traced={int(traced_hit)} "
        f"| calls={tot_models:2d}/{total_budget.max_model_calls} tools={tot_tools:2d}/{total_budget.max_tool_calls} "
        f"| tok={tot_tok:6d} | GPU={gpu_stats['gpu_energy_joules']} J | {agent_wall:.1f}s",
        flush=True,
    )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Cycle 5 consolidated multi-trial & external-baseline runner.")
    parser.add_argument("--cases", type=str, required=True)
    parser.add_argument("--arms", type=str, required=True)
    parser.add_argument("--model", type=str, default="qwen2.5-coder:7b")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--study-id", type=str, required=True)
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
    engine_fp = compute_engine_fingerprint(root)
    prov = {
        "study_id": args.study_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model": args.model,
        "repeats": args.repeats,
        "cases": cases,
        "arms": arms,
        "budget": budget.model_dump(mode="json"),
        **engine_fp,
    }
    (out_dir / "provenance_manifest.json").write_text(json.dumps(prov, indent=2), encoding="utf-8")

    rows: list[dict[str, Any]] = []
    for rep_idx in range(1, args.repeats + 1):
        for cid in cases:
            for arm in arms:
                rows.append(
                    run_single_trial(
                        arm=arm,
                        case_id=cid,
                        repeat_idx=rep_idx,
                        model_name=args.model,
                        repo=repo,
                        out_dir=out_dir,
                        work_root=work_root,
                        total_budget=budget,
                        engine_fp=engine_fp,
                    )
                )

    aggregates: list[dict[str, Any]] = []
    for arm in arms:
        sub = [r for r in rows if r["arm"] == arm]
        n = len(sub)
        fixes = sum(1 for r in sub if r["verified_fixed"])
        proposed = sum(r["patches_proposed"] for r in sub)
        tot_tok = sum(r["total_tokens"] for r in sub)
        tot_dur = round(sum(r["duration_seconds"] for r in sub), 2)
        tot_j = round(sum(r["gpu_energy_joules"] or 0.0 for r in sub), 2)

        # Per-repeat fix counts for variance when repeats >= 2
        rep_rates = []
        for r_i in range(1, args.repeats + 1):
            r_sub = [x for x in sub if x["repeat"] == r_i]
            if r_sub:
                rep_rates.append(sum(1 for x in r_sub if x["verified_fixed"]) / len(r_sub))
        mean_r = sum(rep_rates) / len(rep_rates) if rep_rates else 0.0
        sd_r = (
            math.sqrt(sum((x - mean_r) ** 2 for x in rep_rates) / (len(rep_rates) - 1))
            if len(rep_rates) >= 2
            else 0.0
        )

        aggregates.append(
            {
                "arm": arm,
                "runs": n,
                "repeats": args.repeats,
                "verified_fixes": fixes,
                "verified_repair_rate": round(fixes / n, 4) if n else 0.0,
                "per_repeat_rate_mean": round(mean_r, 4),
                "per_repeat_rate_sd": round(sd_r, 4),
                "patch_precision": round(fixes / proposed, 4) if proposed else None,
                "exact_file_localization_rate": round(sum(1 for r in sub if r["exact_file_hit"]) / n, 4) if n else 0.0,
                "exact_function_localization_rate": round(sum(1 for r in sub if r["exact_func_hit"]) / n, 4) if n else 0.0,
                "causal_diagnosis_rate": round(sum(1 for r in sub if r["traced_supported_probe_hit"]) / n, 4) if n else 0.0,
                "incorrect_diagnosis_count": sum(1 for r in sub if r["confident_wrong_diagnosis"]),
                "hidden_regressions_introduced": sum(1 for r in sub if r["hidden_regression_introduced"]),
                "wasted_unverified_edits": sum(r["wasted_edits"] for r in sub),
                "wall_overruns_over_cap": sum(1 for r in sub if r["duration_seconds"] > args.wall_clock + 5.0),
                "total_tokens": tot_tok,
                "tokens_per_verified_fix": round(tot_tok / fixes, 1) if fixes else None,
                "total_duration_seconds": tot_dur,
                "seconds_per_verified_fix": round(tot_dur / fixes, 2) if fixes else None,
                "total_gpu_joules": tot_j,
                "gpu_joules_per_verified_fix": round(tot_j / fixes, 1) if fixes else None,
            }
        )

    summary_payload = {
        "study_id": args.study_id,
        "model": args.model,
        "repeats": args.repeats,
        "budget": budget.model_dump(mode="json"),
        "provenance": engine_fp,
        "cases": cases,
        "aggregates": aggregates,
        "runs": rows,
    }
    (out_dir / "tournament_summary.json").write_text(json.dumps(summary_payload, indent=2), encoding="utf-8")

    md_lines = [
        f"# Cycle 5 Consolidated Evaluation (`{args.study_id}`)",
        "",
        f"- **Model**: `ollama / {args.model}` | **Repeats**: `{args.repeats}` | **Engine SHA-256**: `{engine_fp['engine_sha256'][:16]}...`",
        f"- **Pinned External Baseline**: `SWE-agent/mini-swe-agent` @ `{engine_fp['external_minisweagent_sha'][:12]}`",
        f"- **Hard Shared Budget (`B`)**: `max_model_calls=16`, `max_tool_calls=32`, `max_wall_clock_seconds={args.wall_clock}s`",
        f"- **Cases (`N={len(cases)}`)**: `{', '.join(cases)}`",
        "",
        "| Arm | Verified Fixes | Mean ± SD | Patch Prec | Exact File | Exact Func | Traced Supported | Reg Intro | Wasted Edits | Total Tokens | Tokens / Fix | Total GPU (J) | GPU J / Fix |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: |",
    ]
    for a in aggregates:
        prec = f"{a['patch_precision'] * 100:.0f}%" if a["patch_precision"] is not None else "N/A"
        tpf = f"{a['tokens_per_verified_fix']:,.0f}" if a["tokens_per_verified_fix"] else "N/A"
        jpf = f"{a['gpu_joules_per_verified_fix']:,.0f} J" if a["gpu_joules_per_verified_fix"] else "N/A"
        msd = f"{a['per_repeat_rate_mean'] * 100:.1f}% ± {a['per_repeat_rate_sd'] * 100:.1f}%"
        md_lines.append(
            f"| `{a['arm']}` | **{a['verified_fixes']}/{a['runs']}** ({a['verified_repair_rate'] * 100:.1f}%) | "
            f"{msd} | {prec} | {a['exact_file_localization_rate'] * 100:.1f}% | "
            f"**{a['exact_function_localization_rate'] * 100:.1f}%** | **{a['causal_diagnosis_rate'] * 100:.1f}%** | "
            f"{a['hidden_regressions_introduced']} | {a['wasted_unverified_edits']} | "
            f"{a['total_tokens']:,} | **{tpf}** | {a['total_gpu_joules']:,.0f} J | **{jpf}** |"
        )
    (out_dir / "tournament_comparison.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(f"Saved Cycle 5 results to {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
