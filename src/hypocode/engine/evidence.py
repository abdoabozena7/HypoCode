"""Stage 5 deterministic observable check evaluation and evidence-driven hypothesis updates.

Epistemic & Scientific Integrity Policy:
1. Experiment outcomes are NEVER invented or interpreted subjectively by an LLM.
   ``evaluate_observable_check`` inspects ``ToolResult`` deterministically.
2. Timeout (``exit_status == 124``) or precondition/execution crashes produce
   ``(None, "inconclusive_execution_error")``, leaving hypothesis weights unchanged.
3. When ``assertion_matched`` is ``True`` or ``False``:
   - Each active hypothesis $H_i$ receives approximate likelihood
     $L_i = p_i$ (if matched) or $1 - p_i$ (if mismatched), defaulting to $0.5$ when
     $H_i$ is absent from ``experiment.predictions``.
   - Relation classification:
     * ``SUPPORTING`` if $L_i \\ge 0.65$
     * ``CONTRADICTING`` if $L_i \\le 0.35$
     * ``INCONCLUSIVE`` if $0.35 < L_i < 0.65$
   - Multiplicative decision-weight update:
     $w_i' \\propto w_i \\cdot \\max(L_i, \\text{likelihood\\_floor})$ across active
     (non-contradicted) hypotheses, renormalized to sum to ``1.0``.
   - Deterministic status transitions strictly from recorded evidence:
     * ``CONTRADICTED``: non-unknown $H_i$ has $(\\ge 1$ contradicting & $0$ supporting)
       OR (contradicting $>$ supporting & $w_i < 0.15$). Active weights are redistributed
       among remaining non-contradicted hypotheses (unless all hypotheses are contradicted).
     * ``SUPPORTED``: non-unknown $H_i$ has $\\ge 1$ supporting observation,
       ($0$ contradicting OR supporting $>$ contradicting), $w_i \\ge 0.45$, and leads
       the runner-up active hypothesis by $\\ge 0.12$.
     * ``INCONCLUSIVE``: $H_i$ has conflicting supporting & contradicting observations
       (without qualifying as ``SUPPORTED``/``CONTRADICTED``) or only inconclusive evidence.
     * ``INVESTIGATING``: tested $H_i$ with supporting evidence that has not yet reached
       the ``SUPPORTED`` weight/margin threshold.
"""

from __future__ import annotations

import re

from hypocode.contracts import (
    EvidenceRecord,
    EvidenceRelation,
    ExperimentPlan,
    Hypothesis,
    HypothesisStatus,
    ObservableCheck,
    ObservableCheckKind,
    ToolResult,
)
from hypocode.engine.information_gain import DEFAULT_NEUTRAL_LIKELIHOOD, normalize_weights

SUPPORTING_LIKELIHOOD_THRESHOLD: float = 0.65
CONTRADICTING_LIKELIHOOD_THRESHOLD: float = 0.35
CONTRADICTED_WEIGHT_CEILING: float = 0.15
SUPPORTED_MIN_WEIGHT: float = 0.45
SUPPORTED_MIN_MARGIN: float = 0.12
_FLOAT_TOL: float = 1e-9

_HARD_ERROR_KEYWORDS = (
    "timeout",
    "timed out",
    "precondition",
    "not found",
    "no such file",
    "outside workspace",
    "path traversal",
    "permission denied",
    "invalid argument",
    "validation error",
    "blocked",
    "oserror",
    "crash",
    "infrastructure",
)


def _is_normal_assertion_failure_for_negative_check(
    check: ObservableCheck,
    tool_result: ToolResult,
) -> bool:
    if check.kind not in (ObservableCheckKind.EXIT_NONZERO, ObservableCheckKind.STDERR_CONTAINS):
        return False
    err = (tool_result.error_info or "").lower()
    if any(kw in err for kw in _HARD_ERROR_KEYWORDS):
        return False
    combined = f"{tool_result.stdout}\n{tool_result.stderr}\n{err}".lower()
    return (
        "assertion" in combined
        or "failed" in combined
        or "non-zero" in err
        or "nonzero" in err
        or "exit status" in err
        or "exited with" in err
    )


