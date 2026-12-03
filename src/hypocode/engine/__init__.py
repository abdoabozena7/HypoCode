"""Scientific reasoning engine exports."""

from __future__ import annotations

from hypocode.engine.controller import InvestigationController
from hypocode.engine.events import EventRecorder, load_events_jsonl
from hypocode.engine.evidence import evaluate_observable_check, update_hypotheses_with_evidence
from hypocode.engine.experiments import (
    mark_remaining_candidates_skipped,
    parse_candidate_experiments,
)
from hypocode.engine.hypotheses import (
    UNKNOWN_HYPOTHESIS_ID,
    all_concrete_contradicted,
    build_hypotheses_from_payload,
    create_unknown_hypothesis,
    find_supported_hypothesis,
    should_revise_hypotheses,
    unknown_hypothesis_dominates,
)
from hypocode.engine.information_gain import (
    compute_entropy,
    compute_expected_information_gain,
    initialize_uniform_weights,
    normalize_weights,
    rank_experiments,
    score_experiment,
)

__all__ = [
    "EventRecorder",
    "InvestigationController",
    "UNKNOWN_HYPOTHESIS_ID",
    "all_concrete_contradicted",
    "build_hypotheses_from_payload",
    "compute_entropy",
    "compute_expected_information_gain",
    "create_unknown_hypothesis",
    "evaluate_observable_check",
    "find_supported_hypothesis",
    "initialize_uniform_weights",
    "load_events_jsonl",
    "mark_remaining_candidates_skipped",
    "normalize_weights",
    "parse_candidate_experiments",
    "rank_experiments",
    "score_experiment",
    "should_revise_hypotheses",
    "unknown_hypothesis_dominates",
    "update_hypotheses_with_evidence",
]
