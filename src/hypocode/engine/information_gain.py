"""Algorithmic experiment selection using Shannon entropy and Expected Information Gain.

Epistemic Honesty Note:
Hypothesis weights (``Hypothesis.weight``) and predicted outcome likelihoods
(``ExperimentPlan.predictions`` / ``OutcomePrediction.pass_likelihood``) are
**approximate internal decision estimates** used solely to prioritize diagnostic
experiments under bounded investigation budgets. They are NOT calibrated
probabilities of scientific truth.
"""

from __future__ import annotations

import math

from hypocode.contracts import (
    ExperimentPlan,
    ExperimentStatus,
    Hypothesis,
    HypothesisStatus,
    OutcomePrediction,
)

DEFAULT_NEUTRAL_LIKELIHOOD: float = 0.5
_EPSILON: float = 1e-14


def initialize_uniform_weights(hypotheses: list[Hypothesis]) -> list[Hypothesis]:
    """Assign uniform approximate decision weights across all active (non-contradicted) hypotheses.

    Contradicted hypotheses receive weight ``0.0``. Hypothetical weights represent
    internal belief estimates for experiment selection, not calibrated probabilities.
    """
    if not hypotheses:
        return []

    active_count = sum(1 for h in hypotheses if h.status != HypothesisStatus.CONTRADICTED)
    if active_count == 0:
        return [h.model_copy(update={"weight": 0.0}) for h in hypotheses]

    uniform = 1.0 / float(active_count)
    updated: list[Hypothesis] = []
    for hyp in hypotheses:
        w = 0.0 if hyp.status == HypothesisStatus.CONTRADICTED else uniform
        updated.append(hyp.model_copy(update={"weight": w}))
    return updated


def normalize_weights(weights: dict[str, float]) -> dict[str, float]:
    """Normalize non-negative approximate hypothesis weights to sum to ``1.0``.

    If all weights are zero or negative for a non-empty dictionary, falls back to
    a uniform distribution across all provided keys.
    """
    if not weights:
        return {}

    clamped = {hid: max(0.0, float(val)) for hid, val in weights.items()}
    total = sum(clamped.values())
    if total <= 0.0:
        uniform = 1.0 / float(len(clamped))
        return {hid: uniform for hid in clamped}
    return {hid: val / total for hid, val in clamped.items()}


def compute_entropy(weights: dict[str, float]) -> float:
    """Compute Shannon entropy $H(W) = -\\sum_{w_i > 0} w_i \\log_2(w_i)$ in bits.

    Operates over approximate internal decision weights; positive entries are
    normalized prior to summation to guard against minor floating-point drift.
    """
    positive = {hid: float(w) for hid, w in weights.items() if float(w) > 0.0}
    if len(positive) <= 1:
        return 0.0

    total = sum(positive.values())
    if total <= 0.0:
        return 0.0

    entropy = 0.0
    for val in positive.values():
        prob = val / total
        if prob > 0.0:
            entropy -= prob * math.log2(prob)

    if abs(entropy) < _EPSILON:
        return 0.0
    return max(0.0, entropy)


def compute_expected_information_gain(
    weights: dict[str, float],
    predictions: dict[str, OutcomePrediction],
) -> tuple[float, float, float]:
    """Compute ``(current_entropy, expected_remaining_entropy, information_gain)`` in bits.

    All weights and ``pass_likelihood`` predictions are approximate internal decision
    estimates rather than calibrated probabilities. Any active hypothesis missing from
    ``predictions`` (including ``H_UNK``) defaults to ``pass_likelihood = 0.5`` (neutral,
    uninformative prediction).
    """
    positive_inputs = {hid: max(0.0, float(w)) for hid, w in weights.items() if float(w) > 0.0}
    if not positive_inputs:
        return (0.0, 0.0, 0.0)

    norm_w = normalize_weights(positive_inputs)
    current_entropy = compute_entropy(norm_w)
    if current_entropy <= 0.0:
        return (0.0, 0.0, 0.0)

    p_map: dict[str, float] = {}
    for hid in norm_w:
        if hid == "H_UNK":
            p_map[hid] = DEFAULT_NEUTRAL_LIKELIHOOD
            continue
        pred = predictions.get(hid)
        if pred is None:
            p_map[hid] = DEFAULT_NEUTRAL_LIKELIHOOD
        else:
            p_map[hid] = min(1.0, max(0.0, float(pred.pass_likelihood)))

    p_match = sum(norm_w[hid] * p_map[hid] for hid in norm_w)
    p_mismatch = sum(norm_w[hid] * (1.0 - p_map[hid]) for hid in norm_w)

    expected_remaining_entropy = 0.0
    if p_match > _EPSILON:
        posterior_match = {
            hid: (norm_w[hid] * p_map[hid]) / p_match
            for hid in norm_w
        }
        expected_remaining_entropy += p_match * compute_entropy(posterior_match)

    if p_mismatch > _EPSILON:
        posterior_mismatch = {
            hid: (norm_w[hid] * (1.0 - p_map[hid])) / p_mismatch
            for hid in norm_w
        }
        expected_remaining_entropy += p_mismatch * compute_entropy(posterior_mismatch)

    information_gain = max(0.0, current_entropy - expected_remaining_entropy)
    if information_gain < _EPSILON:
        information_gain = 0.0

    return (current_entropy, expected_remaining_entropy, information_gain)


def score_experiment(
    experiment: ExperimentPlan,
    hypotheses: list[Hypothesis],
    min_cost: float = 0.05,
) -> ExperimentPlan:
    """Compute EIG and cost-adjusted ``selection_score`` for a candidate experiment.

    Uses active (non-``CONTRADICTED``) hypotheses and approximate internal decision
    weights: ``selection_score = expected_information_gain / max(estimated_cost, min_cost)``.
    """
    active = [h for h in hypotheses if h.status != HypothesisStatus.CONTRADICTED]
    if not active:
        return experiment.model_copy(
            update={
                "current_entropy": 0.0,
                "expected_remaining_entropy": 0.0,
                "expected_information_gain": 0.0,
                "selection_score": 0.0,
            }
        )

    raw_weights = {h.id: h.weight for h in active}
    active_weights = normalize_weights(raw_weights)
    current_h, expected_rem_h, eig = compute_expected_information_gain(
        active_weights,
        experiment.predictions,
    )
    effective_cost = max(float(experiment.estimated_cost), float(min_cost))
    selection_score = eig / effective_cost

    return experiment.model_copy(
        update={
            "current_entropy": current_h,
            "expected_remaining_entropy": expected_rem_h,
            "expected_information_gain": eig,
            "selection_score": selection_score,
        }
    )


def rank_experiments(
    experiments: list[ExperimentPlan],
    hypotheses: list[Hypothesis],
) -> list[ExperimentPlan]:
    """Score and deterministically rank all ``CANDIDATE`` experiments.

    Tie-breaking order:
    ``(-round(selection_score, 9), -round(expected_information_gain, 9), round(estimated_cost, 9), id)``.
    """
    scored_candidates = [
        score_experiment(exp, hypotheses)
        for exp in experiments
        if exp.status == ExperimentStatus.CANDIDATE
    ]
    scored_candidates.sort(
        key=lambda exp: (
            -round(exp.selection_score or 0.0, 9),
            -round(exp.expected_information_gain or 0.0, 9),
            round(exp.estimated_cost, 9),
            exp.id,
        )
    )
    return scored_candidates
