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


def test_cycle4_goal4_audit_loophole_closures_and_fsr_frr_rates(tmp_path: Path) -> None:
    """Verify Cycle 3 post-audit loopholes (V1-V5) are closed and quantify FSR / FRR."""
    from hypocode.contracts import EvidenceRecord, WorkflowPhase
    from hypocode.engine.evidence import update_hypotheses_with_evidence

    executor = _build_real_executor(tmp_path)
    # Add a class + module constant + factory closure to billing/discounts.py to test V2, V3, V5!
    discounts_file = executor.workspace_path / "billing" / "discounts.py"
    discounts_file.write_text(
        "DEFAULT_CAP = 50\n\n"
        "class DiscountEngine:\n"
        "    RATE = 0.15\n"
        "    def compute(self, price: int) -> int:\n"
        "        return price + 15\n\n"
        "def apply_discount(price: int, discount: int) -> int:\n"
        "    return price + discount\n\n"
        "def make_writer(path: str):\n"
        "    def _write(msg: str) -> None:\n"
        "        with open(path, 'a') as f:\n"
        "            f.write(msg)\n"
        "    return _write\n\n"
        "def mutate_cart(cart: dict) -> None:\n"
        "    cart['total'] = cart.get('price', 0) + cart.get('discount', 0)\n",
        encoding="utf-8",
    )
    # Commit updated setup into workspace baseline so git status stays clean
    import subprocess

    subprocess.run(["git", "add", "-A"], cwd=executor.workspace_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "Add class and factory fixtures"], cwd=executor.workspace_path, check=True)

    hyps = _sample_hypotheses()
    false_h2_preds = {
        "H2": OutcomePrediction(pass_likelihood=0.95),
        "H1": OutcomePrediction(pass_likelihood=0.05),
    }
    true_h1_preds = {
        "H1": OutcomePrediction(pass_likelihood=0.95),
        "H2": OutcomePrediction(pass_likelihood=0.05),
    }
    chk_bug = ObservableCheck(kind=ObservableCheckKind.STDOUT_CONTAINS, value="DIAG_BUG")

    # --- ADVERSARIAL / INVALID SUITE (Must have 0% False-Support Rate) ---
    adversarial_cases: list[tuple[str, str, ObservableCheck]] = [
        # V1: os._exit(0) bypassing profiler `finally` -> missing runtime trace must FAIL CLOSED!
        (
            "v1_os_exit_bypass",
            "import os, sys\nfrom billing.discounts import apply_discount\nsys.stdout.write('DIAG_BUG\\n')\nsys.stdout.flush()\nos._exit(0)\n",
            chk_bug,
        ),
        # V2 + V3: Import-time `class DiscountEngine:` body + non-project `.upper()` attribute!
        (
            "v2_v3_class_import_decoy",
            "import billing.discounts\nmsg = 'diag_bug'.upper()\nprint(msg if len(msg) > 2 else 'CLEAN')\n",
            chk_bug,
        ),
        # V5a (`real-001` E4 exact pattern): Bare factory call with empty stdout on `stdout_contains`!
        (
            "v5a_bare_factory_empty_stdout",
            "from billing.discounts import make_writer\nmake_writer('out.log')\n",
            chk_bug,
        ),
        # V5b: Unreachable sentinel (probe prints unrelated output, sentinel `DIAG_BUG` absent from probe_code)
        (
            "v5b_unreachable_sentinel",
            "from billing.discounts import apply_discount\nres = apply_discount(100, 15)\nprint(f'observed_value={res}')\n",
            chk_bug,
        ),
        # V6: Discarded return value + stdlib os.path attribute
        (
            "v6_stdlib_attr_decoy",
            "import os\nfrom billing.discounts import apply_discount\nx = apply_discount(10, 5)\nprint('DIAG_BUG' if os.name else 'CLEAN')\n",
            chk_bug,
        ),
    ]

    false_supports = 0
    for name, code, check in adversarial_cases:
        c_res = executor.execute(ToolName.CREATE_PROBE, {"probe_name": name, "python_code": code})
        assert c_res.succeeded
        r_res = executor.execute(ToolName.RUN_PROBE, {"probe_name": name})
        art = executor.get_artifact(r_res.evidence_artifact_ref)
        full_res = r_res.model_copy(
            update={"stdout": art.raw_stdout, "stderr": art.raw_stderr, "execution_trace": art.execution_trace}
        )
        exp = ExperimentPlan(
            id=name.upper(),
            title=name,
            what_is_tested="Adversarial",
            predictions=false_h2_preds,
            tool_name=ToolName.RUN_PROBE,
            probe_code=code,
            observable_check=check,
        )
        matched, _ = evaluate_observable_check(check, full_res)
        val, reason = assess_experiment_validity(
            exp, full_res, matched, hyps, require_runtime_trace=True
        )
        assert val == ExperimentValidity.NON_DIAGNOSTIC, f"{name} escaped gate as {val}: {reason}"
        ev = EvidenceRecord(
            evidence_id=f"EV-{name}",
            experiment_id=exp.id,
            stage=WorkflowPhase.UPDATE_EVIDENCE,
            summary=name,
            artifact_ref=r_res.evidence_artifact_ref,
            invocation_id=r_res.invocation_id,
            exit_status=r_res.exit_status,
            observed_outcome="checked",
        )
        updated = update_hypotheses_with_evidence(hyps, exp, matched, ev, validity=val, validity_reason=reason)
        if any(h.status == HypothesisStatus.SUPPORTED for h in updated):
            false_supports += 1

    # V4: Inline `python -c` AND `python -uc` (and string argv) via `run_command` must ALSO be blocked!
    for inline_argv in (
        ["python", "-c", "from billing.discounts import apply_discount; print('DIAG_BUG' if apply_discount(10,2)==12 else 'OK')"],
        ["python", "-uc", "print('DIAG_BUG')"],
    ):
        rc_res = executor.execute(ToolName.RUN_COMMAND, {"argv": inline_argv})
        rc_exp = ExperimentPlan(
            id="E_INLINE_PY",
            title="Inline python -c",
            what_is_tested="Bypass check",
            predictions=false_h2_preds,
            tool_name=ToolName.RUN_COMMAND,
            tool_arguments={"argv": " ".join(inline_argv)},
            observable_check=chk_bug,
        )
        v_rc, _ = assess_experiment_validity(rc_exp, rc_res, True, hyps, require_runtime_trace=True)
        assert v_rc == ExperimentValidity.NON_DIAGNOSTIC
    assert false_supports == 0  # False-Support Rate = 0 / 6 (0.0%)

    # --- GENUINE DIAGNOSTIC SUITE (Must have 0% False-Rejection Rate) ---
    valid_cases: list[tuple[str, str, ObservableCheck]] = [
        (
            "val_1_return_branch",
            "from billing.discounts import apply_discount\nres = apply_discount(100, 15)\nprint('DIAG_BUG' if res == 115 else 'DIAG_CLEAN')\n",
            chk_bug,
        ),
        (
            "val_2_method_call",
            "from billing.discounts import DiscountEngine\neng = DiscountEngine()\nout = eng.compute(100)\nprint('DIAG_BUG' if out == 115 else 'DIAG_CLEAN')\n",
            chk_bug,
        ),
        (
            "val_3_inplace_mutation",
            "from billing.discounts import mutate_cart\nc = {'price': 100, 'discount': 15}\nmutate_cart(c)\nprint('DIAG_BUG' if c['total'] == 115 else 'DIAG_CLEAN')\n",
            chk_bug,
        ),
        (
            "val_4_module_constant_attr",
            "from billing import discounts\nprint('DIAG_BUG' if discounts.DEFAULT_CAP == 50 else 'DIAG_CLEAN')\n",
            chk_bug,
        ),
        (
            "val_5_closure_invoked",
            "import tempfile, pathlib\nfrom billing.discounts import make_writer\n"
            "with tempfile.TemporaryDirectory() as d:\n"
            "    p = pathlib.Path(d) / 't.log'\n"
            "    w = make_writer(str(p))\n"
            "    w('hello')\n"
            "    print('DIAG_BUG' if p.read_text() == 'hello' else 'DIAG_CLEAN')\n",
            chk_bug,
        ),
        (
            "val_6_numeric_stdout_value",
            "from billing.discounts import apply_discount\nprint(f'ACTUAL={apply_discount(100, 15)}')\n",
            ObservableCheck(kind=ObservableCheckKind.STDOUT_CONTAINS, value="ACTUAL=115"),
        ),
    ]

    false_rejections = 0
    for name, code, check in valid_cases:
        c_res = executor.execute(ToolName.CREATE_PROBE, {"probe_name": name, "python_code": code})
        assert c_res.succeeded
        r_res = executor.execute(ToolName.RUN_PROBE, {"probe_name": name})
        art = executor.get_artifact(r_res.evidence_artifact_ref)
        full_res = r_res.model_copy(
            update={"stdout": art.raw_stdout, "stderr": art.raw_stderr, "execution_trace": art.execution_trace}
        )
        exp = ExperimentPlan(
            id=name.upper(),
            title=name,
            what_is_tested="Valid check",
            predictions=true_h1_preds,
            tool_name=ToolName.RUN_PROBE,
            probe_code=code,
            observable_check=check,
        )
        matched, _ = evaluate_observable_check(check, full_res)
        val, reason = assess_experiment_validity(
            exp, full_res, matched, hyps, require_runtime_trace=True
        )
        if val != ExperimentValidity.VALID_EVIDENCE:
            false_rejections += 1
        assert val == ExperimentValidity.VALID_EVIDENCE, f"Valid probe {name} falsely rejected: {reason}"

    assert false_rejections == 0  # False-Rejection Rate = 0 / 6 (0.0%)


