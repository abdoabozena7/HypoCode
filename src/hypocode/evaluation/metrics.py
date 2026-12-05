"""Empirical debugging evaluation metrics (all 12 Section 11 metrics with explicit denominators)."""

from __future__ import annotations

from collections.abc import Sequence

from hypocode.contracts import (
    BenchmarkCaseResult,
    BenchmarkSuiteSummary,
    CaseManifest,
    DatasetSplit,
    EvaluatorSpec,
    FinalStatus,
    HypothesisStatus,
    InvestigationReport,
    ProviderKind,
    RateMetric,
    StrategyAggregateMetrics,
    StrategyName,
)


def _norm_relpath(path_str: str) -> str:
    return path_str.replace("\\", "/").lstrip("./").strip().lower()


def _norm_func_variants(func_str: str) -> set[str]:
    cleaned = func_str.strip().lower()
    if not cleaned:
        return set()
    variants = {cleaned}
    if "::" in cleaned:
        variants.add(cleaned.split("::")[-1])
    if "." in cleaned:
        variants.add(cleaned.split(".")[-1])
    return variants


def make_rate_metric(numerator: int, denominator: int) -> RateMetric:
    """Construct a ``RateMetric`` with explicit numerator, denominator, and safe division."""
    if denominator <= 0:
        return RateMetric(numerator=0, denominator=0, rate=None)
    return RateMetric(
        numerator=numerator,
        denominator=denominator,
        rate=round(numerator / denominator, 6),
    )


def evaluate_root_cause_localization(
    report: InvestigationReport,
    evaluator_spec: EvaluatorSpec | None,
) -> tuple[bool, float]:
    """Deterministically evaluate whether ``report`` localized the true root cause.

    Checks overlap between reported suspected files/functions (and any supported hypothesis's
    suspected files/functions/keywords) against ``EvaluatorSpec``.
    """
    if evaluator_spec is None:
        return False, 0.0

    gt_files = {_norm_relpath(f) for f in evaluator_spec.root_cause_files if f.strip()}
    gt_funcs_exact = {fn.strip().lower() for fn in evaluator_spec.root_cause_functions if fn.strip()}
    gt_funcs_short: set[str] = set()
    for fn in evaluator_spec.root_cause_functions:
        gt_funcs_short.update(_norm_func_variants(fn))
    gt_keywords = [kw.strip().lower() for kw in evaluator_spec.root_cause_keywords if kw.strip()]

    cand_files = {_norm_relpath(f) for f in report.suspected_root_cause_files if f.strip()}
    cand_funcs: set[str] = set()
    for fn in report.suspected_root_cause_functions:
        cand_funcs.update(_norm_func_variants(fn))

    explanation_parts: list[str] = []
    if report.root_cause_explanation.strip():
        explanation_parts.append(report.root_cause_explanation.lower())

    has_supported_hyp = False
    if report.supported_hypothesis_id:
        for hyp in report.hypotheses:
            if hyp.id == report.supported_hypothesis_id and not hyp.is_unknown_placeholder:
                has_supported_hyp = True
                for sf in hyp.suspected_files:
                    if sf.strip():
                        cand_files.add(_norm_relpath(sf))
                for sfn in hyp.suspected_functions:
                    cand_funcs.update(_norm_func_variants(sfn))
                if hyp.description.strip():
                    explanation_parts.append(hyp.description.lower())
    else:
        for hyp in report.hypotheses:
            if hyp.status == HypothesisStatus.SUPPORTED and not hyp.is_unknown_placeholder:
                has_supported_hyp = True
                for sf in hyp.suspected_files:
                    if sf.strip():
                        cand_files.add(_norm_relpath(sf))
                for sfn in hyp.suspected_functions:
                    cand_funcs.update(_norm_func_variants(sfn))
                if hyp.description.strip():
                    explanation_parts.append(hyp.description.lower())

    file_match = bool(gt_files and (cand_files & gt_files))
    exact_func_match = bool(gt_funcs_exact and (cand_funcs & gt_funcs_exact))
    short_func_match = bool(gt_funcs_short and (cand_funcs & gt_funcs_short))
    func_match = exact_func_match or short_func_match

    combined_text = " ".join(explanation_parts)
    matched_kw_count = sum(1 for kw in gt_keywords if kw in combined_text) if combined_text else 0
    kw_ratio = (matched_kw_count / len(gt_keywords)) if gt_keywords else 0.0

    score = 0.0
    if file_match:
        score += 0.55
    if func_match:
        score += 0.30 if file_match else 0.55
    if has_supported_hyp and kw_ratio > 0.0:
        score += 0.15 * min(1.0, kw_ratio * 2.0)

    score = round(min(1.0, score), 6)
    localized = bool(
        file_match
        or func_match
        or (has_supported_hyp and matched_kw_count >= 2)
    )
    return localized, score


