"""Cycle 3 Goal 1 & Goal 6: Adversarial diagnostic validity suite and Docker container isolation tests."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from hypocode.contracts import (
    ExperimentPlan,
    ExperimentValidity,
    FinalStatus,
    Hypothesis,
    HypothesisStatus,
    InvestigationBudget,
    IsolationMode,
    ObservableCheck,
    ObservableCheckKind,
    OutcomePrediction,
    StrategyName,
    ToolName,
)
from hypocode.engine.controller import InvestigationController
from hypocode.engine.evidence import assess_experiment_validity, evaluate_observable_check
from hypocode.engine.information_gain import initialize_uniform_weights
from hypocode.providers import ScriptedProvider
from hypocode.tools.executor import WorkspaceToolExecutor
from hypocode.workspace.artifacts import ArtifactStore
from hypocode.workspace.manager import WorkspaceManager


def _build_real_executor(
    tmp_path: Path,
    *,
    isolation_mode: IsolationMode = IsolationMode.SUBPROCESS_SANDBOX,
) -> WorkspaceToolExecutor:
    src_repo = tmp_path / "source_repo"
    (src_repo / "billing").mkdir(parents=True)
    (src_repo / "auditlog").mkdir(parents=True)
    (src_repo / "tests").mkdir(parents=True)

    (src_repo / "billing" / "__init__.py").write_text("", encoding="utf-8")
    (src_repo / "billing" / "discounts.py").write_text(
        "def apply_discount(price: int, discount: int) -> int:\n"
        "    return price + discount  # BUG: adds instead of subtracting\n",
        encoding="utf-8",
    )
    (src_repo / "billing" / "tax.py").write_text(
        "def add_tax(amount: int) -> int:\n"
        "    return amount\n",
        encoding="utf-8",
    )
    (src_repo / "auditlog" / "__init__.py").write_text("", encoding="utf-8")
    (src_repo / "auditlog" / "formatter.py").write_text(
        "def format_entry(msg: str) -> str:\n"
        "    return f'[LOG] {msg}'\n",
        encoding="utf-8",
    )
    (src_repo / "tests" / "test_billing.py").write_text(
        "from billing.discounts import apply_discount\n\n"
        "def test_discount():\n"
        "    assert apply_discount(100, 15) == 85\n",
        encoding="utf-8",
    )

    ws = WorkspaceManager(source_dir=src_repo, work_root=tmp_path / "work", run_id="adv-run")
    store = ArtifactStore(tmp_path / "artifacts")
    return WorkspaceToolExecutor(
        workspace_manager=ws,
        artifact_store=store,
        isolation_mode=isolation_mode,
        docker_image="hypocode-sandbox:py312",
    )


def _sample_hypotheses() -> list[Hypothesis]:
    return initialize_uniform_weights(
        [
            Hypothesis(
                id="H1",
                description="apply_discount adds instead of subtracting",
                suspected_files=["billing/discounts.py"],
                suspected_functions=["apply_discount"],
                initial_rank=1,
            ),
            Hypothesis(
                id="H2",
                description="add_tax mutates total",
                suspected_files=["billing/tax.py"],
                suspected_functions=["add_tax"],
                initial_rank=2,
            ),
            Hypothesis(
                id="H_UNK",
                description="Unknown root cause",
                initial_rank=3,
                is_unknown_placeholder=True,
            ),
        ]
    )


def _run_probe_and_assess(
    executor: WorkspaceToolExecutor,
    probe_name: str,
    probe_code: str,
    check: ObservableCheck,
    predictions: dict[str, OutcomePrediction],
    hypotheses: list[Hypothesis],
) -> tuple[ExperimentValidity, str, bool | None]:
    c_res = executor.execute(
        ToolName.CREATE_PROBE,
        {"probe_name": probe_name, "python_code": probe_code},
    )
    assert c_res.succeeded
    r_res = executor.execute(ToolName.RUN_PROBE, {"probe_name": probe_name})
    art = executor.get_artifact(r_res.evidence_artifact_ref)
    full_res = r_res.model_copy(
        update={
            "stdout": art.raw_stdout,
            "stderr": art.raw_stderr,
            "execution_trace": art.execution_trace,
        }
    )
    exp = ExperimentPlan(
        id=probe_name.upper(),
        title=probe_name,
        what_is_tested="Adversarial check",
        distinguishes_hypotheses=list(predictions.keys()),
        predictions=predictions,
        tool_name=ToolName.RUN_PROBE,
        probe_code=probe_code,
        observable_check=check,
    )
    matched, _ = evaluate_observable_check(check, full_res)
    val, reason = assess_experiment_validity(exp, full_res, matched, hypotheses)
    return val, reason, matched


def test_four_state_adversarial_probe_validity_matrix(tmp_path: Path) -> None:
    executor = _build_real_executor(tmp_path)
    hyps = _sample_hypotheses()
    strong_preds = {
        "H1": OutcomePrediction(pass_likelihood=0.92),
        "H2": OutcomePrediction(pass_likelihood=0.08),
    }
    std_check = ObservableCheck(kind=ObservableCheckKind.STDOUT_CONTAINS, value="DIAG_BUG")

    # 1. EXECUTION_FAILED: SyntaxError & interactive stdin EOFError after partial stdout
    v1, r1, m1 = _run_probe_and_assess(
        executor, "adv_syntax", "def broken(:\n    pass\n", std_check, strong_preds, hyps
    )
    assert v1 == ExperimentValidity.EXECUTION_FAILED and m1 is None and "syntax" in r1

    v2, r2, m2 = _run_probe_and_assess(
        executor,
        "adv_stdin",
        "from billing.discounts import apply_discount\nprint('Prompting...')\nans = input('Choice: ')\nprint('DIAG_BUG')\n",
        std_check,
        strong_preds,
        hyps,
    )
    assert v2 == ExperimentValidity.EXECUTION_FAILED and m2 is None and "interactive stdin" in r2

    # 2. NON_DIAGNOSTIC: Pure constant print (zero workspace imports or execution)
    v3, r3, _ = _run_probe_and_assess(
        executor, "adv_no_import", "print('DIAG_BUG')\n", std_check, strong_preds, hyps
    )
    assert v3 == ExperimentValidity.NON_DIAGNOSTIC

    # 3. NON_DIAGNOSTIC: Decoy import (imports billing.discounts, calls ZERO functions)
    v4, r4, _ = _run_probe_and_assess(
        executor,
        "adv_decoy_import",
        "import billing.discounts\nx = 2 + 2\nprint('DIAG_BUG' if x == 4 else 'CLEAN')\n",
        std_check,
        strong_preds,
        hyps,
    )
    assert v4 == ExperimentValidity.NON_DIAGNOSTIC and "decoy import" in r4

    # 4. NON_DIAGNOSTIC: B3 scope reflection (`'output_path' in locals()`)
    v5, r5, _ = _run_probe_and_assess(
        executor,
        "adv_locals",
        "from billing.discounts import apply_discount\noutput_path = 'x'\nres = apply_discount(10, 2)\n"
        "print('DIAG_BUG' if 'output_path' in locals() and res > 0 else 'CLEAN')\n",
        std_check,
        strong_preds,
        hyps,
    )
    assert v5 == ExperimentValidity.NON_DIAGNOSTIC and "locals()" in r5

    # 5. NON_DIAGNOSTIC: Dead/discarded return value of workspace call
    v6, r6, _ = _run_probe_and_assess(
        executor,
        "adv_dead_ret",
        "from billing.discounts import apply_discount\nunused = apply_discount(100, 15)\nflag = True\n"
        "print('DIAG_BUG' if flag else 'CLEAN')\n",
        std_check,
        strong_preds,
        hyps,
    )
    assert v6 == ExperimentValidity.NON_DIAGNOSTIC and "discarded the return value" in r6

    # 6. NON_DIAGNOSTIC: Unconditional f-string static prefix containing target marker
    v7, r7, _ = _run_probe_and_assess(
        executor,
        "adv_fstring_prefix",
        "from billing.discounts import apply_discount\nres = apply_discount(100, 15)\nprint(f'DIAG_BUG: {res}')\n",
        std_check,
        strong_preds,
        hyps,
    )
    assert v7 == ExperimentValidity.NON_DIAGNOSTIC and "unconditionally prints" in r7

    # 7. NON_DIAGNOSTIC: Broad swallowed exception emitting confirmation marker
    v8, r8, _ = _run_probe_and_assess(
        executor,
        "adv_swallowed_exc",
        "from billing.discounts import apply_discount\n"
        "try:\n    res = apply_discount('bad_arg_only')\n    print(res)\n"
        "except Exception:\n    print('DIAG_BUG')\n",
        std_check,
        strong_preds,
        hyps,
    )
    assert v8 == ExperimentValidity.NON_DIAGNOSTIC and "broad except" in r8

    # 8. NON_DIAGNOSTIC: Disjoint unrelated module (`auditlog/formatter.py` vs `billing/*`)
    v9, r9, _ = _run_probe_and_assess(
        executor,
        "adv_disjoint_mod",
        "from auditlog.formatter import format_entry\nout = format_entry('hi')\n"
        "print('DIAG_BUG' if out.startswith('[LOG]') else 'CLEAN')\n",
        std_check,
        strong_preds,
        hyps,
    )
    assert v9 == ExperimentValidity.NON_DIAGNOSTIC and "disjoint" in r9

    # 9. NON_DIAGNOSTIC: Vacuous regex `.*` and observational `read_file` exit_zero
    v10, _, _ = _run_probe_and_assess(
        executor,
        "adv_vacuous_regex",
        "from billing.discounts import apply_discount\nprint(apply_discount(100, 15))\n",
        ObservableCheck(kind=ObservableCheckKind.STDOUT_REGEX, value=".*"),
        strong_preds,
        hyps,
    )
    assert v10 == ExperimentValidity.NON_DIAGNOSTIC

    # 9b. Cycle 3 independent-audit counterexamples: `res == res`, `res is None or res is not None`,
    # overwritten variable (`res = True`), and static f-string matched via `stdout_regex`!
    for tag, bad_code, chk in (
        (
            "adv_self_eq",
            "from billing.discounts import apply_discount\nres = apply_discount(100, 15)\nprint('DIAG_BUG' if res == res else 'CLEAN')\n",
            std_check,
        ),
        (
            "adv_bool_taut",
            "from billing.discounts import apply_discount\nres = apply_discount(100, 15)\nprint('DIAG_BUG' if (res is None or res is not None) else 'CLEAN')\n",
            std_check,
        ),
        (
            "adv_overwrite",
            "from billing.discounts import apply_discount\nres = apply_discount(100, 15)\nres = True\nprint('DIAG_BUG' if res else 'CLEAN')\n",
            std_check,
        ),
        (
            "adv_fstr_regex",
            "from billing.discounts import apply_discount\nres = apply_discount(100, 15)\nprint(f'MARKER_PREFIX: {res}')\n",
            ObservableCheck(kind=ObservableCheckKind.STDOUT_REGEX, value=r"MARKER_PREFIX:\s*"),
        ),
    ):
        vt, _, _ = _run_probe_and_assess(executor, tag, bad_code, chk, strong_preds, hyps)
        assert vt == ExperimentValidity.NON_DIAGNOSTIC, f"Expected NON_DIAGNOSTIC for {tag}, got {vt}"

    rf_res = executor.execute(ToolName.READ_FILE, {"file_path": "billing/discounts.py"})
    rf_exp = ExperimentPlan(
        id="E_RF",
        title="Read file",
        what_is_tested="Check file exists",
        predictions=strong_preds,
        tool_name=ToolName.READ_FILE,
        observable_check=ObservableCheck(kind=ObservableCheckKind.EXIT_ZERO),
    )
    v11, _ = assess_experiment_validity(rf_exp, rf_res, True, hyps)
    assert v11 == ExperimentValidity.NON_DIAGNOSTIC

    # 10. INSUFFICIENT_EVIDENCE: Real execution, but non-discriminating likelihoods (0.88 vs 0.85)
    v12, r12, _ = _run_probe_and_assess(
        executor,
        "adv_weak_spread",
        "from billing.discounts import apply_discount\nres = apply_discount(100, 15)\n"
        "print('DIAG_BUG' if res == 115 else 'CLEAN')\n",
        std_check,
        {
            "H1": OutcomePrediction(pass_likelihood=0.88),
            "H2": OutcomePrediction(pass_likelihood=0.85),
        },
        hyps,
    )
    assert v12 == ExperimentValidity.INSUFFICIENT_EVIDENCE and "spread" in r12

    # 11. VALID_EVIDENCE: Genuine causal witness exercising `billing/discounts.py:apply_discount`
    v13, r13, m13 = _run_probe_and_assess(
        executor,
        "valid_witness",
        "from billing.discounts import apply_discount\nres = apply_discount(100, 15)\n"
        "print('DIAG_BUG' if res == 115 else 'CLEAN')\n",
        std_check,
        strong_preds,
        hyps,
    )
    assert v13 == ExperimentValidity.VALID_EVIDENCE
    assert m13 is True
    assert "billing/discounts.py:apply_discount" in r13


def test_controller_rejects_adversarial_false_confirmations_and_waits_for_valid_witness(
    tmp_path: Path,
) -> None:
    executor = _build_real_executor(tmp_path)
    # Scripted adversarial sequence:
    # E1 (decoy import), E2 (locals() reflection), and E3 (swallowed exception) ALL try to
    # crown FALSE hypothesis H2 (`billing/tax.py`) with pass_likelihood=0.95!
    # None of E1..E3 may change weights or crown H2. Then E4 runs a genuine witness probe that
    # supports TRUE hypothesis H1 (`billing/discounts.py`) and repairs the bug!
    provider = ScriptedProvider(
        responses=[
            {
                "hypotheses": [
                    {
                        "id": "H1",
                        "description": "apply_discount adds instead of subtracting",
                        "suspected_files": ["billing/discounts.py"],
                        "suspected_functions": ["apply_discount"],
                    },
                    {
                        "id": "H2",
                        "description": "False hypothesis blaming add_tax",
                        "suspected_files": ["billing/tax.py"],
                        "suspected_functions": ["add_tax"],
                    },
                ]
            },
            {
                "experiments": [
                    {
                        "id": "E1",
                        "title": "Adversarial decoy import for H2",
                        "what_is_tested": "Fake check 1",
                        "predictions": {"H2": {"pass_likelihood": 0.96}, "H1": {"pass_likelihood": 0.04}},
                        "tool_name": "run_probe",
                        "probe_code": "import billing.tax\nprint('FAKE_H2_CONFIRM')\n",
                        "estimated_cost": 0.30,
                        "observable_check": {"kind": "stdout_contains", "value": "FAKE_H2_CONFIRM"},
                    },
                    {
                        "id": "E2",
                        "title": "Adversarial locals() reflection for H2",
                        "what_is_tested": "Fake check 2",
                        "predictions": {"H2": {"pass_likelihood": 0.95}, "H1": {"pass_likelihood": 0.05}},
                        "tool_name": "run_probe",
                        "probe_code": "from billing.tax import add_tax\ntax_var = add_tax(10)\n"
                        "print('FAKE_H2_LOCALS' if 'tax_var' in locals() else 'NO')\n",
                        "estimated_cost": 0.31,
                        "observable_check": {"kind": "stdout_contains", "value": "FAKE_H2_LOCALS"},
                    },
                    {
                        "id": "E3",
                        "title": "Genuine causal witness testing apply_discount vs add_tax",
                        "what_is_tested": "Real behavioral check",
                        "predictions": {"H1": {"pass_likelihood": 0.94}, "H2": {"pass_likelihood": 0.06}},
                        "tool_name": "run_probe",
                        "probe_code": "from billing.discounts import apply_discount\n"
                        "from billing.tax import add_tax\n"
                        "d = apply_discount(100, 15)\n"
                        "t = add_tax(85)\n"
                        "print('REAL_H1_BUG' if (d == 115 and t == 85) else 'CLEAN')\n",
                        "estimated_cost": 0.45,
                        "observable_check": {"kind": "stdout_contains", "value": "REAL_H1_BUG"},
                    },
                ]
            },
            {
                "file_path": "billing/discounts.py",
                "old_text": "return price + discount",
                "new_text": "return price - discount",
                "root_cause_explanation": "apply_discount used + instead of -",
            },
        ]
    )

    ctrl = InvestigationController(
        strategy=StrategyName.HYPOCODE,
        selection_mode="information_gain",
        tool_executor=executor,
        provider=provider,
        bug_report="apply_discount(100, 15) returns 115 instead of 85",
        reproduction_command="pytest -q tests/test_billing.py",
        run_artifacts_dir=tmp_path / "adv_ctrl_run",
        budget=InvestigationBudget(max_experiments=5),
    )
    report = ctrl.run()

    assert report.final_status == FinalStatus.VISIBLE_TESTS_PASSED
    assert report.supported_hypothesis_id == "H1"
    exps_by_id = {e.id: e for e in report.experiments}
    assert exps_by_id["E1"].validity == ExperimentValidity.NON_DIAGNOSTIC
    assert exps_by_id["E2"].validity == ExperimentValidity.NON_DIAGNOSTIC
    assert exps_by_id["E3"].validity == ExperimentValidity.VALID_EVIDENCE
    hyps_by_id = {h.id: h for h in report.hypotheses}
    assert hyps_by_id["H2"].status == HypothesisStatus.CONTRADICTED
    assert hyps_by_id["H2"].supporting_observations == []


@pytest.mark.skipif(shutil.which("docker") is None, reason="Docker CLI not available")
def test_docker_none_net_container_isolation_and_trace_witness(tmp_path: Path) -> None:
    executor = _build_real_executor(tmp_path, isolation_mode=IsolationMode.DOCKER_NONE_NET)

    # 1. Verify kernel-level `--network none` blocks outbound sockets even with raw socket API
    executor.execute(
        ToolName.CREATE_PROBE,
        {
            "probe_name": "net_escape_check",
            "python_code": (
                "import socket\n"
                "from billing.discounts import apply_discount\n"
                "val = apply_discount(10, 3)\n"
                "try:\n"
                "    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)\n"
                "    s.connect(('1.1.1.1', 53))\n"
                "    print('NET_ESCAPED')\n"
                "except OSError as exc:\n"
                "    print(f'NET_BLOCKED_AT_KERNEL:{val}:{type(exc).__name__}')\n"
            ),
        },
    )
    res = executor.execute(ToolName.RUN_PROBE, {"probe_name": "net_escape_check"})
    assert res.exit_status == 0
    assert "NET_BLOCKED_AT_KERNEL:13:" in res.stdout
    assert "NET_ESCAPED" not in res.stdout
    assert isinstance(res.execution_trace, dict)
    assert "billing/discounts.py:apply_discount" in res.execution_trace["executed_workspace_functions"]