def evaluate_observable_check(
    check: ObservableCheck,
    tool_result: ToolResult,
) -> tuple[bool | None, str]:
    """Deterministically evaluate ``tool_result`` against ``check``.

    Returns ``(True, "matched_assertion")``, ``(False, "mismatched_assertion")``,
    or ``(None, "inconclusive_execution_error")`` when execution timed out or crashed.
    """
    if tool_result.exit_status == 124:
        return (None, "inconclusive_execution_error")

    if tool_result.error_info is not None and tool_result.error_info.strip() != "":
        if not _is_normal_assertion_failure_for_negative_check(check, tool_result):
            return (None, "inconclusive_execution_error")

    stdout = tool_result.stdout or ""
    stderr = tool_result.stderr or ""
    needle = check.value or ""

    if not check.case_sensitive:
        stdout_cmp = stdout.lower()
        stderr_cmp = stderr.lower()
        needle_cmp = needle.lower()
    else:
        stdout_cmp = stdout
        stderr_cmp = stderr
        needle_cmp = needle

    if check.kind == ObservableCheckKind.EXIT_ZERO:
        matched = tool_result.exit_status == 0
    elif check.kind == ObservableCheckKind.EXIT_NONZERO:
        matched = tool_result.exit_status != 0
    elif check.kind == ObservableCheckKind.STDOUT_CONTAINS:
        matched = needle_cmp in stdout_cmp
    elif check.kind == ObservableCheckKind.STDOUT_NOT_CONTAINS:
        matched = needle_cmp not in stdout_cmp
    elif check.kind == ObservableCheckKind.STDERR_CONTAINS:
        matched = needle_cmp in stderr_cmp
    elif check.kind == ObservableCheckKind.STDOUT_REGEX:
        flags = 0 if check.case_sensitive else re.IGNORECASE
        try:
            matched = re.search(needle, stdout, flags) is not None
        except re.error:
            return (None, "inconclusive_execution_error")
    else:
        return (None, "inconclusive_execution_error")

    return (True, "matched_assertion") if matched else (False, "mismatched_assertion")


def _classify_likelihood(likelihood: float) -> EvidenceRelation:
    if likelihood >= SUPPORTING_LIKELIHOOD_THRESHOLD - _FLOAT_TOL:
        return EvidenceRelation.SUPPORTING
    if likelihood <= CONTRADICTING_LIKELIHOOD_THRESHOLD + _FLOAT_TOL:
        return EvidenceRelation.CONTRADICTING
    return EvidenceRelation.INCONCLUSIVE


def _tested_hypothesis_ids(
    hypotheses: list[Hypothesis],
    experiment: ExperimentPlan,
) -> set[str]:
    explicit = set(experiment.distinguishes_hypotheses) | set(experiment.predictions.keys())
    if explicit:
        return explicit
    return {h.id for h in hypotheses if not h.is_unknown_placeholder}


