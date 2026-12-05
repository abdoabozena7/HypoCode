"""Deterministic unit tests for Shannon entropy, EIG, cost-adjusted scoring, and evidence updates."""

from __future__ import annotations

import math

import pytest

from hypocode.contracts import (
    EvidenceRecord,
    EvidenceRelation,
    ExperimentPlan,
    ExperimentStatus,
    Hypothesis,
    HypothesisStatus,
    ObservableCheck,
    ObservableCheckKind,
    OutcomePrediction,
    ToolName,
    WorkflowPhase,
)
from hypocode.engine.evidence import update_hypotheses_with_evidence
from hypocode.engine.hypotheses import create_unknown_hypothesis
from hypocode.engine.information_gain import (
    compute_entropy,
    compute_expected_information_gain,
    initialize_uniform_weights,
    normalize_weights,
    rank_experiments,
    score_experiment,
)


def _make_hypotheses() -> list[Hypothesis]:
    return [
        Hypothesis(id="H1", description="Off-by-one in pagination", initial_rank=1),
        Hypothesis(id="H2", description="Stale cache entry", initial_rank=2),
        Hypothesis(id="H3", description="Config override ignored", initial_rank=3),
        create_unknown_hypothesis(initial_rank=4),
    ]


def test_initialize_uniform_weights_active_and_contradicted() -> None:
    hyps = _make_hypotheses()
    weighted = initialize_uniform_weights(hyps)
    assert [h.weight for h in weighted] == pytest.approx([0.25, 0.25, 0.25, 0.25])

    hyps[1] = hyps[1].model_copy(update={"status": HypothesisStatus.CONTRADICTED})
    weighted_three = initialize_uniform_weights(hyps)
    assert weighted_three[1].weight == 0.0
    assert weighted_three[0].weight == pytest.approx(1.0 / 3.0)
    assert weighted_three[2].weight == pytest.approx(1.0 / 3.0)
    assert weighted_three[3].weight == pytest.approx(1.0 / 3.0)
    assert initialize_uniform_weights([]) == []


def test_normalize_weights_handles_positive_zero_and_negative() -> None:
    norm = normalize_weights({"H1": 2.0, "H2": 6.0})
    assert norm == pytest.approx({"H1": 0.25, "H2": 0.75})

    fallback = normalize_weights({"H1": 0.0, "H2": -3.0})
    assert fallback == pytest.approx({"H1": 0.5, "H2": 0.5})
    assert normalize_weights({}) == {}


def test_compute_entropy_exact_bits() -> None:
    assert compute_entropy({}) == 0.0
    assert compute_entropy({"H1": 0.0, "H2": 0.0}) == 0.0
    assert compute_entropy({"H1": 1.0, "H2": 0.0}) == 0.0
    assert compute_entropy({"H1": 0.5, "H2": 0.5}) == pytest.approx(1.0)
    assert compute_entropy({"H1": 0.25, "H2": 0.25, "H3": 0.25, "H_UNK": 0.25}) == pytest.approx(2.0)

    skewed = {"H1": 0.75, "H2": 0.25}
    expected = -(0.75 * math.log2(0.75) + 0.25 * math.log2(0.25))
    assert compute_entropy(skewed) == pytest.approx(expected)


def test_expected_information_gain_perfect_and_zero_ig_experiments() -> None:
    weights = {"H1": 0.5, "H2": 0.5}
    perfect_preds = {
        "H1": OutcomePrediction(pass_likelihood=1.0),
        "H2": OutcomePrediction(pass_likelihood=0.0),
    }
    cur_h, rem_h, eig = compute_expected_information_gain(weights, perfect_preds)
    assert cur_h == pytest.approx(1.0)
    assert rem_h == pytest.approx(0.0)
    assert eig == pytest.approx(1.0)

    # Identical predictions across all hypotheses yield zero expected information gain.
    uninformative_preds = {
        "H1": OutcomePrediction(pass_likelihood=0.8),
        "H2": OutcomePrediction(pass_likelihood=0.8),
    }
    cur_h2, rem_h2, eig2 = compute_expected_information_gain(weights, uninformative_preds)
    assert cur_h2 == pytest.approx(1.0)
    assert rem_h2 == pytest.approx(1.0)
    assert eig2 == 0.0