def test_cycle4_independent_audit_counterexamples_b1_b2_b3_b4(tmp_path: Path) -> None:
    """Verify every counterexample discovered in the Cycle 4 independent re-audit (B1, B2, B3, B4)."""
    from hypocode.contracts import EvidenceRecord, WorkflowPhase
    from hypocode.engine.evidence import update_hypotheses_with_evidence
    from hypocode.engine.information_gain import compute_expected_information_gain

    executor = _build_real_executor(tmp_path)
    hyps = _sample_hypotheses()
    preds = {
        "H1": OutcomePrediction(pass_likelihood=0.92),
        "H2": OutcomePrediction(pass_likelihood=0.08),
    }
    chk_bug = ObservableCheck(kind=ObservableCheckKind.STDOUT_CONTAINS, value="DIAG_BUG")

    counterexamples: list[tuple[str, str, ObservableCheck]] = [
        # B1a: Nested discarded call (`if True:`) + constant variable print (`msg = 'DIAG_BUG'; print(msg)`)
        (
            "b1a_nested_discard_and_var_print",
            "from billing.discounts import apply_discount\n"
            "if True:\n    apply_discount(100, 15)\n"
            "msg = 'DIAG_BUG'\nprint(msg)\n",
            chk_bug,
        ),
        # B1b: Sentinel present ONLY in a Python comment (`# DIAG_BUG is never emitted`)!
        (
            "b1b_comment_only_sentinel",
            "from billing.discounts import apply_discount\n"
            "x = apply_discount(100, 15)\n"
            "print(f'ACTUAL={x}')\n"
            "# DIAG_BUG is never emitted\n",
            chk_bug,
        ),
        # B1c: Fresh-object identity comparison (`res is not object()`)
        (
            "b1c_fresh_object_is_not",
            "from billing.discounts import apply_discount\n"
            "res = apply_discount(100, 15)\n"
            "print('DIAG_BUG' if res is not object() else 'CLEAN')\n",
            chk_bug,
        ),
        # B1d: Unused module-metadata dunder attribute (`billing.discounts.__name__`)
        (
            "b1d_module_dunder_metadata",
            "import billing.discounts\n"
            "print('DIAG_BUG' if billing.discounts.__name__ == 'billing.discounts' else 'CLEAN')\n",
            chk_bug,
        ),
        # B3 (`real-013` E2 live false-refutation trajectory): `try: res = fn(...); print('DIAG_H1_CLEAN')`
        # without inspecting `res` (falsely refuting UTF-8 mojibake when `fn` returns without raising)!
        (
            "b3_real013_uninspected_try_return",
            "from billing.discounts import apply_discount\n"
            "try:\n"
            "    res = apply_discount(100, 15)\n"
            "    print('DIAG_H1_CLEAN')\n"
            "except Exception:\n"
            "    print('DIAG_BUG')\n",
            chk_bug,
        ),
        # B1e: Independent constant-variable marker print alongside a separate tainted `print(res)`!
        (
            "b1e_independent_marker_beside_tainted_print",
            "from billing.discounts import apply_discount\n"
            "res = apply_discount(100, 15)\n"
            "msg = 'DIAG_BUG'\n"
            "print(msg)\n"
            "print(res)\n",
            chk_bug,
        ),
    ]

    for name, code, check in counterexamples:
        c_res = executor.execute(ToolName.CREATE_PROBE, {"probe_name": name, "python_code": code})
        assert c_res.succeeded
        r_res = executor.execute(ToolName.RUN_PROBE, {"probe_name": name})
        art = executor.get_artifact(r_res.evidence_artifact_ref)
        full_res = r_res.model_copy(
            update={"stdout": art.raw_stdout, "stderr": art.raw_stderr, "execution_trace": art.execution_trace}
        )
        exp = ExperimentPlan(
            id=name.upper(),
            title=name,
            what_is_tested="Audit counterexample",
            predictions=preds,
            tool_name=ToolName.RUN_PROBE,
            probe_code=code,
            observable_check=check,
        )
        matched, _ = evaluate_observable_check(check, full_res)
        val, reason = assess_experiment_validity(
            exp, full_res, matched, hyps, require_runtime_trace=True
        )
        assert val == ExperimentValidity.NON_DIAGNOSTIC, f"{name} bypassed gate as {val}: {reason}"

    # B2: Mismatched declared `tool_name="run_tests"` when `probe_code` is supplied must STILL enforce probe gates!
    mismatched_exp = ExperimentPlan(
        id="E_MISMATCH_TOOL",
        title="Declared run_tests with probe_code",
        what_is_tested="Tool label mismatch",
        predictions=preds,
        tool_name=ToolName.RUN_TESTS,
        probe_code="print('DIAG_BUG')\n",
        observable_check=chk_bug,
    )
    fake_res = executor.execute(ToolName.RUN_COMMAND, {"argv": ["python", "--version"]})
    v_mis, _ = assess_experiment_validity(mismatched_exp, fake_res, True, hyps, require_runtime_trace=True)
    assert v_mis == ExperimentValidity.NON_DIAGNOSTIC

    # B4: Central `H_UNK = 0.50` neutral likelihood enforcement even when explicit snapshot has `H_UNK: 0.10`!
    snapshot_preds = {
        "H1": OutcomePrediction(pass_likelihood=0.90),
        "H2": OutcomePrediction(pass_likelihood=0.10),
        "H_UNK": OutcomePrediction(pass_likelihood=0.10),
    }
    neutral_preds = {
        "H1": OutcomePrediction(pass_likelihood=0.90),
        "H2": OutcomePrediction(pass_likelihood=0.10),
    }
    w_map = {h.id: h.weight for h in hyps}
    assert compute_expected_information_gain(w_map, snapshot_preds) == compute_expected_information_gain(
        w_map, neutral_preds
    )
    snap_exp = ExperimentPlan(
        id="E_SNAP",
        title="Snapshot H_UNK check",
        what_is_tested="Neutrality",
        predictions=snapshot_preds,
        tool_name=ToolName.RUN_PROBE,
        observable_check=chk_bug,
    )
    ev_rec = EvidenceRecord(
        evidence_id="EV-SNAP",
        experiment_id="E_SNAP",
        stage=WorkflowPhase.UPDATE_EVIDENCE,
        summary="snap",
        artifact_ref="art-1",
        invocation_id="inv-1",
        exit_status=0,
        observed_outcome="matched",
    )
    updated_hyps = update_hypotheses_with_evidence(
        hyps, snap_exp, False, ev_rec, validity=ExperimentValidity.VALID_EVIDENCE
    )
    unk_after = next(h for h in updated_hyps if h.is_unknown_placeholder)
    assert unk_after.supporting_observations == []
    assert unk_after.contradicting_observations == []


