"""Developer & CI Pull-Request Root-Cause Diagnostic Brief generator (Goal 4).

Transforms any ``InvestigationReport`` (whether ``VERIFIED_FIXED``, ``VISIBLE_TESTS_PASSED``,
or safely abstained ``INCONCLUSIVE``) into a concise, auditable Markdown brief ready for
GitHub Issues, Pull Requests, or CI failure summaries.
"""

from __future__ import annotations

from pathlib import Path

from hypocode.contracts import (
    ExperimentStatus,
    ExperimentValidity,
    FinalStatus,
    HypothesisStatus,
    InvestigationReport,
)


def generate_developer_triage_markdown(report: InvestigationReport) -> str:
    """Render an actionable developer root-cause triage & verification brief in Markdown."""
    is_verified = report.final_status in (
        FinalStatus.VERIFIED_FIXED,
        FinalStatus.VISIBLE_TESTS_PASSED,
    )
    if report.final_status == FinalStatus.VERIFIED_FIXED:
        verdict_badge = "VERIFIED FIXED (Visible + Clean-Room Regression Suites Passed)"
    elif report.final_status == FinalStatus.VISIBLE_TESTS_PASSED:
        verdict_badge = "VISIBLE TESTS PASSED (Local Project Verification Passed)"
    elif report.final_status == FinalStatus.INCONCLUSIVE:
        verdict_badge = "SAFE ABSTENTION — INCONCLUSIVE (Zero Unverified Source Edits Shipped)"
    else:
        verdict_badge = f"{report.final_status.value.upper()} ({report.status_reason})"

    mode_note = (
        "Scripted deterministic test provider (`is_scripted_provider=true`)"
        if report.is_scripted_provider
        else f"Live model `{report.provider_kind.value} / {report.model_name}` (`strategy={report.strategy.value}`)"
    )

    lines: list[str] = [
        f"# HypoCode Diagnostic Triage Brief — `{report.case_id}`",
        "",
        f"- **Verdict**: **{verdict_badge}**",
        f"- **Execution Mode**: {mode_note}",
        f"- **Reproduction Command**: `{report.reproduction_command}`",
        f"- **Resource Footprint**: `{report.metrics.experiments_executed}` experiments • "
        f"`{report.metrics.model_calls}` model calls • `{report.metrics.tool_calls}` tool calls • "
        f"`{report.metrics.total_duration_seconds:.1f}s` • "
        f"tokens: `{report.metrics.total_tokens if report.metrics.total_tokens is not None else 'null'}`",
        "",
        "## 1. Reported Symptom",
        f"> {report.bug_report.strip()}",
        "",
    ]

    # Section 2: Competing Hypotheses (Supported vs Falsified Alternatives)
    concrete_hyps = [h for h in report.hypotheses if not h.is_unknown_placeholder]
    if concrete_hyps:
        lines.append("## 2. Hypothesis Elimination & Root-Cause Localization")
        lines.append("")
        lines.append("| Hypothesis | Final Status | Decision Weight | Suspected Location | Evidence Summary |")
        lines.append("| :--- | :---: | :---: | :--- | :--- |")
        for h in report.hypotheses:
            loc_parts = [*h.suspected_files, *(f"`{fn}()`" for fn in h.suspected_functions)]
            loc_str = ", ".join(loc_parts) if loc_parts else "(open-world placeholder)" if h.is_unknown_placeholder else "(unspecified)"
            ev_count = f"+{len(h.supporting_observations)} / -{len(h.contradicting_observations)} ({', '.join(h.evidence_refs) or 'none'})"
            lines.append(
                f"| **{h.id}** | `{h.status.value}` | `{h.weight:.3f}` | {loc_str} | {h.description} ({ev_count}) |"
            )
        lines.append("")

        falsified = [h for h in concrete_hyps if h.status == HypothesisStatus.CONTRADICTED]
        if falsified:
            lines.append(
                f"**Eliminated Candidate Hypotheses**: Falsified **{len(falsified)}** competing hypothesis(es) "
                f"({', '.join(h.id for h in falsified)}) via diagnostic checks prior to repair."
            )
            lines.append("")

    # Section 3: Diagnostic Experiments & Causal Validity Audit
    executed_exps = [
        e for e in report.experiments if e.status in (ExperimentStatus.COMPLETED, ExperimentStatus.FAILED)
    ]
    if executed_exps:
        lines.append("## 3. Executed Diagnostic Probes & Causal Validity")
        lines.append("")
        lines.append("| Exp | Title | EIG (bits) | Score (EIG/Cost) | Scientific Validity | Traced Target Functions | Outcome |")
        lines.append("| :--- | :--- | :---: | :---: | :---: | :--- | :--- |")
        for e in executed_exps:
            eig_s = f"{e.expected_information_gain:.3f}" if e.expected_information_gain is not None else "n/a"
            sc_s = f"{e.selection_score:.3f}" if e.selection_score is not None else "n/a"
            traced = ", ".join(f"`{fn}`" for fn in e.executed_workspace_functions[:3]) or "—"
            val_tag = (
                e.validity.value
                if e.validity != ExperimentValidity.UNEXECUTED
                else ("execution_failed" if e.status == ExperimentStatus.FAILED else "completed")
            )
            lines.append(
                f"| **{e.id}** | {e.title} | `{eig_s}` | `{sc_s}` | `{val_tag}` | {traced} | `{e.actual_outcome or e.status.value}` |"
            )
        lines.append("")

    # Section 4: Root-Cause Diagnosis or Unresolved / Safe Abstention Guidance
    if is_verified and report.final_patch.strip():
        sec4_title = (
            "## 4. Verified Root-Cause Diagnosis & Minimal Patch"
            if report.final_status == FinalStatus.VERIFIED_FIXED
            else "## 4. Candidate Diagnosis & Minimal Patch (Visible Tests Passed Only)"
        )
        lines.extend(
            [
                sec4_title,
                "",
                f"**Diagnosis Summary**: {report.root_cause_explanation or report.status_reason}",
                "",
                "```diff",
                report.final_patch.rstrip(),
                "```",
                "",
            ]
        )
        if report.visible_verification is not None:
            v = report.visible_verification
            lines.append(
                f"- **Visible Test Suite** (`{v.command}`): **{'PASSED' if v.passed else 'FAILED'}** (`exit={v.exit_status}`, `{v.duration_seconds:.2f}s`)"
            )
        if report.independent_verification is not None:
            iv = report.independent_verification
            lines.append(
                f"- **Clean-Room Independent Verification** (`{iv.command}`): **{'PASSED' if iv.passed else 'FAILED'}** (`exit={iv.exit_status}`, `{iv.duration_seconds:.2f}s`)"
            )
        lines.append("")
    elif report.final_status == FinalStatus.INCONCLUSIVE and report.metrics.source_code_edits == 0:
        lines.extend(
            [
                "## 4. Safe Abstention & Next Human Investigation Step",
                "",
                f"HypoCode **abstained from modifying source files** (`{report.final_status.value}`: {report.status_reason}).",
                "Temporary `.hypocode_probes/` scripts were purged; the original source repository was never modified.",
                "",
            ]
        )
    else:
        lines.extend(
            [
                "## 4. Unverified Trial Outcome & Next Human Investigation Step",
                "",
                f"Investigation ended with `{report.final_status.value}` ({report.status_reason}). "
                "All trial edits ran strictly inside a disposable sandbox copy; the original source repository remains untouched.",
                "",
            ]
        )
        active_rem = [
            h for h in concrete_hyps if h.status != HypothesisStatus.CONTRADICTED
        ]
        if active_rem:
            top_h = max(active_rem, key=lambda item: item.weight)
            lines.append(
                f"- **Highest-Weight Remaining Candidate**: **{top_h.id}** (`w={top_h.weight:.3f}`) — {top_h.description} "
                f"(files: `{', '.join(top_h.suspected_files) or 'inspect reproduction traceback'}`)"
            )
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def write_developer_triage_markdown(report: InvestigationReport, output_path: Path) -> Path:
    resolved = Path(output_path).resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    resolved.write_text(generate_developer_triage_markdown(report), encoding="utf-8")
    return resolved
