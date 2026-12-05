"""Reusable widgets, accessible status badges, and Rich renderers for HypoCode TUI."""

from __future__ import annotations

import json
from typing import Any

from rich.console import RenderableType
from rich.markup import escape
from rich.syntax import Syntax
from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Container, Horizontal, Vertical
from textual.widgets import Button, Checkbox, Input, Label, Select, Static, TextArea, Tree

from hypocode.contracts import (
    BenchmarkSuiteSummary,
    CaseManifest,
    EvidenceRecord,
    EvidenceRelation,
    ExperimentPlan,
    ExperimentStatus,
    FinalStatus,
    Hypothesis,
    HypothesisStatus,
    InvestigationBudget,
    ProviderKind,
    RawEvidenceArtifact,
    StrategyName,
    ToolResult,
    VerificationSummary,
    WorkflowPhase,
)
from hypocode.tui.state import TuiInvestigationState

# Accessible high-contrast palette (always paired with explicit symbol + text label)
COLOR_GRAY = "#8b949e"
COLOR_BLUE = "#58a6ff"
COLOR_GREEN = "#3fb950"
COLOR_RED = "#f85149"
COLOR_YELLOW = "#d29922"
COLOR_FG = "#e6edf3"

WEIGHT_DISCLAIMER_NOTE = (
    "Weights are approximate internal decision estimates, not calibrated truth probabilities"
)
REPLAY_BANNER_TEXT = "[REPLAY MODE — Recorded Investigation Events]"
SCRIPTED_BANNER_TEXT = "[SCRIPTED PROVIDER — Deterministic Test Mode]"


def ascii_bar(value: float, maximum: float = 1.0, width: int = 16) -> str:
    """Render a terminal-safe horizontal bar using █ and ░ glyphs."""
    if width <= 0:
        return ""
    if maximum <= 0:
        ratio = 0.0
    else:
        ratio = max(0.0, min(1.0, value / maximum))
    filled = int(round(ratio * width))
    filled = max(0, min(width, filled))
    return ("█" * filled) + ("░" * (width - filled))