def build_case_result(
    *,
    benchmark_id: str,
    case: CaseManifest,
    strategy: StrategyName,
    repeat_index: int,
    report: InvestigationReport,
    evaluator_spec: EvaluatorSpec | None = None,
    report_path: str = "",
    events_path: str = "",
) -> BenchmarkCaseResult:
    """Convert an ``InvestigationReport`` into a flat ``BenchmarkCaseResult`` record."""
    localized, loc_score = evaluate_root_cause_localization(report, evaluator_spec)

    ind_ver = report.independent_verification
    vis_ver = report.visible_verification

    verified_fixed = bool(
        ind_ver is not None
        and ind_ver.passed
        and report.final_status == FinalStatus.VERIFIED_FIXED
    )
    visible_passed = bool(
        (vis_ver is not None and vis_ver.passed)
        or report.final_status in (FinalStatus.VERIFIED_FIXED, FinalStatus.VISIBLE_TESTS_PASSED)
    )

    reg_failures = max(
        report.metrics.regression_failures,
        ind_ver.regression_failures if ind_ver is not None else 0,
        vis_ver.regression_failures if vis_ver is not None else 0,
    )

    is_inconclusive = report.final_status == FinalStatus.INCONCLUSIVE
    is_infra = report.final_status == FinalStatus.INFRASTRUCTURE_ERROR
    is_blocked = report.final_status == FinalStatus.BLOCKED

    note_parts = [p for p in (report.status_reason, ind_ver.notes if ind_ver else None) if p]

    return BenchmarkCaseResult(
        benchmark_id=benchmark_id,
        run_id=report.run_id,
        case_id=case.case_id,
        category=case.category,
        split=case.split,
        source_type=case.source_type,
        strategy=strategy,
        repeat_index=repeat_index,
        provider_kind=report.provider_kind,
        model_name=report.model_name,
        is_scripted_provider=report.is_scripted_provider,
        final_status=report.final_status,
        verified_fixed=verified_fixed,
        visible_tests_passed=visible_passed,
        root_cause_localized=localized,
        localization_score=loc_score,
        experiments_executed=report.metrics.experiments_executed,
        tool_calls=report.metrics.tool_calls,
        model_calls=report.metrics.model_calls,
        source_code_edits=report.metrics.source_code_edits,
        time_to_supported_root_cause_seconds=report.metrics.time_to_supported_root_cause_seconds,
        total_duration_seconds=report.metrics.total_duration_seconds,
        input_tokens=report.metrics.input_tokens,
        output_tokens=report.metrics.output_tokens,
        total_tokens=report.metrics.total_tokens,
        estimated_cost_usd=report.metrics.estimated_cost_usd,
        regression_failures=reg_failures,
        is_inconclusive=is_inconclusive,
        is_infrastructure_failure=is_infra,
        is_blocked=is_blocked,
        report_path=report_path or report.artifacts_dir,
        events_path=events_path or report.events_jsonl_path,
        notes="; ".join(note_parts),
    )


