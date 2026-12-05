"""Stage 2 hypothesis formulation, unknown-cause placeholder management, and bounded revision."""

from __future__ import annotations

from typing import Any

from hypocode.contracts import Hypothesis, HypothesisStatus
from hypocode.engine.information_gain import initialize_uniform_weights

UNKNOWN_HYPOTHESIS_ID = "H_UNK"
UNKNOWN_HYPOTHESIS_DESCRIPTION = (
    "Unmodeled or alternative root cause not captured by the current explicit hypotheses."
)


def create_unknown_hypothesis(
    initial_rank: int = 4,
    revision_round: int = 0,
) -> Hypothesis:
    """Create the explicit unknown-cause placeholder hypothesis ``H_UNK``."""
    return Hypothesis(
        id=UNKNOWN_HYPOTHESIS_ID,
        description=UNKNOWN_HYPOTHESIS_DESCRIPTION,
        suspected_files=[],
        suspected_functions=[],
        initial_rank=max(1, initial_rank),
        weight=0.25,
        status=HypothesisStatus.UNTESTED,
        is_unknown_placeholder=True,
        revision_round=revision_round,
    )


def _coerce_str_list(value: Any) -> list[str]:
    if isinstance(value, str):
        stripped = value.strip()
        return [stripped] if stripped else []
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return []


def _is_protected_test_path(file_path: str) -> bool:
    norm = file_path.strip().replace("\\", "/").lstrip("./")
    if not norm:
        return False
    parts = [p.lower() for p in norm.split("/") if p]
    if any(seg in {"tests", "test", "hidden_tests", "__tests__", "spec"} for seg in parts[:-1]):
        return True
    leaf = parts[-1]
    return (
        (leaf.startswith("test_") and leaf.endswith(".py"))
        or leaf.endswith("_test.py")
        or leaf == "conftest.py"
    )


def build_hypotheses_from_payload(
    payload: dict[str, Any] | list[Any],
    *,
    existing_hypotheses: list[Hypothesis] | None = None,
    revision_round: int = 0,
    max_concrete: int = 3,
) -> list[Hypothesis]:
    """Parse up to ``max_concrete`` root-cause hypotheses plus ``H_UNK`` with uniform active weights.

    Preserves prior ``CONTRADICTED`` hypotheses across bounded revision rounds so the
    investigation audit trail retains falsified hypotheses alongside revised ones.
    """
    if isinstance(payload, dict):
        raw_items = payload.get("hypotheses", [])
        if not isinstance(raw_items, list):
            raw_items = []
    elif isinstance(payload, list):
        raw_items = payload
    else:
        raw_items = []

    prior = list(existing_hypotheses or [])
    preserved: list[Hypothesis] = []
    existing_unk: Hypothesis | None = None
    used_ids: set[str] = {UNKNOWN_HYPOTHESIS_ID}

    for hyp in prior:
        if hyp.is_unknown_placeholder or hyp.id == UNKNOWN_HYPOTHESIS_ID:
            existing_unk = hyp
            continue
        used_ids.add(hyp.id)
        if hyp.status == HypothesisStatus.CONTRADICTED:
            preserved.append(hyp.model_copy(update={"weight": 0.0}))
        elif revision_round > 0:
            # Keep previously active but superseded hypotheses in history if still non-contradicted,
            # or allow new hypotheses to compete alongside them.
            preserved.append(hyp)

    next_index = 1
    while f"H{next_index}" in used_ids:
        next_index += 1

    rank_counter = len(preserved) + 1
    new_concrete: list[Hypothesis] = []

    for item in raw_items:
        if len(new_concrete) >= max_concrete:
            break
        if not isinstance(item, dict):
            continue
        if item.get("is_unknown_placeholder") is True:
            continue
        raw_id = str(item.get("id", "")).strip()
        if raw_id.upper() == UNKNOWN_HYPOTHESIS_ID:
            continue

        desc = str(item.get("description") or item.get("summary") or "").strip()
        if not desc:
            continue

        raw_suspected_files = _coerce_str_list(item.get("suspected_files"))
        cleaned_suspected_files = [
            sf for sf in raw_suspected_files if not _is_protected_test_path(sf)
        ]
        suspected_funcs = [
            fn for fn in _coerce_str_list(item.get("suspected_functions"))
            if not fn.lower().startswith("test_")
        ]
        desc_low = desc.lower()
        blames_test = (
            ("test_" in desc_low or "test setup" in desc_low or "test case" in desc_low or "the test" in desc_low)
            and ("issue with the test" in desc_low or "test is flawed" in desc_low or "test expects" in desc_low or "bug in test" in desc_low)
        )
        # Skip hypotheses that blame protected test files without naming any production symbol
        if blames_test or (raw_suspected_files and not cleaned_suspected_files and not suspected_funcs):
            continue

        if raw_id and raw_id not in used_ids:
            hid = raw_id
        else:
            while f"H{next_index}" in used_ids:
                next_index += 1
            hid = f"H{next_index}"
            next_index += 1

        used_ids.add(hid)
        new_concrete.append(
            Hypothesis(
                id=hid,
                description=desc,
                suspected_files=cleaned_suspected_files,
                suspected_functions=suspected_funcs,
                initial_rank=rank_counter,
                status=HypothesisStatus.UNTESTED,
                is_unknown_placeholder=False,
                revision_round=revision_round,
            )
        )
        rank_counter += 1

    if not new_concrete:
        while f"H{next_index}" in used_ids:
            next_index += 1
        hid = f"H{next_index}"
        used_ids.add(hid)
        new_concrete.append(
            Hypothesis(
                id=hid,
                description="Primary implementation defect in code exercised by failing reproduction command.",
                suspected_files=[],
                suspected_functions=[],
                initial_rank=rank_counter,
                status=HypothesisStatus.UNTESTED,
                is_unknown_placeholder=False,
                revision_round=revision_round,
            )
        )
        rank_counter += 1

    if existing_unk is not None:
        unk = existing_unk.model_copy(
            update={
                "status": HypothesisStatus.UNTESTED
                if existing_unk.status == HypothesisStatus.CONTRADICTED
                else existing_unk.status,
                "revision_round": revision_round,
            }
        )
    else:
        unk = create_unknown_hypothesis(initial_rank=rank_counter, revision_round=revision_round)

    combined = [*preserved, *new_concrete, unk]
    return initialize_uniform_weights(combined)


