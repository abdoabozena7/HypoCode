"""Headless Textual tests for the HypoCode TUI (Worker C)."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from textual.containers import Container
from textual.widgets import DataTable, Input, RichLog, Select, Static, TextArea, Tree

from hypocode.config import HypoCodeConfig
from hypocode.contracts import (
    BenchmarkSuiteSummary,
    CaseManifest,
    DatasetSourceType,
    DatasetSplit,
    EvidenceRecord,
    EvidenceRelation,
    EventCallback,
    EventType,
    ExperimentPlan,
    ExperimentStatus,
    FinalStatus,
    Hypothesis,
    HypothesisStatus,
    InvestigationEvent,
    InvestigationReport,
    ObservableCheck,
    ObservableCheckKind,
    OutcomePrediction,
    ProviderKind,
    RateMetric,
    RawEvidenceArtifact,
    RunControl,
    RunMetrics,
    StrategyAggregateMetrics,
    StrategyName,
    ToolName,
    ToolResult,
    VerificationSummary,
    WorkflowPhase,
)
from hypocode.tui import HypoCodeApp, TuiInvestigationState, TuiRunRequest


def _sample_cases() -> list[CaseManifest]:
    return [
        CaseManifest(
            case_id="dev_off_by_one",
            title="Pagination slice off-by-one boundary",
            category="boundary_logic",
            split=DatasetSplit.DEVELOPMENT,
            source_type=DatasetSourceType.SEEDED,
            bug_report="paginate(items, page=2, size=5) drops index 5 and returns wrong slice.",
            repo_relpath="datasets/repos/dev_off_by_one",
            reproduction_command="pytest tests/test_pagination.py::test_page_two -q",
            visible_test_command="pytest -q",
        ),
        CaseManifest(
            case_id="dev_cache_mutation",
            title="Shared default cache dictionary mutation",
            category="mutable_default",
            split=DatasetSplit.DEVELOPMENT,
            source_type=DatasetSourceType.SEEDED,
            bug_report="Repeated calls leak cached keys across independent sessions.",
            repo_relpath="datasets/repos/dev_cache_mutation",
            reproduction_command="pytest tests/test_session.py -q",
            visible_test_command="pytest -q",
        ),
    ]


def _sample_events_and_report(run_id: str = "run_demo_001", is_replay: bool = False) -> tuple[
    list[InvestigationEvent],
    InvestigationReport,
    dict[str, RawEvidenceArtifact],
]:
    h1_initial = Hypothesis(
        id="H1",
        description="Start offset multiplies (page) instead of (page - 1) + 1 boundary error",
        suspected_files=["paginator.py"],
        suspected_functions=["paginate"],
        supporting_observations=["Page 2 skips item at index 5"],
        contradicting_observations=[],
        initial_rank=1,
        weight=0.55,
        status=HypothesisStatus.UNTESTED,
    )
    h2_initial = Hypothesis(
        id="H2",
        description="Input sequence is mutated in-place before slicing",
        suspected_files=["paginator.py"],
        suspected_functions=["normalize_items"],
        supporting_observations=[],
        contradicting_observations=[],
        initial_rank=2,
        weight=0.30,
        status=HypothesisStatus.UNTESTED,
    )
    h_unk = Hypothesis(
        id="H_UNK",
        description="Other unmodeled root cause",
        initial_rank=3,
        weight=0.15,
        status=HypothesisStatus.UNTESTED,
        is_unknown_placeholder=True,
    )

    exp1 = ExperimentPlan(
        id="E1",
        title="Probe start/end indices computed by paginate()",
        what_is_tested="Check exact slice indices on page=2, size=5 without mutating repo",
        distinguishes_hypotheses=["H1", "H2"],
        predictions={
            "H1": OutcomePrediction(pass_likelihood=0.90, expected_observation="start index equals 6 instead of 5"),
            "H2": OutcomePrediction(pass_likelihood=0.10, expected_observation="input list length shrinks"),
        },
        tool_name=ToolName.RUN_PROBE,
        tool_arguments={"probe_name": "check_slice"},
        estimated_cost=0.50,
        observable_check=ObservableCheck(kind=ObservableCheckKind.STDOUT_CONTAINS, value="First item on page 2: 6"),
        observable_assertion="stdout contains 'First item on page 2: 6'",
        current_entropy=1.41,
        expected_remaining_entropy=0.60,
        expected_information_gain=0.81,
        selection_score=1.62,
        status=ExperimentStatus.CANDIDATE,
    )

    tr_repro = ToolResult(
        invocation_id="inv_repro_1",
        tool_name=ToolName.RUN_TESTS,
        validated_arguments={"target": "tests/test_pagination.py::test_page_two", "extra_args": ["-q"]},
        exit_status=1,
        stdout="F\nAssertionError: assert [6, 7, 8, 9] == [5, 6, 7, 8, 9]",
        stderr="",
        duration_seconds=0.32,
        evidence_artifact_ref="art_repro_1",
    )
    tr_probe = ToolResult(
        invocation_id="inv_probe_1",
        tool_name=ToolName.RUN_PROBE,
        validated_arguments={"probe_name": "check_slice"},
        exit_status=0,
        stdout="First item on page 2: 6 (expected 5)",
        stderr="",
        duration_seconds=0.14,
        evidence_artifact_ref="art_probe_1",
    )
    raw_artifacts = {
        "art_repro_1": RawEvidenceArtifact(
            artifact_id="art_repro_1",
            invocation_id="inv_repro_1",
            tool_name=ToolName.RUN_TESTS,
            validated_arguments=tr_repro.validated_arguments,
            exit_status=1,
            raw_stdout="FULL RAW REPRO STDOUT:\nAssertionError: assert [6, 7, 8, 9] == [5, 6, 7, 8, 9]",
            raw_stderr="",
            duration_seconds=0.32,
        ),
        "art_probe_1": RawEvidenceArtifact(
            artifact_id="art_probe_1",
            invocation_id="inv_probe_1",
            tool_name=ToolName.RUN_PROBE,
            validated_arguments=tr_probe.validated_arguments,
            exit_status=0,
            raw_stdout="FULL RAW PROBE STDOUT:\nFirst item on page 2: 6 (expected 5)\nInput list unchanged: True",
            raw_stderr="",
            duration_seconds=0.14,
        ),
    }

    ev_repro = EvidenceRecord(
        evidence_id="ev_repro",
        experiment_id=None,
        stage=WorkflowPhase.REPRODUCE,
        summary="Reproduced failing assertion on page=2 slice",
        artifact_ref="art_repro_1",
        invocation_id="inv_repro_1",
        exit_status=1,
        observed_outcome="Exit status 1: [6, 7, 8, 9] != [5, 6, 7, 8, 9]",
    )
    ev_exp1 = EvidenceRecord(
        evidence_id="ev_1",
        experiment_id="E1",
        stage=WorkflowPhase.UPDATE_EVIDENCE,
        summary="Probe confirmed start index jumped to 6 while input remained intact",
        artifact_ref="art_probe_1",
        invocation_id="inv_probe_1",
        exit_status=0,
        observed_outcome="Matched observable check: First item on page 2: 6",
        hypothesis_impacts={
            "H1": EvidenceRelation.SUPPORTING,
            "H2": EvidenceRelation.CONTRADICTING,
        },
    )

    h1_supported = h1_initial.model_copy(
        update={
            "weight": 0.86,
            "status": HypothesisStatus.SUPPORTED,
            "supporting_observations": [
                "Page 2 skips item at index 5",
                "Probe E1 showed start index = 6 without input mutation",
            ],
            "evidence_refs": ["ev_1"],
        }
    )
    h2_contradicted = h2_initial.model_copy(
        update={
            "weight": 0.06,
            "status": HypothesisStatus.CONTRADICTED,
            "contradicting_observations": ["Probe E1 confirmed input sequence was not mutated"],
            "evidence_refs": ["ev_1"],
        }
    )
    h_unk_updated = h_unk.model_copy(update={"weight": 0.08})

    diff_patch = (
        "diff --git a/paginator.py b/paginator.py\n"
        "--- a/paginator.py\n"
        "+++ b/paginator.py\n"
        "@@ -2,5 +2,5 @@\n"
        " def paginate(items: list[int], page: int, size: int) -> list[int]:\n"
        "-    start = (page - 1) * size + 1\n"
        "+    start = (page - 1) * size\n"
        "     return items[start : start + size]\n"
    )

    vis_ver = VerificationSummary(
        passed=True,
        command="pytest -q",
        exit_status=0,
        stdout="4 passed in 0.11s",
        duration_seconds=0.11,
        is_independent=False,
    )
    indep_ver = VerificationSummary(
        passed=True,
        command="pytest tests/hidden_eval_pagination.py -q",
        exit_status=0,
        stdout="3 passed in 0.09s",
        duration_seconds=0.09,
        is_independent=True,
    )

    events_list = [
        InvestigationEvent(
            event_id="evt_1",
            run_id=run_id,
            sequence=1,
            phase=WorkflowPhase.INITIALIZE,
            event_type=EventType.RUN_STARTED,
            is_replay=is_replay,
            is_scripted_provider=True,
            message="Started scientific investigation",
            payload={
                "case_id": "dev_off_by_one",
                "project_label": "dev_off_by_one",
                "model_name": "scripted-deterministic",
                "provider_kind": "scripted",
                "strategy": "hypocode",
                "bug_report": "paginate(items, page=2, size=5) drops index 5 and returns wrong slice.",
                "reproduction_command": "pytest tests/test_pagination.py::test_page_two -q",
            },
        ),
        InvestigationEvent(
            event_id="evt_2",
            run_id=run_id,
            sequence=2,
            phase=WorkflowPhase.REPRODUCE,
            event_type=EventType.TOOL_CALLED,
            is_replay=is_replay,
            is_scripted_provider=True,
            message="Running reproduction command",
            payload={
                "invocation_id": "inv_repro_1",
                "tool_name": "run_tests",
                "command": "pytest tests/test_pagination.py::test_page_two -q",
            },
        ),
        InvestigationEvent(
            event_id="evt_3",
            run_id=run_id,
            sequence=3,
            phase=WorkflowPhase.REPRODUCE,
            event_type=EventType.TERMINAL_OUTPUT,
            is_replay=is_replay,
            is_scripted_provider=True,
            message="Streamed test failure",
            payload={
                "invocation_id": "inv_repro_1",
                "chunk": "F\nAssertionError: assert [6, 7, 8, 9] == [5, 6, 7, 8, 9]",
            },
        ),
        InvestigationEvent(
            event_id="evt_4",
            run_id=run_id,
            sequence=4,
            phase=WorkflowPhase.REPRODUCE,
            event_type=EventType.TOOL_COMPLETED,
            is_replay=is_replay,
            is_scripted_provider=True,
            message="Reproduction command exited with failure as expected",
            payload={"tool_result": tr_repro.model_dump()},
        ),
        InvestigationEvent(
            event_id="evt_5",
            run_id=run_id,
            sequence=5,
            phase=WorkflowPhase.REPRODUCE,
            event_type=EventType.EVIDENCE_RECORDED,
            is_replay=is_replay,
            is_scripted_provider=True,
            message="Recorded reproduction evidence",
            payload={"evidence": ev_repro.model_dump()},
        ),
        InvestigationEvent(
            event_id="evt_6",
            run_id=run_id,
            sequence=6,
            phase=WorkflowPhase.HYPOTHESIZE,
            event_type=EventType.HYPOTHESES_GENERATED,
            is_replay=is_replay,
            is_scripted_provider=True,
            message="Generated 2 competing hypotheses + H_UNK",
            payload={
                "hypotheses": [
                    h1_initial.model_dump(),
                    h2_initial.model_dump(),
                    h_unk.model_dump(),
                ]
            },
        ),
        InvestigationEvent(
            event_id="evt_7",
            run_id=run_id,
            sequence=7,
            phase=WorkflowPhase.PLAN_EXPERIMENTS,
            event_type=EventType.EXPERIMENTS_PLANNED,
            is_replay=is_replay,
            is_scripted_provider=True,
            message="Planned discriminating probe experiment E1",
            payload={"experiments": [exp1.model_dump()]},
        ),
        InvestigationEvent(
            event_id="evt_8",
            run_id=run_id,
            sequence=8,
            phase=WorkflowPhase.SELECT_EXPERIMENT,
            event_type=EventType.EXPERIMENT_SELECTED,
            is_replay=is_replay,
            is_scripted_provider=True,
            message="Selected E1 with highest EIG/cost score 1.62",
            payload={"experiment_id": "E1"},
        ),
        InvestigationEvent(
            event_id="evt_9",
            run_id=run_id,
            sequence=9,
            phase=WorkflowPhase.EXECUTE,
            event_type=EventType.TOOL_CALLED,
            is_replay=is_replay,
            is_scripted_provider=True,
            message="Executing probe E1",
            payload={
                "invocation_id": "inv_probe_1",
                "experiment_id": "E1",
                "tool_name": "run_probe",
                "arguments": {"probe_name": "check_slice"},
            },
        ),
        InvestigationEvent(
            event_id="evt_10",
            run_id=run_id,
            sequence=10,
            phase=WorkflowPhase.EXECUTE,
            event_type=EventType.TOOL_COMPLETED,
            is_replay=is_replay,
            is_scripted_provider=True,
            message="Probe E1 completed",
            payload={"tool_result": tr_probe.model_dump()},
        ),
        InvestigationEvent(
            event_id="evt_11",
            run_id=run_id,
            sequence=11,
            phase=WorkflowPhase.UPDATE_EVIDENCE,
            event_type=EventType.EVIDENCE_RECORDED,
            is_replay=is_replay,
            is_scripted_provider=True,
            message="Recorded evidence ev_1 for E1",
            payload={"evidence": ev_exp1.model_dump()},
        ),
        InvestigationEvent(
            event_id="evt_12",
            run_id=run_id,
            sequence=12,
            phase=WorkflowPhase.DECIDE,
            event_type=EventType.HYPOTHESIS_UPDATED,
            is_replay=is_replay,
            is_scripted_provider=True,
            message="Updated hypothesis weights; H1 supported",
            payload={
                "hypotheses": [
                    h1_supported.model_dump(),
                    h2_contradicted.model_dump(),
                    h_unk_updated.model_dump(),
                ]
            },
        ),
        InvestigationEvent(
            event_id="evt_13",
            run_id=run_id,
            sequence=13,
            phase=WorkflowPhase.REPAIR,
            event_type=EventType.REPAIR_APPLIED,
            is_replay=is_replay,
            is_scripted_provider=True,
            message="Applied minimal root-cause patch to paginator.py",
            payload={"patch": diff_patch},
        ),
        InvestigationEvent(
            event_id="evt_14",
            run_id=run_id,
            sequence=14,
            phase=WorkflowPhase.VERIFY,
            event_type=EventType.VERIFICATION_RESULT,
            is_replay=is_replay,
            is_scripted_provider=True,
            message="Visible and independent verification suites passed",
            payload={
                "visible_verification": vis_ver.model_dump(),
                "independent_verification": indep_ver.model_dump(),
            },
        ),
        InvestigationEvent(
            event_id="evt_15",
            run_id=run_id,
            sequence=15,
            phase=WorkflowPhase.REPORT,
            event_type=EventType.RUN_COMPLETED,
            is_replay=is_replay,
            is_scripted_provider=True,
            message="Investigation verified fixed",
            payload={
                "final_status": FinalStatus.VERIFIED_FIXED.value,
                "supported_hypothesis_id": "H1",
                "final_patch": diff_patch,
                "elapsed_seconds": 1.25,
            },
        ),
    ]

    exp1_done = exp1.model_copy(
        update={
            "status": ExperimentStatus.COMPLETED,
            "actual_outcome": ev_exp1.observed_outcome,
            "assertion_matched": True,
            "evidence_ref": "ev_1",
        }
    )
    report = InvestigationReport(
        run_id=run_id,
        case_id="dev_off_by_one",
        split=DatasetSplit.DEVELOPMENT,
        source_type=DatasetSourceType.SEEDED,
        strategy=StrategyName.HYPOCODE,
        provider_kind=ProviderKind.SCRIPTED,
        model_name="scripted-deterministic",
        is_scripted_provider=True,
        bug_report="paginate(items, page=2, size=5) drops index 5 and returns wrong slice.",
        reproduction_command="pytest tests/test_pagination.py::test_page_two -q",
        started_at="2026-12-03T19:00:00+00:00",
        completed_at="2026-12-03T19:00:01.250000+00:00",
        final_status=FinalStatus.VERIFIED_FIXED,
        reproduction_evidence_ref="ev_repro",
        hypotheses=[h1_supported, h2_contradicted, h_unk_updated],
        experiments=[exp1_done],
        evidence_records=[ev_repro, ev_exp1],
        supported_hypothesis_id="H1",
        root_cause_explanation="paginate() added + 1 to (page - 1) * size.",
        root_cause_evidence_refs=["ev_1"],
        suspected_root_cause_files=["paginator.py"],
        suspected_root_cause_functions=["paginate"],
        final_patch=diff_patch,
        visible_verification=vis_ver,
        independent_verification=indep_ver,
        metrics=RunMetrics(
            experiments_executed=1,
            tool_calls=3,
            model_calls=3,
            source_code_edits=1,
            time_to_supported_root_cause_seconds=0.8,
            total_duration_seconds=1.25,
        ),
    )
    return events_list, report, raw_artifacts


def _sample_benchmark_summaries() -> list[BenchmarkSuiteSummary]:
    return [
        BenchmarkSuiteSummary(
            benchmark_id="bench_smoke_01",
            split=DatasetSplit.DEVELOPMENT,
            repeats=1,
            provider_kind=ProviderKind.SCRIPTED,
            model_name="scripted-deterministic",
            is_scripted_smoke_benchmark=True,
            strategy_metrics=[
                StrategyAggregateMetrics(
                    strategy=StrategyName.CONVENTIONAL,
                    provider_kind=ProviderKind.SCRIPTED,
                    model_name="scripted-deterministic",
                    is_scripted_provider=True,
                    total_runs=8,
                    eligible_runs_denominator=8,
                    blocked_runs=0,
                    infrastructure_failures=0,
                    verified_repair_rate=RateMetric(numerator=5, denominator=8, rate=0.625),
                    root_cause_localization_rate=RateMetric(numerator=4, denominator=8, rate=0.50),
                    inconclusive_rate=RateMetric(numerator=2, denominator=8, rate=0.25),
                    regression_failure_rate=RateMetric(numerator=1, denominator=8, rate=0.125),
                    mean_experiments=0.0,
                    mean_tool_calls=9.5,
                    mean_model_calls=6.0,
                    mean_source_code_edits=2.8,
                ),
                StrategyAggregateMetrics(
                    strategy=StrategyName.HYPOTHESIS,
                    provider_kind=ProviderKind.SCRIPTED,
                    model_name="scripted-deterministic",
                    is_scripted_provider=True,
                    total_runs=8,
                    eligible_runs_denominator=8,
                    blocked_runs=0,
                    infrastructure_failures=0,
                    verified_repair_rate=RateMetric(numerator=6, denominator=8, rate=0.75),
                    root_cause_localization_rate=RateMetric(numerator=6, denominator=8, rate=0.75),
                    inconclusive_rate=RateMetric(numerator=1, denominator=8, rate=0.125),
                    regression_failure_rate=RateMetric(numerator=1, denominator=8, rate=0.125),
                    mean_experiments=2.5,
                    mean_tool_calls=7.0,
                    mean_model_calls=5.0,
                    mean_source_code_edits=1.4,
                ),
                StrategyAggregateMetrics(
                    strategy=StrategyName.HYPOCODE,
                    provider_kind=ProviderKind.SCRIPTED,
                    model_name="scripted-deterministic",
                    is_scripted_provider=True,
                    total_runs=8,
                    eligible_runs_denominator=8,
                    blocked_runs=0,
                    infrastructure_failures=0,
                    verified_repair_rate=RateMetric(numerator=8, denominator=8, rate=1.0),
                    root_cause_localization_rate=RateMetric(numerator=8, denominator=8, rate=1.0),
                    inconclusive_rate=RateMetric(numerator=0, denominator=8, rate=0.0),
                    regression_failure_rate=RateMetric(numerator=0, denominator=8, rate=0.0),
                    mean_experiments=1.4,
                    mean_tool_calls=5.2,
                    mean_model_calls=4.0,
                    mean_source_code_edits=1.0,
                ),
            ],
        )
    ]


import io
from rich.console import Console


def _render_static_text(widget: Static) -> str:
    buf = io.StringIO()
    console = Console(file=buf, width=140, force_terminal=False, color_system=None)
    console.print(widget.content)
    return buf.getvalue()


def _find_tree_nodes(node: Any, predicate: Any) -> list[Any]:
    found: list[Any] = []
    if predicate(node):
        found.append(node)
    for child in node.children:
        found.extend(_find_tree_nodes(child, predicate))
    return found


async def _wait_until(predicate: Any, pilot: Any, timeout: float = 4.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        await pilot.pause(0.03)
        if predicate():
            return
    raise AssertionError("Timed out waiting for expected TUI condition.")


@pytest.mark.asyncio
async def test_case_selection_autopopulates_and_responsive_resize() -> None:
    cases = _sample_cases()
    app = HypoCodeApp(config=HypoCodeConfig(), available_cases=cases)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        split_container = app.query_one("#investigation-split", Container)
        assert not app.is_narrow_layout
        assert split_container.styles.layout.name == "horizontal"

        case_select = app.query_one("#case-select", Select)
        case_select.value = "dev_off_by_one"
        await pilot.pause()

        bug_area = app.query_one("#bug-report-input", TextArea)
        repro_input = app.query_one("#repro-command-input", Input)
        vis_input = app.query_one("#visible-test-input", Input)

        assert bug_area.text == cases[0].bug_report
        assert repro_input.value == cases[0].reproduction_command
        assert vis_input.value == cases[0].visible_test_command

        req = app.build_run_request()
        assert isinstance(req, TuiRunRequest)
        assert req.case_id == "dev_off_by_one"
        assert req.bug_report == cases[0].bug_report
        assert req.reproduction_command == cases[0].reproduction_command
        assert req.strategy == StrategyName.HYPOCODE

    # Verify narrow layout (< 100 columns) switches split container to stacked vertical
    app_narrow = HypoCodeApp(
        config=HypoCodeConfig(),
        available_cases=cases,
        initial_case_id="dev_cache_mutation",
    )
    async with app_narrow.run_test(size=(85, 30)) as pilot:
        await pilot.pause()
        split_narrow = app_narrow.query_one("#investigation-split", Container)
        assert app_narrow.is_narrow_layout
        assert split_narrow.styles.layout.name == "vertical"
        assert app_narrow.query_one("#bug-report-input", TextArea).text == cases[1].bug_report


@pytest.mark.asyncio
async def test_live_background_run_streams_into_all_views_and_exports(tmp_path: Path) -> None:
    events_list, final_report, raw_artifacts = _sample_events_and_report(run_id="run_live_42")
    captured_requests: list[TuiRunRequest] = []

    def fake_launcher(
        request: TuiRunRequest,
        control: RunControl,
        on_event: EventCallback,
    ) -> InvestigationReport:
        captured_requests.append(request)
        for ev in events_list:
            if not control.checkpoint():
                break
            on_event(ev)
            time.sleep(0.005)
        return final_report

    def loader(run_id: str, artifact_ref: str) -> RawEvidenceArtifact | None:
        assert run_id == "run_live_42"
        return raw_artifacts.get(artifact_ref)

    cfg = HypoCodeConfig(artifacts_dir=tmp_path / "artifacts")
    app = HypoCodeApp(
        config=cfg,
        available_cases=_sample_cases(),
        initial_case_id="dev_off_by_one",
        run_launcher=fake_launcher,
        artifact_loader=loader,
    )

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        await pilot.press("ctrl+r")
        await _wait_until(lambda: app.state.final_status == FinalStatus.VERIFIED_FIXED, pilot)
        await pilot.pause()

        assert len(captured_requests) == 1
        assert app.query_one("#scripted-banner", Static).has_class("visible")
        assert not app.query_one("#replay-banner", Static).has_class("visible")

        # 1. Investigation Tree populated with Hypotheses, Experiments, Evidence, Status, and Targeted repair
        tree = app.query_one("#investigation-tree", Tree)
        all_labels = [str(n.label) for n in _find_tree_nodes(tree.root, lambda _: True)]
        joined_tree = "\n".join(all_labels)
        assert "H1:" in joined_tree
        assert "[✓ SUPPORTED]" in joined_tree
        assert "[✗ CONTRADICTED]" in joined_tree
        assert "E1:" in joined_tree
        assert "Evidence (ev_1):" in joined_tree
        assert "Targeted repair" in joined_tree
        assert "Patch applied" in joined_tree
        assert "Reproduction test:" in joined_tree
        assert "Verification:" in joined_tree

        # Selecting experiment E1 node updates right-hand Selected Evidence inspector with raw artifact stdout
        exp_nodes = _find_tree_nodes(
            tree.root,
            lambda n: isinstance(n.data, dict) and n.data.get("kind") == "experiment" and n.data.get("id") == "E1",
        )
        assert exp_nodes
        tree.select_node(exp_nodes[0])
        await pilot.pause()
        inspector_txt = _render_static_text(app.query_one("#selected-evidence-pane", Static))
        assert "Experiment E1" in inspector_txt
        assert "FULL RAW PROBE STDOUT" in inspector_txt

        # 2. Live Terminal RichLog contains ONLY real executed commands and streamed output
        live_log = app.query_one("#live-terminal-log", RichLog)
        rendered_lines = "\n".join(strip.text for strip in live_log.lines)
        assert "$ pytest tests/test_pagination.py::test_page_two -q" in rendered_lines
        assert "AssertionError" in rendered_lines
        assert ".hypocode_probes/check_slice.py" in rendered_lines
        assert "[exit_status=0" in rendered_lines

        # 3. Hypotheses table + weight disclaimer
        hyp_table = app.query_one("#hypotheses-table", DataTable)
        assert hyp_table.row_count == 3
        hyp_detail = _render_static_text(app.query_one("#hypothesis-detail-pane", Static))
        assert "Weights are approximate internal decision estimates" in hyp_detail
        assert "[✓ SUPPORTED]" in hyp_detail

        # 4. Experiments table includes EIG, cost, and selection score
        exp_table = app.query_one("#experiments-table", DataTable)
        assert exp_table.row_count == 1
        exp_row = [str(cell) for cell in exp_table.get_row("E1")]
        assert "0.810" in exp_row
        assert "0.50" in exp_row
        assert "1.620" in exp_row
        assert "[✓ COMPLETED]" in exp_row

        # 5. Evidence raw inspector loads untruncated artifact via artifact_loader & updates on cursor move
        ev_table = app.query_one("#evidence-table", DataTable)
        assert ev_table.row_count >= 2
        ev_raw_text_0 = _render_static_text(app.query_one("#evidence-raw-pane", Static))
        assert "FULL RAW REPRO STDOUT" in ev_raw_text_0
        ev_table.move_cursor(row=1)
        await pilot.pause()
        ev_raw_text_1 = _render_static_text(app.query_one("#evidence-raw-pane", Static))
        assert "FULL RAW PROBE STDOUT" in ev_raw_text_1

        # Verify all 7 tabs exist and switch cleanly, and Toggle Setup (ctrl+o) works
        tabs = app.query_one("#main-tabs")
        for tab_id in (
            "tab-terminal",
            "tab-hypotheses",
            "tab-experiments",
            "tab-evidence",
            "tab-patch",
            "tab-benchmarks",
            "tab-investigation",
        ):
            tabs.active = tab_id  # type: ignore[attr-defined]
            await pilot.pause()
            assert tabs.active == tab_id  # type: ignore[attr-defined]

        setup_panel = app.query_one("#launch-config-panel")
        assert not setup_panel.has_class("collapsed")
        await pilot.press("ctrl+o")
        await pilot.pause()
        assert setup_panel.has_class("collapsed")
        await pilot.press("ctrl+o")
        await pilot.pause()
        assert not setup_panel.has_class("collapsed")

        # 6. Patch diff view & Export to disk
        assert "def paginate" in app.state.current_patch
        patch_view_text = _render_static_text(app.query_one("#patch-diff-view", Static))
        assert "diff --git a/paginator.py b/paginator.py" in patch_view_text
        assert "start = (page - 1) * size" in patch_view_text
        export_dir = tmp_path / "custom_exports"
        app.query_one("#export-dir-input", Input).value = str(export_dir)
        await pilot.press("ctrl+s")
        await pilot.pause()

        assert app.last_exported_paths is not None
        patch_file, report_file = app.last_exported_paths
        assert patch_file.is_file()
        assert report_file.is_file()
        assert "-    start = (page - 1) * size + 1" in patch_file.read_text(encoding="utf-8")
        loaded_json = json.loads(report_file.read_text(encoding="utf-8"))
        assert loaded_json["run_id"] == "run_live_42"
        assert loaded_json["final_status"] == "verified_fixed"


@pytest.mark.asyncio
async def test_pause_step_and_cancel_controls_drive_run_control() -> None:
    events_list, final_report, _ = _sample_events_and_report(run_id="run_step_ctrl")
    steps_completed = 0
    entered_runner = threading.Event()

    def controlled_launcher(
        request: TuiRunRequest,
        control: RunControl,
        on_event: EventCallback,
    ) -> InvestigationReport:
        nonlocal steps_completed
        entered_runner.set()
        for ev in events_list[:5]:
            if not control.checkpoint(poll_interval=0.01):
                return final_report.model_copy(update={"final_status": FinalStatus.CANCELLED})
            steps_completed += 1
            on_event(ev)
        return final_report

    app = HypoCodeApp(
        config=HypoCodeConfig(),
        available_cases=_sample_cases(),
        initial_case_id="dev_off_by_one",
        run_launcher=controlled_launcher,
    )

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        # Enable pause-between-actions before starting
        app.query_one("#pause-between-checkbox").value = True  # type: ignore[attr-defined]
        await pilot.pause()

        await pilot.press("ctrl+r")
        await asyncio.to_thread(entered_runner.wait, 2.0)
        await _wait_until(lambda: app.run_control is not None and app.run_control.is_paused, pilot)

        assert steps_completed == 0
        header_txt = _render_static_text(app.query_one("#status-header-bar", Static))
        assert "[⏸ PAUSED]" in header_txt

        # Step once ('n') -> executes exactly 1 event and pauses again
        await pilot.press("n")
        await _wait_until(lambda: steps_completed == 1 and app.state.events_processed == 1, pilot)
        await _wait_until(lambda: app.run_control is not None and app.run_control.is_paused, pilot)
        assert steps_completed == 1

        # Step a second time ('n') -> executes event #2 and pauses again
        await pilot.press("n")
        await _wait_until(lambda: steps_completed == 2 and app.state.events_processed == 2, pilot)
        assert steps_completed == 2

        # Resume ('c') then Pause ('p') then Cancel ('ctrl+x')
        await pilot.press("p")
        await pilot.pause()
        assert app.run_control is not None and app.run_control.is_paused

        # Cancel ('ctrl+x') -> sets is_cancelled and exits background worker cleanly
        await pilot.press("ctrl+x")
        await _wait_until(
            lambda: app.run_control is not None
            and app.run_control.is_cancelled
            and app.state.final_status == FinalStatus.CANCELLED,
            pilot,
        )
        assert app.run_control is not None
        assert app.run_control.is_cancelled


@pytest.mark.asyncio
async def test_replay_mode_banner_views_and_stepping_and_benchmarks() -> None:
    events_list, report, raw_artifacts = _sample_events_and_report(run_id="run_replay_99", is_replay=True)
    summaries = _sample_benchmark_summaries()

    app = HypoCodeApp(
        config=HypoCodeConfig(),
        replay_events=events_list,
        replay_report=report,
        benchmark_summaries=summaries,
        artifact_loader=lambda _rid, ref: raw_artifacts.get(ref),
    )

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()

        # Verify Replay banner and header mode badge + QA-001/QA-002/QA-004 regressions
        replay_banner = app.query_one("#replay-banner", Static)
        assert replay_banner.has_class("visible")
        assert "[REPLAY MODE — Recorded Investigation Events]" in _render_static_text(replay_banner)
        header_text = _render_static_text(app.query_one("#status-header-bar", Static))
        assert "[REPLAY]" in header_text
        # QA-002: Replay header case_id must NOT be overwritten on mount by Select.Changed
        assert app.state.case_id == report.case_id

        # QA-001: Active TabPane and investigation tree MUST have non-zero visible geometry
        assert app.query_one("#tab-investigation").region.height > 10
        assert app.query_one("#investigation-tree", Tree).region.height > 5
        from hypocode.tui.widgets import experiment_badge_spec
        from hypocode.contracts import ExperimentStatus

        # QA-004: Skipped experiment renders distinct [- SKIPPED] badge
        assert experiment_badge_spec(ExperimentStatus.SKIPPED)[0] == "[- SKIPPED]"

        # All views populated from recorded events
        assert app.state.is_replay is True
        assert app.state.final_status == FinalStatus.VERIFIED_FIXED
        assert app.query_one("#hypotheses-table", DataTable).row_count == 3
        assert app.query_one("#experiments-table", DataTable).row_count == 1
        assert "def paginate" in app.state.current_patch

        # Verify stepping through replay from event 0
        app.reset_replay()
        await pilot.pause()
        assert app.state.events_processed == 0
        await pilot.press("n")
        await pilot.pause()
        assert app.state.events_processed == 1
        assert app.state.current_phase == WorkflowPhase.INITIALIZE

        # Verify Benchmarks comparison DataTable & terminal bar charts
        bench_table = app.query_one("#benchmarks-table", DataTable)
        assert bench_table.row_count == 3
        charts_text = _render_static_text(app.query_one("#benchmarks-charts-pane", Static))
        assert "Verified Repair Rate" in charts_text
        assert "Root-Cause Localization" in charts_text
        assert "Mean Experiments" in charts_text
        assert "Mean Source Edits" in charts_text
        assert "[SCRIPTED SMOKE RUN" in charts_text
        assert "█" in charts_text


@pytest.mark.asyncio
async def test_pause_and_resume_completes_run() -> None:
    events_list, final_report, _ = _sample_events_and_report(run_id="run_resume_ok")
    gate = threading.Event()

    def gated_launcher(
        request: TuiRunRequest,
        control: RunControl,
        on_event: EventCallback,
    ) -> InvestigationReport:
        on_event(events_list[0])
        gate.wait(timeout=2.0)
        for ev in events_list[1:]:
            if not control.checkpoint(poll_interval=0.01):
                break
            on_event(ev)
        return final_report

    app = HypoCodeApp(
        config=HypoCodeConfig(),
        available_cases=_sample_cases(),
        initial_case_id="dev_off_by_one",
        run_launcher=gated_launcher,
    )

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        await pilot.press("ctrl+r")
        await _wait_until(lambda: app.state.events_processed >= 1, pilot)

        # Pause mid-run via 'p', then release worker gate so it parks on checkpoint()
        await pilot.press("p")
        await pilot.pause()
        assert app.run_control is not None and app.run_control.is_paused
        gate.set()
        await pilot.pause(0.05)
        assert app.state.final_status is None

        # Resume via 'c' and verify run completes
        await pilot.press("c")
        await _wait_until(lambda: app.state.final_status == FinalStatus.VERIFIED_FIXED, pilot)
        assert app.run_control is not None and not app.run_control.is_paused


def test_event_sourced_state_reducer_parity() -> None:
    events_list, report, _ = _sample_events_and_report(run_id="run_parity_check")
    live_state = TuiInvestigationState.from_events(events_list, report=report, is_replay=False)
    replay_state = TuiInvestigationState.from_events(events_list, report=report, is_replay=True)

    assert live_state.is_replay is False
    assert replay_state.is_replay is True
    assert live_state.hypotheses == replay_state.hypotheses
    assert live_state.experiments == replay_state.experiments
    assert live_state.evidence_records == replay_state.evidence_records
    assert live_state.terminal_lines == replay_state.terminal_lines
    assert live_state.current_patch == replay_state.current_patch
    assert live_state.final_status == replay_state.final_status == FinalStatus.VERIFIED_FIXED


@pytest.mark.asyncio
async def test_live_ollama_replay_hides_scripted_banner_qa012() -> None:
    events_list, report, _ = _sample_events_and_report(run_id="run_ollama_live", is_replay=True)
    live_events = []
    for ev in events_list:
        payload = dict(ev.payload or {})
        if ev.event_type == EventType.RUN_STARTED:
            payload["provider_kind"] = ProviderKind.OLLAMA.value
            payload["model_name"] = "gemma4:e4b"
            payload["is_scripted_provider"] = False
            payload.pop("is_scripted", None)
        live_events.append(ev.model_copy(update={"is_scripted_provider": False, "payload": payload}))

    live_report = report.model_copy(
        update={
            "provider_kind": ProviderKind.OLLAMA,
            "model_name": "gemma4:e4b",
            "is_scripted_provider": False,
        }
    )

    app = HypoCodeApp(
        config=HypoCodeConfig(),  # defaults to provider_kind=SCRIPTED
        available_cases=_sample_cases(),
        replay_events=live_events,
        replay_report=live_report,
    )
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        assert app.state.is_replay is True
        assert app.state.is_scripted is False
        assert app.query_one("#replay-banner", Static).has_class("visible")
        assert not app.query_one("#scripted-banner", Static).has_class("visible")

