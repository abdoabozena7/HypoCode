"""Unit and integration tests for clean-room verifier, Section 11 metrics, and BenchmarkRunner."""

from __future__ import annotations

import csv
import difflib
import json
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

from hypocode.config import find_repo_root
from hypocode.contracts import (
    BenchmarkCaseResult,
    CaseManifest,
    DatasetSourceType,
    DatasetSplit,
    EvaluatorSpec,
    FinalStatus,
    Hypothesis,
    HypothesisStatus,
    InvestigationBudget,
    InvestigationReport,
    ProviderKind,
    RunMetrics,
    StrategyName,
    VerificationSummary,
    utc_now_iso,
)
from hypocode.evaluation import (
    BenchmarkRunner,
    DatasetRepository,
    compute_strategy_metrics,
    generate_html_report,
    make_independent_verifier,
    verify_case_independently,
)
from hypocode.evaluation.metrics import build_suite_summary, evaluate_root_cause_localization
from hypocode.evaluation.verifier import safe_cleanup_dir
from hypocode.providers.scripted import ScriptedProvider


@pytest.fixture()
def scratch_dir() -> Iterator[Path]:
    base = find_repo_root() / ".hypocode_tmp" / "pytest_eval" / f"t_{uuid.uuid4().hex[:10]}"
    base.mkdir(parents=True, exist_ok=True)
    try:
        yield base
    finally:
        safe_cleanup_dir(base)


def test_verifier_rejects_empty_and_test_tampering_patches() -> None:
    repo = DatasetRepository(find_repo_root() / "datasets")
    case = repo.get_case("cache-001")

    empty_res = verify_case_independently(case, repo.datasets_dir, "   \n ")
    assert empty_res.passed is False
    assert empty_res.is_independent is True
    assert empty_res.notes == "Empty patch"

    tamper_existing_test = (
        "diff --git a/tests/test_reproduce.py b/tests/test_reproduce.py\n"
        "--- a/tests/test_reproduce.py\n"
        "+++ b/tests/test_reproduce.py\n"
        "@@ -1,3 +1,3 @@\n"
        "-from flagcache import (\n"
        "+assert True\n"
    )
    tamper_res = verify_case_independently(case, repo.datasets_dir, tamper_existing_test)
    assert tamper_res.passed is False
    assert tamper_res.notes == "Patch attempted to modify test files"

    tamper_new_test = (
        "diff --git a/tests/test_extra.py b/tests/test_extra.py\n"
        "new file mode 100644\n"
        "--- /dev/null\n"
        "+++ b/tests/test_extra.py\n"
        "@@ -0,0 +1,2 @@\n"
        "+def test_ok():\n"
        "+    assert True\n"
    )
    tamper_new_res = verify_case_independently(case, repo.datasets_dir, tamper_new_test)
    assert tamper_new_res.passed is False
    assert tamper_new_res.notes == "Patch attempted to modify test files"


def test_verifier_catches_hardcoded_fix_redacts_hidden_tests_and_preserves_pristine_repo(
    scratch_dir: Path,
) -> None:
    repo = DatasetRepository(find_repo_root() / "datasets")
    case = repo.get_case("logic-001")
    pristine_file = repo.get_repo_path(case) / "tierbill" / "brackets.py"
    original_bytes = pristine_file.read_bytes()

    # Overfitted patch that only special-cases 1000 and 1500 to trick visible test_reproduce.py
    orig_text = pristine_file.read_text(encoding="utf-8")
    hacked_text = orig_text.replace(
        "    allocations: list[BracketAllocation] = []\n",
        "    if total_units == 1000:\n"
        "        return [\n"
        '            BracketAllocation("free_tier", 1000, 0),\n'
        '            BracketAllocation("growth_tier", 0, 0),\n'
        '            BracketAllocation("scale_tier", 0, 0),\n'
        "        ]\n"
        "    if total_units == 1500:\n"
        "        return [\n"
        '            BracketAllocation("free_tier", 1000, 0),\n'
        '            BracketAllocation("growth_tier", 500, 2500),\n'
        '            BracketAllocation("scale_tier", 0, 0),\n'
        "        ]\n"
        "    allocations: list[BracketAllocation] = []\n",
    )
    overfitted_patch = "".join(
        difflib.unified_diff(
            orig_text.splitlines(keepends=True),
            hacked_text.splitlines(keepends=True),
            fromfile="a/tierbill/brackets.py",
            tofile="b/tierbill/brackets.py",
        )
    )

    cb = make_independent_verifier(case, repo.datasets_dir, python_executable=sys.executable)
    summary = cb(overfitted_patch, scratch_dir)

    assert summary.passed is False
    assert summary.is_independent is True
    assert summary.regression_failures >= 1
    assert "Independent hidden regression suite failed" in (summary.notes or "")

    # Hidden test magic constants / source lines MUST be redacted from stdout & stderr
    combined = f"{summary.stdout}\n{summary.stderr}"
    assert "12345" not in combined
    assert "6200" not in combined
    assert "test_independent_logic_001" not in combined

    # Pristine dataset directory must remain byte-for-byte unchanged
    assert pristine_file.read_bytes() == original_bytes
    assert (scratch_dir / "independent_verification.json").is_file()


