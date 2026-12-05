"""Capture authentic Textual SVG screenshots of HypoCode TUI from real recorded artifacts."""

from __future__ import annotations

import asyncio
from pathlib import Path

from textual.widgets import TabbedContent

from hypocode.config import HypoCodeConfig
from hypocode.contracts import DatasetSplit
from hypocode.evaluation import DatasetRepository
from hypocode.runtime import (
    load_benchmark_summaries,
    load_replay_bundle,
    make_tui_artifact_loader,
    make_tui_run_launcher,
)
from hypocode.tui import HypoCodeApp


async def capture_demos() -> list[Path]:
    cfg = HypoCodeConfig.load()
    demos_dir = (cfg.artifacts_dir / "demos").resolve()
    demos_dir.mkdir(parents=True, exist_ok=True)

    # Prefer a Cycle 1 recorded LIVE verified run (clean stderr, zero scripted banner)
    cycle1_live_dir = (
        cfg.artifacts_dir
        / "benchmarks"
        / "frozen_heldout_gemma4"
        / "runs"
        / "frozen_heldout_gemma4_integ-002_hypocode_r1"
    )
    live_run_dir = (
        cfg.artifacts_dir
        / "benchmarks"
        / "live_gemma4_cache001"
        / "runs"
        / "live_gemma4_cache001_cache-001_hypocode_r1"
    )
    bench_run_dir = (
        cfg.artifacts_dir
        / "benchmarks"
        / "smoke_dev_v1"
        / "runs"
        / "smoke_dev_v1_cache-001_hypocode_r1"
    )
    if cycle1_live_dir.is_dir():
        run_ref = str(cycle1_live_dir)
    elif live_run_dir.is_dir():
        run_ref = str(live_run_dir)
    elif bench_run_dir.is_dir():
        run_ref = str(bench_run_dir)
    else:
        runs = sorted((cfg.artifacts_dir / "runs").glob("run_cache-001_hypocode_*"), reverse=True)
        if not runs:
            raise FileNotFoundError("No recorded cache-001 hypocode run found.")
        run_ref = str(runs[0])

    _, events, report = load_replay_bundle(run_ref, cfg.artifacts_dir)
    summaries = load_benchmark_summaries(cfg.artifacts_dir)
    repo = DatasetRepository(cfg.datasets_dir)

    app = HypoCodeApp(
        config=cfg,
        available_cases=repo.list_cases(),
        run_launcher=make_tui_run_launcher(cfg),
        replay_events=events,
        replay_report=report,
        benchmark_summaries=summaries,
        artifact_loader=make_tui_artifact_loader(cfg.artifacts_dir),
    )

    saved: list[Path] = []
    async with app.run_test(size=(140, 44)) as pilot:
        await pilot.pause(0.25)
        inv_svg = demos_dir / "tui_investigation_replay.svg"
        app.save_screenshot(filename=inv_svg.name, path=str(demos_dir))
        saved.append(inv_svg)

        tabs = app.query_one(TabbedContent)
        for tab_id, out_name in [
            ("tab-experiments", "tui_experiments_view.svg"),
            ("tab-patch", "tui_patch_view.svg"),
            ("tab-benchmarks", "tui_benchmarks_view.svg"),
        ]:
            try:
                tabs.active = tab_id
                await pilot.pause(0.25)
                out_path = demos_dir / out_name
                app.save_screenshot(filename=out_path.name, path=str(demos_dir))
                saved.append(out_path)
            except Exception:
                continue

    return saved


if __name__ == "__main__":
    paths = asyncio.run(capture_demos())
    for p in paths:
        print(f"Captured: {p}")
