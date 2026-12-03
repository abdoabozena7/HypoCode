"""End-to-end integration tests connecting Workspace, Tools, Engine, Strategies, Evaluator, and TUI."""

from __future__ import annotations

from pathlib import Path

from hypocode.config import HypoCodeConfig
from hypocode.contracts import (
    DatasetSplit,
    FinalStatus,
    ProviderKind,
    StrategyName,
)
from hypocode.evaluation import BenchmarkRunner, DatasetRepository
from hypocode.providers import create_provider
from hypocode.runtime import (
    load_replay_bundle,
    make_tui_artifact_loader,
    make_tui_run_launcher,
    run_local_project,
    run_prepared_case,
)
from hypocode.tui import HypoCodeApp


def test_end_to_end_prepared_case_all_three_strategies(tmp_path: Path) -> None:
    """Gate 5 & Gate 8: Verify all 3 strategies run end-to-end on cache-001 with real clean-room verification."""
    cfg = HypoCodeConfig.load(
        overrides={
            "provider_kind": ProviderKind.SCRIPTED,
            "model_name": "scripted-deterministic",
            "artifacts_dir": tmp_path / "artifacts",
        }
    )

    reports = {}
    for strategy in (StrategyName.CONVENTIONAL, StrategyName.HYPOTHESIS, StrategyName.HYPOCODE):
        rep = run_prepared_case(
            case_id="cache-001",
            config=cfg,
            strategy=strategy,
        )
        reports[strategy] = rep
        assert rep.is_scripted_provider is True
        assert rep.final_status == FinalStatus.VERIFIED_FIXED
        assert rep.visible_verification is not None and rep.visible_verification.passed
        assert rep.independent_verification is not None and rep.independent_verification.passed
        assert rep.independent_verification.is_independent is True
        assert "flagcache/resolver.py" in rep.final_patch
        assert ".hypocode_probes" not in rep.final_patch
        assert rep.metrics.input_tokens is None

    # Strategy C (HypoCode EIG/cost) selects the low-cost high-EIG probe directly (1 experiment),
    # whereas Strategy B (LLM order) runs the costlier experiment first (2 experiments),
    # and Strategy A (Conventional) runs 0 structured experiments.
    assert reports[StrategyName.CONVENTIONAL].metrics.experiments_executed == 0
    assert reports[StrategyName.HYPOCODE].metrics.experiments_executed == 1
    assert (
        reports[StrategyName.HYPOTHESIS].metrics.experiments_executed
        >= reports[StrategyName.HYPOCODE].metrics.experiments_executed
    )

    # Verify replay bundle loads cleanly and marks events as is_replay=True
    run_dir, replay_events, loaded_report = load_replay_bundle(
        reports[StrategyName.HYPOCODE].run_id,
        cfg.artifacts_dir,
    )
    assert run_dir.is_dir()
    assert len(replay_events) > 5
    assert all(ev.is_replay for ev in replay_events)
    assert loaded_report is not None
    assert loaded_report.final_status == FinalStatus.VERIFIED_FIXED


def test_local_user_project_distinguishes_visible_tests_from_verified_fixed(tmp_path: Path) -> None:
    """Section 6: Ordinary user projects without hidden evaluator tests report VISIBLE_TESTS_PASSED."""
    user_proj = tmp_path / "my_calc_app"
    (user_proj / "tests").mkdir(parents=True)
    (user_proj / "calc.py").write_text(
        "def apply_discount(price: float, discount: float) -> float:\n"
        "    return price + discount\n",
        encoding="utf-8",
    )
    (user_proj / "tests" / "test_calc.py").write_text(
        "from calc import apply_discount\n\n"
        "def test_discount():\n"
        "    assert apply_discount(100.0, 15.0) == 85.0\n",
        encoding="utf-8",
    )

    cfg = HypoCodeConfig.load(
        overrides={
            "provider_kind": ProviderKind.SCRIPTED,
            "artifacts_dir": tmp_path / "artifacts",
        }
    )
    report = run_local_project(
        project_dir=user_proj,
        bug_report="apply_discount(100.0, 15.0) adds discount instead of subtracting it, returning 115.0.",
        reproduction_command="pytest -q tests/test_calc.py",
        config=cfg,
        strategy=StrategyName.HYPOCODE,
    )
    # Original user directory MUST remain untouched!
    assert "price + discount" in (user_proj / "calc.py").read_text(encoding="utf-8")
    assert report.final_status == FinalStatus.VISIBLE_TESTS_PASSED
    assert report.independent_verification is None
    assert report.visible_verification is not None and report.visible_verification.passed


async def test_integrated_tui_with_real_replay_bundle(tmp_path: Path) -> None:
    """Gate 7: Verify TUI loads a real recorded engine run in Replay mode and renders all views."""
    cfg = HypoCodeConfig.load(
        overrides={
            "provider_kind": ProviderKind.SCRIPTED,
            "artifacts_dir": tmp_path / "artifacts",
        }
    )
    report = run_prepared_case(
        case_id="cache-001",
        config=cfg,
        strategy=StrategyName.HYPOCODE,
    )
    _, events, loaded_report = load_replay_bundle(report.run_id, cfg.artifacts_dir)
    repo = DatasetRepository(cfg.datasets_dir)

    app = HypoCodeApp(
        config=cfg,
        available_cases=repo.list_cases(split=DatasetSplit.DEVELOPMENT),
        run_launcher=make_tui_run_launcher(cfg),
        replay_events=events,
        replay_report=loaded_report,
        artifact_loader=make_tui_artifact_loader(cfg.artifacts_dir),
    )
    async with app.run_test(size=(130, 42)) as pilot:
        await pilot.pause()
        assert app.state.is_replay is True
        assert app.state.final_status == FinalStatus.VERIFIED_FIXED
        assert "H1" in app.state.hypotheses
        assert "flagcache/resolver.py" in app.state.current_patch


def test_integrated_benchmark_runner_generates_all_five_outputs(tmp_path: Path) -> None:
    """Gate 8 & Section 12: Multi-strategy benchmark produces JSON, CSV, metrics, MD, and HTML."""
    cfg = HypoCodeConfig.load(
        overrides={
            "provider_kind": ProviderKind.SCRIPTED,
            "artifacts_dir": tmp_path / "artifacts",
        }
    )
    repo = DatasetRepository(cfg.datasets_dir)
    one_case = [repo.get_case("logic-001")]
    out_dir = tmp_path / "bench_out"

    runner = BenchmarkRunner(
        dataset_repo=repo,
        output_dir=out_dir,
        provider_factory=lambda _s, _c, _r: create_provider(cfg),
        strategies=[StrategyName.CONVENTIONAL, StrategyName.HYPOTHESIS, StrategyName.HYPOCODE],
        repeats=1,
        budget=cfg.budget,
    )
    summary, results = runner.run(cases=one_case, split=DatasetSplit.DEVELOPMENT)
    assert summary.is_scripted_smoke_benchmark is True
    assert len(results) == 3
    assert all(r.verified_fixed for r in results)
    for fname in ("results.json", "results.csv", "metrics.json", "comparison.md", "report.html"):
        fpath = out_dir / fname
        assert fpath.is_file() and fpath.stat().st_size > 0
    html_text = (out_dir / "report.html").read_text(encoding="utf-8")
    assert "<svg" in html_text
    assert "SCRIPTED" in html_text.upper()