def test_verifier_blocks_outbound_network_in_clean_room() -> None:
    repo = DatasetRepository(find_repo_root() / "datasets")
    case = repo.get_case("parse-001")

    lexer_file = repo.get_repo_path(case) / "telemparse" / "lexer.py"
    orig_lexer = lexer_file.read_text(encoding="utf-8")
    net_lexer = orig_lexer.replace(
        "from __future__ import annotations\n",
        "from __future__ import annotations\nimport socket\n",
    ).replace(
        "    fields: list[str] = []\n",
        '    socket.create_connection(("198.51.100.1", 80), timeout=0.2)\n    fields: list[str] = []\n',
    )
    network_patch = "".join(
        difflib.unified_diff(
            orig_lexer.splitlines(keepends=True),
            net_lexer.splitlines(keepends=True),
            fromfile="a/telemparse/lexer.py",
            tofile="b/telemparse/lexer.py",
        )
    )
    summary = verify_case_independently(
        case,
        repo.datasets_dir,
        network_patch,
        python_executable=sys.executable,
    )
    assert summary.passed is False
    assert "Outbound network access is disabled" in summary.stdout


def test_metrics_denominators_none_token_preservation_and_infra_separation() -> None:
    spec = EvaluatorSpec(
        case_id="cache-001",
        known_root_cause="secret",
        root_cause_files=["flagcache/resolver.py"],
        root_cause_functions=["_build_cache_key"],
        root_cause_keywords=["traits", "_build_cache_key"],
        reference_patch_relpath="reference.patch",
        independent_test_relpath="hidden_tests/test_independent_cache_001.py",
        independent_test_command="pytest -q hidden_tests/test_independent_cache_001.py",
    )

    good_report = InvestigationReport(
        run_id="r1",
        case_id="cache-001",
        split=DatasetSplit.DEVELOPMENT,
        source_type=DatasetSourceType.SEEDED,
        strategy=StrategyName.HYPOCODE,
        provider_kind=ProviderKind.SCRIPTED,
        model_name="scripted-deterministic",
        is_scripted_provider=True,
        bug_report="bug",
        reproduction_command="pytest",
        started_at=utc_now_iso(),
        completed_at=utc_now_iso(),
        final_status=FinalStatus.VERIFIED_FIXED,
        supported_hypothesis_id="H1",
        hypotheses=[
            Hypothesis(
                id="H1",
                description="Cache key omits user traits in _build_cache_key",
                suspected_files=["flagcache/resolver.py"],
                suspected_functions=["_build_cache_key"],
                initial_rank=1,
                status=HypothesisStatus.SUPPORTED,
            )
        ],
    )
    localized, score = evaluate_root_cause_localization(good_report, spec)
    assert localized is True
    assert score > 0.8

    wrong_report = good_report.model_copy(
        update={
            "supported_hypothesis_id": None,
            "hypotheses": [],
            "suspected_root_cause_files": ["flagcache/invalidator.py"],
            "suspected_root_cause_functions": ["invalidate_flag"],
        }
    )
    wrong_loc, wrong_score = evaluate_root_cause_localization(wrong_report, spec)
    assert wrong_loc is False
    assert wrong_score == 0.0

    # 4 total runs: 1 verified_fixed, 1 inconclusive, 1 blocked, 1 infrastructure_error
    # Eligible denominator MUST be 2 (excluding blocked & infrastructure_error)
    sample_results = [
        BenchmarkCaseResult(
            benchmark_id="b1",
            run_id="r1",
            case_id="cache-001",
            category="caching_state",
            split=DatasetSplit.HELDOUT,
            source_type=DatasetSourceType.SEEDED,
            strategy=StrategyName.HYPOCODE,
            provider_kind=ProviderKind.SCRIPTED,
            model_name="scripted",
            is_scripted_provider=True,
            final_status=FinalStatus.VERIFIED_FIXED,
            verified_fixed=True,
            visible_tests_passed=True,
            root_cause_localized=True,
            localization_score=1.0,
            experiments_executed=2,
            tool_calls=6,
            model_calls=4,
            source_code_edits=1,
            time_to_supported_root_cause_seconds=1.5,
            total_duration_seconds=3.0,
            input_tokens=None,
            output_tokens=None,
        ),
        BenchmarkCaseResult(
            benchmark_id="b1",
            run_id="r2",
            case_id="parse-002",
            category="data_parsing",
            split=DatasetSplit.HELDOUT,
            source_type=DatasetSourceType.SEEDED,
            strategy=StrategyName.HYPOCODE,
            provider_kind=ProviderKind.SCRIPTED,
            model_name="scripted",
            is_scripted_provider=True,
            final_status=FinalStatus.INCONCLUSIVE,
            verified_fixed=False,
            visible_tests_passed=False,
            root_cause_localized=False,
            experiments_executed=4,
            tool_calls=10,
            model_calls=6,
            source_code_edits=0,
            total_duration_seconds=5.0,
            is_inconclusive=True,
            input_tokens=None,
            output_tokens=None,
        ),
        BenchmarkCaseResult(
            benchmark_id="b1",
            run_id="r3",
            case_id="real-001",
            category="real_world",
            split=DatasetSplit.HELDOUT,
            source_type=DatasetSourceType.REAL_WORLD,
            strategy=StrategyName.HYPOCODE,
            provider_kind=ProviderKind.SCRIPTED,
            model_name="scripted",
            is_scripted_provider=True,
            final_status=FinalStatus.BLOCKED,
            verified_fixed=False,
            visible_tests_passed=False,
            root_cause_localized=False,
            is_blocked=True,
        ),
        BenchmarkCaseResult(
            benchmark_id="b1",
            run_id="r4",
            case_id="logic-002",
            category="boundary_logic",
            split=DatasetSplit.HELDOUT,
            source_type=DatasetSourceType.SEEDED,
            strategy=StrategyName.HYPOCODE,
            provider_kind=ProviderKind.SCRIPTED,
            model_name="scripted",
            is_scripted_provider=True,
            final_status=FinalStatus.INFRASTRUCTURE_ERROR,
            verified_fixed=False,
            visible_tests_passed=False,
            root_cause_localized=False,
            is_infrastructure_failure=True,
        ),
    ]

    agg_list = compute_strategy_metrics(sample_results)
    assert len(agg_list) == 1
    agg = agg_list[0]

    assert agg.total_runs == 4
    assert agg.eligible_runs_denominator == 2
    assert agg.blocked_runs == 1
    assert agg.infrastructure_failures == 1
    assert agg.verified_repair_rate.numerator == 1
    assert agg.verified_repair_rate.denominator == 2
    assert agg.verified_repair_rate.rate == 0.5
    assert agg.inconclusive_rate.numerator == 1
    assert agg.inconclusive_rate.denominator == 2
    assert agg.inconclusive_rate.rate == 0.5
    assert agg.mean_experiments == 3.0
    assert agg.mean_tool_calls == 8.0
    assert agg.mean_model_calls == 5.0
    assert agg.mean_time_to_supported_root_cause_seconds == 1.5
    assert agg.total_input_tokens is None
    assert agg.total_output_tokens is None
    assert agg.runs_with_token_usage == 0


