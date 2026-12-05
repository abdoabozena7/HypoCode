"""Interactive Textual Terminal User Interface for HypoCode."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any, Callable

from rich.text import Text
from textual import events
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.timer import Timer
from textual.widgets import (
    Button,
    Checkbox,
    DataTable,
    Input,
    RichLog,
    Select,
    Static,
    TabbedContent,
    TabPane,
    TextArea,
    Tree,
)
from textual.worker import Worker

from hypocode.config import HypoCodeConfig, find_repo_root
from hypocode.contracts import (
    BenchmarkSuiteSummary,
    CaseManifest,
    EvidenceRecord,
    EventCallback,
    InvestigationEvent,
    InvestigationReport,
    ProviderKind,
    RawEvidenceArtifact,
    RunControl,
    StrategyName,
    ToolResult,
)
from hypocode.tui.state import TuiInvestigationState, TuiRunRequest
from hypocode.tui.widgets import (
    COLOR_BLUE,
    COLOR_FG,
    COLOR_GREEN,
    COLOR_RED,
    COLOR_YELLOW,
    REPLAY_BANNER_TEXT,
    SCRIPTED_BANNER_TEXT,
    WEIGHT_DISCLAIMER_NOTE,
    ControlFooterBar,
    LaunchConfigPanel,
    StatusHeaderBar,
    ascii_bar,
    badge_text,
    experiment_badge_spec,
    hypothesis_badge_spec,
    populate_investigation_tree,
    render_benchmark_charts,
    render_bug_summary,
    render_evidence_raw_detail,
    render_experiment_detail,
    render_hypothesis_detail,
    render_patch_diff,
    render_selected_node_details,
)


def _sanitize_filename(raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", raw.strip())
    return cleaned.strip("_") or "hypocode_run"


class HypoCodeApp(App[None]):
    """Scientific debugging TUI supporting live non-blocking execution and event-sourced replay."""

    TITLE = "HypoCode — Scientific Debugging Agent"
    CSS_PATH = "theme.tcss"
    NARROW_BREAKPOINT_COLS = 100

    BINDINGS = [
        Binding("ctrl+r", "start_run", "Start", show=True, priority=True),
        Binding("p", "pause_run", "Pause", show=True),
        Binding("n", "step_run", "Step", show=True),
        Binding("c", "resume_run", "Resume", show=True),
        Binding("ctrl+x", "cancel_run", "Cancel", show=True, priority=True),
        Binding("ctrl+s", "export_artifacts", "Export Patch/Report", show=True, priority=True),
        Binding("ctrl+o", "toggle_setup", "Toggle Setup", show=True, priority=True),
        Binding("q", "quit", "Quit", show=True),
    ]

    def __init__(
        self,
        config: HypoCodeConfig | None = None,
        available_cases: list[CaseManifest] | None = None,
        initial_case_id: str | None = None,
        initial_project_dir: Path | None = None,
        initial_strategy: StrategyName = StrategyName.HYPOCODE,
        run_launcher: Callable[[TuiRunRequest, RunControl, EventCallback], InvestigationReport] | None = None,
        replay_events: list[InvestigationEvent] | None = None,
        replay_report: InvestigationReport | None = None,
        benchmark_summaries: list[BenchmarkSuiteSummary] | None = None,
        artifact_loader: Callable[[str, str], RawEvidenceArtifact | None] | None = None,
    ) -> None:
        super().__init__()
        self.config = config or HypoCodeConfig.load()
        self.available_cases: list[CaseManifest] = list(available_cases or [])
        self._cases_by_id: dict[str, CaseManifest] = {c.case_id: c for c in self.available_cases}
        self.initial_case_id = initial_case_id
        self.initial_project_dir = initial_project_dir
        self.initial_strategy = initial_strategy
        self._run_launcher = run_launcher
        self._replay_events: list[InvestigationEvent] = list(replay_events) if replay_events is not None else []
        self._has_initial_replay = replay_events is not None or replay_report is not None
        self._replay_report = replay_report
        self.benchmark_summaries: list[BenchmarkSuiteSummary] = list(benchmark_summaries or [])
        self.artifact_loader = artifact_loader

        self.state = TuiInvestigationState(
            is_replay=self._has_initial_replay,
            is_scripted=(self.config.provider_kind == ProviderKind.SCRIPTED),
            provider_kind=self.config.provider_kind,
            model_name=self.config.model_name,
            strategy=initial_strategy,
        )
        self.run_control: RunControl | None = None
        self._active_worker: Worker[InvestigationReport | None] | None = None
        self._latest_report: InvestigationReport | None = replay_report
        self.last_exported_paths: tuple[Path, Path] | None = None
        self.is_narrow_layout: bool = False

        self._replay_cursor: int = 0
        self._replay_timer: Timer | None = None
        self._clock_timer: Timer | None = None
        self._live_monotonic_start: float | None = None
        self._pause_monotonic_start: float | None = None
        self._paused_total_seconds: float = 0.0

        self._selected_tree_target: dict[str, Any] | None = None
        self._selected_hypothesis_id: str | None = None
        self._selected_experiment_id: str | None = None
        self._selected_evidence_key: str | None = None

        self._updating_inputs_guard: bool = False
        self._rebuilding_tree_guard: bool = False
        self._rebuilding_tables_guard: bool = False
        self._shutting_down: bool = False

    def compose(self) -> ComposeResult:
        default_export_dir = str(self.config.artifacts_dir / "exports")

        with Vertical(id="workspace-root"):
            yield StatusHeaderBar(id="status-header-bar")
            yield Static(REPLAY_BANNER_TEXT, id="replay-banner", classes="mode-banner")
            yield Static(SCRIPTED_BANNER_TEXT, id="scripted-banner", classes="mode-banner")

            yield LaunchConfigPanel(
                available_cases=self.available_cases,
                initial_provider=self.config.provider_kind,
                initial_model=self.config.model_name,
                initial_strategy=self.initial_strategy,
                id="launch-config-panel",
            )

            with TabbedContent(initial="tab-investigation", id="main-tabs"):
                with TabPane("Investigation", id="tab-investigation"):
                    with Container(id="investigation-split"):
                        with Vertical(id="investigation-left"):
                            yield Static("Bug Report Summary", classes="section-heading")
                            yield Static("", id="bug-summary-pane")
                            yield Static("Scientific Investigation Tree", classes="section-heading")
                            yield Tree(
                                "Bug: Awaiting Bug Report",
                                data={"kind": "bug_root"},
                                id="investigation-tree",
                            )
                        with Vertical(id="investigation-right"):
                            yield Static(
                                "Live Executed Commands & Streamed Output",
                                classes="section-heading",
                            )
                            yield RichLog(
                                id="live-terminal-log",
                                wrap=True,
                                highlight=False,
                                markup=False,
                                auto_scroll=True,
                            )
                            yield Static("Selected Evidence / Node Details", classes="section-heading")
                            with VerticalScroll(id="selected-evidence-scroll"):
                                yield Static("", id="selected-evidence-pane")

                with TabPane("Terminal", id="tab-terminal"):
                    with Vertical(id="terminal-tab-container"):
                        yield Static(
                            "Full Executed Command Stream & Exit Statuses",
                            id="terminal-summary-heading",
                            classes="section-heading",
                        )
                        yield RichLog(
                            id="full-terminal-log",
                            wrap=True,
                            highlight=False,
                            markup=False,
                            auto_scroll=True,
                        )

                with TabPane("Hypotheses", id="tab-hypotheses"):
                    with Vertical(classes="tab-split-container"):
                        yield Static(
                            f"Note: {WEIGHT_DISCLAIMER_NOTE}",
                            id="hypotheses-disclaimer",
                            classes="disclaimer-note",
                        )
                        yield DataTable(id="hypotheses-table", cursor_type="row")
                        with VerticalScroll(classes="detail-scroll"):
                            yield Static("", id="hypothesis-detail-pane")

                with TabPane("Experiments", id="tab-experiments"):
                    with Vertical(classes="tab-split-container"):
                        yield Static(
                            "Diagnostic Experiments (Information Gain & Selection Score)",
                            classes="section-heading",
                        )
                        yield DataTable(id="experiments-table", cursor_type="row")
                        with VerticalScroll(classes="detail-scroll"):
                            yield Static("", id="experiment-detail-pane")

                with TabPane("Evidence", id="tab-evidence"):
                    with Vertical(classes="tab-split-container"):
                        yield Static(
                            "Execution Evidence & Raw Untruncated Artifacts",
                            classes="section-heading",
                        )
                        yield DataTable(id="evidence-table", cursor_type="row")
                        with VerticalScroll(classes="detail-scroll"):
                            yield Static("", id="evidence-raw-pane")

                with TabPane("Patch", id="tab-patch"):
                    with Vertical(id="patch-tab-container"):
                        with Horizontal(id="patch-toolbar"):
                            yield Input(
                                value=default_export_dir,
                                placeholder="Export directory path...",
                                id="export-dir-input",
                                compact=True,
                            )
                            yield Button(
                                "Export Patch & Report (^S)",
                                id="btn-export-patch",
                                variant="primary",
                            )
                            yield Static("", id="export-status-label")
                        with VerticalScroll(id="patch-diff-scroll"):
                            yield Static("", id="patch-diff-view")

                with TabPane("Benchmarks", id="tab-benchmarks"):
                    with Vertical(classes="tab-split-container"):
                        yield Static(
                            "Strategy Benchmark Comparison & Empirical Charts",
                            classes="section-heading",
                        )
                        yield DataTable(id="benchmarks-table", cursor_type="row")
                        with VerticalScroll(classes="detail-scroll"):
                            yield Static("", id="benchmarks-charts-pane")

            yield ControlFooterBar(id="control-footer-bar")

    def on_mount(self) -> None:
        self._init_data_tables()
        self._apply_responsive_layout(self.size.width)

        if self.initial_case_id and self.initial_case_id in self._cases_by_id:
            case_select = self.query_one("#case-select", Select)
            case_select.value = self.initial_case_id
            self._apply_case_manifest(self._cases_by_id[self.initial_case_id])
        elif self.initial_project_dir is not None:
            self._updating_inputs_guard = True
            try:
                self.query_one("#project-dir-input", Input).value = str(self.initial_project_dir)
                self.state.project_label = str(self.initial_project_dir)
            finally:
                self._updating_inputs_guard = False

        if self._has_initial_replay:
            self.query_one("#launch-config-panel", LaunchConfigPanel).add_class("collapsed")
            self.load_replay(self._replay_events, self._replay_report)
        else:
            self._refresh_all_views()

        self._refresh_benchmarks_view()
        self._clock_timer = self.set_interval(0.2, self._tick_elapsed_clock)
        self.query_one("#investigation-tree", Tree).focus()

    def on_unmount(self) -> None:
        self._shutting_down = True
        if self._replay_timer is not None:
            self._replay_timer.stop()
        if self._clock_timer is not None:
            self._clock_timer.stop()
        if self.run_control is not None:
            self.run_control.cancel()

    def on_resize(self, event: events.Resize) -> None:
        self._apply_responsive_layout(event.size.width)

    def _apply_responsive_layout(self, width: int) -> None:
        narrow = width < self.NARROW_BREAKPOINT_COLS
        self.is_narrow_layout = narrow
        root = self.query_one("#workspace-root", Vertical)
        if narrow:
            root.add_class("narrow-layout")
            self.add_class("narrow-layout")
        else:
            root.remove_class("narrow-layout")
            self.remove_class("narrow-layout")

    def _init_data_tables(self) -> None:
        hyp_table = self.query_one("#hypotheses-table", DataTable)
        hyp_table.add_columns(
            "ID",
            "Status",
            "Approx. Weight",
            "Suspected Files",
            "Suspected Functions",
            "Evidence Refs",
        )

        exp_table = self.query_one("#experiments-table", DataTable)
        exp_table.add_columns(
            "ID",
            "Title",
            "Distinguishes",
            "EIG (bits)",
            "Est. Cost",
            "Score (EIG/Cost)",
            "Status",
            "Actual Outcome",
            "Evidence Ref",
        )

        ev_table = self.query_one("#evidence-table", DataTable)
        ev_table.add_columns(
            "ID",
            "Stage / Tool",
            "Experiment",
            "Exit",
            "Summary",
            "Artifact Ref",
        )

        bench_table = self.query_one("#benchmarks-table", DataTable)
        bench_table.add_columns(
            "Benchmark",
            "Mode",
            "Split",
            "Strategy",
            "Model",
            "Verified Repair",
            "Root-Cause Loc.",
            "Inconclusive",
            "Mean Exps",
            "Mean Edits",
            "Mean Tools",
        )

    def _resolve_case_project_dir(self, case: CaseManifest) -> Path:
        repo_root = find_repo_root()
        for candidate in (
            repo_root / case.repo_relpath,
            self.config.datasets_dir / case.repo_relpath,
        ):
            if candidate.exists():
                return candidate.resolve()
        return Path(case.repo_relpath)

    def _apply_case_manifest(self, case: CaseManifest) -> None:
        self._updating_inputs_guard = True
        try:
            resolved_dir = self._resolve_case_project_dir(case)
            self.query_one("#project-dir-input", Input).value = str(resolved_dir)
            self.query_one("#bug-report-input", TextArea).load_text(case.bug_report)
            self.query_one("#repro-command-input", Input).value = case.reproduction_command
            self.query_one("#visible-test-input", Input).value = case.visible_test_command

            if not self.state.is_running and not self.state.is_replay:
                self.state.case_id = case.case_id
                self.state.project_label = f"{case.case_id} ({case.repo_relpath})"
                self.state.bug_report = case.bug_report
                self.state.reproduction_command = case.reproduction_command
                self.state.visible_test_command = case.visible_test_command
                self._refresh_header_and_banners()
                self.query_one("#bug-summary-pane", Static).update(render_bug_summary(self.state))
                self._rebuild_investigation_tree()
        finally:
            self._updating_inputs_guard = False

    def on_select_changed(self, event: Select.Changed) -> None:
        if self._updating_inputs_guard:
            return
        select_id = event.select.id
        val = event.value
        if not isinstance(val, str):
            return

        if select_id == "case-select":
            if val in self._cases_by_id and not self.state.is_running and not self.state.is_replay:
                self._apply_case_manifest(self._cases_by_id[val])
            elif (
                val == LaunchConfigPanel.CUSTOM_CASE_VALUE
                and not self.state.is_running
                and not self.state.is_replay
            ):
                self.state.case_id = None
                proj_val = self.query_one("#project-dir-input", Input).value.strip()
                self.state.project_label = proj_val or "Custom Project"
                self._refresh_header_and_banners()

        elif select_id == "provider-select":
            try:
                pk = ProviderKind(val)
            except ValueError:
                return
            model_input = self.query_one("#model-name-input", Input)
            cur_model = model_input.value.strip()
            if pk == ProviderKind.SCRIPTED and not cur_model:
                model_input.value = "scripted-deterministic"
            elif pk == ProviderKind.OLLAMA and cur_model in ("", "scripted-deterministic", "auto"):
                from hypocode.providers import discover_ollama_models

                found = discover_ollama_models(self.config.ollama_base_url, timeout_seconds=1.0)
                model_input.value = found[0] if found else "gemma4:e4b"
            elif pk == ProviderKind.OPENAI_COMPATIBLE and cur_model in ("", "scripted-deterministic", "auto"):
                model_input.value = "gpt-4.1"
            elif pk == ProviderKind.AUTO and cur_model in ("", "scripted-deterministic"):
                from hypocode.providers import resolve_auto_provider_spec

                _, auto_model = resolve_auto_provider_spec(self.config, probe_timeout_seconds=1.0)
                model_input.value = auto_model
            if not self.state.is_running and not self.state.is_replay:
                self.state.provider_kind = pk
                self.state.is_scripted = pk == ProviderKind.SCRIPTED
                self.state.model_name = model_input.value.strip() or self.state.model_name
                self._refresh_header_and_banners()

        elif select_id == "strategy-select":
            try:
                strat = StrategyName(val)
            except ValueError:
                return
            if not self.state.is_running and not self.state.is_replay:
                self.state.strategy = strat
                self._refresh_header_and_banners()

    def on_checkbox_changed(self, event: Checkbox.Changed) -> None:
        if self._updating_inputs_guard:
            return
        if event.checkbox.id == "pause-between-checkbox":
            if self.run_control is not None and self.state.is_running:
                self.run_control.set_pause_between_actions(event.value)
                self.state.is_paused = self.run_control.is_paused
                self._refresh_header_and_banners()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        btn_id = event.button.id
        if btn_id == "btn-start":
            self.action_start_run()
        elif btn_id == "btn-pause":
            self.action_pause_run()
        elif btn_id == "btn-step":
            self.action_step_run()
        elif btn_id == "btn-resume":
            self.action_resume_run()
        elif btn_id == "btn-cancel":
            self.action_cancel_run()
        elif btn_id in ("btn-export", "btn-export-patch"):
            self.action_export_artifacts()
        elif btn_id == "btn-toggle-setup":
            self.action_toggle_setup()
        elif btn_id == "btn-quit":
            self.exit()

    def on_tree_node_selected(self, event: Tree.NodeSelected[dict[str, Any]]) -> None:
        if self._rebuilding_tree_guard:
            return
        if isinstance(event.node.data, dict):
            self._selected_tree_target = dict(event.node.data)
            self._refresh_selected_inspector()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        self._handle_table_selection(event.data_table.id, event.row_key.value)

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        if self._rebuilding_tables_guard or event.row_key is None:
            return
        self._handle_table_selection(event.data_table.id, event.row_key.value)

    def _handle_table_selection(self, table_id: str | None, key_val: str | None) -> None:
        if not key_val:
            return
        if table_id == "hypotheses-table":
            self._selected_hypothesis_id = key_val
            hyp = self.state.hypotheses.get(key_val)
            self.query_one("#hypothesis-detail-pane", Static).update(render_hypothesis_detail(hyp))
        elif table_id == "experiments-table":
            self._selected_experiment_id = key_val
            exp = self.state.experiments.get(key_val)
            self.query_one("#experiment-detail-pane", Static).update(render_experiment_detail(exp))
        elif table_id == "evidence-table":
            self._selected_evidence_key = key_val
            self._refresh_evidence_detail_pane()

    def build_run_request(self) -> TuiRunRequest:
        """Build a validated TuiRunRequest from current configuration widgets."""
        case_val = self.query_one("#case-select", Select).value
        case_id = (
            case_val
            if isinstance(case_val, str) and case_val in self._cases_by_id
            else None
        )
        proj_str = self.query_one("#project-dir-input", Input).value.strip()
        project_dir = Path(proj_str) if proj_str else None
        bug_report = self.query_one("#bug-report-input", TextArea).text.strip()
        repro_cmd = self.query_one("#repro-command-input", Input).value.strip()
        vis_cmd = self.query_one("#visible-test-input", Input).value.strip()

        prov_val = self.query_one("#provider-select", Select).value
        provider_kind = (
            ProviderKind(prov_val)
            if isinstance(prov_val, str)
            else self.config.provider_kind
        )
        model_str = self.query_one("#model-name-input", Input).value.strip()
        if not model_str:
            model_str = (
                "scripted-deterministic"
                if provider_kind == ProviderKind.SCRIPTED
                else self.config.model_name
            )
        strat_val = self.query_one("#strategy-select", Select).value
        strategy = (
            StrategyName(strat_val)
            if isinstance(strat_val, str)
            else self.initial_strategy
        )
        pause_between = self.query_one("#pause-between-checkbox", Checkbox).value

        return TuiRunRequest(
            case_id=case_id,
            project_dir=project_dir,
            bug_report=bug_report,
            reproduction_command=repro_cmd,
            visible_test_command=vis_cmd,
            provider_kind=provider_kind,
            model_name=model_str,
            strategy=strategy,
            pause_between_actions=pause_between,
        )

    # ── Actions & RunControl Integration ──

    def action_toggle_setup(self) -> None:
        panel = self.query_one("#launch-config-panel", LaunchConfigPanel)
        if panel.has_class("collapsed"):
            panel.remove_class("collapsed")
        else:
            panel.add_class("collapsed")

    def action_start_run(self) -> None:
        if self._active_worker is not None and self._active_worker.is_running:
            self.notify("An investigation is already running.", severity="warning")
            return

        if self._run_launcher is None:
            if self._replay_events:
                self.play_replay()
                return
            self.notify("No run_launcher configured for live execution.", severity="warning")
            return

        request = self.build_run_request()
        if not request.bug_report or not request.reproduction_command:
            self.notify(
                "Please provide both a bug report and a reproduction command before starting.",
                severity="warning",
            )
            return

        if self._replay_timer is not None:
            self._replay_timer.stop()
            self._replay_timer = None

        self.run_control = RunControl(pause_between_actions=request.pause_between_actions)
        self._latest_report = None
        self._selected_tree_target = None
        self._selected_hypothesis_id = None
        self._selected_experiment_id = None
        self._selected_evidence_key = None

        self._live_monotonic_start = time.monotonic()
        self._pause_monotonic_start = (
            self._live_monotonic_start if request.pause_between_actions else None
        )
        self._paused_total_seconds = 0.0

        self.state.reset_for_request(request, is_replay=False)
        self._clear_terminal_widgets()
        self._refresh_all_views()
        self.query_one("#investigation-tree", Tree).focus()

        control = self.run_control
        launcher = self._run_launcher

        def _worker_entry() -> InvestigationReport | None:
            def _on_event(ev: InvestigationEvent) -> None:
                if self._shutting_down:
                    return
                try:
                    self.call_from_thread(self._handle_live_event, ev)
                except RuntimeError:
                    pass

            try:
                report = launcher(request, control, _on_event)
            except Exception as exc:
                if not self._shutting_down:
                    try:
                        self.call_from_thread(self._handle_worker_error, str(exc))
                    except RuntimeError:
                        pass
                return None

            if not self._shutting_down:
                try:
                    self.call_from_thread(self._handle_run_completed, report)
                except RuntimeError:
                    pass
            return report

        self._active_worker = self.run_worker(
            _worker_entry,
            name="hypocode-investigation",
            thread=True,
            exclusive=True,
        )

    def action_pause_run(self) -> None:
        if self.state.is_replay:
            if self._replay_timer is not None:
                self._replay_timer.stop()
                self._replay_timer = None
            self.state.is_paused = True
            self._refresh_header_and_banners()
            return

        if self.run_control is not None and self.state.is_running:
            self.run_control.set_pause_between_actions(True)
            self.run_control.pause()
            if self._pause_monotonic_start is None:
                self._pause_monotonic_start = time.monotonic()
            self.state.is_paused = True
            self._sync_pause_checkbox(True)
            self._refresh_header_and_banners()

    def action_step_run(self) -> None:
        if self.state.is_replay and self._replay_events:
            self.step_replay()
            return

        if self.run_control is not None and self.state.is_running:
            if not self.run_control.pause_between_actions:
                self.run_control.set_pause_between_actions(True)
                self._sync_pause_checkbox(True)
            if self._pause_monotonic_start is not None:
                self._paused_total_seconds += time.monotonic() - self._pause_monotonic_start
                self._pause_monotonic_start = time.monotonic()
            self.run_control.step_once()
            self._refresh_header_and_banners()

    def action_resume_run(self) -> None:
        if self.state.is_replay and self._replay_events:
            self.state.is_paused = False
            if self._replay_cursor >= len(self._replay_events):
                self._replay_cursor = 0
                self.state.clear_for_replay()
                self._clear_terminal_widgets()
            self._start_replay_timer()
            self._refresh_header_and_banners()
            return

        if self.run_control is not None and self.state.is_running:
            if self._pause_monotonic_start is not None:
                self._paused_total_seconds += time.monotonic() - self._pause_monotonic_start
                self._pause_monotonic_start = None
            self.run_control.resume()
            self.state.is_paused = False
            self._sync_pause_checkbox(False)
            self._refresh_header_and_banners()

    def action_cancel_run(self) -> None:
        if self.state.is_replay:
            if self._replay_timer is not None:
                self._replay_timer.stop()
                self._replay_timer = None
            self.state.is_paused = False
            self._refresh_header_and_banners()
            return

        if self.run_control is not None:
            self.run_control.cancel()
            self.state.is_paused = False
            self._refresh_header_and_banners()

    def action_export_artifacts(self) -> None:
        self.export_artifacts()

    def export_artifacts(self, target_dir: Path | str | None = None) -> tuple[Path, Path]:
        """Write final unified Git patch (.patch) and InvestigationReport (.json) to disk."""
        if target_dir is not None:
            out_dir = Path(target_dir)
        else:
            raw_dir = self.query_one("#export-dir-input", Input).value.strip()
            out_dir = Path(raw_dir) if raw_dir else (self.config.artifacts_dir / "exports")

        out_dir.mkdir(parents=True, exist_ok=True)
        stem = _sanitize_filename(self.state.run_id or self.state.case_id or "hypocode_run")
        patch_path = out_dir / f"{stem}.patch"
        report_path = out_dir / f"{stem}_report.json"

        patch_content = self.state.current_patch
        if patch_content and not patch_content.endswith("\n"):
            patch_content += "\n"
        patch_path.write_text(patch_content, encoding="utf-8")

        report_obj = self._latest_report if self._latest_report is not None else self.state.to_report()
        if self.state.current_patch and not report_obj.final_patch:
            report_obj = report_obj.model_copy(update={"final_patch": self.state.current_patch})
        report_path.write_text(report_obj.model_dump_json(indent=2), encoding="utf-8")

        self.last_exported_paths = (patch_path, report_path)
        status_lbl = self.query_one("#export-status-label", Static)
        status_lbl.update(f"[✓ COMPLETED] Exported {patch_path.name} & {report_path.name}")
        self.notify(f"Exported patch & report to {out_dir}")
        return patch_path, report_path

    # ── Replay Mode API ──

    def load_replay(
        self,
        events_list: list[InvestigationEvent],
        report: InvestigationReport | None = None,
        *,
        step_by_step: bool = False,
    ) -> None:
        """Load recorded InvestigationEvents into Replay Mode."""
        if self._replay_timer is not None:
            self._replay_timer.stop()
            self._replay_timer = None

        self._replay_events = list(events_list)
        self._replay_report = report
        self._latest_report = report
        self.state.clear_for_replay()
        self._clear_terminal_widgets()

        if step_by_step:
            self._replay_cursor = 0
            self.state.is_paused = True
            self._refresh_all_views()
            return

        for ev in self._replay_events:
            new_lines = self.state.apply_event(ev)
            self._append_lines_to_terminal_widgets(new_lines)
        self._replay_cursor = len(self._replay_events)

        if report is not None:
            new_lines = self.state.apply_report(report)
            self._append_lines_to_terminal_widgets(new_lines)

        self.state.is_replay = True
        self.state.is_running = False
        self._refresh_all_views()

    def reset_replay(self) -> None:
        """Rewind Replay Mode to event 0 for interactive stepping or playback."""
        if self._replay_timer is not None:
            self._replay_timer.stop()
            self._replay_timer = None
        self._replay_cursor = 0
        self.state.clear_for_replay()
        self.state.is_paused = True
        self._clear_terminal_widgets()
        self._refresh_all_views()

    def step_replay(self) -> bool:
        """Advance Replay Mode by exactly one recorded InvestigationEvent."""
        if not self._replay_events:
            return False
        if self._replay_timer is not None:
            self._replay_timer.stop()
            self._replay_timer = None

        if self._replay_cursor >= len(self._replay_events):
            self._replay_cursor = 0
            self.state.clear_for_replay()
            self._clear_terminal_widgets()

        ev = self._replay_events[self._replay_cursor]
        self._replay_cursor += 1
        new_lines = self.state.apply_event(ev)
        self.state.is_replay = True
        self.state.is_running = False
        self._append_lines_to_terminal_widgets(new_lines)

        if self._replay_cursor >= len(self._replay_events) and self._replay_report is not None:
            extra_lines = self.state.apply_report(self._replay_report)
            self.state.is_replay = True
            self._append_lines_to_terminal_widgets(extra_lines)

        self._refresh_all_views()
        return self._replay_cursor < len(self._replay_events)

    def play_replay(self, interval_seconds: float = 0.05) -> None:
        """Play recorded InvestigationEvents sequentially from start on the UI timer."""
        if not self._replay_events:
            return
        self.reset_replay()
        self.state.is_paused = False
        self._start_replay_timer(interval_seconds)
        self._refresh_header_and_banners()

    def _start_replay_timer(self, interval_seconds: float = 0.05) -> None:
        if self._replay_timer is not None:
            self._replay_timer.stop()

        def _on_replay_tick() -> None:
            if self.state.is_paused or self._replay_cursor >= len(self._replay_events):
                if self._replay_timer is not None:
                    self._replay_timer.stop()
                    self._replay_timer = None
                return
            ev = self._replay_events[self._replay_cursor]
            self._replay_cursor += 1
            new_lines = self.state.apply_event(ev)
            self.state.is_replay = True
            self.state.is_running = False
            self._append_lines_to_terminal_widgets(new_lines)
            if self._replay_cursor >= len(self._replay_events):
                if self._replay_report is not None:
                    extra = self.state.apply_report(self._replay_report)
                    self.state.is_replay = True
                    self._append_lines_to_terminal_widgets(extra)
                if self._replay_timer is not None:
                    self._replay_timer.stop()
                    self._replay_timer = None
            self._refresh_all_views()

        self._replay_timer = self.set_interval(interval_seconds, _on_replay_tick)

    def set_benchmarks(self, summaries: list[BenchmarkSuiteSummary]) -> None:
        """Update benchmark comparison summaries and re-render table and charts."""
        self.benchmark_summaries = list(summaries)
        self._refresh_benchmarks_view()

    # ── Live Worker Callbacks & Refresh Pipeline ──

    def _sync_pause_checkbox(self, checked: bool) -> None:
        self._updating_inputs_guard = True
        try:
            self.query_one("#pause-between-checkbox", Checkbox).value = checked
        finally:
            self._updating_inputs_guard = False

    def _tick_elapsed_clock(self) -> None:
        if (
            self.state.is_running
            and not self.state.is_replay
            and self._live_monotonic_start is not None
        ):
            now = time.monotonic()
            paused_now = (
                (now - self._pause_monotonic_start)
                if self._pause_monotonic_start is not None
                else 0.0
            )
            active = max(0.0, now - self._live_monotonic_start - self._paused_total_seconds - paused_now)
            self.state.elapsed_seconds = max(self.state.elapsed_seconds, active)
            if self.run_control is not None:
                self.state.is_paused = self.run_control.is_paused
            self._refresh_header_and_banners()

    def _handle_live_event(self, event: InvestigationEvent) -> None:
        new_lines = self.state.apply_event(event)
        if self.run_control is not None:
            self.state.is_paused = self.run_control.is_paused
        self._append_lines_to_terminal_widgets(new_lines)
        self._refresh_all_views()

    def _handle_run_completed(self, report: InvestigationReport) -> None:
        self._latest_report = report
        new_lines = self.state.apply_report(report)
        self.state.is_running = False
        self.state.is_paused = False
        self._append_lines_to_terminal_widgets(new_lines)
        self._refresh_all_views()

    def _handle_worker_error(self, error_text: str) -> None:
        self.state.is_running = False
        self.state.is_paused = False
        self.state.error_message = error_text
        self._refresh_all_views()
        self.notify(f"Investigation error: {error_text}", severity="error")

    def _clear_terminal_widgets(self) -> None:
        self.query_one("#live-terminal-log", RichLog).clear()
        self.query_one("#full-terminal-log", RichLog).clear()

    def _style_terminal_line(self, line: str) -> Text:
        if line.startswith("$ "):
            return Text(line, style=f"bold {COLOR_BLUE}")
        if line.startswith("[stderr]"):
            return Text(line, style=COLOR_RED)
        if line.startswith("[exit_status=0"):
            return Text(line, style=f"bold {COLOR_GREEN}")
        if line.startswith("[exit_status="):
            return Text(line, style=f"bold {COLOR_RED}")
        return Text(line, style=COLOR_FG)

    def _append_lines_to_terminal_widgets(self, lines: list[str]) -> None:
        if not lines:
            return
        live_log = self.query_one("#live-terminal-log", RichLog)
        full_log = self.query_one("#full-terminal-log", RichLog)
        for line in lines:
            styled = self._style_terminal_line(line)
            live_log.write(styled)
            full_log.write(styled)

    def _load_raw_artifact(self, artifact_ref: str | None) -> RawEvidenceArtifact | None:
        if not artifact_ref or self.artifact_loader is None:
            return None
        try:
            return self.artifact_loader(self.state.run_id, artifact_ref)
        except Exception:
            return None

    def _refresh_header_and_banners(self) -> None:
        self.query_one("#status-header-bar", StatusHeaderBar).update_from_state(self.state)

        replay_banner = self.query_one("#replay-banner", Static)
        if self.state.is_replay:
            total = len(self._replay_events)
            suffix = f"  (Event {self._replay_cursor}/{total})" if total > 0 else ""
            replay_banner.update(f"{REPLAY_BANNER_TEXT}{suffix}")
            replay_banner.add_class("visible")
        else:
            replay_banner.remove_class("visible")

        scripted_banner = self.query_one("#scripted-banner", Static)
        if self.state.is_scripted:
            scripted_banner.update(SCRIPTED_BANNER_TEXT)
            scripted_banner.add_class("visible")
        else:
            scripted_banner.remove_class("visible")

        self.query_one("#control-footer-bar", ControlFooterBar).update_progress(
            self.state,
            self.config.budget,
        )

    def _rebuild_investigation_tree(self) -> None:
        tree = self.query_one("#investigation-tree", Tree)
        self._rebuilding_tree_guard = True
        try:
            populate_investigation_tree(tree, self.state)
        finally:
            self._rebuilding_tree_guard = False

    def _refresh_selected_inspector(self) -> None:
        target = self._selected_tree_target
        raw_art: RawEvidenceArtifact | None = None
        if target is not None:
            kind = target.get("kind")
            if kind == "evidence":
                ev = self.state.evidence_records.get(str(target.get("id", "")))
                if ev is not None:
                    raw_art = self._load_raw_artifact(ev.artifact_ref)
            elif kind == "experiment":
                exp = self.state.experiments.get(str(target.get("id", "")))
                if exp is not None:
                    ev_obj: EvidenceRecord | None = None
                    if exp.evidence_ref and exp.evidence_ref in self.state.evidence_records:
                        ev_obj = self.state.evidence_records[exp.evidence_ref]
                    else:
                        for cand in self.state.evidence_records.values():
                            if cand.experiment_id == exp.id:
                                ev_obj = cand
                                break
                    if ev_obj is not None:
                        raw_art = self._load_raw_artifact(ev_obj.artifact_ref)
        elif self.state.evidence_records:
            latest_ev = list(self.state.evidence_records.values())[-1]
            raw_art = self._load_raw_artifact(latest_ev.artifact_ref)

        pane = self.query_one("#selected-evidence-pane", Static)
        pane.update(render_selected_node_details(target, self.state, raw_art))

    def _refresh_hypotheses_view(self) -> None:
        table = self.query_one("#hypotheses-table", DataTable)
        sorted_hyps = sorted(
            self.state.hypotheses.values(),
            key=lambda h: (h.is_unknown_placeholder, -h.weight, h.initial_rank, h.id),
        )
        self._rebuilding_tables_guard = True
        try:
            table.clear(columns=False)
            for hyp in sorted_hyps:
                b_lbl, b_col = hypothesis_badge_spec(hyp.status)
                weight_cell = Text(
                    f"{hyp.weight:.3f} {ascii_bar(hyp.weight, 1.0, width=10)}",
                    style=COLOR_BLUE,
                )
                table.add_row(
                    hyp.id,
                    badge_text(b_lbl, b_col),
                    weight_cell,
                    ", ".join(hyp.suspected_files) or "—",
                    ", ".join(hyp.suspected_functions) or "—",
                    ", ".join(hyp.evidence_refs) or "—",
                    key=hyp.id,
                )
        finally:
            self._rebuilding_tables_guard = False

        chosen_id = self._selected_hypothesis_id
        if not chosen_id or chosen_id not in self.state.hypotheses:
            chosen_id = (
                self.state.supported_hypothesis_id
                if self.state.supported_hypothesis_id in self.state.hypotheses
                else (sorted_hyps[0].id if sorted_hyps else None)
            )
            self._selected_hypothesis_id = chosen_id

        chosen_hyp = self.state.hypotheses.get(chosen_id) if chosen_id else None
        self.query_one("#hypothesis-detail-pane", Static).update(render_hypothesis_detail(chosen_hyp))

    def _refresh_experiments_view(self) -> None:
        table = self.query_one("#experiments-table", DataTable)
        sorted_exps = sorted(
            self.state.experiments.values(),
            key=lambda e: (
                -(e.selection_score if e.selection_score is not None else -1.0),
                -(e.expected_information_gain if e.expected_information_gain is not None else -1.0),
                e.estimated_cost,
                e.id,
            ),
        )
        self._rebuilding_tables_guard = True
        try:
            table.clear(columns=False)
            for exp in sorted_exps:
                b_lbl, b_col = experiment_badge_spec(exp.status)
                eig_str = (
                    f"{exp.expected_information_gain:.3f}"
                    if exp.expected_information_gain is not None
                    else "—"
                )
                score_str = (
                    f"{exp.selection_score:.3f}"
                    if exp.selection_score is not None
                    else "—"
                )
                table.add_row(
                    exp.id,
                    exp.title,
                    ", ".join(exp.distinguishes_hypotheses) or "—",
                    eig_str,
                    f"{exp.estimated_cost:.2f}",
                    score_str,
                    badge_text(b_lbl, b_col),
                    exp.actual_outcome or "—",
                    exp.evidence_ref or "—",
                    key=exp.id,
                )
        finally:
            self._rebuilding_tables_guard = False

        chosen_id = self._selected_experiment_id
        if not chosen_id or chosen_id not in self.state.experiments:
            chosen_id = (
                self.state.selected_experiment_id
                if self.state.selected_experiment_id in self.state.experiments
                else (sorted_exps[0].id if sorted_exps else None)
            )
            self._selected_experiment_id = chosen_id

        chosen_exp = self.state.experiments.get(chosen_id) if chosen_id else None
        self.query_one("#experiment-detail-pane", Static).update(render_experiment_detail(chosen_exp))

    def _refresh_evidence_view(self) -> None:
        table = self.query_one("#evidence-table", DataTable)
        covered_invocations: set[str] = set()
        available_keys: list[str] = []

        self._rebuilding_tables_guard = True
        try:
            table.clear(columns=False)
            for ev in self.state.evidence_records.values():
                covered_invocations.add(ev.invocation_id)
                row_key = f"ev:{ev.evidence_id}"
                available_keys.append(row_key)
                exit_style = COLOR_GREEN if ev.exit_status == 0 else COLOR_RED
                table.add_row(
                    ev.evidence_id,
                    ev.stage.value,
                    ev.experiment_id or "—",
                    Text(str(ev.exit_status), style=f"bold {exit_style}"),
                    ev.summary,
                    ev.artifact_ref,
                    key=row_key,
                )

            for tr in self.state.tool_results.values():
                if tr.invocation_id in covered_invocations:
                    continue
                row_key = f"tr:{tr.invocation_id}"
                available_keys.append(row_key)
                exit_style = COLOR_GREEN if tr.exit_status == 0 else COLOR_RED
                summary = (tr.stdout.strip().splitlines()[0] if tr.stdout.strip() else tr.tool_name.value)[:70]
                table.add_row(
                    tr.invocation_id,
                    tr.tool_name.value,
                    "—",
                    Text(str(tr.exit_status), style=f"bold {exit_style}"),
                    summary,
                    tr.evidence_artifact_ref,
                    key=row_key,
                )
        finally:
            self._rebuilding_tables_guard = False

        if not self._selected_evidence_key or self._selected_evidence_key not in available_keys:
            self._selected_evidence_key = available_keys[-1] if available_keys else None
        self._refresh_evidence_detail_pane()

    def _refresh_evidence_detail_pane(self) -> None:
        key = self._selected_evidence_key
        ev: EvidenceRecord | None = None
        tr: ToolResult | None = None
        art_ref: str | None = None

        if key and key.startswith("ev:"):
            ev_id = key[3:]
            ev = self.state.evidence_records.get(ev_id)
            if ev is not None:
                tr = self.state.tool_results.get(ev.invocation_id)
                art_ref = ev.artifact_ref
        elif key and key.startswith("tr:"):
            inv_id = key[3:]
            tr = self.state.tool_results.get(inv_id)
            if tr is not None:
                art_ref = tr.evidence_artifact_ref

        raw_art = self._load_raw_artifact(art_ref)
        self.query_one("#evidence-raw-pane", Static).update(
            render_evidence_raw_detail(ev, tr, raw_art)
        )

    def _refresh_patch_view(self) -> None:
        self.query_one("#patch-diff-view", Static).update(render_patch_diff(self.state.current_patch))

    def _refresh_benchmarks_view(self) -> None:
        table = self.query_one("#benchmarks-table", DataTable)
        self._rebuilding_tables_guard = True
        try:
            table.clear(columns=False)
            for suite in self.benchmark_summaries:
                for m in suite.strategy_metrics:
                    is_scripted_row = suite.is_scripted_smoke_benchmark or m.is_scripted_provider
                    mode_cell = (
                        Text("[SCRIPTED SMOKE]", style=f"bold {COLOR_YELLOW}")
                        if is_scripted_row
                        else Text("[LIVE MODEL]", style=f"bold {COLOR_GREEN}")
                    )
                    vr_rate = (
                        f"{m.verified_repair_rate.rate * 100:.1f}% "
                        f"({m.verified_repair_rate.numerator}/{m.verified_repair_rate.denominator})"
                        if m.verified_repair_rate.rate is not None
                        else f"N/A ({m.verified_repair_rate.numerator}/{m.verified_repair_rate.denominator})"
                    )
                    loc_rate = (
                        f"{m.root_cause_localization_rate.rate * 100:.1f}% "
                        f"({m.root_cause_localization_rate.numerator}/{m.root_cause_localization_rate.denominator})"
                        if m.root_cause_localization_rate.rate is not None
                        else f"N/A ({m.root_cause_localization_rate.numerator}/{m.root_cause_localization_rate.denominator})"
                    )
                    inc_rate = (
                        f"{m.inconclusive_rate.rate * 100:.1f}%"
                        if m.inconclusive_rate.rate is not None
                        else "N/A"
                    )
                    row_key = f"{suite.benchmark_id}:{m.strategy.value}:{m.model_name}"
                    table.add_row(
                        suite.benchmark_id,
                        mode_cell,
                        suite.split.value,
                        m.strategy.value,
                        m.model_name,
                        vr_rate,
                        loc_rate,
                        inc_rate,
                        f"{m.mean_experiments:.2f}" if m.mean_experiments is not None else "—",
                        f"{m.mean_source_code_edits:.2f}" if m.mean_source_code_edits is not None else "—",
                        f"{m.mean_tool_calls:.2f}" if m.mean_tool_calls is not None else "—",
                        key=row_key,
                    )
        finally:
            self._rebuilding_tables_guard = False

        self.query_one("#benchmarks-charts-pane", Static).update(
            render_benchmark_charts(self.benchmark_summaries)
        )

    def _refresh_all_views(self) -> None:
        self._refresh_header_and_banners()
        self.query_one("#bug-summary-pane", Static).update(render_bug_summary(self.state))
        self.query_one("#terminal-summary-heading", Static).update(
            f"Full Executed Command Stream & Exit Statuses "
            f"(Commands/Tool Calls: {max(self.state.tool_call_count, len(self.state.tool_results))} │ "
            f"Lines: {len(self.state.terminal_lines)})"
        )
        self._rebuild_investigation_tree()
        self._refresh_selected_inspector()
        self._refresh_hypotheses_view()
        self._refresh_experiments_view()
        self._refresh_evidence_view()
        self._refresh_patch_view()