def test_missing_and_unknown_hypothesis_defaults_to_neutral_likelihood() -> None:
    weights = {"H1": 0.25, "H2": 0.25, "H3": 0.25, "H_UNK": 0.25}
    # H3 and H_UNK omitted -> both must default to pass_likelihood = 0.5
    preds = {
        "H1": OutcomePrediction(pass_likelihood=1.0),
        "H2": OutcomePrediction(pass_likelihood=0.0),
    }
    cur_h, rem_h, eig = compute_expected_information_gain(weights, preds)
    assert cur_h == pytest.approx(2.0)
    # P(match) = 0.25*1 + 0.25*0 + 0.25*0.5 + 0.25*0.5 = 0.5
    # Posterior(match) = {H1: 0.5, H3: 0.25, H_UNK: 0.25} -> H = 1.5 bits
    # Symmetric for mismatch -> E[H] = 1.5 bits, EIG = 0.5 bits
    assert rem_h == pytest.approx(1.5)
    assert eig == pytest.approx(0.5)


def test_cost_sensitive_selection_and_min_cost_floor() -> None:
    hyps = initialize_uniform_weights(_make_hypotheses())

    expensive_high_ig = ExperimentPlan(
        id="E_EXPENSIVE",
        title="Full integration suite",
        what_is_tested="All tests",
        predictions={
            "H1": OutcomePrediction(pass_likelihood=0.95),
            "H2": OutcomePrediction(pass_likelihood=0.05),
            "H3": OutcomePrediction(pass_likelihood=0.05),
        },
        tool_name=ToolName.RUN_TESTS,
        estimated_cost=5.0,
    )
    cheap_probe = ExperimentPlan(
        id="E_CHEAP",
        title="Focused probe",
        what_is_tested="Check pagination boundary",
        predictions={
            "H1": OutcomePrediction(pass_likelihood=0.88),
            "H2": OutcomePrediction(pass_likelihood=0.12),
            "H3": OutcomePrediction(pass_likelihood=0.12),
        },
        tool_name=ToolName.RUN_PROBE,
        estimated_cost=0.25,
    )

    ranked = rank_experiments([expensive_high_ig, cheap_probe], hyps)
    assert [e.id for e in ranked] == ["E_CHEAP", "E_EXPENSIVE"]
    assert (ranked[0].expected_information_gain or 0.0) < (ranked[1].expected_information_gain or 0.0)
    assert (ranked[0].selection_score or 0.0) > (ranked[1].selection_score or 0.0)

    # Verify min_cost floor (default 0.05) clamps tiny cost estimates.
    tiny_cost = cheap_probe.model_copy(update={"id": "E_TINY", "estimated_cost": 0.001})
    scored_tiny = score_experiment(tiny_cost, hyps, min_cost=0.05)
    assert scored_tiny.selection_score == pytest.approx(
        (scored_tiny.expected_information_gain or 0.0) / 0.05
    )


def test_rank_experiments_deterministic_tie_breaking_and_candidate_filtering() -> None:
    hyps = initialize_uniform_weights(
        [
            Hypothesis(id="H1", description="Cause 1", initial_rank=1),
            Hypothesis(id="H2", description="Cause 2", initial_rank=2),
        ]
    )
    preds = {
        "H1": OutcomePrediction(pass_likelihood=0.9),
        "H2": OutcomePrediction(pass_likelihood=0.1),
    }

    e_b = ExperimentPlan(
        id="E2",
        title="Tie B",
        what_is_tested="B",
        predictions=preds,
        tool_name=ToolName.READ_FILE,
        estimated_cost=1.0,
    )
    e_a = ExperimentPlan(
        id="E1",
        title="Tie A",
        what_is_tested="A",
        predictions=preds,
        tool_name=ToolName.READ_FILE,
        estimated_cost=1.0,
    )
    e_done = ExperimentPlan(
        id="E0",
        title="Already completed",
        what_is_tested="Done",
        predictions=preds,
        tool_name=ToolName.READ_FILE,
        estimated_cost=0.1,
        status=ExperimentStatus.COMPLETED,
    )

    ranked = rank_experiments([e_b, e_done, e_a], hyps)
    assert [e.id for e in ranked] == ["E1", "E2"]


