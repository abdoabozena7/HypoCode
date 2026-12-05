"""Escalated Scientific Debugging & Intelligence Layer (`StrategyName.ESCALATED`).

Discovered empirically in Cycle 4 (`H3 + H4` Escalation Architecture):
1. **Stage 1 (Fast Direct Pass)**: Runs a single-attempt `AgentlessBaselineRunner` (`max_repair_attempts=1`)
   without upfront probe overhead. If Stage 1 passes visible reproduction & test suites cleanly,
   evaluates independent verification (when configured) and finishes at fast-path token/energy cost.
2. **Stage 2 (Triggered Scientific Escalation)**: Strictly when Stage 1 fails visible reproduction/tests
   (zero hidden-test oracle peeking!), resets the workspace, deducts 100% of Stage 1's consumed
   model calls, tool calls, and wall-clock time from `budget`, and launches a bounded `HypoCode`
   scientific investigation (`EIG / Cost` + 4-state causal probe validator) to falsify dead-end
   hypotheses and gather runtime-traced evidence.
3. **Stage 3 (Evidence-Guided Targeted Repair or Safe Triage Brief)**: Uses the remaining budget
   to run one focused repair attempt seeded with HypoCode's validated diagnostic brief (plus Stage 1's
   failure note), returning a unified `InvestigationReport` summing all stages' tokens, calls,
   edits, and retaining the full scientific hypothesis/probe audit trail.
"""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from hypocode.contracts import (
    DatasetSourceType,
    DatasetSplit,
    EventCallback,
    ExperimentStatus,
    ExperimentValidity,
    FinalStatus,
    HypothesisStatus,
    IndependentVerifierCallback,
    InvestigationBudget,
    InvestigationReport,
    ModelProviderProtocol,
    RunControl,
    RunMetrics,
    StrategyName,
    ToolExecutorProtocol,
    ToolName,
)
from hypocode.engine.controller import InvestigationController
from hypocode.strategies.agentless_baseline import AgentlessBaselineRunner


def _format_escalation_brief(
    diag: InvestigationReport,
    stage1_reason: str,
    tool_executor: ToolExecutorProtocol | None = None,
) -> tuple[str, list[str], list[str]]:
    files = list(diag.suspected_root_cause_files)
    funcs = list(diag.suspected_root_cause_functions)
    for exp in diag.experiments:
        if exp.status == ExperimentStatus.COMPLETED and exp.validity == ExperimentValidity.VALID_EVIDENCE:
            for item in exp.executed_workspace_functions[:4]:
                fp, fn_short = (item.split(":", 1) + [""])[:2]
                if fp and fp not in files:
                    files.append(fp)
                if fn_short and fn_short not in funcs:
                    funcs.append(fn_short)

    falsified = [
        f"{h.id} ({', '.join(h.suspected_files)}): {h.description}"
        for h in diag.hypotheses
        if not h.is_unknown_placeholder and h.status == HypothesisStatus.CONTRADICTED
    ]
    valid_obs: list[str] = []
    for ev in diag.evidence_records:
        if ev.validity == ExperimentValidity.VALID_EVIDENCE:
            raw_excerpt = ""
            if tool_executor is not None and ev.artifact_ref:
                try:
                    art = tool_executor.get_artifact(ev.artifact_ref)
                    if art and (art.raw_stdout or art.raw_stderr):
                        combined_out = f"{art.raw_stdout.strip()} {art.raw_stderr.strip()}".strip()
                        raw_excerpt = f" | probe_output={combined_out[:260]!r}"
                except Exception:
                    raw_excerpt = ""
            valid_obs.append(f"{ev.evidence_id}: {ev.summary}{raw_excerpt}")

    lines = [
        f"- Fast-Pass Trigger Note: {stage1_reason[:220]}; Scientific Escalation Executed.",
        f"- Primary Localized Files: {', '.join(files) or 'inspect traceback'}",
        f"- Primary Localized Functions: {', '.join(funcs) or 'inspect traceback'}",
        f"- Causal Mechanism Diagnosis ({'EVIDENCE-SUPPORTED' if diag.supported_hypothesis_id else 'CANDIDATE'}): "
        f"{diag.root_cause_explanation or diag.status_reason}",
    ]
    if valid_obs:
        lines.append("- Validated Runtime Probe Observations:\n  * " + "\n  * ".join(valid_obs[:3]))
    if falsified:
        lines.append("- Falsified Hypotheses (DO NOT EDIT THESE): " + "; ".join(falsified[:2]))
    return "\n".join(lines), files, funcs