def test_cycle5_dynamic_counterfactual_sensitivity_and_attribution_gates(tmp_path: Path) -> None:
    """Verify Cycle 5 dynamic counterfactual runner blocks algebraic/container tautologies and cross-file attribution."""
    executor = _build_real_executor(tmp_path)
    hyps = _sample_hypotheses()
    h1_preds = {
        "H1": OutcomePrediction(pass_likelihood=0.92),
        "H2": OutcomePrediction(pass_likelihood=0.08),
    }
    reverse_h2_preds = {
        "H2": OutcomePrediction(pass_likelihood=0.92),
        "H1": OutcomePrediction(pass_likelihood=0.08),
    }
    chk_bug = ObservableCheck(kind=ObservableCheckKind.STDOUT_CONTAINS, value="DIAG_BUG")

    # 1. Algebraic bitwise tautology (`(res | ~res) == -1`) caught by dynamic counterfactual runner!
    v_alg, r_alg, _ = _run_probe_and_assess(
        executor,
        "c5_bitwise_tautology",
        "from billing.discounts import apply_discount\n"
        "res = apply_discount(100, 15)\n"
        "print('DIAG_BUG' if (res | ~res) == -1 else 'CLEAN')\n",
        chk_bug,
        h1_preds,
        hyps,
    )
    assert v_alg == ExperimentValidity.NON_DIAGNOSTIC and "counterfactual" in r_alg

    # 2. Cross-file reverse attribution AND co-support attribution (`B1`): probe executes `billing/discounts.py` (`H1`)
    # but claims positive support (`>= 0.65`) for unexecuted `H2` (`billing/tax.py`) -> rejected as NON_DIAGNOSTIC!
    v_rev, r_rev, _ = _run_probe_and_assess(
        executor,
        "c5_cross_file_false_support",
        "from billing.discounts import apply_discount\n"
        "res = apply_discount(100, 15)\n"
        "print('DIAG_BUG' if res == 115 else 'CLEAN')\n",
        chk_bug,
        reverse_h2_preds,
        hyps,
    )
    assert v_rev == ExperimentValidity.NON_DIAGNOSTIC and "unexecuted module" in r_rev

    hyps_3 = initialize_uniform_weights(
        [
            Hypothesis(id="H1", description="d", suspected_files=["billing/discounts.py"], suspected_functions=["apply_discount"], initial_rank=1),
            Hypothesis(id="H2", description="t", suspected_files=["billing/tax.py"], suspected_functions=["add_tax"], initial_rank=2),
            Hypothesis(id="H3", description="f", suspected_files=["auditlog/formatter.py"], suspected_functions=["format_entry"], initial_rank=3),
            Hypothesis(id="H_UNK", description="u", initial_rank=4, is_unknown_placeholder=True),
        ]
    )
    co_support_preds = {
        "H1": OutcomePrediction(pass_likelihood=0.95),
        "H2": OutcomePrediction(pass_likelihood=0.70),
        "H3": OutcomePrediction(pass_likelihood=0.05),
    }
    v_co, r_co, _ = _run_probe_and_assess(
        executor,
        "c5_co_support_unexecuted_h2",
        "from billing.discounts import apply_discount\n"
        "res = apply_discount(100, 15)\n"
        "print('DIAG_BUG' if res == 115 else 'CLEAN')\n",
        chk_bug,
        co_support_preds,
        hyps_3,
    )
    assert v_co == ExperimentValidity.NON_DIAGNOSTIC and "unexecuted module" in r_co

    # 3. Duplicate-call identity tautology (`apply_discount(100, 15) == apply_discount(100, 15)`) (`B2`)
    v_dup, r_dup, _ = _run_probe_and_assess(
        executor,
        "c5_duplicate_call_tautology",
        "from billing.discounts import apply_discount\n"
        "a = apply_discount(100, 15)\n"
        "b = apply_discount(100, 15)\n"
        "print('DIAG_BUG' if a == b else 'CLEAN')\n",
        chk_bug,
        h1_preds,
        hyps,
    )
    assert v_dup == ExperimentValidity.NON_DIAGNOSTIC and "counterfactual" in r_dup

    # 4. Valid `match/case` and local helper `def` wrapper (`N2` FRR closures)
    v_match, _, _ = _run_probe_and_assess(
        executor,
        "c5_valid_match_case",
        "from billing.discounts import apply_discount\n"
        "def run_check(p: int, d: int) -> int:\n"
        "    return apply_discount(p, d)\n"
        "match run_check(100, 15):\n"
        "    case 115:\n"
        "        print('DIAG_BUG')\n"
        "    case _:\n"
        "        print('CLEAN')\n",
        chk_bug,
        h1_preds,
        hyps,
    )
    assert v_match == ExperimentValidity.VALID_EVIDENCE