def test_evidence_inconclusive_preserves_weights_and_marks_untested_inconclusive() -> None:
    hyps = initialize_uniform_weights(_make_hypotheses())
    exp = ExperimentPlan(
        id="E1",
        title="Timed-out probe",
        what_is_tested="Pagination",
        distinguishes_hypotheses=["H1", "H2"],
        predictions={
            "H1": OutcomePrediction(pass_likelihood=0.9),
            "H2": OutcomePrediction(pass_likelihood=0.1),
        },
        tool_name=ToolName.RUN_PROBE,
        observable_check=ObservableCheck(kind=ObservableCheckKind.EXIT_ZERO),
    )
    ev = EvidenceRecord(
        evidence_id="EV-001",
        experiment_id="E1",
        stage=WorkflowPhase.UPDATE_EVIDENCE,
        summary="Probe timed out",
        artifact_ref="art-1",
        invocation_id="inv-1",
        exit_status=124,
        observed_outcome="inconclusive_execution_error",
    )

    updated = update_hypotheses_with_evidence(hyps, exp, None, ev)
    assert [h.weight for h in updated] == pytest.approx([0.25, 0.25, 0.25, 0.25])
    by_id = {h.id: h for h in updated}
    assert by_id["H1"].status == HypothesisStatus.INCONCLUSIVE
    assert by_id["H2"].status == HypothesisStatus.INCONCLUSIVE
    assert by_id["H3"].status == HypothesisStatus.UNTESTED
    assert ev.hypothesis_impacts["H1"] == EvidenceRelation.INCONCLUSIVE


def test_contradicting_and_supporting_evidence_transitions() -> None:
    hyps = initialize_uniform_weights(_make_hypotheses())
    exp1 = ExperimentPlan(
        id="E1",
        title="Discriminating probe",
        what_is_tested="Distinguish H1 from H2/H3",
        distinguishes_hypotheses=["H1", "H2", "H3"],
        predictions={
            "H1": OutcomePrediction(pass_likelihood=0.90),
            "H2": OutcomePrediction(pass_likelihood=0.10),
            "H3": OutcomePrediction(pass_likelihood=0.10),
        },
        tool_name=ToolName.RUN_PROBE,
    )
    ev1 = EvidenceRecord(
        evidence_id="EV-001",
        experiment_id="E1",
        stage=WorkflowPhase.UPDATE_EVIDENCE,
        summary="Matched",
        artifact_ref="art-1",
        invocation_id="inv-1",
        exit_status=0,
        observed_outcome="matched_assertion",
    )

    after_e1 = update_hypotheses_with_evidence(hyps, exp1, True, ev1)
    by_id = {h.id: h for h in after_e1}

    assert by_id["H2"].status == HypothesisStatus.CONTRADICTED
    assert by_id["H3"].status == HypothesisStatus.CONTRADICTED
    assert by_id["H2"].weight == 0.0
    assert by_id["H3"].weight == 0.0
    assert by_id["H1"].status == HypothesisStatus.SUPPORTED
    assert by_id["H1"].weight == pytest.approx(0.90 / (0.90 + 0.50))
    assert by_id["H_UNK"].weight == pytest.approx(0.50 / (0.90 + 0.50))
    assert by_id["H_UNK"].status != HypothesisStatus.SUPPORTED

    # Now feed a conflicting observation against H1 -> H1 has 1 supporting and 1 contradicting -> INCONCLUSIVE.
    ev2 = EvidenceRecord(
        evidence_id="EV-002",
        experiment_id="E2",
        stage=WorkflowPhase.UPDATE_EVIDENCE,
        summary="Mismatched",
        artifact_ref="art-2",
        invocation_id="inv-2",
        exit_status=1,
        observed_outcome="mismatched_assertion",
    )
    exp2 = exp1.model_copy(update={"id": "E2"})
    after_e2 = update_hypotheses_with_evidence(after_e1, exp2, False, ev2)
    by_id_2 = {h.id: h for h in after_e2}
    assert by_id_2["H1"].status == HypothesisStatus.INCONCLUSIVE
    assert len(by_id_2["H1"].supporting_observations) == 1
    assert len(by_id_2["H1"].contradicting_observations) == 1