def _sum_opt_int(*vals: int | None) -> int | None:
    non_null = [v for v in vals if v is not None]
    return sum(non_null) if non_null else None


class EscalatedScientificRunner:
    """Fast direct triage pass followed by triggered HypoCode scientific investigation on failure."""

    def __init__(
        self,
        *,
        tool_executor: ToolExecutorProtocol,
        provider: ModelProviderProtocol,
        bug_report: str,
        reproduction_command: str,
        visible_test_command: str | None = None,
        case_id: str = "local-project",
        split: DatasetSplit = DatasetSplit.LOCAL,
        source_type: DatasetSourceType = DatasetSourceType.USER_PROJECT,
        budget: InvestigationBudget | None = None,
        run_artifacts_dir: Path,
        run_id: str | None = None,
        run_control: RunControl | None = None,
        on_event: EventCallback | None = None,
        independent_verifier: IndependentVerifierCallback | None = None,
    ) -> None:
        self.tool_executor = tool_executor
        self.provider = provider
        self.bug_report = bug_report
        self.reproduction_command = reproduction_command
        self.visible_test_command = visible_test_command
        self.case_id = case_id
        self.split = split
        self.source_type = source_type
        self.budget = budget or InvestigationBudget()
        self.run_artifacts_dir = Path(run_artifacts_dir)
        self.run_id = run_id or f"escalated-{uuid.uuid4().hex[:8]}"
        self.run_control = run_control or RunControl()
        self.on_event = on_event
        self.independent_verifier = independent_verifier

    def run(self) -> InvestigationReport:
        self.run_artifacts_dir.mkdir(parents=True, exist_ok=True)
        started_at = datetime.now(timezone.utc).isoformat()
        t0 = time.perf_counter()

        if self.run_control.is_cancelled:
            cancelled_rep = InvestigationReport(
                run_id=self.run_id,
                case_id=self.case_id,
                split=self.split,
                source_type=self.source_type,
                strategy=StrategyName.ESCALATED,
                provider_kind=self.provider.provider_kind,
                model_name=self.provider.model_name,
                is_scripted_provider=bool(self.provider.is_scripted),
                bug_report=self.bug_report,
                reproduction_command=self.reproduction_command,
                started_at=started_at,
                completed_at=datetime.now(timezone.utc).isoformat(),
                final_status=FinalStatus.CANCELLED,
                status_reason="Run cancelled before start.",
                artifacts_dir=str(self.run_artifacts_dir),
                metrics=RunMetrics(),
            )
            (self.run_artifacts_dir / "report.json").write_text(
                cancelled_rep.model_dump_json(indent=2), encoding="utf-8"
            )
            return cancelled_rep

        # Stage 1: Single-attempt fast pass WITHOUT touching `independent_verifier` during the
        # escalation decision (decision depends strictly on visible outcomes, never hidden tests!).
        s1_dir = self.run_artifacts_dir / "stage1_fast_pass"
        s1_models = max(1, min(self.budget.max_model_calls, min(4, max(3, self.budget.max_model_calls // 4))))
        s1_tools = max(1, min(self.budget.max_tool_calls, min(9, max(6, self.budget.max_tool_calls // 3))))
        s1_tokens = (
            max(1, int(self.budget.max_total_tokens * 0.30))
            if self.budget.max_total_tokens is not None
            else None
        )
        s1_budget = InvestigationBudget(
            max_model_calls=s1_models,
            max_tool_calls=s1_tools,
            max_experiments=0,
            max_repair_attempts=1,
            max_revision_rounds=0,
            max_wall_clock_seconds=max(1.0, self.budget.max_wall_clock_seconds * 0.30),
            max_total_tokens=s1_tokens,
            command_timeout_seconds=self.budget.command_timeout_seconds,
        )
        s1_runner = AgentlessBaselineRunner(
            tool_executor=self.tool_executor,
            provider=self.provider,
            bug_report=self.bug_report,
            reproduction_command=self.reproduction_command,
            visible_test_command=self.visible_test_command,
            case_id=self.case_id,
            split=self.split,
            source_type=self.source_type,
            budget=s1_budget,
            run_artifacts_dir=s1_dir,
            run_id=f"{self.run_id}_s1",
            run_control=self.run_control,
            on_event=self.on_event,
            independent_verifier=None,  # Strictly NO hidden-oracle peeking during escalation gate!
        )
        s1_rep = s1_runner.run()

        # Do NOT escalate if bug was unreproducible, cancelled, or hit a provider/infrastructure error.
        if (
            self.run_control.is_cancelled
            or s1_rep.final_status in (FinalStatus.UNREPRODUCIBLE, FinalStatus.INFRASTRUCTURE_ERROR, FinalStatus.CANCELLED)
        ):
            final_s1 = s1_rep.model_copy(update={"run_id": self.run_id, "strategy": StrategyName.ESCALATED})
            (self.run_artifacts_dir / "report.json").write_text(final_s1.model_dump_json(indent=2), encoding="utf-8")
            return final_s1

        # Observable Multi-Module Ambiguity Check (Goal 1 — strictly zero hidden-test access!):
        # If Stage 1 passed only a narrow 1-2 test end-to-end reproduction check while Stage 1b
        # flagged competing coupled modules (`s1_runner.competing_files`), a fast single-module patch
        # risks masking an intermediate contract bug (e.g. `integ-003`). Only accept Stage 1 directly
        # when localization is unambiguous OR a broader visible suite (>=3 tests) passed!
        vis_out = (s1_rep.visible_verification.stdout if s1_rep.visible_verification else "") or ""
        import re as _re
        passed_m = _re.search(r"(\d+)\s+passed", vis_out)
        n_vis_passed = int(passed_m.group(1)) if passed_m else 1
        has_coupled_contract_ambiguity = bool(s1_runner.competing_files and n_vis_passed <= 2)
        s1_candidate_patch = s1_rep.final_patch if (s1_rep.final_status == FinalStatus.VISIBLE_TESTS_PASSED and s1_rep.final_patch.strip()) else ""

        if s1_candidate_patch and not has_coupled_contract_ambiguity:
            (self.run_artifacts_dir / "final.patch").write_text(s1_rep.final_patch, encoding="utf-8")
            ind_ver = None
            final_status = FinalStatus.VISIBLE_TESTS_PASSED
            reason = s1_rep.status_reason
            reg_fails = s1_rep.metrics.regression_failures
            if self.independent_verifier is not None:
                ind_ver = self.independent_verifier(s1_rep.final_patch, self.run_artifacts_dir).model_copy(
                    update={"is_independent": True}
                )
                if ind_ver.passed:
                    final_status = FinalStatus.VERIFIED_FIXED
                    reason = "Fast-pass repair verified against visible and independent clean-room suites."
                else:
                    final_status = FinalStatus.FAILED_VERIFICATION
                    reason = "Fast-pass patch passed visible tests but failed independent clean-room suite."
                    reg_fails += max(1, ind_ver.regression_failures or 1)

            elapsed = round(max(0.0, time.perf_counter() - t0), 6)
            fast_report = s1_rep.model_copy(
                update={
                    "run_id": self.run_id,
                    "strategy": StrategyName.ESCALATED,
                    "started_at": started_at,
                    "completed_at": datetime.now(timezone.utc).isoformat(),
                    "final_status": final_status,
                    "status_reason": reason,
                    "independent_verification": ind_ver,
                    "artifacts_dir": str(self.run_artifacts_dir),
                    "metrics": s1_rep.metrics.model_copy(
                        update={"total_duration_seconds": elapsed, "regression_failures": reg_fails}
                    ),
                }
            )
            (self.run_artifacts_dir / "report.json").write_text(fast_report.model_dump_json(indent=2), encoding="utf-8")
            return fast_report

        # Check global budget BEFORE executing any reset tool call so `max_tool_calls` is never exceeded!
        used_models = s1_rep.metrics.model_calls
        used_tools = s1_rep.metrics.tool_calls
        used_tokens = s1_rep.metrics.total_tokens or 0
        used_wall = time.perf_counter() - t0

        avail_models_pre = max(0, self.budget.max_model_calls - used_models)
        avail_tools_pre = max(0, self.budget.max_tool_calls - used_tools)
        avail_wall_pre = max(0.0, self.budget.max_wall_clock_seconds - used_wall)
        avail_tokens_pre = (
            max(0, self.budget.max_total_tokens - used_tokens)
            if self.budget.max_total_tokens is not None
            else None
        )

        # Need at least 1 reset + 2 stage-2 tools (+ 1 post-stage-2 reset if edits exist) to escalate meaningfully
        if (
            avail_models_pre < 1
            or avail_tools_pre < 3
            or avail_wall_pre < 2.0
            or (avail_tokens_pre is not None and avail_tokens_pre < 1)
        ):
            exhausted = s1_rep.model_copy(
                update={
                    "run_id": self.run_id,
                    "strategy": StrategyName.ESCALATED,
                    "status_reason": f"[Budget exhausted after Stage 1] {s1_rep.status_reason}",
                }
            )
            (self.run_artifacts_dir / "report.json").write_text(exhausted.model_dump_json(indent=2), encoding="utf-8")
            return exhausted

        # Stage 1 failed to produce a visible-test-passing patch -> Reset workspace & Escalate to HypoCode!
        self.tool_executor.execute(ToolName.RESET_WORKSPACE, {"clean_probes": True})
        used_tools += 1  # count the reset_workspace call!
        used_wall = time.perf_counter() - t0

        avail_models = max(0, self.budget.max_model_calls - used_models)
        avail_tools = max(0, self.budget.max_tool_calls - used_tools - 1)  # reserve 1 tool call for post-s2 reset
        avail_wall = max(0.0, self.budget.max_wall_clock_seconds - used_wall)
        avail_tokens = avail_tokens_pre

        rem_models_for_s2 = min(avail_models, max(1, min(5, avail_models - 4 if avail_models > 5 else avail_models)))
        rem_tools_for_s2 = min(avail_tools, max(2, min(12, avail_tools - 8 if avail_tools > 10 else avail_tools)))
        rem_wall_for_s2 = min(avail_wall, max(2.0, avail_wall * 0.48))
        s2_tokens = max(1, int(avail_tokens * 0.5)) if avail_tokens is not None else None

        s2_dir = self.run_artifacts_dir / "stage2_hypocode_investigation"
        s2_budget = InvestigationBudget(
            max_model_calls=rem_models_for_s2,
            max_tool_calls=rem_tools_for_s2,
            max_experiments=min(2, self.budget.max_experiments),
            max_repair_attempts=1,
            max_revision_rounds=0,
            max_wall_clock_seconds=rem_wall_for_s2,
            max_total_tokens=s2_tokens,
            command_timeout_seconds=min(self.budget.command_timeout_seconds, rem_wall_for_s2),
        )
        diag_rep = InvestigationController(
            strategy=StrategyName.HYPOCODE,
            selection_mode="information_gain",
            tool_executor=self.tool_executor,
            provider=self.provider,
            bug_report=self.bug_report,
            reproduction_command=self.reproduction_command,
            visible_test_command=self.visible_test_command,
            case_id=self.case_id,
            split=self.split,
            source_type=self.source_type,
            budget=s2_budget,
            run_artifacts_dir=s2_dir,
            run_id=f"{self.run_id}_s2_diag",
            run_control=self.run_control,
            on_event=self.on_event,
            diagnostic_only=True,
        ).run()
        self.tool_executor.cleanup_probes()
        self.tool_executor.execute(ToolName.RESET_WORKSPACE, {"clean_probes": True})

        used_models += diag_rep.metrics.model_calls
        used_tools += diag_rep.metrics.tool_calls + 1
        used_tokens += diag_rep.metrics.total_tokens or 0
        used_wall = time.perf_counter() - t0

        rem_models_s3 = max(0, self.budget.max_model_calls - used_models)
        rem_tools_s3 = max(0, self.budget.max_tool_calls - used_tools)
        rem_wall_s3 = max(0.0, self.budget.max_wall_clock_seconds - used_wall)
        rem_tokens_s3 = (
            max(0, self.budget.max_total_tokens - used_tokens)
            if self.budget.max_total_tokens is not None
            else None
        )

        # Stage 3: Focused Evidence-Guided Repair Attempt (if budget remains), else Safe Triage Report!
        s3_rep: InvestigationReport | None = None
        if (
            not self.run_control.is_cancelled
            and diag_rep.final_status not in (FinalStatus.INFRASTRUCTURE_ERROR, FinalStatus.CANCELLED)
            and rem_models_s3 >= 2
            and rem_tools_s3 >= 5
            and rem_wall_s3 >= 10.0
            and (rem_tokens_s3 is None or rem_tokens_s3 >= 500)
        ):
            esc_reason = (
                f"Multi-module contract ambiguity ({', '.join(s1_runner.competing_files)}) with narrow visible suite"
                if s1_candidate_patch
                else s1_rep.status_reason
            )
            brief_txt, pre_files, pre_funcs = _format_escalation_brief(diag_rep, esc_reason, self.tool_executor)
            s3_dir = self.run_artifacts_dir / "stage3_guided_repair"
            s3_attempts = 2 if (rem_models_s3 >= 4 and rem_tools_s3 >= 8 and rem_wall_s3 >= 25.0) else 1
            s3_budget = InvestigationBudget(
                max_model_calls=rem_models_s3,
                max_tool_calls=rem_tools_s3,
                max_experiments=0,
                max_repair_attempts=s3_attempts,
                max_revision_rounds=0,
                max_wall_clock_seconds=rem_wall_s3,
                max_total_tokens=rem_tokens_s3,
                command_timeout_seconds=min(self.budget.command_timeout_seconds, rem_wall_s3),
            )
            s3_rep = AgentlessBaselineRunner(
                tool_executor=self.tool_executor,
                provider=self.provider,
                bug_report=self.bug_report,
                reproduction_command=self.reproduction_command,
                visible_test_command=self.visible_test_command,
                case_id=self.case_id,
                split=self.split,
                source_type=self.source_type,
                budget=s3_budget,
                run_artifacts_dir=s3_dir,
                run_id=f"{self.run_id}_s3_repair",
                run_control=self.run_control,
                on_event=self.on_event,
                independent_verifier=self.independent_verifier,
                diagnostic_brief=brief_txt,
                pre_localized_files=pre_files,
                pre_localized_functions=pre_funcs,
            ).run()

        elapsed = round(max(0.0, time.perf_counter() - t0), 6)
        in_tok = _sum_opt_int(
            s1_rep.metrics.input_tokens,
            diag_rep.metrics.input_tokens,
            s3_rep.metrics.input_tokens if s3_rep else None,
        )
        out_tok = _sum_opt_int(
            s1_rep.metrics.output_tokens,
            diag_rep.metrics.output_tokens,
            s3_rep.metrics.output_tokens if s3_rep else None,
        )
        tot_tok = _sum_opt_int(
            s1_rep.metrics.total_tokens,
            diag_rep.metrics.total_tokens,
            s3_rep.metrics.total_tokens if s3_rep else None,
        )
        merged_metrics = RunMetrics(
            experiments_executed=diag_rep.metrics.experiments_executed,
            tool_calls=used_tools + (s3_rep.metrics.tool_calls if s3_rep else 0),
            model_calls=used_models + (s3_rep.metrics.model_calls if s3_rep else 0),
            source_code_edits=s1_rep.metrics.source_code_edits + (s3_rep.metrics.source_code_edits if s3_rep else 0),
            time_to_supported_root_cause_seconds=diag_rep.metrics.time_to_supported_root_cause_seconds,
            total_duration_seconds=elapsed,
            input_tokens=in_tok,
            output_tokens=out_tok,
            total_tokens=tot_tok,
            regression_failures=s1_rep.metrics.regression_failures + (s3_rep.metrics.regression_failures if s3_rep else 0),
        )

        final_patch = s3_rep.final_patch if (s3_rep and s3_rep.final_patch.strip()) else ""
        fallback_ind_ver = None
        fallback_status = None
        fallback_reason = None

        # If Stage 1 had a visible-passing patch escalated only for contract ambiguity, and Stage 2 did NOT
        # contradict Stage 1's file while Stage 3 failed to produce a visible-passing patch, retain Stage 1's patch!
        s1_contradicted = any(
            h.status == HypothesisStatus.CONTRADICTED
            and any(sf in s1_rep.suspected_root_cause_files for sf in h.suspected_files)
            for h in diag_rep.hypotheses
        )
        s3_succeeded_visibly = bool(
            s3_rep is not None
            and s3_rep.final_status in (FinalStatus.VERIFIED_FIXED, FinalStatus.VISIBLE_TESTS_PASSED)
            and s3_rep.final_patch.strip()
        )
        if s1_candidate_patch and not s3_succeeded_visibly and not s1_contradicted:
            final_patch = s1_candidate_patch
            if self.independent_verifier is not None:
                fallback_ind_ver = self.independent_verifier(final_patch, self.run_artifacts_dir).model_copy(
                    update={"is_independent": True}
                )
                fallback_status = (
                    FinalStatus.VERIFIED_FIXED if fallback_ind_ver.passed else FinalStatus.FAILED_VERIFICATION
                )
                fallback_reason = (
                    "Stage 1 fast patch retained after Stage 2 contract check and verified in clean room."
                    if fallback_ind_ver.passed
                    else "Stage 1 fast patch retained after Stage 2 check but failed clean-room verification."
                )
            else:
                fallback_status = FinalStatus.VISIBLE_TESTS_PASSED
                fallback_reason = "Stage 1 fast patch retained after Stage 2 contract check."

        (self.run_artifacts_dir / "final.patch").write_text(final_patch, encoding="utf-8")

        merged_files = list(
            dict.fromkeys(
                [
                    *diag_rep.suspected_root_cause_files,
                    *(s3_rep.suspected_root_cause_files if s3_rep else []),
                    *s1_rep.suspected_root_cause_files,
                ]
            )
        )
        merged_funcs = list(
            dict.fromkeys(
                [
                    *diag_rep.suspected_root_cause_functions,
                    *(s3_rep.suspected_root_cause_functions if s3_rep else []),
                    *s1_rep.suspected_root_cause_functions,
                ]
            )
        )

        final_status = (
            fallback_status
            if fallback_status is not None
            else (s3_rep.final_status if s3_rep is not None else diag_rep.final_status)
        )
        status_reason = (
            fallback_reason
            if fallback_reason is not None
            else (
                f"[Escalated after Stage 1 failure] {s3_rep.status_reason}"
                if s3_rep is not None
                else f"[Escalated Triage] {diag_rep.status_reason}"
            )
        )
        root_expl = (
            (s3_rep.root_cause_explanation if (s3_rep and s3_rep.root_cause_explanation) else "")
            or diag_rep.root_cause_explanation
            or s1_rep.root_cause_explanation
        )

        combined_report = InvestigationReport(
            run_id=self.run_id,
            case_id=self.case_id,
            split=self.split,
            source_type=self.source_type,
            strategy=StrategyName.ESCALATED,
            provider_kind=self.provider.provider_kind,
            model_name=self.provider.model_name,
            is_scripted_provider=bool(self.provider.is_scripted),
            bug_report=self.bug_report,
            reproduction_command=self.reproduction_command,
            started_at=started_at,
            completed_at=datetime.now(timezone.utc).isoformat(),
            final_status=final_status,
            status_reason=status_reason,
            reproduction_evidence_ref=diag_rep.reproduction_evidence_ref or s1_rep.reproduction_evidence_ref,
            hypotheses=diag_rep.hypotheses,
            experiments=diag_rep.experiments,
            evidence_records=diag_rep.evidence_records,
            supported_hypothesis_id=diag_rep.supported_hypothesis_id,
            root_cause_explanation=root_expl,
            root_cause_evidence_refs=diag_rep.root_cause_evidence_refs,
            suspected_root_cause_files=merged_files,
            suspected_root_cause_functions=merged_funcs,
            final_patch=final_patch,
            visible_verification=s3_rep.visible_verification if (s3_rep and s3_rep.visible_verification) else s1_rep.visible_verification,
            independent_verification=fallback_ind_ver or (s3_rep.independent_verification if s3_rep else None),
            metrics=merged_metrics,
            artifacts_dir=str(self.run_artifacts_dir),
            events_jsonl_path=diag_rep.events_jsonl_path,
        )
        (self.run_artifacts_dir / "report.json").write_text(
            combined_report.model_dump_json(indent=2), encoding="utf-8"
        )
        return combined_report