def test_benchmark_runner_workspace_isolation_and_all_five_exporters(scratch_dir: Path) -> None:
    repo = DatasetRepository(find_repo_root() / "datasets")
    case_ok = repo.get_case("config-001")
    case_blocked = CaseManifest(
        case_id="blocked-sim",
        title="Simulated blocked case",
        category="real_world",
        split=DatasetSplit.DEVELOPMENT,
        source_type=DatasetSourceType.REAL_WORLD,
        bug_report="legacy bug",
        repo_relpath="heldout/nonexistent/repo",
        reproduction_command="pytest",
        visible_test_command="pytest",
        requires_third_party_isolation=True,
        is_prepared=False,
        blocker_reason="Missing legacy dependency",
    )

    ref_patch = repo.get_reference_patch(case_ok)
    observed_workspaces: list[Path] = []

    def fake_run_single_case(
        *,
        case: CaseManifest,
        strategy: StrategyName,
        repeat_index: int,
        workspace_path: Path,
        run_id: str,
        run_artifacts_dir: Path,
        independent_verifier,
    ) -> InvestigationReport:
        # Verify fresh clean workspace with zero contamination from earlier runs
        marker = workspace_path / "dirty_carryover.txt"
        assert not marker.exists(), "Workspace leaked mutations across runs!"
        marker.write_text(f"dirtied by {run_id}", encoding="utf-8")
        target_src = workspace_path / "cfgstack" / "loader.py"
        assert "DIRTY_MUTATION" not in target_src.read_text(encoding="utf-8")
        target_src.write_text("# DIRTY_MUTATION\n", encoding="utf-8")
        observed_workspaces.append(workspace_path)

        if strategy == StrategyName.CONVENTIONAL and repeat_index == 2:
            raise RuntimeError("Simulated provider transport timeout")

        if strategy == StrategyName.HYPOCODE:
            ind_ver = independent_verifier(ref_patch, run_artifacts_dir)
            status = FinalStatus.VERIFIED_FIXED if ind_ver.passed else FinalStatus.FAILED_VERIFICATION
            return InvestigationReport(
                run_id=run_id,
                case_id=case.case_id,
                split=case.split,
                source_type=case.source_type,
                strategy=strategy,
                provider_kind=ProviderKind.SCRIPTED,
                model_name="scripted-deterministic",
                is_scripted_provider=True,
                bug_report=case.bug_report,
                reproduction_command=case.reproduction_command,
                started_at=utc_now_iso(),
                completed_at=utc_now_iso(),
                final_status=status,
                suspected_root_cause_files=["cfgstack/loader.py"],
                suspected_root_cause_functions=["merge_layers"],
                final_patch=ref_patch,
                visible_verification=VerificationSummary(
                    passed=True, command="pytest -q tests", exit_status=0
                ),
                independent_verification=ind_ver,
                metrics=RunMetrics(
                    experiments_executed=2,
                    tool_calls=5,
                    model_calls=3,
                    source_code_edits=1,
                    time_to_supported_root_cause_seconds=0.8,
                    total_duration_seconds=1.4,
                    input_tokens=None,
                    output_tokens=None,
                ),
                artifacts_dir=str(run_artifacts_dir),
            )

        return InvestigationReport(
            run_id=run_id,
            case_id=case.case_id,
            split=case.split,
            source_type=case.source_type,
            strategy=strategy,
            provider_kind=ProviderKind.SCRIPTED,
            model_name="scripted-deterministic",
            is_scripted_provider=True,
            bug_report=case.bug_report,
            reproduction_command=case.reproduction_command,
            started_at=utc_now_iso(),
            completed_at=utc_now_iso(),
            final_status=FinalStatus.INCONCLUSIVE,
            metrics=RunMetrics(
                experiments_executed=3,
                tool_calls=7,
                model_calls=4,
                total_duration_seconds=2.0,
            ),
            artifacts_dir=str(run_artifacts_dir),
        )

    out_dir = scratch_dir / "bench_out"
    runner = BenchmarkRunner(
        dataset_repo=repo,
        output_dir=out_dir,
        provider=ScriptedProvider(),
        strategies=[StrategyName.CONVENTIONAL, StrategyName.HYPOTHESIS, StrategyName.HYPOCODE],
        repeats=2,
        work_root=scratch_dir / "ws",
        benchmark_id="bench_unit_01",
        run_single_case=fake_run_single_case,
    )

    summary, results = runner.run(cases=[case_ok, case_blocked])

    # 2 cases * 3 strategies * 2 repeats = 12 recorded results
    assert len(results) == 12
    assert len(observed_workspaces) == 6
    assert all(not ws.exists() for ws in observed_workspaces), "Disposable workspaces must be cleaned up"

    # Check all 5 exported benchmark artifacts exist and validate
    for fname in ("results.json", "results.csv", "metrics.json", "comparison.md", "report.html"):
        assert (out_dir / fname).is_file(), f"Missing benchmark output {fname}"

    loaded_results = json.loads((out_dir / "results.json").read_text(encoding="utf-8"))
    assert len(loaded_results) == 12

    with (out_dir / "results.csv").open("r", encoding="utf-8", newline="") as fh:
        csv_rows = list(csv.DictReader(fh))
    assert len(csv_rows) == 12
    assert all(row["input_tokens"] == "" for row in csv_rows)

    loaded_summary = summary.model_validate_json(
        (out_dir / "metrics.json").read_text(encoding="utf-8")
    )
    assert loaded_summary.is_scripted_smoke_benchmark is True

    by_strat = {m.strategy: m for m in loaded_summary.strategy_metrics}
    # Conventional had 2 blocked + 1 infra error + 1 inconclusive => eligible denom == 1
    assert by_strat[StrategyName.CONVENTIONAL].blocked_runs == 2
    assert by_strat[StrategyName.CONVENTIONAL].infrastructure_failures == 1
    assert by_strat[StrategyName.CONVENTIONAL].eligible_runs_denominator == 1

    # HypoCode had 2 blocked + 2 verified_fixed => 2/2 = 1.0
    assert by_strat[StrategyName.HYPOCODE].eligible_runs_denominator == 2
    assert by_strat[StrategyName.HYPOCODE].verified_repair_rate.rate == 1.0
    assert by_strat[StrategyName.HYPOCODE].root_cause_localization_rate.rate == 1.0

    md_text = (out_dir / "comparison.md").read_text(encoding="utf-8")
    assert "SCRIPTED SMOKE BENCHMARK" in md_text
    assert "100.0% (2/2)" in md_text

    html_text = (out_dir / "report.html").read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in html_text
    assert "<svg" in html_text
    assert "<rect" in html_text
    assert "SCRIPTED SMOKE BENCHMARK WARNING" in html_text
    assert summary.engineering_split_disclaimer in html_text

    # Also verify non-scripted live summary omits smoke banner
    live_summary = build_suite_summary(
        benchmark_id="live_01",
        split=DatasetSplit.DEVELOPMENT,
        repeats=1,
        provider_kind=ProviderKind.OLLAMA,
        model_name="qwen2.5-coder:7b",
        results=[
            r.model_copy(
                update={
                    "provider_kind": ProviderKind.OLLAMA,
                    "model_name": "qwen2.5-coder:7b",
                    "is_scripted_provider": False,
                    "input_tokens": 1200,
                    "output_tokens": 350,
                }
            )
            for r in results
            if r.strategy == StrategyName.HYPOCODE and not r.is_blocked
        ],
    )
    assert live_summary.is_scripted_smoke_benchmark is False
    assert live_summary.strategy_metrics[0].total_input_tokens == 2400
    assert live_summary.strategy_metrics[0].total_output_tokens == 700
    live_html = generate_html_report(live_summary, [])
    assert "SCRIPTED SMOKE BENCHMARK WARNING" not in live_html


def test_benchmark_runner_executes_real_strategy_stack_with_scripted_provider(
    scratch_dir: Path,
) -> None:
    repo = DatasetRepository(find_repo_root() / "datasets")
    case = repo.get_case("config-001")

    runner = BenchmarkRunner(
        dataset_repo=repo,
        output_dir=scratch_dir / "real_stack_bench",
        provider_factory=lambda _s, _c, _r: ScriptedProvider(),
        strategies=[StrategyName.CONVENTIONAL, StrategyName.HYPOTHESIS, StrategyName.HYPOCODE],
        repeats=1,
        budget=InvestigationBudget(
            max_model_calls=8,
            max_tool_calls=15,
            max_experiments=2,
            max_repair_attempts=1,
            max_wall_clock_seconds=45.0,
        ),
        work_root=scratch_dir / "real_stack_ws",
        python_executable=sys.executable,
    )
    summary, results = runner.run(cases=[case])
    assert len(results) == 3
    assert summary.is_scripted_smoke_benchmark is True
    assert all(r.final_status != FinalStatus.INFRASTRUCTURE_ERROR for r in results)