def test_goal_a_scientific_integrity_no_redistribution_false_support_and_crash_invalidation() -> None:
    from hypocode.contracts import ToolResult
    from hypocode.engine.evidence import evaluate_observable_check
    from hypocode.engine.experiments import parse_candidate_experiments
    from hypocode.engine.hypotheses import build_hypotheses_from_payload

    # 1. Partial-stdout probe crash (printed Key 1 before raising TypeError/AssertionError)
    # MUST be invalidated as inconclusive_execution_error rather than matched/mismatched!
    crashed_with_partial_stdout = ToolResult(
        invocation_id="inv-crash-1",
        tool_name=ToolName.RUN_PROBE,
        exit_status=1,
        stdout="Key 1: tenant::flag\n",
        stderr="Traceback (most recent call last):\n  File 'probe.py', line 6\nTypeError: unhashable type: 'dict'\n",
        duration_seconds=0.1,
        evidence_artifact_ref="art-crash-1",
    )
    assert evaluate_observable_check(
        ObservableCheck(kind=ObservableCheckKind.STDOUT_CONTAINS, value="Key 1: tenant::flag"),
        crashed_with_partial_stdout,
    ) == (None, "inconclusive_execution_error")

    # Authoring error (NameError) on exit_zero check must also be inconclusive, not false refutation.
    crashed_exit_check = ToolResult(
        invocation_id="inv-crash-2",
        tool_name=ToolName.RUN_PROBE,
        exit_status=1,
        stdout="",
        stderr="NameError: name 'CacheBackend' is not defined\n",
        duration_seconds=0.1,
        evidence_artifact_ref="art-crash-2",
    )
    assert evaluate_observable_check(
        ObservableCheck(kind=ObservableCheckKind.EXIT_ZERO),
        crashed_exit_check,
    ) == (None, "inconclusive_execution_error")

    # Third-party unhandled traceback (e.g. click.exceptions.Abort after partial prompt stdout)
    # must ALSO be inconclusive rather than mismatched_assertion (Audit Finding B1).
    click_abort_probe = ToolResult(
        invocation_id="inv-crash-3",
        tool_name=ToolName.RUN_PROBE,
        exit_status=1,
        stdout="Select license:\n1 - MIT\nChoose from 1: ",
        stderr="Traceback (most recent call last):\n  File 'probe.py', line 4\nclick.exceptions.Abort\n",
        duration_seconds=0.1,
        evidence_artifact_ref="art-crash-3",
    )
    assert evaluate_observable_check(
        ObservableCheck(kind=ObservableCheckKind.STDOUT_CONTAINS, value="DIAG_H1_BUG"),
        click_abort_probe,
    ) == (None, "inconclusive_execution_error")

    # Complement-invariance check (Audit Finding B2):
    # Positive check matching {H1:0.9, H2:0.1, H3:0.1} and complementary negative check mismatching
    # {H1:0.1, H2:0.9, H3:0.9} must yield identical weights AND identical HypothesisStatus!
    base_hyps = initialize_uniform_weights(_make_hypotheses())
    pos_exp = ExperimentPlan(
        id="E_POS",
        title="Positive encoding",
        what_is_tested="Check",
        predictions={
            "H1": OutcomePrediction(pass_likelihood=0.90),
            "H2": OutcomePrediction(pass_likelihood=0.10),
            "H3": OutcomePrediction(pass_likelihood=0.10),
        },
        tool_name=ToolName.RUN_PROBE,
    )
    neg_exp = ExperimentPlan(
        id="E_NEG",
        title="Complementary negative encoding",
        what_is_tested="Check",
        predictions={
            "H1": OutcomePrediction(pass_likelihood=0.10),
            "H2": OutcomePrediction(pass_likelihood=0.90),
            "H3": OutcomePrediction(pass_likelihood=0.90),
        },
        tool_name=ToolName.RUN_PROBE,
    )
    ev_pos = EvidenceRecord(
        evidence_id="EV-POS",
        experiment_id="E_POS",
        stage=WorkflowPhase.UPDATE_EVIDENCE,
        summary="Matched",
        artifact_ref="art-pos",
        invocation_id="inv-pos",
        exit_status=0,
        observed_outcome="matched_assertion",
    )
    ev_neg = EvidenceRecord(
        evidence_id="EV-NEG",
        experiment_id="E_NEG",
        stage=WorkflowPhase.UPDATE_EVIDENCE,
        summary="Mismatched",
        artifact_ref="art-neg",
        invocation_id="inv-neg",
        exit_status=0,
        observed_outcome="mismatched_assertion",
    )
    res_pos = {h.id: h for h in update_hypotheses_with_evidence(base_hyps, pos_exp, True, ev_pos)}
    res_neg = {h.id: h for h in update_hypotheses_with_evidence(base_hyps, neg_exp, False, ev_neg)}
    for hid in ("H1", "H2", "H3", "H_UNK"):
        assert res_pos[hid].weight == pytest.approx(res_neg[hid].weight)
        assert res_pos[hid].status == res_neg[hid].status
    assert res_neg["H1"].status == HypothesisStatus.SUPPORTED

    # Strict IEEE-754 boundary complement-invariance regression (reproduced by Cycle 2 audit):
    # p(H1)=0.05 matched vs p(H1)=0.95 mismatched at CONTRADICTED_WEIGHT_CEILING=0.15 boundary
    # must produce identical weights and identical Supported/Contradicted statuses!
    boundary_hyps = [
        Hypothesis(
            id="H1",
            description="H1",
            initial_rank=1,
            weight=0.6382978723404255,
            status=HypothesisStatus.INCONCLUSIVE,
            supporting_observations=["s1"],
            contradicting_observations=["c1"],
            evidence_refs=["EV-1", "EV-2"],
        ),
        Hypothesis(
            id="H2",
            description="H2",
            initial_rank=2,
            weight=0.20425531914893622,
            status=HypothesisStatus.INVESTIGATING,
            supporting_observations=["s1", "s2"],
            contradicting_observations=[],
            evidence_refs=["EV-1", "EV-2"],
        ),
        Hypothesis(
            id="H_UNK",
            description="Unknown",
            initial_rank=3,
            weight=0.15744680851063833,
            status=HypothesisStatus.INCONCLUSIVE,
            is_unknown_placeholder=True,
            evidence_refs=["EV-1", "EV-2"],
        ),
    ]
    b_dir = ExperimentPlan(
        id="E_B_DIR",
        title="Boundary direct",
        what_is_tested="Check",
        predictions={"H1": OutcomePrediction(pass_likelihood=0.05)},
        tool_name=ToolName.RUN_PROBE,
    )
    b_comp = ExperimentPlan(
        id="E_B_COMP",
        title="Boundary complement",
        what_is_tested="Check",
        predictions={"H1": OutcomePrediction(pass_likelihood=0.95)},
        tool_name=ToolName.RUN_PROBE,
    )
    out_dir = {h.id: h for h in update_hypotheses_with_evidence(boundary_hyps, b_dir, True, ev_pos)}
    out_comp = {h.id: h for h in update_hypotheses_with_evidence(boundary_hyps, b_comp, False, ev_neg)}
    for hid in ("H1", "H2", "H_UNK"):
        assert out_dir[hid].weight == pytest.approx(out_comp[hid].weight, abs=1e-12)
        assert out_dir[hid].status == out_comp[hid].status

    # 2. Redistribution-only false-support prevention:
    # With uniform {H1: 0.25, H2: 0.25, H3: 0.25, H_UNK: 0.25}, if E1 tests H1 (p=0.9) vs H2 (p=0.1)
    # while leaving H3 untested (p=0.5), and E1 mismatches (refuting H1), H2 jumps via redistribution
    # from 0.25 -> 0.4737, while H3 remains completely untested. H2 MUST stay INVESTIGATING, NOT SUPPORTED!
    hyps = initialize_uniform_weights(_make_hypotheses())
    e_indirect = ExperimentPlan(
        id="E1",
        title="Check H1 only",
        what_is_tested="Test H1",
        distinguishes_hypotheses=["H1", "H2"],
        predictions={
            "H1": OutcomePrediction(pass_likelihood=0.90),
            "H2": OutcomePrediction(pass_likelihood=0.10),
        },
        tool_name=ToolName.RUN_PROBE,
    )
    ev = EvidenceRecord(
        evidence_id="EV-010",
        experiment_id="E1",
        stage=WorkflowPhase.UPDATE_EVIDENCE,
        summary="Mismatched",
        artifact_ref="art-10",
        invocation_id="inv-10",
        exit_status=0,
        observed_outcome="mismatched_assertion",
    )
    updated = update_hypotheses_with_evidence(hyps, e_indirect, False, ev)
    by_id = {h.id: h for h in updated}
    assert by_id["H1"].status == HypothesisStatus.CONTRADICTED
    assert by_id["H2"].weight > 0.45  # Redistributed weight crossed 0.45...
    assert by_id["H2"].status == HypothesisStatus.INVESTIGATING  # ...but NOT prematurely SUPPORTED!
    assert by_id["H3"].status == HypothesisStatus.UNTESTED

    # 3. Grounded tool cost floors & test-path sanitization in hypotheses
    sanitized_hyps = build_hypotheses_from_payload(
        {
            "hypotheses": [
                {
                    "id": "H1",
                    "description": "Discount sign bug",
                    "suspected_files": ["orderflow/discounts.py", "tests/test_reproduce.py"],
                }
            ]
        }
    )
    assert sanitized_hyps[0].suspected_files == ["orderflow/discounts.py"]

    parsed_exps = parse_candidate_experiments(
        {
            "experiments": [
                {
                    "id": "E_SUITE",
                    "title": "Run full suite",
                    "tool_name": "run_tests",
                    "estimated_cost": 0.05,
                }
            ]
        },
        hypotheses=sanitized_hyps,
    )
    assert parsed_exps[0].estimated_cost >= 1.50
