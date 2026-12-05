"""Deterministic unit tests for the 11-state InvestigationController, evidence checks, and RunControl."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import pytest

from hypocode.contracts import (
    EventType,
    FinalStatus,
    InvestigationBudget,
    ObservableCheck,
    ObservableCheckKind,
    OutputChunkCallback,
    RawEvidenceArtifact,
    RunControl,
    StrategyName,
    ToolName,
    ToolResult,
    VerificationSummary,
    WorkflowPhase,
)
from hypocode.engine.controller import InvestigationController
from hypocode.engine.events import load_events_jsonl
from hypocode.engine.evidence import evaluate_observable_check
from hypocode.providers import ScriptedProvider


class FakeWorkspaceExecutor:
    """Self-contained in-memory ToolExecutorProtocol double for deterministic engine tests."""

    def __init__(
        self,
        workspace_path: Path,
        artifacts_dir: Path,
        initial_files: dict[str, str],
        *,
        repro_passes_initially: bool = False,
        expected_fix_substring: str = "price - discount",
        visible_suite_requires_substring: str | None = None,
    ) -> None:
        self._workspace_path = workspace_path
        self._artifacts_dir = artifacts_dir
        self._baseline_files = dict(initial_files)
        self.files = dict(initial_files)
        self.probes: dict[str, str] = {}
        self.probes_cleaned_count = 0
        self.reset_count = 0
        self.invocations: list[tuple[ToolName, dict[str, Any]]] = []
        self._artifacts: dict[str, RawEvidenceArtifact] = {}
        self._repro_passes_initially = repro_passes_initially
        self._expected_fix_substring = expected_fix_substring
        self._visible_suite_requires_substring = visible_suite_requires_substring

    @property
    def workspace_path(self) -> Path:
        return self._workspace_path

    @property
    def artifacts_dir(self) -> Path:
        return self._artifacts_dir

    def execute(
        self,
        tool_name: ToolName | str,
        arguments: dict[str, Any] | None = None,
        on_output_chunk: OutputChunkCallback | None = None,
    ) -> ToolResult:
        tname = tool_name if isinstance(tool_name, ToolName) else ToolName(str(tool_name))
        args = dict(arguments or {})
        self.invocations.append((tname, args))
        inv_id = f"inv-{len(self.invocations):04d}"
        art_ref = f"art-{len(self.invocations):04d}.json"

        exit_status = 0
        stdout = ""
        stderr = ""
        affected: list[str] = []
        error_info: str | None = None

        if tname == ToolName.LIST_FILES:
            stdout = "\n".join(sorted(self.files.keys()))
        elif tname == ToolName.READ_FILE:
            fp = str(args.get("file_path", ""))
            if fp in self.files:
                stdout = self.files[fp]
            else:
                exit_status = 1
                error_info = f"File not found: {fp}"
        elif tname == ToolName.SEARCH_CODE:
            pat = str(args.get("pattern", ""))
            matches = [
                f"{p}:{idx + 1}:{line}"
                for p, text in sorted(self.files.items())
                for idx, line in enumerate(text.splitlines())
                if pat in line
            ]
            stdout = "\n".join(matches)
            exit_status = 0 if matches else 1
        elif tname == ToolName.CREATE_PROBE:
            pname = str(args.get("probe_name", "probe")).removesuffix(".py")
            self.probes[pname] = str(args.get("python_code", ""))
            stdout = f"Created .hypocode_probes/{pname}.py"
        elif tname == ToolName.RUN_PROBE:
            pname = str(args.get("probe_name", "probe")).removesuffix(".py")
            code = self.probes.get(pname, "")
            if "EXIT_1" in code:
                exit_status = 1
                stdout = "PROBE_MISS"
            elif "PROBE_MATCH" in code:
                exit_status = 0
                stdout = "PROBE_MATCH"
            else:
                exit_status = 0
                stdout = "PROBE_OK"
            if on_output_chunk is not None:
                on_output_chunk(stdout)
        elif tname == ToolName.APPLY_PATCH:
            fp = str(args.get("file_path", ""))
            old_txt = str(args.get("old_text", ""))
            new_txt = str(args.get("new_text", ""))
            if fp not in self.files:
                exit_status = 1
                error_info = f"File not found: {fp}"
            elif not old_txt or old_txt not in self.files[fp]:
                exit_status = 1
                error_info = f"old_text not found in {fp}"
            else:
                updated = self.files[fp].replace(old_txt, new_txt, 1)
                if updated == self.files[fp]:
                    exit_status = 1
                    error_info = "No disk mutation produced by apply_patch"
                else:
                    self.files[fp] = updated
                    affected = [fp]
                    stdout = f"Patched {fp}"
        elif tname == ToolName.INSPECT_GIT_DIFF:
            stdout = self.snapshot_diff()
        elif tname == ToolName.RESET_WORKSPACE:
            self.reset_count += 1
            self.files = dict(self._baseline_files)
            if args.get("clean_probes", True):
                self.probes.clear()
            stdout = "Workspace reset to baseline."
        elif tname in (ToolName.RUN_COMMAND, ToolName.RUN_TESTS):
            argv = args.get("argv") or []
            cmd_str = " ".join(str(x) for x in argv) if isinstance(argv, list) else str(argv)
            app_code = self.files.get("billing.py", "")
            if self._repro_passes_initially:
                exit_status = 0
                stdout = "1 passed in 0.01s"
            elif "visible_full" in cmd_str and self._visible_suite_requires_substring:
                if (
                    self._expected_fix_substring in app_code
                    and self._visible_suite_requires_substring in app_code
                ):
                    exit_status = 0
                    stdout = "2 passed in 0.02s"
                else:
                    exit_status = 1
                    stdout = "1 failed, 1 passed in 0.02s"
            elif self._expected_fix_substring in app_code:
                exit_status = 0
                stdout = "1 passed in 0.01s"
            else:
                exit_status = 1
                stdout = (
                    'File "billing.py", line 2, in apply_discount\n'
                    "AssertionError: assert 120 == 80"
                )
            if on_output_chunk is not None:
                on_output_chunk(stdout)

        artifact = RawEvidenceArtifact(
            artifact_id=art_ref,
            invocation_id=inv_id,
            tool_name=tname,
            validated_arguments=args,
            exit_status=exit_status,
            raw_stdout=stdout,
            raw_stderr=stderr,
            duration_seconds=0.01,
            affected_files=affected,
            error_info=error_info,
        )
        self._artifacts[art_ref] = artifact
        return ToolResult(
            invocation_id=inv_id,
            tool_name=tname,
            validated_arguments=args,
            exit_status=exit_status,
            stdout=stdout,
            stderr=stderr,
            duration_seconds=0.01,
            affected_files=affected,
            error_info=error_info,
            evidence_artifact_ref=art_ref,
        )

    def get_artifact(self, artifact_ref: str) -> RawEvidenceArtifact:
        return self._artifacts[artifact_ref]

    def cleanup_probes(self) -> list[str]:
        self.probes_cleaned_count += 1
        removed = sorted(self.probes.keys())
        self.probes.clear()
        return removed

    def snapshot_diff(self) -> str:
        diffs: list[str] = []
        for fp, current in sorted(self.files.items()):
            orig = self._baseline_files.get(fp, "")
            if current != orig:
                diffs.append(
                    f"diff --git a/{fp} b/{fp}\n--- a/{fp}\n+++ b/{fp}\n"
                    f"@@ -1 +1 @@\n-{orig.strip()}\n+{current.strip()}\n"
                )
        return "".join(diffs)


def test_evaluate_observable_check_all_kinds_and_crash_handling() -> None:
    base = ToolResult(
        invocation_id="i1",
        tool_name=ToolName.RUN_PROBE,
        exit_status=0,
        stdout="Result: ALPHA_42 ok",
        stderr="warn: deprecated",
        duration_seconds=0.01,
        evidence_artifact_ref="a1",
    )
    assert evaluate_observable_check(ObservableCheck(kind=ObservableCheckKind.EXIT_ZERO), base) == (
        True,
        "matched_assertion",
    )
    assert evaluate_observable_check(
        ObservableCheck(kind=ObservableCheckKind.EXIT_NONZERO), base
    ) == (False, "mismatched_assertion")
    assert evaluate_observable_check(
        ObservableCheck(kind=ObservableCheckKind.STDOUT_CONTAINS, value="alpha_42", case_sensitive=False),
        base,
    ) == (True, "matched_assertion")
    assert evaluate_observable_check(
        ObservableCheck(kind=ObservableCheckKind.STDOUT_NOT_CONTAINS, value="FATAL"),
        base,
    ) == (True, "matched_assertion")
    assert evaluate_observable_check(
        ObservableCheck(kind=ObservableCheckKind.STDERR_CONTAINS, value="deprecated"),
        base,
    ) == (True, "matched_assertion")
    assert evaluate_observable_check(
        ObservableCheck(kind=ObservableCheckKind.STDOUT_REGEX, value=r"ALPHA_\d+"),
        base,
    ) == (True, "matched_assertion")

    # Timeout exit_status == 124 must be inconclusive.
    timed_out = base.model_copy(update={"exit_status": 124})
    assert evaluate_observable_check(
        ObservableCheck(kind=ObservableCheckKind.EXIT_NONZERO), timed_out
    ) == (None, "inconclusive_execution_error")

    # Precondition crash must be inconclusive.
    crashed = base.model_copy(update={"exit_status": 1, "error_info": "File not found: foo.py"})
    assert evaluate_observable_check(
        ObservableCheck(kind=ObservableCheckKind.STDOUT_NOT_CONTAINS, value="x"), crashed
    ) == (None, "inconclusive_execution_error")

    # Probe script authoring error (NameError/ImportError/SyntaxError on stderr with empty stdout)
    # must be inconclusive rather than falsely supporting/contradicting stdout assertions!
    broken_probe = base.model_copy(
        update={
            "exit_status": 1,
            "stdout": "",
            "stderr": "Traceback (most recent call last):\nNameError: name 'CacheBackend' is not defined\n",
            "error_info": None,
        }
    )
    assert evaluate_observable_check(
        ObservableCheck(kind=ObservableCheckKind.STDOUT_CONTAINS, value="variant"),
        broken_probe,
    ) == (None, "inconclusive_execution_error")
    assert evaluate_observable_check(
        ObservableCheck(kind=ObservableCheckKind.STDOUT_NOT_CONTAINS, value="variant"),
        broken_probe,
    ) == (None, "inconclusive_execution_error")


def test_unreproducible_bug_exits_immediately_without_model_calls(tmp_path: Path) -> None:
    executor = FakeWorkspaceExecutor(
        tmp_path / "ws",
        tmp_path / "raw",
        {"billing.py": "def apply_discount(price, discount):\n    return price - discount\n"},
        repro_passes_initially=True,
    )
    provider = ScriptedProvider()
    controller = InvestigationController(
        strategy=StrategyName.HYPOCODE,
        selection_mode="information_gain",
        tool_executor=executor,
        provider=provider,
        bug_report="Discount broken",
        reproduction_command="pytest tests/test_billing.py",
        run_artifacts_dir=tmp_path / "run_unrepro",
    )
    report = controller.run()
    assert report.final_status == FinalStatus.UNREPRODUCIBLE
    assert report.metrics.model_calls == 0
    assert report.hypotheses == []
    assert (tmp_path / "run_unrepro" / "report.json").is_file()


def test_fsm_transitions_probe_cleanup_temp_restore_and_replay_events(tmp_path: Path) -> None:
    executor = FakeWorkspaceExecutor(
        tmp_path / "ws",
        tmp_path / "raw",
        {
            "billing.py": "def apply_discount(price, discount):\n    return price + discount\n",
            "tests/test_billing.py": "def test_disc(): assert True\n",
        },
    )
    provider = ScriptedProvider(
        responses=[
            # 1. HYPOTHESIZE
            {
                "hypotheses": [
                    {
                        "id": "H1",
                        "description": "Addition instead of subtraction in apply_discount",
                        "suspected_files": ["billing.py"],
                        "suspected_functions": ["apply_discount"],
                    },
                    {
                        "id": "H2",
                        "description": "Tax rounding issue",
                        "suspected_files": ["billing.py"],
                        "suspected_functions": ["apply_discount"],
                    },
                ]
            },
            # 2. PLAN_EXPERIMENTS (includes probe + temp code modification flag)
            {
                "experiments": [
                    {
                        "id": "E1",
                        "title": "Probe apply_discount operator",
                        "what_is_tested": "Verify + vs - in billing.py",
                        "distinguishes_hypotheses": ["H1", "H2"],
                        "predictions": {
                            "H1": {"pass_likelihood": 0.92},
                            "H2": {"pass_likelihood": 0.08},
                        },
                        "tool_name": "run_probe",
                        "probe_code": "print('PROBE_MATCH')",
                        "temporarily_modifies_code": True,
                        "estimated_cost": 0.3,
                        "observable_check": {"kind": "stdout_contains", "value": "PROBE_MATCH"},
                    }
                ]
            },
            # 3. REPAIR (first attempt tries to tamper with test file -> rejected! second fixes billing.py)
            {
                "file_path": "tests/test_billing.py",
                "old_text": "assert True",
                "new_text": "assert 1 == 1",
                "root_cause_explanation": "Tamper test",
            },
            {
                "file_path": "billing.py",
                "old_text": "return price + discount",
                "new_text": "return price - discount",
                "root_cause_explanation": "Replaced '+' with '-' in apply_discount.",
                "suspected_files": ["billing.py"],
                "suspected_functions": ["apply_discount"],
            },
        ]
    )

    run_dir = tmp_path / "run_fsm"
    controller = InvestigationController(
        strategy=StrategyName.HYPOCODE,
        selection_mode="information_gain",
        tool_executor=executor,
        provider=provider,
        bug_report="apply_discount adds instead of subtracting",
        reproduction_command="pytest tests/test_billing.py",
        run_artifacts_dir=run_dir,
        budget=InvestigationBudget(max_repair_attempts=2),
    )
    report = controller.run()

    assert report.final_status == FinalStatus.VISIBLE_TESTS_PASSED
    assert report.supported_hypothesis_id == "H1"
    assert executor.probes == {}
    assert executor.probes_cleaned_count >= 2
    # Reset called once after temporarily_modifies_code=True experiment + once before repair attempt #2
    assert executor.reset_count >= 2
    assert "tests/test_billing.py" not in report.final_patch
    assert "price - discount" in report.final_patch

    replay_events = load_events_jsonl(run_dir / "events.jsonl", as_replay=True)
    assert len(replay_events) > 0
    assert all(ev.is_replay is True for ev in replay_events)
    phases_seen = [
        ev.payload["to_phase"]
        for ev in replay_events
        if ev.event_type == EventType.PHASE_CHANGED
    ]
    for expected_phase in (
        WorkflowPhase.REPRODUCE.value,
        WorkflowPhase.HYPOTHESIZE.value,
        WorkflowPhase.PLAN_EXPERIMENTS.value,
        WorkflowPhase.SELECT_EXPERIMENT.value,
        WorkflowPhase.EXECUTE.value,
        WorkflowPhase.UPDATE_EVIDENCE.value,
        WorkflowPhase.DECIDE.value,
        WorkflowPhase.REPAIR.value,
        WorkflowPhase.VERIFY.value,
        WorkflowPhase.REPORT.value,
    ):
        assert expected_phase in phases_seen


def test_hypothesis_revision_round_when_initial_hypotheses_contradicted(tmp_path: Path) -> None:
    executor = FakeWorkspaceExecutor(
        tmp_path / "ws",
        tmp_path / "raw",
        {"billing.py": "def apply_discount(price, discount):\n    return price + discount\n"},
    )
    provider = ScriptedProvider(
        responses=[
            # Round 0 hypotheses (both wrong!)
            {
                "hypotheses": [
                    {"id": "H1", "description": "Wrong hypothesis 1", "suspected_files": ["billing.py"]},
                    {"id": "H2", "description": "Wrong hypothesis 2", "suspected_files": ["billing.py"]},
                ]
            },
            # Round 0 experiment predicts pass (0.9), but probe exits 1 -> mismatches -> contradicts H1 & H2!
            {
                "experiments": [
                    {
                        "id": "E1",
                        "title": "Falsifying probe",
                        "what_is_tested": "Check wrong assumption",
                        "predictions": {
                            "H1": {"pass_likelihood": 0.9},
                            "H2": {"pass_likelihood": 0.9},
                        },
                        "tool_name": "run_probe",
                        "probe_code": "EXIT_1",
                        "estimated_cost": 0.4,
                        "observable_check": {"kind": "exit_zero"},
                    }
                ]
            },
            # Round 1 revised hypotheses!
            {
                "hypotheses": [
                    {
                        "id": "H3",
                        "description": "Operator inversion in apply_discount",
                        "suspected_files": ["billing.py"],
                        "suspected_functions": ["apply_discount"],
                    }
                ]
            },
            # Round 1 experiment confirms H3
            {
                "experiments": [
                    {
                        "id": "E2",
                        "title": "Confirming probe",
                        "what_is_tested": "Check + operator",
                        "predictions": {"H3": {"pass_likelihood": 0.95}},
                        "tool_name": "run_probe",
                        "probe_code": "print('PROBE_MATCH')",
                        "estimated_cost": 0.3,
                        "observable_check": {"kind": "stdout_contains", "value": "PROBE_MATCH"},
                    }
                ]
            },
            # Repair
            {
                "file_path": "billing.py",
                "old_text": "return price + discount",
                "new_text": "return price - discount",
                "root_cause_explanation": "Fixed operator in apply_discount.",
            },
        ]
    )

    verifier_calls: list[str] = []

    def independent_verifier(patch_text: str, artifacts_dir: Path) -> VerificationSummary:
        assert (artifacts_dir / "final.patch").is_file()
        verifier_calls.append(patch_text)
        return VerificationSummary(
            passed="price - discount" in patch_text,
            command="pytest hidden_tests.py",
            exit_status=0,
            is_independent=True,
        )

    controller = InvestigationController(
        strategy=StrategyName.HYPOCODE,
        selection_mode="information_gain",
        tool_executor=executor,
        provider=provider,
        bug_report="apply_discount wrong result",
        reproduction_command="pytest tests/test_billing.py",
        run_artifacts_dir=tmp_path / "run_revision",
        independent_verifier=independent_verifier,
    )
    report = controller.run()

    assert report.final_status == FinalStatus.VERIFIED_FIXED
    assert report.supported_hypothesis_id == "H3"
    assert len(verifier_calls) == 1
    by_id = {h.id: h for h in report.hypotheses}
    assert by_id["H1"].revision_round == 0
    assert by_id["H2"].revision_round == 0
    assert by_id["H3"].revision_round == 1


def test_independent_verification_failure_retries_repair_then_succeeds(tmp_path: Path) -> None:
    executor = FakeWorkspaceExecutor(
        tmp_path / "ws",
        tmp_path / "raw",
        {"billing.py": "def apply_discount(price, discount):\n    return price + discount\n"},
    )
    provider = ScriptedProvider(
        responses=[
            {"hypotheses": [{"id": "H1", "description": "Sign bug", "suspected_files": ["billing.py"]}]},
            {
                "experiments": [
                    {
                        "id": "E1",
                        "title": "Check sign",
                        "what_is_tested": "Sign",
                        "predictions": {"H1": {"pass_likelihood": 0.95}},
                        "tool_name": "run_probe",
                        "probe_code": "print('PROBE_MATCH')",
                        "observable_check": {"kind": "stdout_contains", "value": "PROBE_MATCH"},
                    }
                ]
            },
            # Attempt 1 passes visible check ("price - discount") but lacks max(0, ...) needed by hidden verifier!
            {
                "file_path": "billing.py",
                "old_text": "return price + discount",
                "new_text": "return price - discount",
            },
            # Attempt 2 satisfies both visible and hidden checks!
            {
                "file_path": "billing.py",
                "old_text": "return price + discount",
                "new_text": "return max(0, price - discount)",
            },
        ]
    )

    def strict_independent_verifier(patch_text: str, _dir: Path) -> VerificationSummary:
        ok = "max(0, price - discount)" in patch_text
        return VerificationSummary(
            passed=ok,
            command="pytest hidden_edge_cases.py",
            exit_status=0 if ok else 1,
            is_independent=True,
            regression_failures=0 if ok else 1,
        )

    controller = InvestigationController(
        strategy=StrategyName.HYPOCODE,
        selection_mode="information_gain",
        tool_executor=executor,
        provider=provider,
        bug_report="Discount negative edge case",
        reproduction_command="pytest tests/test_billing.py",
        run_artifacts_dir=tmp_path / "run_ind_retry",
        budget=InvestigationBudget(max_repair_attempts=2),
        independent_verifier=strict_independent_verifier,
    )
    report = controller.run()
    assert report.final_status == FinalStatus.VERIFIED_FIXED
    assert report.metrics.regression_failures == 1
    assert "max(0, price - discount)" in report.final_patch


def test_budget_exhaustion_produces_inconclusive(tmp_path: Path) -> None:
    executor = FakeWorkspaceExecutor(
        tmp_path / "ws",
        tmp_path / "raw",
        {"billing.py": "def apply_discount(price, discount):\n    return price + discount\n"},
    )
    provider = ScriptedProvider(
        responses=[
            {
                "hypotheses": [
                    {"id": "H1", "description": "Cause A", "suspected_files": ["billing.py"]},
                    {"id": "H2", "description": "Cause B", "suspected_files": ["billing.py"]},
                ]
            },
            {
                "experiments": [
                    {
                        "id": "E1",
                        "title": "Weak experiment",
                        "what_is_tested": "Weak signal",
                        "predictions": {
                            "H1": {"pass_likelihood": 0.70},
                            "H2": {"pass_likelihood": 0.65},
                        },
                        "tool_name": "run_probe",
                        "probe_code": "print('PROBE_MATCH')",
                        "observable_check": {"kind": "stdout_contains", "value": "PROBE_MATCH"},
                    }
                ]
            },
        ]
    )
    controller = InvestigationController(
        strategy=StrategyName.HYPOCODE,
        selection_mode="information_gain",
        tool_executor=executor,
        provider=provider,
        bug_report="Ambiguous failure",
        reproduction_command="pytest tests/test_billing.py",
        run_artifacts_dir=tmp_path / "run_budget",
        budget=InvestigationBudget(max_experiments=1),
    )
    report = controller.run()
    assert report.final_status == FinalStatus.INCONCLUSIVE
    assert report.supported_hypothesis_id is None
    assert report.final_patch == ""


def test_run_control_pause_step_resume_and_cancel(tmp_path: Path) -> None:
    executor = FakeWorkspaceExecutor(
        tmp_path / "ws",
        tmp_path / "raw",
        {"billing.py": "def apply_discount(price, discount):\n    return price + discount\n"},
    )
    provider = ScriptedProvider()
    control = RunControl(pause_between_actions=True)
    events_seen: list[EventType] = []

    controller = InvestigationController(
        strategy=StrategyName.HYPOCODE,
        selection_mode="information_gain",
        tool_executor=executor,
        provider=provider,
        bug_report="apply_discount adds instead of subtracting discount from price",
        reproduction_command="pytest tests/test_billing.py",
        run_artifacts_dir=tmp_path / "run_paused",
        run_control=control,
        on_event=lambda ev: events_seen.append(ev.event_type),
    )

    result_holder: dict[str, Any] = {}

    def _worker() -> None:
        result_holder["report"] = controller.run()

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()

    # Wait until controller pauses at first checkpoint, step once, then resume to completion.
    deadline = time.time() + 5.0
    while EventType.PAUSED not in events_seen and time.time() < deadline:
        time.sleep(0.02)
    assert EventType.PAUSED in events_seen

    control.step_once()
    time.sleep(0.08)
    control.resume()
    thread.join(timeout=5.0)
    assert not thread.is_alive()
    assert EventType.RESUMED in events_seen
    assert result_holder["report"].final_status == FinalStatus.VISIBLE_TESTS_PASSED

    # Now test immediate cancellation via RunControl.
    cancel_control = RunControl()
    cancel_control.cancel()
    cancelled_report = InvestigationController(
        strategy=StrategyName.HYPOCODE,
        selection_mode="information_gain",
        tool_executor=executor,
        provider=ScriptedProvider(),
        bug_report="Discount bug",
        reproduction_command="pytest tests/test_billing.py",
        run_artifacts_dir=tmp_path / "run_cancelled",
        run_control=cancel_control,
    ).run()
    assert cancelled_report.final_status == FinalStatus.CANCELLED


def test_provider_failure_maps_to_infrastructure_error_and_token_budget_enforced(tmp_path: Path) -> None:
    import httpx
    from hypocode.providers import OpenAICompatibleProvider, ProviderError

    executor = FakeWorkspaceExecutor(
        tmp_path / "ws",
        tmp_path / "raw",
        {"billing.py": "def apply_discount(price, discount):\n    return price + discount\n"},
    )
    failing_provider = ScriptedProvider(
        responses=[ProviderError("Upstream API 502 Bad Gateway")]
    )
    err_report = InvestigationController(
        strategy=StrategyName.HYPOCODE,
        selection_mode="information_gain",
        tool_executor=executor,
        provider=failing_provider,
        bug_report="Discount bug",
        reproduction_command="pytest tests/test_billing.py",
        run_artifacts_dir=tmp_path / "run_infra_err",
    ).run()
    assert err_report.final_status == FinalStatus.INFRASTRUCTURE_ERROR
    assert "502 Bad Gateway" in err_report.status_reason

    # Token budget exhaustion with live-style OpenAICompatibleProvider MockTransport
    def token_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '{"hypotheses": [{"id": "H1", "description": "Sign bug"}]}'
                        }
                    }
                ],
                "usage": {"prompt_tokens": 400, "completion_tokens": 200, "total_tokens": 600},
            },
        )

    tok_provider = OpenAICompatibleProvider(
        model_name="gpt-4o-mini",
        api_key="test",
        input_cost_per_1m_usd=1.0,
        output_cost_per_1m_usd=2.0,
        transport=httpx.MockTransport(token_handler),
    )
    tok_report = InvestigationController(
        strategy=StrategyName.HYPOCODE,
        selection_mode="information_gain",
        tool_executor=executor,
        provider=tok_provider,
        bug_report="Discount bug",
        reproduction_command="pytest tests/test_billing.py",
        run_artifacts_dir=tmp_path / "run_tok_budget",
        budget=InvestigationBudget(max_total_tokens=500),
    ).run()
    assert tok_report.final_status == FinalStatus.INCONCLUSIVE
    assert tok_report.is_scripted_provider is False
    assert tok_report.metrics.input_tokens == 400
    assert tok_report.metrics.output_tokens == 200
    assert tok_report.metrics.total_tokens == 600
    assert tok_report.metrics.estimated_cost_usd == pytest.approx(0.0004 + 0.0004)


def test_qa003_probe_tool_budget_boundary_and_qa007_test_dir_protection(tmp_path: Path) -> None:
    from hypocode.contracts import HypothesisStatus
    from hypocode.engine.controller import is_test_file_path

    # QA-007: Support files inside test/ or tests/ directories are protected from edits
    assert is_test_file_path("test/helper.py") is True
    assert is_test_file_path("tests/fixtures.py") is True
    assert is_test_file_path("hidden_tests/util.py") is True
    assert is_test_file_path("src/runner_service.py") is False

    # QA-003: Probe requiring 2 tool calls with only 1 call left after REPRODUCE must NOT
    # evaluate create_probe stdout as a fake probe execution!
    executor = FakeWorkspaceExecutor(
        tmp_path / "ws_qa3",
        tmp_path / "raw_qa3",
        {"billing.py": "def apply_discount(price, discount):\n    return price + discount\n"},
    )
    provider = ScriptedProvider(
        responses=[
            {"hypotheses": [{"id": "H1", "description": "Sign bug", "suspected_files": ["billing.py"]}]},
            {
                "experiments": [
                    {
                        "id": "E1",
                        "title": "Probe sign",
                        "what_is_tested": "Sign",
                        "predictions": {"H1": {"pass_likelihood": 0.95}},
                        "tool_name": "run_probe",
                        "probe_code": "print('KEY_COLLISION_CONFIRMED')",
                        "observable_check": {"kind": "stdout_contains", "value": "KEY_COLLISION_CONFIRMED"},
                    }
                ]
            },
        ]
    )
    # REPRODUCE uses list_files (1) + run_command (2); with max_tool_calls=3 only 1 call remains!
    report = InvestigationController(
        strategy=StrategyName.HYPOCODE,
        selection_mode="information_gain",
        tool_executor=executor,
        provider=provider,
        bug_report="Discount bug",
        reproduction_command="pytest tests/test_billing.py",
        run_artifacts_dir=tmp_path / "run_qa3",
        budget=InvestigationBudget(max_tool_calls=3),
    ).run()
    assert report.final_status == FinalStatus.INCONCLUSIVE
    # H1 must NOT have been falsely contradicted by create_probe stdout!
    h1 = next(h for h in report.hypotheses if h.id == "H1")
    assert h1.status != HypothesisStatus.CONTRADICTED


def test_live_provider_json_self_healing_and_focused_large_file_window(tmp_path: Path) -> None:
    import json
    import httpx
    from hypocode.providers import OllamaProvider

    call_count = 0

    def flaky_json_handler(_req: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            # First response is truncated/invalid JSON — controller must self-heal AND retain its 150 tokens!
            return httpx.Response(
                200,
                json={
                    "message": {"role": "assistant", "content": "Sure! Here is broken {json"},
                    "prompt_eval_count": 100,
                    "eval_count": 50,
                },
            )
        if call_count == 2:
            return httpx.Response(
                200,
                json={
                    "message": {
                        "role": "assistant",
                        "content": json.dumps(
                            {
                                "hypotheses": [
                                    {
                                        "id": "H1",
                                        "description": "tail_discount adds instead of subtracting",
                                        "suspected_files": ["billing.py"],
                                        "suspected_functions": ["tail_discount"],
                                    }
                                ]
                            }
                        ),
                    },
                    "prompt_eval_count": 100,
                    "eval_count": 50,
                },
            )
        if call_count == 3:
            return httpx.Response(
                200,
                json={
                    "message": {
                        "role": "assistant",
                        "content": json.dumps(
                            {
                                "experiments": [
                                    {
                                        "id": "E1",
                                        "title": "Check tail_discount",
                                        "what_is_tested": "Sign check",
                                        "predictions": {"H1": {"pass_likelihood": 0.95}},
                                        "tool_name": "run_probe",
                                        "probe_code": "print('PROBE_MATCH')",
                                        "observable_check": {
                                            "kind": "stdout_contains",
                                            "value": "PROBE_MATCH",
                                        },
                                    }
                                ]
                            }
                        ),
                    },
                    "prompt_eval_count": 100,
                    "eval_count": 50,
                },
            )
        return httpx.Response(
            200,
            json={
                "message": {
                    "role": "assistant",
                    "content": json.dumps(
                        {
                            "file_path": "billing.py",
                            "old_text": "return price + discount",
                            "new_text": "return price - discount",
                            "root_cause_explanation": "Fixed sign in tail_discount",
                        }
                    ),
                },
                "prompt_eval_count": 100,
                "eval_count": 50,
            },
        )

    padding = "\n".join(f"CONST_{i} = {i}" for i in range(900))
    large_source = f"{padding}\n\ndef tail_discount(price: int, discount: int) -> int:\n    return price + discount\n"
    executor = FakeWorkspaceExecutor(
        tmp_path / "ws_large",
        tmp_path / "raw_large",
        {"billing.py": large_source},
    )
    live_provider = OllamaProvider(
        model_name="gemma4:e4b",
        transport=httpx.MockTransport(flaky_json_handler),
    )
    ctrl = InvestigationController(
        strategy=StrategyName.HYPOCODE,
        selection_mode="information_gain",
        tool_executor=executor,
        provider=live_provider,
        bug_report="tail_discount adds discount",
        reproduction_command="pytest tests/test_billing.py",
        run_artifacts_dir=tmp_path / "run_self_heal",
    )
    snippet = ctrl._extract_focused_file_snippet(
        "billing.py",
        large_source,
        max_chars=4000,
        focus_symbols=["tail_discount"],
    )
    assert "def tail_discount" in snippet

    report = ctrl.run()
    assert report.final_status == FinalStatus.VISIBLE_TESTS_PASSED
    assert report.metrics.model_calls == 4
    # Audit Finding N1: All 4 responses (including malformed call #1) must be accounted in token totals!
    assert report.metrics.input_tokens == 400
    assert report.metrics.output_tokens == 200
    assert report.metrics.total_tokens == 600


def test_select_experiment_prompt_includes_untruncated_probe_and_prediction_details(tmp_path: Path) -> None:
    from hypocode.contracts import ExperimentPlan, ObservableCheck, ObservableCheckKind, OutcomePrediction, ToolName

    executor = FakeWorkspaceExecutor(tmp_path / "ws_b5", tmp_path / "raw_b5", {"billing.py": "x = 1\n"})
    ctrl = InvestigationController(
        strategy=StrategyName.HYPOTHESIS,
        selection_mode="llm",
        tool_executor=executor,
        provider=ScriptedProvider(),
        bug_report="Bug",
        reproduction_command="pytest",
        run_artifacts_dir=tmp_path / "run_b5",
    )
    long_probe = "\n".join([f"step_{i} = {i}" for i in range(45)] + ["print('TAIL_SENTINEL_MARKER_999')"])
    assert len(long_probe) > 400
    cand = ExperimentPlan(
        id="E1",
        title="Long probe candidate",
        what_is_tested="Full probe visibility",
        predictions={
            "H1": OutcomePrediction(pass_likelihood=0.9, expected_observation="TAIL_SENTINEL_MARKER_999"),
        },
        tool_name=ToolName.RUN_PROBE,
        probe_code=long_probe,
        estimated_cost=0.35,
        observable_check=ObservableCheck(
            kind=ObservableCheckKind.STDOUT_CONTAINS,
            value="TAIL_SENTINEL_MARKER_999",
            case_sensitive=False,
        ),
    )
    prompt_text = ctrl._build_select_experiment_prompt([cand])
    assert "TAIL_SENTINEL_MARKER_999" in prompt_text
    assert "case_sensitive=False" in prompt_text
    assert "H1:p=0.90 (TAIL_SENTINEL_MARKER_999)" in prompt_text




