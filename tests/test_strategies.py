"""Deterministic unit tests for Strategies A (conventional), B (hypothesis), and C (hypocode)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from hypocode.contracts import (
    DatasetSourceType,
    DatasetSplit,
    FinalStatus,
    InvestigationBudget,
    OutputChunkCallback,
    RawEvidenceArtifact,
    StrategyName,
    ToolName,
    ToolResult,
    VerificationSummary,
)
from hypocode.providers import ScriptedProvider
from hypocode.strategies import execute_strategy_run


class StrategyTestExecutor:
    """Self-contained ToolExecutorProtocol test double executing Python assertions in-memory."""

    def __init__(self, root: Path, initial_files: dict[str, str]) -> None:
        self._workspace_path = root / "workspace"
        self._artifacts_dir = root / "raw_artifacts"
        self._baseline = dict(initial_files)
        self.files = dict(initial_files)
        self.probes: dict[str, str] = {}
        self._seq = 0
        self._artifacts: dict[str, RawEvidenceArtifact] = {}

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
        self._seq += 1
        inv_id = f"inv-{self._seq:04d}"
        art_ref = f"art-{self._seq:04d}.json"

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
            hits = [
                f"{fp}:{i + 1}:{ln}"
                for fp, content in sorted(self.files.items())
                for i, ln in enumerate(content.splitlines())
                if pat in ln
            ]
            stdout = "\n".join(hits)
            exit_status = 0 if hits else 1
        elif tname == ToolName.CREATE_PROBE:
            pname = str(args.get("probe_name", "probe")).removesuffix(".py")
            self.probes[pname] = str(args.get("python_code", ""))
            stdout = f"Probe {pname} created."
        elif tname == ToolName.RUN_PROBE:
            pname = str(args.get("probe_name", "probe")).removesuffix(".py")
            code = self.probes.get(pname, "")
            # Evaluate probe needle check against current in-memory workspace files.
            if "PROBE_MATCH" in code:
                pricing_src = self.files.get("pricing.py", "")
                matched = "price + discount" in pricing_src or "apply_discount" in pricing_src
                stdout = "PROBE_MATCH" if matched else "PROBE_MISS"
                exit_status = 0 if matched else 1
            else:
                stdout = "PROBE_OK"
                exit_status = 0
            if on_output_chunk is not None:
                on_output_chunk(stdout)
        elif tname == ToolName.APPLY_PATCH:
            fp = str(args.get("file_path", ""))
            old_text = str(args.get("old_text", ""))
            new_text = str(args.get("new_text", ""))
            if fp not in self.files:
                exit_status = 1
                error_info = f"File not found: {fp}"
            elif not old_text or old_text not in self.files[fp]:
                exit_status = 1
                error_info = f"old_text not matched in {fp}"
            else:
                self.files[fp] = self.files[fp].replace(old_text, new_text, 1)
                affected = [fp]
                stdout = f"Updated {fp}"
        elif tname == ToolName.INSPECT_GIT_DIFF:
            stdout = self.snapshot_diff()
        elif tname == ToolName.RESET_WORKSPACE:
            self.files = dict(self._baseline)
            if args.get("clean_probes", True):
                self.probes.clear()
            stdout = "Reset complete."
        elif tname in (ToolName.RUN_COMMAND, ToolName.RUN_TESTS):
            namespace: dict[str, Any] = {}
            try:
                exec(self.files["pricing.py"], namespace)
                fn = namespace["apply_discount"]
                actual = fn(100, 20)
                if actual == 80:
                    exit_status = 0
                    stdout = "1 passed in 0.01s"
                else:
                    exit_status = 1
                    stdout = (
                        'File "pricing.py", line 2, in apply_discount\n'
                        f"AssertionError: assert {actual} == 80"
                    )
            except Exception as exc:
                exit_status = 1
                stderr = f"{type(exc).__name__}: {exc}"
            if on_output_chunk is not None:
                on_output_chunk(stdout or stderr)

        art = RawEvidenceArtifact(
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
        self._artifacts[art_ref] = art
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
        removed = sorted(self.probes.keys())
        self.probes.clear()
        return removed

    def snapshot_diff(self) -> str:
        chunks: list[str] = []
        for fp, content in sorted(self.files.items()):
            orig = self._baseline.get(fp, "")
            if content != orig:
                chunks.append(
                    f"diff --git a/{fp} b/{fp}\n--- a/{fp}\n+++ b/{fp}\n"
                    f"@@ -1 +1 @@\n-{orig.strip()}\n+{content.strip()}\n"
                )
        return "".join(chunks)


def _make_clean_room_verifier(initial_files: dict[str, str]):
    def _verify(patch_text: str, _artifacts_dir: Path) -> VerificationSummary:
        passed = "+    return price - discount" in patch_text or "- discount" in patch_text
        return VerificationSummary(
            passed=passed,
            command="pytest hidden/test_pricing_regression.py",
            exit_status=0 if passed else 1,
            is_independent=True,
        )

    del initial_files
    return _verify


def test_all_three_strategies_end_to_end_with_builtin_scripted_fallback(tmp_path: Path) -> None:
    initial_files = {
        "pricing.py": "def apply_discount(price, discount):\n    return price + discount\n",
        "tests/test_pricing.py": (
            "from pricing import apply_discount\n"
            "def test_discount():\n    assert apply_discount(100, 20) == 80\n"
        ),
    }

    reports = {}
    providers = {}
    for strat in (StrategyName.CONVENTIONAL, StrategyName.HYPOTHESIS, StrategyName.HYPOCODE):
        executor = StrategyTestExecutor(tmp_path / f"env_{strat.value}", initial_files)
        provider = ScriptedProvider()
        providers[strat] = provider
        report = execute_strategy_run(
            strategy=strat,
            tool_executor=executor,
            provider=provider,
            bug_report="apply_discount(100, 20) returns 120 instead of subtracting discount to return 80.",
            reproduction_command="pytest tests/test_pricing.py",
            visible_test_command="pytest -q",
            case_id="seed-logic-01",
            split=DatasetSplit.DEVELOPMENT,
            source_type=DatasetSourceType.SEEDED,
            budget=InvestigationBudget(),
            run_artifacts_dir=tmp_path / f"artifacts_{strat.value}",
            independent_verifier=_make_clean_room_verifier(initial_files),
        )
        reports[strat] = report
        assert report.final_status == FinalStatus.VERIFIED_FIXED
        assert report.is_scripted_provider is True
        assert report.metrics.input_tokens is None
        assert report.metrics.output_tokens is None
        assert (tmp_path / f"artifacts_{strat.value}" / "report.json").is_file()
        assert (tmp_path / f"artifacts_{strat.value}" / "final.patch").is_file()
        assert (tmp_path / f"artifacts_{strat.value}" / "events.jsonl").is_file()

    # Strategy A has NO structured hypotheses or candidate experiments.
    conv_report = reports[StrategyName.CONVENTIONAL]
    assert conv_report.hypotheses == []
    assert conv_report.experiments == []
    assert conv_report.supported_hypothesis_id is None

    # Strategy B calls LLM `select_experiment`; Strategy C selects algorithmically via EIG/Cost!
    hyp_tags = [c["task_tag"] for c in providers[StrategyName.HYPOTHESIS].call_history]
    hypocode_tags = [c["task_tag"] for c in providers[StrategyName.HYPOCODE].call_history]
    assert "select_experiment" in hyp_tags
    assert "select_experiment" not in hypocode_tags

    # Strategy C picked the sharp low-cost probe directly, executing fewer experiments & model calls than Strategy B!
    b_report = reports[StrategyName.HYPOTHESIS]
    c_report = reports[StrategyName.HYPOCODE]
    assert c_report.supported_hypothesis_id is not None
    assert c_report.metrics.experiments_executed <= b_report.metrics.experiments_executed
    assert c_report.metrics.model_calls < b_report.metrics.model_calls


def test_conventional_strategy_rejects_test_file_tampering_and_recovers(tmp_path: Path) -> None:
    initial_files = {
        "pricing.py": "def apply_discount(price, discount):\n    return price + discount\n",
        "tests/test_pricing.py": "def test_discount(): assert False\n",
    }
    executor = StrategyTestExecutor(tmp_path / "conv_tamper", initial_files)
    provider = ScriptedProvider(
        responses=[
            # Attempt 1: tries to edit test file -> rejected!
            {
                "action": "apply_patch",
                "file_path": "tests/test_pricing.py",
                "old_text": "assert False",
                "new_text": "assert True",
                "ready_to_verify": True,
            },
            # Attempt 2: fixes source file properly!
            {
                "action": "apply_patch",
                "file_path": "pricing.py",
                "old_text": "return price + discount",
                "new_text": "return price - discount",
                "ready_to_verify": True,
                "root_cause_explanation": "Subtracted discount instead of adding.",
            },
        ]
    )
    report = execute_strategy_run(
        strategy=StrategyName.CONVENTIONAL,
        tool_executor=executor,
        provider=provider,
        bug_report="Discount calculation inverted.",
        reproduction_command="pytest tests/test_pricing.py",
        budget=InvestigationBudget(max_repair_attempts=2),
        run_artifacts_dir=tmp_path / "conv_tamper_artifacts",
    )
    assert report.final_status == FinalStatus.VISIBLE_TESTS_PASSED
    assert "tests/test_pricing.py" not in report.final_patch
    assert "price - discount" in report.final_patch


def test_agentless_external_baseline_runner_and_skeleton_helpers(tmp_path: Path) -> None:
    from hypocode.strategies.agentless_baseline import (
        AgentlessBaselineRunner,
        extract_exact_function_block,
        extract_python_skeleton,
    )

    src_code = (
        "MAX_RATE = 0.5\n\n"
        "class Pricer:\n"
        "    def compute(self, x: int) -> int:\n"
        "        return x\n\n"
        "def apply_discount(price: int, discount: int) -> int:\n"
        "    return price + discount\n"
    )
    skel = extract_python_skeleton("pricing.py", src_code)
    assert "class Pricer:" in skel
    assert "def apply_discount(" in skel
    fn_blk = extract_exact_function_block(src_code, "apply_discount")
    assert fn_blk is not None and "return price + discount" in fn_blk

    initial_files = {
        "pricing.py": src_code,
        "tests/test_pricing.py": "def test_discount(): assert False\n",
    }
    executor = StrategyTestExecutor(tmp_path / "agentless_env", initial_files)
    provider = ScriptedProvider(
        responses=[
            {"suspicious_files": ["pricing.py"]},
            {
                "target_file": "pricing.py",
                "target_functions": ["apply_discount"],
                "root_cause_diagnosis": "Operator inverted in apply_discount",
            },
            {
                "file_path": "pricing.py",
                "target_function": "apply_discount",
                "replacement_function_code": "def apply_discount(price: int, discount: int) -> int:\n    return price - discount\n",
                "root_cause_explanation": "Replaced + with - in apply_discount.",
            },
        ]
    )
    report = AgentlessBaselineRunner(
        tool_executor=executor,
        provider=provider,
        bug_report="apply_discount(100, 20) returns 120 instead of 80",
        reproduction_command="pytest tests/test_pricing.py",
        run_artifacts_dir=tmp_path / "agentless_art",
        independent_verifier=_make_clean_room_verifier(initial_files),
    ).run()
    assert report.final_status == FinalStatus.VERIFIED_FIXED
    assert report.strategy == StrategyName.AGENTLESS
    assert "price - discount" in report.final_patch


def test_escalated_scientific_runner_fast_pass_and_triggered_escalation(tmp_path: Path) -> None:
    initial_files = {
        "pricing.py": "def apply_discount(price: int, discount: int) -> int:\n    return price + discount\n",
        "tests/test_pricing.py": "def test_discount(): assert False\n",
    }
    # Case 1: Stage 1 fast pass fails visible reproduction (bad edit) -> triggers Stage 2 HypoCode
    # scientific investigation -> Stage 3 guided repair succeeds within total budget!
    executor = StrategyTestExecutor(tmp_path / "esc_env", initial_files)
    provider = ScriptedProvider(
        responses=[
            # Stage 1 Agentless fast pass: proposes wrong edit (`price + discount * 2`) -> fails visible test!
            {"suspicious_files": ["pricing.py"]},
            {
                "target_file": "pricing.py",
                "target_functions": ["apply_discount"],
                "root_cause_diagnosis": "Guessing multiplier",
            },
            {
                "file_path": "pricing.py",
                "old_text": "return price + discount",
                "new_text": "return price + discount * 2",
            },
            # Stage 2 HypoCode escalation: hypotheses + valid probe
            {
                "hypotheses": [
                    {
                        "id": "H1",
                        "description": "apply_discount uses + instead of -",
                        "suspected_files": ["pricing.py"],
                        "suspected_functions": ["apply_discount"],
                    },
                    {
                        "id": "H2",
                        "description": "Alternative cause",
                        "suspected_files": ["pricing.py"],
                        "suspected_functions": ["other"],
                    },
                ]
            },
            {
                "experiments": [
                    {
                        "id": "E1",
                        "title": "Check operator",
                        "what_is_tested": "Sign check",
                        "predictions": {"H1": {"pass_likelihood": 0.92}, "H2": {"pass_likelihood": 0.08}},
                        "tool_name": "run_probe",
                        "probe_code": "print('PROBE_MATCH')",
                        "observable_check": {"kind": "stdout_contains", "value": "PROBE_MATCH"},
                    }
                ]
            },
            # Stage 3 Guided Agentless repair: localized functions + correct patch!
            {
                "target_file": "pricing.py",
                "target_functions": ["apply_discount"],
                "root_cause_diagnosis": "Confirmed + instead of -",
            },
            {
                "file_path": "pricing.py",
                "old_text": "return price + discount",
                "new_text": "return price - discount",
                "root_cause_explanation": "Confirmed operator inversion via escalated probe.",
            },
        ]
    )
    budget = InvestigationBudget(max_model_calls=15, max_tool_calls=30)
    rep = execute_strategy_run(
        strategy=StrategyName.ESCALATED,
        tool_executor=executor,
        provider=provider,
        bug_report="apply_discount(100, 20) returns 120 instead of 80",
        reproduction_command="pytest tests/test_pricing.py",
        budget=budget,
        run_artifacts_dir=tmp_path / "esc_art",
        independent_verifier=_make_clean_room_verifier(initial_files),
    )
    assert rep.final_status == FinalStatus.VERIFIED_FIXED
    assert rep.supported_hypothesis_id == "H1"
    assert rep.metrics.experiments_executed == 1
    assert rep.metrics.model_calls <= budget.max_model_calls
    assert rep.metrics.tool_calls <= budget.max_tool_calls


def test_escalated_and_agentless_cancellation_and_budget_exhaustion_guards(tmp_path: Path) -> None:
    from hypocode.contracts import RunControl

    initial_files = {
        "pricing.py": "def apply_discount(price: int, discount: int) -> int:\n    return price + discount\n",
        "tests/test_pricing.py": "def test_discount(): assert False\n",
    }
    # 1. Pre-cancelled RunControl executes 0 model calls and 0 tool calls.
    ctrl = RunControl()
    ctrl.cancel()
    exec1 = StrategyTestExecutor(tmp_path / "cancel_env", initial_files)
    prov1 = ScriptedProvider(responses=[{"suspicious_files": ["pricing.py"]}])
    rep_cancel = execute_strategy_run(
        strategy=StrategyName.ESCALATED,
        tool_executor=exec1,
        provider=prov1,
        bug_report="Cancelled run",
        reproduction_command="pytest tests/test_pricing.py",
        run_artifacts_dir=tmp_path / "cancel_art",
        run_control=ctrl,
    )
    assert rep_cancel.final_status == FinalStatus.CANCELLED
    assert rep_cancel.metrics.model_calls == 0
    assert rep_cancel.metrics.tool_calls == 0
    assert exec1._seq == 0

    # 2. `max_tool_calls=1` executes strictly <= 1 tool call (no unbudgeted reset call!).
    exec2 = StrategyTestExecutor(tmp_path / "tight_env", initial_files)
    prov2 = ScriptedProvider(responses=[{"suspicious_files": ["pricing.py"]}])
    rep_tight = execute_strategy_run(
        strategy=StrategyName.ESCALATED,
        tool_executor=exec2,
        provider=prov2,
        bug_report="Tight budget",
        reproduction_command="pytest tests/test_pricing.py",
        budget=InvestigationBudget(max_model_calls=2, max_tool_calls=1),
        run_artifacts_dir=tmp_path / "tight_art",
    )
    assert exec2._seq <= 1
    assert rep_tight.metrics.tool_calls <= 1