def update_hypotheses_with_evidence(
    hypotheses: list[Hypothesis],
    experiment: ExperimentPlan,
    assertion_matched: bool | None,
    evidence_record: EvidenceRecord,
    likelihood_floor: float = 0.05,
) -> list[Hypothesis]:
    """Update hypothesis weights, observations, and statuses strictly from recorded evidence.

    Also populates ``evidence_record.hypothesis_impacts`` in-place with each active
    hypothesis's ``EvidenceRelation``.
    """
    if not hypotheses:
        return []

    tested_ids = _tested_hypothesis_ids(hypotheses, experiment)

    # Case 1: Inconclusive execution error / timeout — weights MUST NOT change.
    if assertion_matched is None:
        inconclusive_result: list[Hypothesis] = []
        for hyp in hypotheses:
            if hyp.status == HypothesisStatus.CONTRADICTED:
                inconclusive_result.append(hyp.model_copy())
                continue
            if hyp.id in tested_ids:
                evidence_record.hypothesis_impacts[hyp.id] = EvidenceRelation.INCONCLUSIVE
                new_refs = list(hyp.evidence_refs)
                if evidence_record.evidence_id not in new_refs:
                    new_refs.append(evidence_record.evidence_id)
                new_status = (
                    HypothesisStatus.INCONCLUSIVE
                    if hyp.status == HypothesisStatus.UNTESTED
                    else hyp.status
                )
                inconclusive_result.append(
                    hyp.model_copy(update={"evidence_refs": new_refs, "status": new_status})
                )
            else:
                inconclusive_result.append(hyp.model_copy())
        return inconclusive_result

    # Case 2: Deterministic boolean assertion outcome (True or False).
    working = [h.model_copy() for h in hypotheses]
    active_before = [h for h in working if h.status != HypothesisStatus.CONTRADICTED]
    if not active_before:
        return working

    prior_weights = normalize_weights({h.id: h.weight for h in active_before})
    unnormalized_post: dict[str, float] = {}
    floor = max(1e-6, float(likelihood_floor))

    for hyp in active_before:
        pred = experiment.predictions.get(hyp.id)
        p_match = (
            min(1.0, max(0.0, float(pred.pass_likelihood)))
            if pred is not None
            else DEFAULT_NEUTRAL_LIKELIHOOD
        )
        likelihood = p_match if assertion_matched else (1.0 - p_match)
        relation = _classify_likelihood(likelihood)
        evidence_record.hypothesis_impacts[hyp.id] = relation

        obs_entry = (
            f"[{evidence_record.evidence_id}] {experiment.id} ({experiment.title}): "
            f"{evidence_record.observed_outcome} (L={likelihood:.2f})"
        )

        if relation == EvidenceRelation.SUPPORTING:
            hyp.supporting_observations = [*hyp.supporting_observations, obs_entry]
            if evidence_record.evidence_id not in hyp.evidence_refs:
                hyp.evidence_refs = [*hyp.evidence_refs, evidence_record.evidence_id]
        elif relation == EvidenceRelation.CONTRADICTING:
            hyp.contradicting_observations = [*hyp.contradicting_observations, obs_entry]
            if evidence_record.evidence_id not in hyp.evidence_refs:
                hyp.evidence_refs = [*hyp.evidence_refs, evidence_record.evidence_id]
        elif hyp.id in tested_ids:
            if evidence_record.evidence_id not in hyp.evidence_refs:
                hyp.evidence_refs = [*hyp.evidence_refs, evidence_record.evidence_id]

        unnormalized_post[hyp.id] = prior_weights[hyp.id] * max(likelihood, floor)

    post_weights = normalize_weights(unnormalized_post)
    for hyp in working:
        if hyp.status == HypothesisStatus.CONTRADICTED:
            hyp.weight = 0.0
        else:
            hyp.weight = post_weights.get(hyp.id, 0.0)

    # Check CONTRADICTED transitions on active non-unknown hypotheses.
    newly_contradicted = False
    for hyp in working:
        if hyp.status == HypothesisStatus.CONTRADICTED or hyp.is_unknown_placeholder:
            continue
        n_supp = len(hyp.supporting_observations)
        n_contra = len(hyp.contradicting_observations)
        if (n_contra >= 1 and n_supp == 0) or (
            n_contra > n_supp and hyp.weight < CONTRADICTED_WEIGHT_CEILING
        ):
            hyp.status = HypothesisStatus.CONTRADICTED
            newly_contradicted = True

    # Redistribute active weights among remaining non-contradicted hypotheses (unless all are contradicted).
    remaining_active = [h for h in working if h.status != HypothesisStatus.CONTRADICTED]
    if newly_contradicted and remaining_active:
        redistributed = normalize_weights({h.id: h.weight for h in remaining_active})
        for hyp in working:
            if hyp.status == HypothesisStatus.CONTRADICTED:
                hyp.weight = 0.0
            else:
                hyp.weight = redistributed[hyp.id]

    # Evaluate SUPPORTED / INCONCLUSIVE / INVESTIGATING statuses for remaining active hypotheses.
    for hyp in remaining_active:
        n_supp = len(hyp.supporting_observations)
        n_contra = len(hyp.contradicting_observations)
        other_max = max(
            (other.weight for other in remaining_active if other.id != hyp.id),
            default=0.0,
        )

        if (
            not hyp.is_unknown_placeholder
            and n_supp >= 1
            and (n_contra == 0 or n_supp > n_contra)
            and hyp.weight >= SUPPORTED_MIN_WEIGHT - _FLOAT_TOL
            and (hyp.weight - other_max) >= SUPPORTED_MIN_MARGIN - _FLOAT_TOL
        ):
            hyp.status = HypothesisStatus.SUPPORTED
        elif (n_supp > 0 and n_contra > 0) or (
            n_supp == 0 and n_contra == 0 and len(hyp.evidence_refs) > 0
        ):
            hyp.status = HypothesisStatus.INCONCLUSIVE
        elif n_supp > 0 or len(hyp.evidence_refs) > 0:
            hyp.status = HypothesisStatus.INVESTIGATING
        else:
            hyp.status = HypothesisStatus.UNTESTED

    return working
