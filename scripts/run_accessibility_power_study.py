"""Cycle 3 Goal 5: Multi-Model Capability, Accessibility & Direct GPU Power/Energy Study.

Measures actual NVIDIA GPU board power draw (`nvidia-smi --query-gpu=power.draw,memory.used`)
at 0.5s intervals during live matched debugging runs across model tiers (`3B`, `7B`, `Gemma4 e4b`)
and strategies (`conventional` vs `hypocode`), integrating direct GPU energy in Joules (`W * s`).

Measurement Honesty Note:
`gpu_energy_joules` measures ONLY the NVIDIA discrete GPU board power reported by hardware
telemetry; CPU package and DRAM watts are not reported by `nvidia-smi` without privileged
RAPL drivers and are therefore explicitly excluded rather than extrapolated.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from hypocode.config import HypoCodeConfig, find_repo_root
from hypocode.contracts import FinalStatus, InvestigationBudget, StrategyName
from hypocode.runtime import run_prepared_case


class GpuPowerSampler:
    """Samples discrete GPU power (W) and VRAM used (MiB) via `nvidia-smi`."""

    def __init__(self, interval_seconds: float = 0.5) -> None:
        self.interval_seconds = interval_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.samples: list[tuple[float, float, float]] = []  # (perf_ts, watts, vram_mib)

    def start(self) -> None:
        if shutil.which("nvidia-smi") is None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            ts = time.perf_counter()
            try:
                proc = subprocess.run(
                    [
                        "nvidia-smi",
                        "--query-gpu=power.draw,memory.used",
                        "--format=csv,noheader,nounits",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=2.0,
                    check=False,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    first_line = proc.stdout.strip().splitlines()[0]
                    parts = [p.strip() for p in first_line.split(",")]
                    watts = float(parts[0])
                    vram = float(parts[1])
                    self.samples.append((ts, watts, vram))
            except Exception:
                pass
            self._stop.wait(self.interval_seconds)

    def stop(self) -> dict[str, Any]:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)
        if len(self.samples) < 2:
            return {
                "sample_count": len(self.samples),
                "gpu_energy_joules": None,
                "mean_gpu_watts": None,
                "peak_gpu_watts": None,
                "peak_vram_mib": self.samples[0][2] if self.samples else None,
            }
        joules = 0.0
        for i in range(1, len(self.samples)):
            dt = max(0.0, self.samples[i][0] - self.samples[i - 1][0])
            avg_w = 0.5 * (self.samples[i][1] + self.samples[i - 1][1])
            joules += avg_w * dt
        watts_list = [s[1] for s in self.samples]
        vram_list = [s[2] for s in self.samples]
        return {
            "sample_count": len(self.samples),
            "gpu_energy_joules": round(joules, 2),
            "mean_gpu_watts": round(sum(watts_list) / len(watts_list), 2),
            "peak_gpu_watts": round(max(watts_list), 2),
            "peak_vram_mib": round(max(vram_list), 1),
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run multi-model capability & GPU telemetry study.")
    parser.add_argument("--cases", type=str, default="cache-001,config-001,integ-001")
    parser.add_argument("--models", type=str, default="qwen2.5-coder:3b,qwen2.5-coder:7b,gemma4:e4b")
    parser.add_argument("--strategies", type=str, default="conventional,hypocode")
    parser.add_argument("--study-id", type=str, default="cycle3_accessibility_gpu_energy")
    args = parser.parse_args(argv)

    root = find_repo_root()
    out_dir = root / "artifacts" / "benchmarks" / args.study_id
    runs_dir = out_dir / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)

    cases = [c.strip() for c in args.cases.split(",") if c.strip()]
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    strategies = [StrategyName(s.strip()) for s in args.strategies.split(",") if s.strip()]

    rows: list[dict[str, Any]] = []
    summary_file = out_dir / "accessibility_power_summary.json"
    existing_by_key: dict[str, dict[str, Any]] = {}
    if summary_file.is_file():
        prev = json.loads(summary_file.read_text(encoding="utf-8"))
        for item in prev.get("runs", []):
            existing_by_key[f"{item['model']}|{item['strategy']}|{item['case_id']}"] = item

    for model_name in models:
        for strat in strategies:
            for cid in cases:
                key = f"{model_name}|{strat.value}|{cid}"
                if key in existing_by_key:
                    rows.append(existing_by_key[key])
                    continue

                safe_mod = model_name.replace(":", "_").replace(".", "_")
                run_id = f"{args.study_id}_{safe_mod}_{cid}_{strat.value}"
                cfg = HypoCodeConfig.load(
                    overrides={
                        "provider_kind": "ollama",
                        "model_name": model_name,
                        "artifacts_dir": out_dir,
                        "budget": InvestigationBudget(max_wall_clock_seconds=210.0),
                    }
                )
                sampler = GpuPowerSampler(interval_seconds=0.5)
                sampler.start()
                report = run_prepared_case(
                    case_id=cid,
                    config=cfg,
                    strategy=strat,
                    run_id=run_id,
                )
                telemetry = sampler.stop()

                rec = {
                    "model": model_name,
                    "strategy": strat.value,
                    "case_id": cid,
                    "final_status": report.final_status.value,
                    "verified_fixed": report.final_status == FinalStatus.VERIFIED_FIXED,
                    "experiments_executed": report.metrics.experiments_executed,
                    "model_calls": report.metrics.model_calls,
                    "tool_calls": report.metrics.tool_calls,
                    "source_code_edits": report.metrics.source_code_edits,
                    "total_tokens": report.metrics.total_tokens or 0,
                    "duration_seconds": round(report.metrics.total_duration_seconds, 2),
                    **telemetry,
                }
                rows.append(rec)
                print(
                    f"[PowerStudy] {model_name:18s} | {strat.value:12s} | {cid:10s} -> "
                    f"{rec['final_status']:18s} | tok={rec['total_tokens']:6d} | "
                    f"GPU={rec['gpu_energy_joules']} J (peak {rec['peak_vram_mib']} MiB)",
                    flush=True,
                )
                summary_file.write_text(json.dumps({"runs": rows}, indent=2), encoding="utf-8")

    # Aggregate by (model, strategy)
    agg: list[dict[str, Any]] = []
    for model_name in models:
        for strat in strategies:
            sub = [r for r in rows if r["model"] == model_name and r["strategy"] == strat.value]
            if not sub:
                continue
            n = len(sub)
            fixes = sum(1 for r in sub if r["verified_fixed"])
            tot_tok = sum(r["total_tokens"] for r in sub)
            tot_sec = sum(r["duration_seconds"] for r in sub)
            tot_j = sum(r["gpu_energy_joules"] or 0.0 for r in sub)
            peak_vram = max((r["peak_vram_mib"] or 0.0) for r in sub)
            mean_w = sum((r["mean_gpu_watts"] or 0.0) for r in sub) / n
            agg.append(
                {
                    "model": model_name,
                    "strategy": strat.value,
                    "runs": n,
                    "verified_fixes": fixes,
                    "verified_repair_rate": round(fixes / n, 4),
                    "peak_vram_mib": round(peak_vram, 1),
                    "mean_gpu_watts": round(mean_w, 2),
                    "total_gpu_energy_joules": round(tot_j, 1),
                    "gpu_joules_per_verified_fix": round(tot_j / fixes, 1) if fixes > 0 else None,
                    "total_tokens": tot_tok,
                    "tokens_per_verified_fix": round(tot_tok / fixes, 1) if fixes > 0 else None,
                    "total_duration_seconds": round(tot_sec, 1),
                    "seconds_per_verified_fix": round(tot_sec / fixes, 1) if fixes > 0 else None,
                }
            )

    full_payload = {
        "study_id": args.study_id,
        "hardware": "NVIDIA GeForce RTX 3060 Laptop GPU (6144 MiB VRAM) + 16.37 GB Host RAM",
        "measurement_scope": "Direct `nvidia-smi` discrete GPU board power integration (0.5s sampling); CPU/DRAM watts excluded (not extrapolated).",
        "aggregates": agg,
        "runs": rows,
    }
    summary_file.write_text(json.dumps(full_payload, indent=2), encoding="utf-8")

    md = [
        f"# Multi-Model Accessibility & Direct GPU Energy Study (`{args.study_id}`)",
        "",
        "- **Hardware**: NVIDIA GeForce RTX 3060 Laptop GPU (`6144 MiB VRAM`) + `16.37 GB` RAM",
        "- **Direct Hardware Measurement**: `nvidia-smi --query-gpu=power.draw,memory.used` sampled every `0.5s` (`gpu_energy_joules = ∫ P_gpu(t) dt`). CPU/DRAM power is not reported by `nvidia-smi` and is **not** extrapolated.",
        "",
        "| Model | Strategy | Verified Fixes | Peak VRAM (MiB) | Mean GPU Power (W) | Total GPU Energy (J) | GPU Joules / Fix | Total Tokens | Tokens / Fix | Secs / Fix |",
        "| :--- | :--- | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for a in agg:
        jpf = f"{a['gpu_joules_per_verified_fix']:,.1f} J" if a["gpu_joules_per_verified_fix"] is not None else "N/A (0 fixes)"
        tpf = f"{a['tokens_per_verified_fix']:,.0f}" if a["tokens_per_verified_fix"] is not None else "N/A (0 fixes)"
        spf = f"{a['seconds_per_verified_fix']:.1f}s" if a["seconds_per_verified_fix"] is not None else "N/A"
        md.append(
            f"| `{a['model']}` | `{a['strategy']}` | **{a['verified_fixes']}/{a['runs']}** ({a['verified_repair_rate']*100:.0f}%) | "
            f"{a['peak_vram_mib']:.0f} | {a['mean_gpu_watts']:.1f} W | {a['total_gpu_energy_joules']:,.1f} J | "
            f"**{jpf}** | {a['total_tokens']:,} | **{tpf}** | {spf} |"
        )
    (out_dir / "accessibility_power_comparison.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved GPU energy & accessibility study to {out_dir}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