def format_duration_clock(seconds: float) -> str:
    """Format elapsed seconds as MM:SS.d."""
    safe = max(0.0, seconds)
    mins = int(safe // 60)
    rem = safe - (mins * 60)
    return f"{mins:02d}:{rem:04.1f}"


def hypothesis_badge_spec(status: HypothesisStatus) -> tuple[str, str]:
    """Return (symbol+text badge, hex color) for a HypothesisStatus."""
    mapping: dict[HypothesisStatus, tuple[str, str]] = {
        HypothesisStatus.UNTESTED: ("[○ UNTESTED]", COLOR_GRAY),
        HypothesisStatus.INVESTIGATING: ("[● INVESTIGATING]", COLOR_BLUE),
        HypothesisStatus.SUPPORTED: ("[✓ SUPPORTED]", COLOR_GREEN),
        HypothesisStatus.CONTRADICTED: ("[✗ CONTRADICTED]", COLOR_RED),
        HypothesisStatus.INCONCLUSIVE: ("[? INCONCLUSIVE]", COLOR_YELLOW),
    }
    return mapping.get(status, ("[○ UNTESTED]", COLOR_GRAY))


def experiment_badge_spec(status: ExperimentStatus) -> tuple[str, str]:
    """Return (symbol+text badge, hex color) for an ExperimentStatus."""
    mapping: dict[ExperimentStatus, tuple[str, str]] = {
        ExperimentStatus.CANDIDATE: ("[○ CANDIDATE]", COLOR_GRAY),
        ExperimentStatus.SELECTED: ("[● RUNNING]", COLOR_BLUE),
        ExperimentStatus.RUNNING: ("[● RUNNING]", COLOR_BLUE),
        ExperimentStatus.COMPLETED: ("[✓ COMPLETED]", COLOR_GREEN),
        ExperimentStatus.FAILED: ("[✗ FAILED]", COLOR_RED),
        ExperimentStatus.SKIPPED: ("[- SKIPPED]", COLOR_GRAY),
    }
    return mapping.get(status, ("[○ CANDIDATE]", COLOR_GRAY))


def relation_badge_spec(relation: EvidenceRelation) -> tuple[str, str]:
    """Return (symbol+text badge, hex color) for an EvidenceRelation."""
    mapping: dict[EvidenceRelation, tuple[str, str]] = {
        EvidenceRelation.SUPPORTING: ("[✓ SUPPORTED]", COLOR_GREEN),
        EvidenceRelation.CONTRADICTING: ("[✗ CONTRADICTED]", COLOR_RED),
        EvidenceRelation.INCONCLUSIVE: ("[? INCONCLUSIVE]", COLOR_YELLOW),
    }
    return mapping.get(relation, ("[? INCONCLUSIVE]", COLOR_YELLOW))


def run_status_badge_spec(state: TuiInvestigationState) -> tuple[str, str]:
    """Return overall run status badge and color."""
    if state.is_paused:
        return ("[⏸ PAUSED]", COLOR_YELLOW)
    if state.final_status is None:
        if state.is_running:
            return ("[● RUNNING]", COLOR_BLUE)
        return ("[○ UNTESTED]", COLOR_GRAY)

    mapping: dict[FinalStatus, tuple[str, str]] = {
        FinalStatus.VERIFIED_FIXED: ("[✓ VERIFIED]", COLOR_GREEN),
        FinalStatus.VISIBLE_TESTS_PASSED: ("[✓ COMPLETED]", COLOR_GREEN),
        FinalStatus.FAILED_VERIFICATION: ("[✗ FAILED]", COLOR_RED),
        FinalStatus.INFRASTRUCTURE_ERROR: ("[✗ FAILED]", COLOR_RED),
        FinalStatus.INCONCLUSIVE: ("[? INCONCLUSIVE]", COLOR_YELLOW),
        FinalStatus.UNREPRODUCIBLE: ("[? INCONCLUSIVE]", COLOR_YELLOW),
        FinalStatus.BLOCKED: ("[! BLOCKED]", COLOR_YELLOW),
        FinalStatus.CANCELLED: ("[! BLOCKED]", COLOR_YELLOW),
    }
    return mapping.get(state.final_status, ("[? INCONCLUSIVE]", COLOR_YELLOW))


def badge_text(label: str, color: str) -> Text:
    """Create a styled Rich Text badge without markup-bracket ambiguity."""
    return Text(label, style=f"bold {color}")


def badge_markup(label: str, color: str) -> str:
    """Create Rich-safe markup string for a bracketed badge."""
    return f"[bold {color}]{escape(label)}[/]"


class StatusHeaderBar(Static):
    """Top status header displaying project, model, case, strategy, phase, mode, and timer."""

    def update_from_state(self, state: TuiInvestigationState) -> None:
        mode_str = "[REPLAY]" if state.is_replay else "[LIVE]"
        mode_color = COLOR_YELLOW if state.is_replay else COLOR_GREEN
        status_label, status_color = run_status_badge_spec(state)
        case_display = state.case_id or "local"
        elapsed_str = format_duration_clock(state.elapsed_seconds)

        line = Text()
        line.append("HypoCode ", style=f"bold {COLOR_BLUE}")
        line.append(mode_str, style=f"bold {mode_color}")
        line.append(" │ Project: ", style=COLOR_GRAY)
        line.append(state.project_label, style=f"bold {COLOR_FG}")
        line.append(" │ Case: ", style=COLOR_GRAY)
        line.append(case_display, style=COLOR_FG)
        line.append(" │ Model: ", style=COLOR_GRAY)
        line.append(state.model_name, style=COLOR_FG)
        line.append(" │ Strategy: ", style=COLOR_GRAY)
        line.append(state.strategy.value, style=f"bold {COLOR_BLUE}")
        line.append(" │ Phase: ", style=COLOR_GRAY)
        line.append(state.current_phase.value, style=f"bold {COLOR_FG}")
        line.append(" ")
        line.append(status_label, style=f"bold {status_color}")
        line.append(" │ Elapsed: ", style=COLOR_GRAY)
        line.append(elapsed_str, style=f"bold {COLOR_FG}")
        self.update(line)


class LaunchConfigPanel(Container):
    """Collapsible launch configuration bar for selecting cases or custom Python projects."""

    CUSTOM_CASE_VALUE = "__custom__"

    def __init__(
        self,
        available_cases: list[CaseManifest],
        initial_provider: ProviderKind,
        initial_model: str,
        initial_strategy: StrategyName,
        *,
        id: str = "launch-config-panel",
    ) -> None:
        super().__init__(id=id)
        self._available_cases = available_cases
        self._initial_provider = initial_provider
        self._initial_model = initial_model
        self._initial_strategy = initial_strategy

    def compose(self) -> ComposeResult:
        case_options: list[tuple[str, str]] = [("Custom Local Python Project", self.CUSTOM_CASE_VALUE)]
        for case in self._available_cases:
            status_suffix = "" if case.is_prepared else " [blocked]"
            label = f"{case.case_id} — {case.title} ({case.split.value}){status_suffix}"
            case_options.append((label, case.case_id))

        provider_options = [
            ("auto (detect API / Ollama)", ProviderKind.AUTO.value),
            ("scripted (deterministic)", ProviderKind.SCRIPTED.value),
            ("ollama (local)", ProviderKind.OLLAMA.value),
            ("openai_compatible (API)", ProviderKind.OPENAI_COMPATIBLE.value),
        ]
        strategy_options = [
            ("hypocode (EIG/Cost Scientific)", StrategyName.HYPOCODE.value),
            ("hypothesis (LLM Experiment Choice)", StrategyName.HYPOTHESIS.value),
            ("conventional (Baseline Agent)", StrategyName.CONVENTIONAL.value),
        ]

        with Horizontal(classes="config-row"):
            with Vertical(classes="config-field"):
                yield Label("Benchmark Case", classes="field-label")
                yield Select(
                    case_options,
                    value=self.CUSTOM_CASE_VALUE,
                    allow_blank=False,
                    id="case-select",
                    compact=True,
                )
            with Vertical(classes="config-field"):
                yield Label("Local Project Path", classes="field-label")
                yield Input(
                    placeholder="Path to Python repository...",
                    id="project-dir-input",
                    compact=True,
                )
            with Vertical(classes="config-field"):
                yield Label("Provider", classes="field-label")
                yield Select(
                    provider_options,
                    value=self._initial_provider.value,
                    allow_blank=False,
                    id="provider-select",
                    compact=True,
                )
            with Vertical(classes="config-field"):
                yield Label("Model Name", classes="field-label")
                yield Input(
                    value=self._initial_model,
                    placeholder="Model identifier...",
                    id="model-name-input",
                    compact=True,
                )
            with Vertical(classes="config-field"):
                yield Label("Strategy", classes="field-label")
                yield Select(
                    strategy_options,
                    value=self._initial_strategy.value,
                    allow_blank=False,
                    id="strategy-select",
                    compact=True,
                )

        with Horizontal(classes="config-row"):
            with Vertical(classes="config-field"):
                yield Label("Natural-Language Bug Report", classes="field-label")
                yield TextArea("", id="bug-report-input")

        with Horizontal(classes="config-row"):
            with Vertical(classes="config-field"):
                yield Label("Reproduction / Test Command", classes="field-label")
                yield Input(
                    placeholder="pytest tests/test_repro.py -q",
                    id="repro-command-input",
                    compact=True,
                )
            with Vertical(classes="config-field"):
                yield Label("Visible Test Suite Command (Optional)", classes="field-label")
                yield Input(
                    placeholder="pytest -q",
                    id="visible-test-input",
                    compact=True,
                )
            with Vertical(classes="config-field"):
                yield Checkbox("Pause between actions", value=False, id="pause-between-checkbox")


class ControlFooterBar(Container):
    """Bottom progress, hypothesis counts, and run-control action bar."""

    def compose(self) -> ComposeResult:
        yield Static("", id="footer-progress-row")
        with Horizontal(id="footer-actions-row"):
            yield Button("Start ^R", id="btn-start", variant="success", classes="footer-btn")
            yield Button("Pause [P]", id="btn-pause", variant="warning", classes="footer-btn")
            yield Button("Step [N]", id="btn-step", variant="primary", classes="footer-btn")
            yield Button("Resume [C]", id="btn-resume", variant="default", classes="footer-btn")
            yield Button("Cancel ^X", id="btn-cancel", variant="error", classes="footer-btn")
            yield Button("Export ^S", id="btn-export", variant="default", classes="footer-btn")
            yield Button("Setup ^O", id="btn-toggle-setup", variant="default", classes="footer-btn")
            yield Button("Quit [Q]", id="btn-quit", variant="default", classes="footer-btn")

    def update_progress(self, state: TuiInvestigationState, budget: InvestigationBudget) -> None:
        exp_used = state.completed_experiment_count()
        exp_max = max(1, budget.max_experiments)
        tool_used = max(state.tool_call_count, len(state.tool_results))
        tool_max = max(1, budget.max_tool_calls)
        counts = state.hypothesis_counts()

        row = Text()
        row.append("Experiments: ", style=COLOR_GRAY)
        row.append(f"{exp_used}/{budget.max_experiments} ", style=f"bold {COLOR_FG}")
        row.append(ascii_bar(exp_used, exp_max, width=8), style=COLOR_BLUE)
        row.append(" │ Tools: ", style=COLOR_GRAY)
        row.append(f"{tool_used}/{budget.max_tool_calls} ", style=f"bold {COLOR_FG}")
        row.append(ascii_bar(tool_used, tool_max, width=8), style=COLOR_BLUE)
        row.append(" │ Hypotheses: ", style=COLOR_GRAY)
        row.append(f"[✓ {counts[HypothesisStatus.SUPPORTED]}] ", style=f"bold {COLOR_GREEN}")
        row.append(f"[● {counts[HypothesisStatus.INVESTIGATING]}] ", style=f"bold {COLOR_BLUE}")
        row.append(f"[○ {counts[HypothesisStatus.UNTESTED]}] ", style=COLOR_GRAY)
        row.append(f"[✗ {counts[HypothesisStatus.CONTRADICTED]}] ", style=f"bold {COLOR_RED}")
        row.append(f"[? {counts[HypothesisStatus.INCONCLUSIVE]}]", style=f"bold {COLOR_YELLOW}")

        self.query_one("#footer-progress-row", Static).update(row)


def render_bug_summary(state: TuiInvestigationState) -> Text:
    """Render concise bug summary for top-left of the Investigation tab."""
    txt = Text()
    bug_line = state.bug_report.strip().splitlines()[0] if state.bug_report.strip() else "No bug report configured."
    if len(bug_line) > 110:
        bug_line = bug_line[:107] + "..."
    txt.append("Bug: ", style=f"bold {COLOR_BLUE}")
    txt.append(bug_line + "\n", style=COLOR_FG)
    txt.append("Repro Command: ", style=COLOR_GRAY)
    txt.append(state.reproduction_command or "—", style=f"bold {COLOR_FG}")
    if state.last_event_message:
        txt.append("\nLatest: ", style=COLOR_GRAY)
        txt.append(state.last_event_message, style=COLOR_GRAY)
    return txt


def populate_investigation_tree(tree: Tree[dict[str, Any]], state: TuiInvestigationState) -> None:
    """Rebuild the expandable scientific Investigation Tree dynamically from event-sourced state."""
    tree.clear()

    bug_headline = state.bug_report.strip().splitlines()[0] if state.bug_report.strip() else "Awaiting Bug Report"
    if len(bug_headline) > 72:
        bug_headline = bug_headline[:69] + "..."
    root_label = Text()
    root_label.append("Bug: ", style=f"bold {COLOR_BLUE}")
    root_label.append(bug_headline, style=f"bold {COLOR_FG}")
    tree.root.set_label(root_label)
    tree.root.data = {"kind": "bug_root"}
    tree.root.expand()

    # Stage 1: Reproduction evidence node if recorded
    repro_ev: EvidenceRecord | None = None
    if state.reproduction_evidence_ref and state.reproduction_evidence_ref in state.evidence_records:
        repro_ev = state.evidence_records[state.reproduction_evidence_ref]
    else:
        for ev in state.evidence_records.values():
            if ev.stage == WorkflowPhase.REPRODUCE:
                repro_ev = ev
                break
    if repro_ev is not None:
        repro_txt = Text()
        repro_txt.append(f"Reproduction ({repro_ev.evidence_id}): ", style=f"bold {COLOR_BLUE}")
        repro_txt.append(repro_ev.summary, style=COLOR_FG)
        repro_node = tree.root.add(
            repro_txt,
            data={"kind": "evidence", "id": repro_ev.evidence_id},
            allow_expand=False,
        )
        _ = repro_node

    # Map evidence records by experiment_id for fast lookup
    evidence_by_exp: dict[str, list[EvidenceRecord]] = {}
    for ev in state.evidence_records.values():
        if ev.experiment_id:
            evidence_by_exp.setdefault(ev.experiment_id, []).append(ev)

    # Hypotheses -> Experiments -> Evidence + Status
    attached_exp_ids: set[str] = set()
    sorted_hyps = sorted(state.hypotheses.values(), key=lambda h: (h.is_unknown_placeholder, h.initial_rank, h.id))

    for hyp in sorted_hyps:
        h_badge_str, h_color = hypothesis_badge_spec(hyp.status)
        h_label = Text()
        h_label.append(f"{hyp.id}: ", style=f"bold {COLOR_BLUE}")
        desc = hyp.description if len(hyp.description) <= 60 else hyp.description[:57] + "..."
        h_label.append(f"{desc} ", style=COLOR_FG)
        h_label.append(f"(w={hyp.weight:.3f}) ", style=COLOR_GRAY)
        h_label.append(h_badge_str, style=f"bold {h_color}")

        h_node = tree.root.add(h_label, data={"kind": "hypothesis", "id": hyp.id})
        h_node.expand()

        matching_exps = [
            exp for exp in state.experiments.values() if hyp.id in exp.distinguishes_hypotheses
        ]
        for exp in matching_exps:
            attached_exp_ids.add(exp.id)
            _add_experiment_tree_branch(h_node, exp, hyp.id, state, evidence_by_exp)

    # Unattached experiments (e.g., conventional strategy or general probes)
    unattached = [exp for exp in state.experiments.values() if exp.id not in attached_exp_ids]
    if unattached:
        diag_node = tree.root.add(
            Text("Diagnostic Experiments", style=f"bold {COLOR_BLUE}"),
            data={"kind": "diagnostics"},
        )
        diag_node.expand()
        for exp in unattached:
            _add_experiment_tree_branch(diag_node, exp, None, state, evidence_by_exp)

    # Targeted repair -> Patch applied, Reproduction test, Verification
    has_repair_section = bool(
        state.current_patch
        or state.repair_applied_count > 0
        or state.verification_results
        or state.current_phase in (WorkflowPhase.REPAIR, WorkflowPhase.VERIFY, WorkflowPhase.REPORT)
        and (state.final_status is not None or state.current_patch)
    )
    if has_repair_section:
        repair_label = Text("Targeted repair", style=f"bold {COLOR_BLUE}")
        repair_node = tree.root.add(repair_label, data={"kind": "repair_root"})
        repair_node.expand()

        if state.current_patch or state.repair_applied_count > 0:
            patch_txt = Text("Patch applied ", style=COLOR_FG)
            patch_txt.append("[✓ COMPLETED]", style=f"bold {COLOR_GREEN}")
            repair_node.add(patch_txt, data={"kind": "patch"}, allow_expand=False)

        visible_checks = [
            (idx, vs) for idx, vs in enumerate(state.verification_results) if not vs.is_independent
        ]
        indep_checks = [
            (idx, vs) for idx, vs in enumerate(state.verification_results) if vs.is_independent
        ]

        for idx, vs in visible_checks:
            v_badge = "[✓ VERIFIED]" if vs.passed else "[✗ FAILED]"
            v_color = COLOR_GREEN if vs.passed else COLOR_RED
            v_txt = Text("Reproduction test: ", style=COLOR_FG)
            v_txt.append(f"{vs.command} ", style=COLOR_GRAY)
            v_txt.append(v_badge, style=f"bold {v_color}")
            repair_node.add(v_txt, data={"kind": "verification", "index": idx}, allow_expand=False)

        for idx, vs in indep_checks:
            v_badge = "[✓ VERIFIED]" if vs.passed else "[✗ FAILED]"
            v_color = COLOR_GREEN if vs.passed else COLOR_RED
            v_txt = Text("Verification: ", style=COLOR_FG)
            v_txt.append(f"{vs.command} ", style=COLOR_GRAY)
            v_txt.append(v_badge, style=f"bold {v_color}")
            repair_node.add(v_txt, data={"kind": "verification", "index": idx}, allow_expand=False)

        if state.final_status is not None and not state.verification_results:
            f_badge, f_color = run_status_badge_spec(state)
            f_txt = Text("Verification: ", style=COLOR_FG)
            f_txt.append(f"{state.final_status.value} ", style=COLOR_GRAY)
            f_txt.append(f_badge, style=f"bold {f_color}")
            repair_node.add(f_txt, data={"kind": "final_status"}, allow_expand=False)


def _add_experiment_tree_branch(
    parent_node: Any,
    exp: ExperimentPlan,
    hypothesis_id: str | None,
    state: TuiInvestigationState,
    evidence_by_exp: dict[str, list[EvidenceRecord]],
) -> None:
    e_badge_str, e_color = experiment_badge_spec(exp.status)
    e_label = Text()
    e_label.append(f"{exp.id}: ", style=f"bold {COLOR_FG}")
    title_short = exp.title if len(exp.title) <= 46 else exp.title[:43] + "..."
    e_label.append(f"{title_short} ", style=COLOR_FG)
    if exp.expected_information_gain is not None and exp.selection_score is not None:
        e_label.append(
            f"[EIG={exp.expected_information_gain:.2f}b, score={exp.selection_score:.2f}] ",
            style=COLOR_GRAY,
        )
    e_label.append(e_badge_str, style=f"bold {e_color}")

    e_node = parent_node.add(
        e_label,
        data={"kind": "experiment", "id": exp.id, "evidence_ref": exp.evidence_ref},
    )
    e_node.expand()

    linked_evs = list(evidence_by_exp.get(exp.id, []))
    if exp.evidence_ref and exp.evidence_ref in state.evidence_records:
        ref_ev = state.evidence_records[exp.evidence_ref]
        if all(existing.evidence_id != ref_ev.evidence_id for existing in linked_evs):
            linked_evs.append(ref_ev)

    for ev in linked_evs:
        ev_txt = Text()
        ev_txt.append(f"Evidence ({ev.evidence_id}): ", style=f"bold {COLOR_BLUE}")
        ev_txt.append(ev.summary, style=COLOR_FG)
        e_node.add(ev_txt, data={"kind": "evidence", "id": ev.evidence_id}, allow_expand=False)

        if hypothesis_id and hypothesis_id in ev.hypothesis_impacts:
            rel = ev.hypothesis_impacts[hypothesis_id]
            rel_badge, rel_color = relation_badge_spec(rel)
            st_txt = Text("Status: ", style=COLOR_GRAY)
            st_txt.append(rel_badge, style=f"bold {rel_color}")
            e_node.add(st_txt, data={"kind": "evidence", "id": ev.evidence_id}, allow_expand=False)
        elif hypothesis_id and hypothesis_id in state.hypotheses:
            h_badge, h_color = hypothesis_badge_spec(state.hypotheses[hypothesis_id].status)
            st_txt = Text("Status: ", style=COLOR_GRAY)
            st_txt.append(h_badge, style=f"bold {h_color}")
            e_node.add(st_txt, data={"kind": "evidence", "id": ev.evidence_id}, allow_expand=False)


def render_selected_node_details(
    node_data: dict[str, Any] | None,
    state: TuiInvestigationState,
    raw_artifact: RawEvidenceArtifact | None = None,
) -> RenderableType:
    """Render inspector details for the selected node in #investigation-tree."""
    if not node_data:
        if state.evidence_records:
            latest_ev = list(state.evidence_records.values())[-1]
            linked_tr = state.tool_results.get(latest_ev.invocation_id)
            return render_evidence_raw_detail(latest_ev, linked_tr, raw_artifact)
        if state.selected_experiment_id and state.selected_experiment_id in state.experiments:
            return render_experiment_detail(state.experiments[state.selected_experiment_id])
        return Text("Select a hypothesis, experiment, or evidence node in the tree to inspect details.", style=COLOR_GRAY)

    kind = node_data.get("kind")
    if kind == "hypothesis":
        hyp = state.hypotheses.get(str(node_data.get("id", "")))
        return render_hypothesis_detail(hyp)

    if kind == "experiment":
        exp = state.experiments.get(str(node_data.get("id", "")))
        if exp is None:
            return Text("Experiment not found.", style=COLOR_GRAY)
        combined = Text()
        exp_detail = render_experiment_detail(exp)
        if isinstance(exp_detail, Text):
            combined.append_text(exp_detail)
        ev: EvidenceRecord | None = None
        if exp.evidence_ref and exp.evidence_ref in state.evidence_records:
            ev = state.evidence_records[exp.evidence_ref]
        else:
            for candidate_ev in state.evidence_records.values():
                if candidate_ev.experiment_id == exp.id:
                    ev = candidate_ev
                    break
        if ev is not None:
            tr = state.tool_results.get(ev.invocation_id)
            combined.append("\n── Linked Execution Evidence ──\n", style=f"bold {COLOR_BLUE}")
            ev_detail = render_evidence_raw_detail(ev, tr, raw_artifact)
            if isinstance(ev_detail, Text):
                combined.append_text(ev_detail)
        return combined

    if kind == "evidence":
        ev_id = str(node_data.get("id", ""))
        ev = state.evidence_records.get(ev_id)
        tr = state.tool_results.get(ev.invocation_id) if ev else None
        return render_evidence_raw_detail(ev, tr, raw_artifact)

    if kind == "patch" or kind == "repair_root":
        return render_patch_diff(state.current_patch)

    if kind == "verification":
        idx = int(node_data.get("index", 0))
        if 0 <= idx < len(state.verification_results):
            vs = state.verification_results[idx]
            return _render_verification_detail(vs)

    return render_bug_summary(state)


def _render_verification_detail(vs: VerificationSummary) -> RenderableType:
    badge = "[✓ VERIFIED]" if vs.passed else "[✗ FAILED]"
    color = COLOR_GREEN if vs.passed else COLOR_RED
    txt = Text()
    txt.append("Verification Summary ", style=f"bold {COLOR_BLUE}")
    txt.append(badge + "\n", style=f"bold {color}")
    txt.append(f"Scope: {'Independent Held-Out' if vs.is_independent else 'Visible Suite'}\n", style=COLOR_GRAY)
    txt.append(f"Command: {vs.command}\n", style=COLOR_FG)
    txt.append(f"Exit Status: {vs.exit_status} ({vs.duration_seconds:.2f}s)\n", style=COLOR_FG)
    if vs.stdout:
        txt.append("\nSTDOUT:\n", style=f"bold {COLOR_BLUE}")
        txt.append(vs.stdout + "\n", style=COLOR_FG)
    if vs.stderr:
        txt.append("\nSTDERR:\n", style=f"bold {COLOR_RED}")
        txt.append(vs.stderr + "\n", style=COLOR_FG)
    return txt


def render_hypothesis_detail(hyp: Hypothesis | None) -> RenderableType:
    """Render full structured hypothesis details including mandatory weight calibration disclaimer."""
    if hyp is None:
        txt = Text("No hypotheses generated yet.\n\n", style=COLOR_GRAY)
        txt.append(f"Note: {WEIGHT_DISCLAIMER_NOTE}", style=f"italic {COLOR_YELLOW}")
        return txt

    badge_str, color = hypothesis_badge_spec(hyp.status)
    txt = Text()
    txt.append(f"Hypothesis {hyp.id} ", style=f"bold {COLOR_BLUE}")
    if hyp.is_unknown_placeholder:
        txt.append("[Unknown Cause Placeholder] ", style=COLOR_YELLOW)
    txt.append(badge_str + "\n", style=f"bold {color}")
    txt.append(f"Description: {hyp.description}\n", style=COLOR_FG)
    txt.append("Approximate Weight: ", style=COLOR_GRAY)
    txt.append(f"{hyp.weight:.3f} ", style=f"bold {COLOR_FG}")
    txt.append(f"{ascii_bar(hyp.weight, 1.0, width=20)}\n", style=COLOR_BLUE)
    txt.append(f"Note: {WEIGHT_DISCLAIMER_NOTE}\n\n", style=f"italic {COLOR_YELLOW}")

    txt.append("Suspected Files: ", style=f"bold {COLOR_GRAY}")
    txt.append((", ".join(hyp.suspected_files) if hyp.suspected_files else "—") + "\n", style=COLOR_FG)
    txt.append("Suspected Functions: ", style=f"bold {COLOR_GRAY}")
    txt.append((", ".join(hyp.suspected_functions) if hyp.suspected_functions else "—") + "\n", style=COLOR_FG)
    txt.append("Supporting Observations:\n", style=f"bold {COLOR_GREEN}")
    if hyp.supporting_observations:
        for obs in hyp.supporting_observations:
            txt.append(f"  + {obs}\n", style=COLOR_FG)
    else:
        txt.append("  (none)\n", style=COLOR_GRAY)

    txt.append("Contradicting Observations:\n", style=f"bold {COLOR_RED}")
    if hyp.contradicting_observations:
        for obs in hyp.contradicting_observations:
            txt.append(f"  - {obs}\n", style=COLOR_FG)
    else:
        txt.append("  (none)\n", style=COLOR_GRAY)

    txt.append("Evidence Refs: ", style=f"bold {COLOR_GRAY}")
    txt.append(", ".join(hyp.evidence_refs) if hyp.evidence_refs else "—", style=COLOR_BLUE)
    return txt


def render_experiment_detail(exp: ExperimentPlan | None) -> RenderableType:
    """Render full experiment selection math, predictions, and outcome details."""
    if exp is None:
        return Text("No diagnostic experiments planned yet.", style=COLOR_GRAY)

    badge_str, color = experiment_badge_spec(exp.status)
    txt = Text()
    txt.append(f"Experiment {exp.id}: {exp.title} ", style=f"bold {COLOR_BLUE}")
    txt.append(badge_str + "\n", style=f"bold {color}")
    txt.append(f"What is tested: {exp.what_is_tested}\n", style=COLOR_FG)
    txt.append(
        f"Distinguishes: {', '.join(exp.distinguishes_hypotheses) if exp.distinguishes_hypotheses else '—'}\n",
        style=COLOR_FG,
    )
    eig_str = f"{exp.expected_information_gain:.4f} bits" if exp.expected_information_gain is not None else "—"
    score_str = f"{exp.selection_score:.4f}" if exp.selection_score is not None else "—"
    cur_ent = f"{exp.current_entropy:.4f}" if exp.current_entropy is not None else "—"
    rem_ent = f"{exp.expected_remaining_entropy:.4f}" if exp.expected_remaining_entropy is not None else "—"
    txt.append(
        f"Selection Math: H(W)={cur_ent} -> E[H(W|O)]={rem_ent} │ EIG={eig_str} │ "
        f"Cost={exp.estimated_cost:.2f} │ Score(EIG/Cost)={score_str}\n",
        style=COLOR_BLUE,
    )
    txt.append(f"Tool: {exp.tool_name.value}({json.dumps(exp.tool_arguments)})\n", style=COLOR_GRAY)
    txt.append(
        f"Observable Check: {exp.observable_check.kind.value} ({exp.observable_assertion})\n",
        style=COLOR_GRAY,
    )

    if exp.predictions:
        txt.append("Predictions:\n", style=f"bold {COLOR_GRAY}")
        for hid, pred in exp.predictions.items():
            txt.append(
                f"  • {hid}: P(match)={pred.pass_likelihood:.2f} — {pred.expected_observation}\n",
                style=COLOR_FG,
            )

    txt.append(f"Actual Outcome: {exp.actual_outcome or '—'}\n", style=f"bold {COLOR_FG}")
    txt.append(f"Evidence Ref: {exp.evidence_ref or '—'}", style=COLOR_BLUE)
    return txt


def render_evidence_raw_detail(
    evidence: EvidenceRecord | None,
    tool_result: ToolResult | None,
    raw_artifact: RawEvidenceArtifact | None,
) -> RenderableType:
    """Render untruncated raw execution evidence from artifact_loader or in-memory ToolResult."""
    if evidence is None and tool_result is None and raw_artifact is None:
        return Text("No execution evidence recorded yet.", style=COLOR_GRAY)

    txt = Text()
    if evidence is not None:
        txt.append(f"Evidence ID: {evidence.evidence_id} ", style=f"bold {COLOR_BLUE}")
        txt.append(f"(Stage: {evidence.stage.value}, Exit: {evidence.exit_status})\n", style=COLOR_GRAY)
        txt.append(f"Summary: {evidence.summary}\n", style=COLOR_FG)
        txt.append(f"Observed Outcome: {evidence.observed_outcome}\n", style=COLOR_FG)
        txt.append(f"Artifact Ref: {evidence.artifact_ref} │ Invocation: {evidence.invocation_id}\n", style=COLOR_GRAY)
        if evidence.hypothesis_impacts:
            txt.append("Hypothesis Impacts: ", style=COLOR_GRAY)
            for hid, rel in evidence.hypothesis_impacts.items():
                b_str, b_col = relation_badge_spec(rel)
                txt.append(f"{hid} ", style=f"bold {COLOR_FG}")
                txt.append(f"{b_str}  ", style=f"bold {b_col}")
            txt.append("\n")

    if raw_artifact is not None:
        txt.append("\n[Raw Artifact Loaded from Disk]\n", style=f"bold {COLOR_GREEN}")
        txt.append(f"Tool: {raw_artifact.tool_name.value}\n", style=COLOR_FG)
        txt.append(f"Arguments: {json.dumps(raw_artifact.validated_arguments, indent=2)}\n", style=COLOR_GRAY)
        if raw_artifact.affected_files:
            txt.append(f"Affected Files: {', '.join(raw_artifact.affected_files)}\n", style=COLOR_FG)
        txt.append("\n── RAW STDOUT ──\n", style=f"bold {COLOR_BLUE}")
        txt.append((raw_artifact.raw_stdout or "(empty)") + "\n", style=COLOR_FG)
        txt.append("\n── RAW STDERR ──\n", style=f"bold {COLOR_RED}")
        txt.append((raw_artifact.raw_stderr or "(empty)") + "\n", style=COLOR_FG)
        if raw_artifact.git_diff_after:
            txt.append("\n── GIT DIFF AFTER ──\n", style=f"bold {COLOR_YELLOW}")
            txt.append(raw_artifact.git_diff_after + "\n", style=COLOR_FG)
    elif tool_result is not None:
        txt.append(f"\nTool: {tool_result.tool_name.value} ({tool_result.duration_seconds:.2f}s)\n", style=COLOR_FG)
        txt.append(f"Arguments: {json.dumps(tool_result.validated_arguments, indent=2)}\n", style=COLOR_GRAY)
        txt.append("\n── STDOUT ──\n", style=f"bold {COLOR_BLUE}")
        txt.append((tool_result.stdout or "(empty)") + "\n", style=COLOR_FG)
        txt.append("\n── STDERR ──\n", style=f"bold {COLOR_RED}")
        txt.append((tool_result.stderr or "(empty)") + "\n", style=COLOR_FG)

    return txt


def render_patch_diff(patch_text: str) -> RenderableType:
    """Render syntax-highlighted Git unified diff."""
    if not patch_text.strip():
        return Text("No source patch has been applied in this investigation.", style=COLOR_GRAY)
    return Syntax(
        patch_text,
        "diff",
        theme="monokai",
        line_numbers=True,
        word_wrap=False,
        background_color="#090d13",
    )


def render_benchmark_charts(summaries: list[BenchmarkSuiteSummary]) -> RenderableType:
    """Render terminal-compatible Rich horizontal bar charts (█/░) across strategies."""
    if not summaries:
        return Text("No benchmark summaries loaded.", style=COLOR_GRAY)

    combined = Text()
    for suite in summaries:
        header = Text()
        run_tag = (
            "[SCRIPTED SMOKE RUN — Deterministic Infrastructure Check]"
            if suite.is_scripted_smoke_benchmark
            else "[LIVE MODEL EMPIRICAL BENCHMARK]"
        )
        tag_color = COLOR_YELLOW if suite.is_scripted_smoke_benchmark else COLOR_GREEN
        header.append(f"Benchmark {suite.benchmark_id} ", style=f"bold {COLOR_BLUE}")
        header.append(run_tag + "\n", style=f"bold {tag_color}")
        header.append(
            f"Split: {suite.split.value} │ Repeats: {suite.repeats} │ "
            f"Provider: {suite.provider_kind.value} ({suite.model_name})\n",
            style=COLOR_GRAY,
        )
        header.append(f"Disclaimer: {suite.engineering_split_disclaimer}\n\n", style=f"italic {COLOR_GRAY}")

        metrics_list = suite.strategy_metrics
        max_exps = max(
            (m.mean_experiments or 0.0 for m in metrics_list),
            default=1.0,
        )
        max_exps = max(1.0, max_exps)
        max_edits = max(
            (m.mean_source_code_edits or 0.0 for m in metrics_list),
            default=1.0,
        )
        max_edits = max(1.0, max_edits)

        # 1. Verified Repair Rate
        header.append("1. Verified Repair Rate\n", style=f"bold {COLOR_FG}")
        for m in metrics_list:
            rate = m.verified_repair_rate.rate or 0.0
            mode_note = " [scripted]" if m.is_scripted_provider else " [live]"
            label = f"  {m.strategy.value:<13}{mode_note:<12} "
            header.append(label, style=COLOR_FG)
            header.append(ascii_bar(rate, 1.0, width=24) + " ", style=COLOR_GREEN)
            header.append(
                f"{rate * 100:5.1f}% ({m.verified_repair_rate.numerator}/{m.verified_repair_rate.denominator})\n",
                style=f"bold {COLOR_FG}",
            )

        # 2. Root-Cause Localization
        header.append("\n2. Root-Cause Localization\n", style=f"bold {COLOR_FG}")
        for m in metrics_list:
            rate = m.root_cause_localization_rate.rate or 0.0
            mode_note = " [scripted]" if m.is_scripted_provider else " [live]"
            label = f"  {m.strategy.value:<13}{mode_note:<12} "
            header.append(label, style=COLOR_FG)
            header.append(ascii_bar(rate, 1.0, width=24) + " ", style=COLOR_BLUE)
            header.append(
                f"{rate * 100:5.1f}% ({m.root_cause_localization_rate.numerator}/{m.root_cause_localization_rate.denominator})\n",
                style=f"bold {COLOR_FG}",
            )

        # 3. Mean Experiments
        header.append("\n3. Mean Experiments\n", style=f"bold {COLOR_FG}")
        for m in metrics_list:
            val = m.mean_experiments if m.mean_experiments is not None else 0.0
            val_str = f"{m.mean_experiments:.2f}" if m.mean_experiments is not None else "N/A"
            mode_note = " [scripted]" if m.is_scripted_provider else " [live]"
            label = f"  {m.strategy.value:<13}{mode_note:<12} "
            header.append(label, style=COLOR_FG)
            header.append(ascii_bar(val, max_exps, width=24) + " ", style=COLOR_YELLOW)
            header.append(f"{val_str}\n", style=f"bold {COLOR_FG}")

        # 4. Mean Source Edits
        header.append("\n4. Mean Source Edits\n", style=f"bold {COLOR_FG}")
        for m in metrics_list:
            val = m.mean_source_code_edits if m.mean_source_code_edits is not None else 0.0
            val_str = f"{m.mean_source_code_edits:.2f}" if m.mean_source_code_edits is not None else "N/A"
            mode_note = " [scripted]" if m.is_scripted_provider else " [live]"
            label = f"  {m.strategy.value:<13}{mode_note:<12} "
            header.append(label, style=COLOR_FG)
            header.append(ascii_bar(val, max_edits, width=24) + " ", style=COLOR_BLUE)
            header.append(f"{val_str}\n\n", style=f"bold {COLOR_FG}")

        combined.append_text(header)

    return combined