def _mean_or_none(values: Sequence[int | float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 6)


def compute_single_strategy_metrics(
    strategy: StrategyName,
    results: Sequence[BenchmarkCaseResult],
    default_provider_kind: ProviderKind = ProviderKind.SCRIPTED,
    default_model_name: str = "unknown",
    default_is_scripted: bool = False,
) -> StrategyAggregateMetrics:
    """Compute all 12 Section 11 evaluation metrics for a single strategy."""
    scoped = [r for r in results if r.strategy == strategy]

    if scoped:
        provider_kind = scoped[0].provider_kind
        model_name = scoped[0].model_name
        is_scripted = any(r.is_scripted_provider for r in scoped)
    else:
        provider_kind = default_provider_kind
        model_name = default_model_name
        is_scripted = default_is_scripted or (provider_kind == ProviderKind.SCRIPTED)

    total_runs = len(scoped)
    blocked_runs = sum(
        1 for r in scoped if r.is_blocked or r.final_status == FinalStatus.BLOCKED
    )
    infra_failures = sum(
        1
        for r in scoped
        if r.is_infrastructure_failure or r.final_status == FinalStatus.INFRASTRUCTURE_ERROR
    )

    eligible = [
        r
        for r in scoped
        if not (r.is_blocked or r.final_status == FinalStatus.BLOCKED)
        and not (
            r.is_infrastructure_failure or r.final_status == FinalStatus.INFRASTRUCTURE_ERROR
        )
    ]
    denom = len(eligible)

    verified_num = sum(1 for r in eligible if r.verified_fixed)
    localized_num = sum(1 for r in eligible if r.root_cause_localized)
    inconclusive_num = sum(
        1 for r in eligible if r.is_inconclusive or r.final_status == FinalStatus.INCONCLUSIVE
    )
    regression_num = sum(
        1
        for r in eligible
        if r.regression_failures > 0 or r.final_status == FinalStatus.FAILED_VERIFICATION
    )

    ttrc_values = [
        r.time_to_supported_root_cause_seconds
        for r in eligible
        if r.time_to_supported_root_cause_seconds is not None
    ]

    # Never fabricate token counts: keep None when no run reported real token usage
    input_vals = [r.input_tokens for r in eligible if r.input_tokens is not None]
    output_vals = [r.output_tokens for r in eligible if r.output_tokens is not None]
    runs_with_tokens = sum(
        1 for r in eligible if r.input_tokens is not None or r.output_tokens is not None
    )

    # Goal D: Account for ALL attempted runs (including failed, inconclusive, and infra-error runs)
    all_tok_vals: list[int] = []
    for r in scoped:
        if r.total_tokens is not None:
            all_tok_vals.append(r.total_tokens)
        elif r.input_tokens is not None or r.output_tokens is not None:
            all_tok_vals.append((r.input_tokens or 0) + (r.output_tokens or 0))

    total_tokens_all = sum(all_tok_vals) if all_tok_vals else None
    total_dur_all = round(sum(r.total_duration_seconds for r in scoped), 6)
    total_mcalls_all = sum(r.model_calls for r in scoped)
    total_edits_all = sum(r.source_code_edits for r in scoped)
    wasted_edits = sum(r.source_code_edits for r in scoped if not r.verified_fixed)
    all_cost_vals = [r.estimated_cost_usd for r in scoped if r.estimated_cost_usd is not None]
    total_cost_all = sum(all_cost_vals) if all_cost_vals else None

    tok_per_fix = (
        round(total_tokens_all / verified_num, 2)
        if verified_num > 0 and total_tokens_all is not None
        else None
    )
    sec_per_fix = round(total_dur_all / verified_num, 2) if verified_num > 0 else None
    mcalls_per_fix = round(total_mcalls_all / verified_num, 2) if verified_num > 0 else None
    cost_per_fix = (
        round(total_cost_all / verified_num, 6)
        if verified_num > 0 and total_cost_all is not None
        else None
    )

    return StrategyAggregateMetrics(
        strategy=strategy,
        provider_kind=provider_kind,
        model_name=model_name,
        is_scripted_provider=is_scripted,
        total_runs=total_runs,
        eligible_runs_denominator=denom,
        blocked_runs=blocked_runs,
        infrastructure_failures=infra_failures,
        verified_repair_rate=make_rate_metric(verified_num, denom),
        root_cause_localization_rate=make_rate_metric(localized_num, denom),
        inconclusive_rate=make_rate_metric(inconclusive_num, denom),
        regression_failure_rate=make_rate_metric(regression_num, denom),
        mean_experiments=_mean_or_none([r.experiments_executed for r in eligible]),
        mean_tool_calls=_mean_or_none([r.tool_calls for r in eligible]),
        mean_model_calls=_mean_or_none([r.model_calls for r in eligible]),
        mean_source_code_edits=_mean_or_none([r.source_code_edits for r in eligible]),
        mean_time_to_supported_root_cause_seconds=_mean_or_none(ttrc_values),
        mean_total_duration_seconds=_mean_or_none([r.total_duration_seconds for r in eligible]),
        total_input_tokens=sum(input_vals) if input_vals else None,
        total_output_tokens=sum(output_vals) if output_vals else None,
        runs_with_token_usage=runs_with_tokens,
        total_tokens_all_runs=total_tokens_all,
        total_duration_all_runs_seconds=total_dur_all,
        total_model_calls_all_runs=total_mcalls_all,
        total_source_edits_all_runs=total_edits_all,
        wasted_source_edits_unverified=wasted_edits,
        tokens_per_verified_repair=tok_per_fix,
        seconds_per_verified_repair=sec_per_fix,
        model_calls_per_verified_repair=mcalls_per_fix,
        cost_usd_per_verified_repair=cost_per_fix,
    )


def compute_strategy_metrics(
    results: Sequence[BenchmarkCaseResult],
    strategies: Sequence[StrategyName | str] | None = None,
    default_provider_kind: ProviderKind = ProviderKind.SCRIPTED,
    default_model_name: str = "scripted-deterministic",
) -> list[StrategyAggregateMetrics]:
    """Compute aggregated Section 11 metrics across strategies in deterministic order."""
    if strategies is not None:
        ordered_strategies = [
            s if isinstance(s, StrategyName) else StrategyName(str(s)) for s in strategies
        ]
    else:
        present = {r.strategy for r in results}
        canonical_order = [
            StrategyName.CONVENTIONAL,
            StrategyName.HYPOTHESIS,
            StrategyName.HYPOCODE,
        ]
        ordered_strategies = [s for s in canonical_order if s in present]
        for extra in sorted(present - set(ordered_strategies), key=lambda x: x.value):
            ordered_strategies.append(extra)

    return [
        compute_single_strategy_metrics(
            strategy=strat,
            results=results,
            default_provider_kind=default_provider_kind,
            default_model_name=default_model_name,
        )
        for strat in ordered_strategies
    ]


def build_suite_summary(
    *,
    benchmark_id: str,
    split: DatasetSplit,
    repeats: int,
    provider_kind: ProviderKind,
    model_name: str,
    results: Sequence[BenchmarkCaseResult],
    strategies: Sequence[StrategyName | str] | None = None,
) -> BenchmarkSuiteSummary:
    """Assemble ``BenchmarkSuiteSummary`` for ``metrics.json`` and report exporters."""
    metrics_list = compute_strategy_metrics(
        results=results,
        strategies=strategies,
        default_provider_kind=provider_kind,
        default_model_name=model_name,
    )
    is_scripted = provider_kind == ProviderKind.SCRIPTED or any(
        m.is_scripted_provider for m in metrics_list
    )
    return BenchmarkSuiteSummary(
        benchmark_id=benchmark_id,
        split=split,
        repeats=repeats,
        provider_kind=provider_kind,
        model_name=model_name,
        is_scripted_smoke_benchmark=is_scripted,
        strategy_metrics=metrics_list,
    )