def find_supported_hypothesis(hypotheses: list[Hypothesis]) -> Hypothesis | None:
    """Return the highest-weight non-unknown ``SUPPORTED`` hypothesis, if any."""
    supported = [
        h
        for h in hypotheses
        if not h.is_unknown_placeholder and h.status == HypothesisStatus.SUPPORTED
    ]
    if not supported:
        return None
    supported.sort(key=lambda h: (-round(h.weight, 9), h.initial_rank, h.id))
    return supported[0]


def all_concrete_contradicted(hypotheses: list[Hypothesis]) -> bool:
    """Return True if at least one concrete hypothesis exists and all are ``CONTRADICTED``."""
    concrete = [h for h in hypotheses if not h.is_unknown_placeholder]
    return bool(concrete) and all(h.status == HypothesisStatus.CONTRADICTED for h in concrete)


def unknown_hypothesis_dominates(
    hypotheses: list[Hypothesis],
    dominance_threshold: float = 0.55,
    lead_margin: float = 0.12,
) -> bool:
    """Return True when ``H_UNK`` dominates all active concrete hypotheses after evidence."""
    unk = next((h for h in hypotheses if h.is_unknown_placeholder), None)
    if unk is None or unk.status == HypothesisStatus.CONTRADICTED:
        return False

    has_any_evidence = any(
        bool(h.evidence_refs or h.supporting_observations or h.contradicting_observations)
        for h in hypotheses
    )
    if not has_any_evidence:
        return False

    active_concrete = [
        h
        for h in hypotheses
        if not h.is_unknown_placeholder and h.status != HypothesisStatus.CONTRADICTED
    ]
    if not active_concrete:
        return True

    if any(h.status == HypothesisStatus.SUPPORTED for h in active_concrete):
        return False

    best_concrete_weight = max(h.weight for h in active_concrete)
    return unk.weight >= dominance_threshold and (unk.weight - best_concrete_weight) >= lead_margin


def should_revise_hypotheses(
    hypotheses: list[Hypothesis],
    current_revision_round: int,
    max_revision_rounds: int = 1,
) -> bool:
    """Determine whether Stage 2 bounded hypothesis revision should be triggered."""
    if current_revision_round >= max_revision_rounds:
        return False
    if find_supported_hypothesis(hypotheses) is not None:
        return False
    return all_concrete_contradicted(hypotheses) or unknown_hypothesis_dominates(hypotheses)
