"""Stage 5 deterministic observable check evaluation and evidence-driven hypothesis updates.

Epistemic & Scientific Integrity Policy:
1. Experiment outcomes are NEVER invented or interpreted subjectively by an LLM.
   ``evaluate_observable_check`` inspects ``ToolResult`` deterministically.
2. Timeout (``exit_status == 124``) or precondition/execution crashes produce
   ``(None, "inconclusive_execution_error")``, leaving hypothesis weights unchanged.
3. When ``assertion_matched`` is ``True`` or ``False``:
   - Each active hypothesis $H_i$ receives approximate likelihood
     $L_i = p_i$ (if matched) or $1 - p_i$ (if mismatched), defaulting to $0.5$ when
     $H_i$ is absent from ``experiment.predictions``.
   - Relation classification:
     * ``SUPPORTING`` if $L_i \\ge 0.65$
     * ``CONTRADICTING`` if $L_i \\le 0.35$
     * ``INCONCLUSIVE`` if $0.35 < L_i < 0.65$
   - Multiplicative decision-weight update:
     $w_i' \\propto w_i \\cdot \\max(L_i, \\text{likelihood\\_floor})$ across active
     (non-contradicted) hypotheses, renormalized to sum to ``1.0``.
   - Deterministic status transitions strictly from recorded evidence:
     * ``CONTRADICTED``: non-unknown $H_i$ has $(\\ge 1$ contradicting & $0$ supporting)
       OR (contradicting $>$ supporting & $w_i < 0.15$). Active weights are redistributed
       among remaining non-contradicted hypotheses (unless all hypotheses are contradicted).
     * ``SUPPORTED``: non-unknown $H_i$ has $\\ge 1$ supporting observation,
       ($0$ contradicting OR supporting $>$ contradicting), $w_i \\ge 0.45$, and leads
       the runner-up active hypothesis by $\\ge 0.12$.
     * ``INCONCLUSIVE``: $H_i$ has conflicting supporting & contradicting observations
       (without qualifying as ``SUPPORTED``/``CONTRADICTED``) or only inconclusive evidence.
     * ``INVESTIGATING``: tested $H_i$ with supporting evidence that has not yet reached
       the ``SUPPORTED`` weight/margin threshold.
"""

from __future__ import annotations

import ast
import re
from typing import Any

from hypocode.contracts import (
    EvidenceRecord,
    EvidenceRelation,
    ExperimentPlan,
    ExperimentValidity,
    Hypothesis,
    HypothesisStatus,
    ObservableCheck,
    ObservableCheckKind,
    ToolName,
    ToolResult,
)

_PROBE_AUTHORING_ERROR_MARKERS: tuple[str, ...] = (
    "SyntaxError:",
    "IndentationError:",
    "TabError:",
    "NameError:",
    "ImportError:",
    "ModuleNotFoundError:",
)
_PROBE_RUNTIME_EXCEPTION_MARKERS: tuple[str, ...] = (
    *_PROBE_AUTHORING_ERROR_MARKERS,
    "TypeError:",
    "AttributeError:",
    "KeyError:",
    "IndexError:",
    "ValueError:",
    "ZeroDivisionError:",
    "UnboundLocalError:",
    "FileNotFoundError:",
    "OSError:",
    "RuntimeError:",
    "PermissionError:",
)
from hypocode.engine.information_gain import DEFAULT_NEUTRAL_LIKELIHOOD, normalize_weights

SUPPORTING_LIKELIHOOD_THRESHOLD: float = 0.65
CONTRADICTING_LIKELIHOOD_THRESHOLD: float = 0.35
CONTRADICTED_WEIGHT_CEILING: float = 0.15
SUPPORTED_MIN_WEIGHT: float = 0.45
SUPPORTED_MIN_MARGIN: float = 0.12
_FLOAT_TOL: float = 1e-9

_HARD_ERROR_KEYWORDS = (
    "timeout",
    "timed out",
    "precondition",
    "not found",
    "no such file",
    "outside workspace",
    "path traversal",
    "permission denied",
    "invalid argument",
    "validation error",
    "blocked",
    "oserror",
    "crash",
    "infrastructure",
)


def _is_normal_assertion_failure_for_negative_check(
    check: ObservableCheck,
    tool_result: ToolResult,
) -> bool:
    if check.kind not in (ObservableCheckKind.EXIT_NONZERO, ObservableCheckKind.STDERR_CONTAINS):
        return False
    err = (tool_result.error_info or "").lower()
    if any(kw in err for kw in _HARD_ERROR_KEYWORDS):
        return False
    combined = f"{tool_result.stdout}\n{tool_result.stderr}\n{err}".lower()
    return (
        "assertion" in combined
        or "failed" in combined
        or "non-zero" in err
        or "nonzero" in err
        or "exit status" in err
        or "exited with" in err
    )


def evaluate_observable_check(
    check: ObservableCheck,
    tool_result: ToolResult,
) -> tuple[bool | None, str]:
    """Deterministically evaluate ``tool_result`` against ``check``.

    Returns ``(True, "matched_assertion")``, ``(False, "mismatched_assertion")``,
    or ``(None, "inconclusive_execution_error")`` when execution timed out or crashed.
    """
    if tool_result.exit_status == 124:
        return (None, "inconclusive_execution_error")

    if tool_result.error_info is not None and tool_result.error_info.strip() != "":
        if not _is_normal_assertion_failure_for_negative_check(check, tool_result):
            return (None, "inconclusive_execution_error")

    stdout = tool_result.stdout or ""
    stderr = tool_result.stderr or ""
    needle = check.value or ""

    is_probe_like = tool_result.tool_name == ToolName.RUN_PROBE or (
        tool_result.tool_name == ToolName.RUN_COMMAND
        and isinstance(tool_result.validated_arguments.get("argv"), list)
        and "-c" in tool_result.validated_arguments.get("argv", [])
    )
    if is_probe_like and tool_result.exit_status != 0:
        needle_low = needle.lower()
        has_traceback = "Traceback (most recent call last):" in stderr
        if check.kind in (
            ObservableCheckKind.STDOUT_CONTAINS,
            ObservableCheckKind.STDOUT_NOT_CONTAINS,
            ObservableCheckKind.STDOUT_REGEX,
        ):
            # Any unhandled exception traceback in stderr during a stdout-checking probe
            # (including third-party exceptions like click.exceptions.Abort, EOFError, or
            # partial-stdout crashes) invalidates the probe execution rather than refuting hypotheses.
            if has_traceback and "traceback" not in needle_low:
                return (None, "inconclusive_execution_error")
            matched_exc = [
                m for m in _PROBE_RUNTIME_EXCEPTION_MARKERS if m in stderr and m.rstrip(":").lower() not in needle_low
            ]
            if matched_exc:
                return (None, "inconclusive_execution_error")
            if not stdout.strip() and "AssertionError" in stderr:
                return (None, "inconclusive_execution_error")
        elif check.kind in (
            ObservableCheckKind.EXIT_ZERO,
            ObservableCheckKind.EXIT_NONZERO,
        ):
            # Compile/import/name errors or unhandled tracebacks (other than deliberate
            # AssertionError on EXIT_NONZERO) are invalid probe executions, not code evidence.
            if any(m in stderr for m in _PROBE_AUTHORING_ERROR_MARKERS):
                return (None, "inconclusive_execution_error")
            if has_traceback and not (
                check.kind == ObservableCheckKind.EXIT_NONZERO and "AssertionError" in stderr
            ):
                return (None, "inconclusive_execution_error")

    if not check.case_sensitive:
        stdout_cmp = stdout.lower()
        stderr_cmp = stderr.lower()
        needle_cmp = needle.lower()
    else:
        stdout_cmp = stdout
        stderr_cmp = stderr
        needle_cmp = needle

    if check.kind == ObservableCheckKind.EXIT_ZERO:
        matched = tool_result.exit_status == 0
    elif check.kind == ObservableCheckKind.EXIT_NONZERO:
        matched = tool_result.exit_status != 0
    elif check.kind == ObservableCheckKind.STDOUT_CONTAINS:
        matched = needle_cmp in stdout_cmp
    elif check.kind == ObservableCheckKind.STDOUT_NOT_CONTAINS:
        matched = needle_cmp not in stdout_cmp
    elif check.kind == ObservableCheckKind.STDERR_CONTAINS:
        matched = needle_cmp in stderr_cmp
    elif check.kind == ObservableCheckKind.STDOUT_REGEX:
        flags = 0 if check.case_sensitive else re.IGNORECASE
        try:
            matched = re.search(needle, stdout, flags) is not None
        except re.error:
            return (None, "inconclusive_execution_error")
    else:
        return (None, "inconclusive_execution_error")

    return (True, "matched_assertion") if matched else (False, "mismatched_assertion")


def _classify_likelihood(likelihood: float) -> EvidenceRelation:
    if likelihood >= SUPPORTING_LIKELIHOOD_THRESHOLD - _FLOAT_TOL:
        return EvidenceRelation.SUPPORTING
    if likelihood <= CONTRADICTING_LIKELIHOOD_THRESHOLD + _FLOAT_TOL:
        return EvidenceRelation.CONTRADICTING
    return EvidenceRelation.INCONCLUSIVE


def _tested_hypothesis_ids(
    hypotheses: list[Hypothesis],
    experiment: ExperimentPlan,
) -> set[str]:
    explicit = set(experiment.distinguishes_hypotheses) | set(experiment.predictions.keys())
    if explicit:
        return explicit
    return {h.id for h in hypotheses if not h.is_unknown_placeholder}


_STDLIB_AND_TEST_TOP_MODULES: frozenset[str] = frozenset(
    {
        "__future__",
        "abc",
        " argparse".strip(),
        "ast",
        "asyncio",
        "base64",
        "bisect",
        "builtins",
        "collections",
        "contextlib",
        "copy",
        "csv",
        "dataclasses",
        "datetime",
        "decimal",
        "difflib",
        " dis".strip(),
        "enum",
        "errno",
        "functools",
        "gc",
        "glob",
        "hashlib",
        "heapq",
        "hmac",
        "html",
        "http",
        "importlib",
        "inspect",
        "io",
        "itertools",
        "json",
        "logging",
        "math",
        "mimetypes",
        "Mock",
        "numbers",
        "operator",
        "os",
        "pathlib",
        "pickle",
        "platform",
        "posixpath",
        "pprint",
        "pytest",
        "queue",
        "random",
        "re",
        "shlex",
        "shutil",
        "signal",
        "socket",
        "sqlite3",
        "stat",
        "statistics",
        "string",
        "struct",
        "subprocess",
        "sys",
        "tempfile",
        "textwrap",
        "threading",
        "time",
        "timeit",
        "traceback",
        "types",
        "typing",
        "unicodedata",
        "unittest",
        "urllib",
        "uuid",
        "warnings",
        "weakref",
        "xml",
        "zipfile",
    }
)

_OBSERVATIONAL_READ_TOOLS: frozenset[ToolName] = frozenset(
    {
        ToolName.LIST_FILES,
        ToolName.READ_FILE,
        ToolName.COLLECT_ENVIRONMENT_INFO,
    }
)


def classify_execution_failure(tool_result: ToolResult) -> str:
    """Classify why an experiment failed to execute for targeted planner recovery."""
    stderr = tool_result.stderr or ""
    err_info = tool_result.error_info or ""
    combined = f"{stderr}\n{err_info}"
    if tool_result.exit_status == 124 or "timed out" in combined.lower():
        return "execution_failed: command timed out"
    if "click.exceptions.Abort" in combined or "EOFError" in combined:
        return (
            "execution_failed: interactive stdin prompt aborted (stdin is closed in sandbox; "
            "mock click.prompt / builtins.input via unittest.mock.patch)"
        )
    for marker in ("SyntaxError:", "IndentationError:", "TabError:"):
        if marker in combined:
            return f"execution_failed: probe syntax error ({marker.rstrip(':')})"
    for marker in ("ModuleNotFoundError:", "ImportError:", "NameError:"):
        if marker in combined:
            return f"execution_failed: unresolved import or symbol ({marker.rstrip(':')})"
    for marker in ("TypeError:", "AttributeError:"):
        if marker in combined:
            return f"execution_failed: wrong callable signature or attribute ({marker.rstrip(':')})"
    if "Traceback (most recent call last):" in combined:
        last_lines = [ln.strip() for ln in stderr.splitlines() if ln.strip()]
        tail = last_lines[-1][:120] if last_lines else "unhandled exception"
        return f"execution_failed: unhandled runtime exception ({tail})"
    if err_info.strip():
        return f"execution_failed: {err_info.strip()[:120]}"
    return f"execution_failed: non-zero exit ({tool_result.exit_status})"


def _stmt_unconditionally_prints_needle(
    stmt: ast.stmt,
    needle: str,
    *,
    case_sensitive: bool,
    is_regex: bool = False,
) -> bool:
    needle_cmp = needle if case_sensitive else needle.lower()
    if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
        fn = stmt.value.func
        if isinstance(fn, ast.Name) and fn.id == "print":
            static_parts: list[str] = []
            for arg in stmt.value.args:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    static_parts.append(arg.value)
                elif isinstance(arg, ast.JoinedStr):
                    # Concatenate only static literal fragments of f-string:
                    # if static fragments alone already contain `needle`, runtime expressions cannot falsify it!
                    lit = "".join(
                        val.value
                        for val in arg.values
                        if isinstance(val, ast.Constant) and isinstance(val.value, str)
                    )
                    static_parts.append(lit)
            joined_static = " ".join(static_parts)
            if is_regex:
                flags = 0 if case_sensitive else re.IGNORECASE
                try:
                    return bool(joined_static and re.search(needle, joined_static, flags) is not None)
                except re.error:
                    return False
            if not case_sensitive:
                joined_static = joined_static.lower()
            return needle_cmp in joined_static
    if isinstance(stmt, ast.If) and stmt.body and stmt.orelse:
        body_prints = any(
            _stmt_unconditionally_prints_needle(s, needle, case_sensitive=case_sensitive, is_regex=is_regex)
            for s in stmt.body
        )
        else_prints = any(
            _stmt_unconditionally_prints_needle(s, needle, case_sensitive=case_sensitive, is_regex=is_regex)
            for s in stmt.orelse
        )
        return body_prints and else_prints
    if isinstance(stmt, ast.If) and isinstance(stmt.test, ast.Constant) and bool(stmt.test.value):
        return any(
            _stmt_unconditionally_prints_needle(s, needle, case_sensitive=case_sensitive, is_regex=is_regex)
            for s in stmt.body
        )
    return False


def _validate_probe_ast(
    probe_code: str,
    check: ObservableCheck,
    *,
    require_project_interaction: bool,
) -> str | None:
    """Return a non-diagnostic reason string if ``probe_code`` is tautological/self-confirming, else ``None``."""
    try:
        tree = ast.parse(probe_code)
    except SyntaxError:
        return None  # Handled by EXECUTION_FAILED

    # 1. Scope reflection & syntactic tautology checks (e.g. `'x' in locals()`, `res == res`, `res is None or res is not None`).
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in {"locals", "globals"} and len(node.args) == 0:
                return (
                    f"non_diagnostic: probe inspects its own Python frame via {node.func.id}() "
                    "instead of observing target software behavior"
                )
            if node.func.id in {"vars", "dir"} and len(node.args) == 0 and len(node.keywords) == 0:
                return (
                    f"non_diagnostic: zero-argument {node.func.id}() inspects local probe scope "
                    "rather than target object state"
                )
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and len(node.comparators) == 1:
            if ast.dump(node.left) == ast.dump(node.comparators[0]):
                return "non_diagnostic: reflexive self-comparison (`x op x`) is tautological"
        if isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.Or, ast.And)) and len(node.values) == 2:
            a, b = node.values
            if (
                isinstance(a, ast.Compare)
                and isinstance(b, ast.Compare)
                and len(a.ops) == 1
                and len(b.ops) == 1
                and len(a.comparators) == 1
                and len(b.comparators) == 1
                and ast.dump(a.left) == ast.dump(b.left)
                and ast.dump(a.comparators[0]) == ast.dump(b.comparators[0])
                and {type(a.ops[0]), type(b.ops[0])} in ({ast.Is, ast.IsNot}, {ast.Eq, ast.NotEq}, {ast.In, ast.NotIn})
            ):
                return "non_diagnostic: complementary boolean comparison (`x is None or x is not None`) is tautological"

    # 2. Collect project imports and file-open interactions.
    project_imported_names: set[str] = set()
    has_project_import = False
    has_file_read = False
    has_subprocess_call = False

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top and top not in _STDLIB_AND_TEST_TOP_MODULES:
                    has_project_import = True
                    project_imported_names.add(alias.asname or top)
        elif isinstance(node, ast.ImportFrom):
            mod = (node.module or "").split(".")[0]
            if node.level > 0 or (mod and mod not in _STDLIB_AND_TEST_TOP_MODULES):
                has_project_import = True
                for alias in node.names:
                    if alias.name != "*":
                        project_imported_names.add(alias.asname or alias.name)
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id == "open":
                has_file_read = True
            elif isinstance(node.func, ast.Attribute) and node.func.attr in {"read_text", "read_bytes"}:
                has_file_read = True
            elif isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
                if node.func.value.id == "subprocess" and node.func.attr in {"run", "check_output", "Popen"}:
                    has_subprocess_call = True

    if require_project_interaction and not (has_project_import or has_file_read or has_subprocess_call):
        return (
            "non_diagnostic: probe does not import or invoke any project module under investigation"
        )

    needle = check.value or ""
    is_rx = check.kind == ObservableCheckKind.STDOUT_REGEX
    if check.kind in (
        ObservableCheckKind.STDOUT_CONTAINS,
        ObservableCheckKind.STDOUT_NOT_CONTAINS,
        ObservableCheckKind.STDOUT_REGEX,
    ) and needle:
        # 3. Unconditional top-level or all-branch literal emission of `needle`.
        if (require_project_interaction or has_project_import) and any(
            _stmt_unconditionally_prints_needle(
                s, needle, case_sensitive=check.case_sensitive, is_regex=is_rx
            )
            for s in tree.body
        ):
            return (
                f"non_diagnostic: probe unconditionally prints target marker {needle!r} "
                "regardless of software behavior"
            )

        # 4. Broad swallowed-exception handler unconditionally emitting `needle`.
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler):
                is_broad = node.type is None or (
                    isinstance(node.type, ast.Name) and node.type.id in {"Exception", "BaseException"}
                )
                if is_broad and any(
                    _stmt_unconditionally_prints_needle(s, needle, case_sensitive=check.case_sensitive)
                    for s in node.body
                ):
                    # Allow only if handler explicitly inspects the bound exception variable elsewhere in a condition
                    exc_var = node.name
                    uses_exc_var = bool(
                        exc_var
                        and any(
                            isinstance(sub, ast.Name) and sub.id == exc_var and isinstance(sub.ctx, ast.Load)
                            for sub in ast.walk(node)
                        )
                    )
                    if not uses_exc_var:
                        return (
                            "non_diagnostic: broad except handler unconditionally prints target marker, "
                            "masking probe call failures"
                        )

    # 5. Dead/uninspected return value of project call(s):
    # If the probe imports project callables and EVERY top-level assignment `x = proj_fn(...)`
    # stores into a variable `x` with zero Load references while no project symbol is used in any
    # other expression/condition/print/assert/try, the return value was discarded without testing!
    if has_project_import and project_imported_names:
        loaded_names: set[str] = {
            n.id
            for n in ast.walk(tree)
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
        }
        dead_assigned_calls = 0
        live_project_uses = 0

        for stmt in tree.body:
            if (
                isinstance(stmt, ast.Assign)
                and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name)
                and isinstance(stmt.value, ast.Call)
            ):
                lhs_var = stmt.targets[0].id
                call_names = {
                    n.id for n in ast.walk(stmt.value) if isinstance(n, ast.Name)
                }
                if call_names & project_imported_names:
                    arg_vars = {
                        n.id
                        for arg in [*stmt.value.args, *(kw.value for kw in stmt.value.keywords)]
                        for n in ast.walk(arg)
                        if isinstance(n, ast.Name)
                    }
                    # Check if lhs_var is overwritten by a constant/non-project value before being read!
                    stmt_idx = tree.body.index(stmt)
                    overwritten_before_load = False
                    used_before_overwrite = False
                    for later_stmt in tree.body[stmt_idx + 1 :]:
                        if (
                            isinstance(later_stmt, ast.Assign)
                            and len(later_stmt.targets) == 1
                            and isinstance(later_stmt.targets[0], ast.Name)
                            and later_stmt.targets[0].id == lhs_var
                        ):
                            rhs_loads = {
                                n.id
                                for n in ast.walk(later_stmt.value)
                                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
                            }
                            if lhs_var not in rhs_loads and not used_before_overwrite:
                                overwritten_before_load = True
                            break
                        later_stmt_loads = {
                            n.id
                            for n in ast.walk(later_stmt)
                            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
                        }
                        if lhs_var in later_stmt_loads:
                            used_before_overwrite = True
                    later_loads = {
                        n.id
                        for later_stmt in tree.body[stmt_idx + 1 :]
                        for n in ast.walk(later_stmt)
                        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
                    }
                    if overwritten_before_load:
                        dead_assigned_calls += 1
                    elif lhs_var in loaded_names or (arg_vars & later_loads):
                        live_project_uses += 1
                    else:
                        dead_assigned_calls += 1
            else:
                stmt_names = {
                    n.id
                    for n in ast.walk(stmt)
                    if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
                }
                if not isinstance(stmt, (ast.Import, ast.ImportFrom)) and (
                    stmt_names & project_imported_names
                ):
                    live_project_uses += 1

        if dead_assigned_calls >= 1 and live_project_uses == 0:
            return (
                "non_diagnostic: probe called project function(s) but discarded the return value "
                "without invoking, printing, or asserting on it"
            )

    return None


def assess_experiment_validity(
    experiment: ExperimentPlan,
    tool_result: ToolResult,
    assertion_matched: bool | None,
    hypotheses: list[Hypothesis],
) -> tuple[ExperimentValidity, str]:
    """Classify an executed experiment into one of the four scientific validity categories:

    1. ``EXECUTION_FAILED``: Failed to execute cleanly (crash, syntax/import error, timeout).
    2. ``NON_DIAGNOSTIC``: Succeeded technically, but did not meaningfully test its hypothesis
       (vacuous check, scope reflection, decoy import with zero callable execution, unconditional
       marker print, swallowed exception self-confirmation, unused return value, or disjoint module).
    3. ``INSUFFICIENT_EVIDENCE``: Executed and touched target software, but predictions/likelihoods
       do not meaningfully discriminate active competing hypotheses.
    4. ``VALID_EVIDENCE``: Executed target software under investigation and produced valid,
       discriminating evidence about the suspected defect.
    """
    if assertion_matched is None:
        return (ExperimentValidity.EXECUTION_FAILED, classify_execution_failure(tool_result))

    check = experiment.observable_check
    needle = check.value or ""

    # Check 1: Vacuous / tautological ObservableCheck definitions.
    if check.kind in (
        ObservableCheckKind.STDOUT_CONTAINS,
        ObservableCheckKind.STDOUT_NOT_CONTAINS,
        ObservableCheckKind.STDERR_CONTAINS,
    ) and not needle.strip():
        return (
            ExperimentValidity.NON_DIAGNOSTIC,
            f"non_diagnostic: empty observable check value for {check.kind.value}",
        )

    if check.kind == ObservableCheckKind.STDOUT_REGEX:
        if not needle.strip():
            return (
                ExperimentValidity.NON_DIAGNOSTIC,
                "non_diagnostic: empty regex pattern in stdout_regex check",
            )
        flags = 0 if check.case_sensitive else re.IGNORECASE
        try:
            if re.search(needle, "", flags) is not None:
                return (
                    ExperimentValidity.NON_DIAGNOSTIC,
                    f"non_diagnostic: regex {needle!r} matches empty string tautologically",
                )
        except re.error:
            return (ExperimentValidity.EXECUTION_FAILED, "execution_failed: invalid regex pattern")

    if (
        experiment.tool_name == ToolName.RUN_PROBE
        and check.kind == ObservableCheckKind.STDOUT_NOT_CONTAINS
        and not (tool_result.stdout or "").strip()
        and tool_result.exit_status == 0
    ):
        return (
            ExperimentValidity.NON_DIAGNOSTIC,
            "non_diagnostic: probe produced empty stdout, making stdout_not_contains vacuous",
        )

    active_concrete = [
        h
        for h in hypotheses
        if not h.is_unknown_placeholder and h.status != HypothesisStatus.CONTRADICTED
    ]
    probs = [
        float(experiment.predictions[h.id].pass_likelihood)
        if h.id in experiment.predictions
        else DEFAULT_NEUTRAL_LIKELIHOOD
        for h in active_concrete
    ]
    realized = [p if assertion_matched else (1.0 - p) for p in probs]
    has_strong_signal = any(
        r >= SUPPORTING_LIKELIHOOD_THRESHOLD - _FLOAT_TOL
        or r <= CONTRADICTING_LIKELIHOOD_THRESHOLD + _FLOAT_TOL
        for r in realized
    )
    spread = (max(probs) - min(probs)) if len(probs) >= 2 else (abs(probs[0] - 0.5) * 2.0 if probs else 0.0)

    # Check 2: Observational file/env read tools cannot confirm runtime hypotheses via exit_zero.
    if experiment.tool_name in _OBSERVATIONAL_READ_TOOLS and check.kind in (
        ObservableCheckKind.EXIT_ZERO,
        ObservableCheckKind.EXIT_NONZERO,
    ):
        if has_strong_signal:
            return (
                ExperimentValidity.NON_DIAGNOSTIC,
                f"non_diagnostic: {experiment.tool_name.value} with {check.kind.value} only checks "
                "file/tool existence, not software behavior",
            )
        return (
            ExperimentValidity.INSUFFICIENT_EVIDENCE,
            f"insufficient_evidence: observational {experiment.tool_name.value} gathered context without discriminating hypotheses",
        )

    # Check 3: Probe static AST + dynamic runtime execution trace witness (`sys.setprofile`).
    trace = tool_result.execution_trace
    has_live_trace = isinstance(trace, dict)

    if experiment.tool_name == ToolName.RUN_PROBE and experiment.probe_code:
        ast_issue = _validate_probe_ast(
            experiment.probe_code,
            check,
            require_project_interaction=has_live_trace,
        )
        if ast_issue is not None:
            return (ExperimentValidity.NON_DIAGNOSTIC, ast_issue)

    if experiment.tool_name == ToolName.RUN_PROBE and has_live_trace:
        exec_files = [
            str(f).replace("\\", "/").lstrip("./")
            for f in (trace.get("executed_workspace_files") or [])
            if str(f).strip()
        ]
        exec_funcs = [
            str(fn).replace("\\", "/").lstrip("./")
            for fn in (trace.get("executed_workspace_functions") or [])
            if str(fn).strip()
        ]
        if not exec_files:
            return (
                ExperimentValidity.NON_DIAGNOSTIC,
                "non_diagnostic: runtime trace shows probe executed zero workspace source files",
            )

        # If zero functions inside workspace ran (import-only decoy), allow only if probe AST
        # explicitly reads a module-level attribute (e.g. CONFIG_DICT) from the imported module.
        if not exec_funcs:
            reads_module_attr = False
            if experiment.probe_code:
                try:
                    ptree = ast.parse(experiment.probe_code)
                    reads_module_attr = any(isinstance(n, ast.Attribute) for n in ast.walk(ptree))
                except SyntaxError:
                    reads_module_attr = False
            if not reads_module_attr:
                return (
                    ExperimentValidity.NON_DIAGNOSTIC,
                    f"non_diagnostic: decoy import of {exec_files} invoked zero functions or attributes inside workspace",
                )

        # Target alignment check: if all tested active concrete hypotheses specify suspected_files,
        # verify the probe was not exercising a completely unrelated standalone module.
        tested_ids = _tested_hypothesis_ids(hypotheses, experiment)
        tested_hyps = [h for h in active_concrete if h.id in tested_ids]
        all_suspected_files = {
            sf.replace("\\", "/").lstrip("./")
            for h in tested_hyps
            for sf in h.suspected_files
            if sf.strip()
        }
        all_suspected_funcs = {
            fn.split(".")[-1].strip()
            for h in tested_hyps
            for fn in h.suspected_functions
            if fn.strip()
        }
        if all_suspected_files:
            exec_file_set = set(exec_files)
            called_func_names = {item.split(":", 1)[-1] for item in exec_funcs if ":" in item}
            file_overlap = any(
                ef == sf or ef.endswith("/" + sf) or sf.endswith("/" + ef)
                for ef in exec_file_set
                for sf in all_suspected_files
            )
            # Also allow same-package calls (e.g. entrypoint `pkg/api.py` testing whether `pkg/cache.py` was called)
            suspected_pkgs = {sf.split("/", 1)[0] for sf in all_suspected_files if "/" in sf}
            exec_pkgs = {ef.split("/", 1)[0] for ef in exec_file_set if "/" in ef}
            pkg_overlap = bool(suspected_pkgs and (suspected_pkgs & exec_pkgs))
            func_overlap = bool(all_suspected_funcs and (all_suspected_funcs & called_func_names))
            if not (file_overlap or pkg_overlap or func_overlap):
                return (
                    ExperimentValidity.NON_DIAGNOSTIC,
                    f"non_diagnostic: probe executed {sorted(exec_file_set)}, which is disjoint from "
                    f"suspected target module(s) {sorted(all_suspected_files)}",
                )

    is_joint_falsification = bool(active_concrete) and all(
        r <= CONTRADICTING_LIKELIHOOD_THRESHOLD + _FLOAT_TOL for r in realized
    )

    # Check 4: Discrimination sufficiency check.
    # Note: Joint falsification of all concrete hypotheses against H_UNK (`all r <= 0.35`) is a
    # valid refutation experiment that triggers hypothesis revision; co-supporting multiple
    # concrete hypotheses with `spread < 0.15` cannot distinguish them -> INSUFFICIENT_EVIDENCE.
    if not has_strong_signal or (
        len(active_concrete) >= 2 and spread < 0.15 - _FLOAT_TOL and not is_joint_falsification
    ):
        return (
            ExperimentValidity.INSUFFICIENT_EVIDENCE,
            f"insufficient_evidence: outcome likelihoods do not meaningfully separate active hypotheses (spread={spread:.2f})",
        )

    trace_summary = ""
    if has_live_trace:
        funcs = trace.get("executed_workspace_functions") or []
        if funcs:
            trace_summary = f" (exercised {', '.join(str(x) for x in funcs[:3])})"
    return (
        ExperimentValidity.VALID_EVIDENCE,
        f"valid_evidence: causally exercised target software and discriminated hypotheses{trace_summary}",
    )


def update_hypotheses_with_evidence(
    hypotheses: list[Hypothesis],
    experiment: ExperimentPlan,
    assertion_matched: bool | None,
    evidence_record: EvidenceRecord,
    likelihood_floor: float = 0.05,
    validity: ExperimentValidity | None = None,
    validity_reason: str = "",
) -> list[Hypothesis]:
    """Update hypothesis weights, observations, and statuses strictly from recorded evidence.

    Only ``ExperimentValidity.VALID_EVIDENCE`` observations can add supporting/contradicting
    evidence or crown a hypothesis ``Supported``. ``EXECUTION_FAILED`` and ``NON_DIAGNOSTIC``
    experiments leave hypothesis weights completely unchanged.
    """
    if not hypotheses:
        return []

    resolved_validity = validity or (
        ExperimentValidity.EXECUTION_FAILED
        if assertion_matched is None
        else ExperimentValidity.VALID_EVIDENCE
    )
    evidence_record.validity = resolved_validity
    if validity_reason:
        evidence_record.validity_reason = validity_reason

    tested_ids = _tested_hypothesis_ids(hypotheses, experiment)

    # Case 1: Execution failed, non-diagnostic (tautological/irrelevant), or insufficient evidence
    # -> weights MUST NOT be mutated by invalid/non-discriminating probes!
    if assertion_matched is None or resolved_validity in (
        ExperimentValidity.EXECUTION_FAILED,
        ExperimentValidity.NON_DIAGNOSTIC,
        ExperimentValidity.INSUFFICIENT_EVIDENCE,
    ):
        inconclusive_result: list[Hypothesis] = []
        for hyp in hypotheses:
            if hyp.status == HypothesisStatus.CONTRADICTED:
                inconclusive_result.append(hyp.model_copy())
                continue
            if hyp.id in tested_ids:
                evidence_record.hypothesis_impacts[hyp.id] = EvidenceRelation.INCONCLUSIVE
                new_refs = list(hyp.evidence_refs)
                if evidence_record.evidence_id not in new_refs:
                    new_refs.append(evidence_record.evidence_id)
                new_status = (
                    HypothesisStatus.INCONCLUSIVE
                    if hyp.status == HypothesisStatus.UNTESTED
                    else hyp.status
                )
                inconclusive_result.append(
                    hyp.model_copy(update={"evidence_refs": new_refs, "status": new_status})
                )
            else:
                inconclusive_result.append(hyp.model_copy())
        return inconclusive_result

    # Case 2: Deterministic boolean assertion outcome (True or False).
    working = [h.model_copy() for h in hypotheses]
    active_before = [h for h in working if h.status != HypothesisStatus.CONTRADICTED]
    if not active_before:
        return working

    prior_weights = normalize_weights({h.id: h.weight for h in active_before})
    unnormalized_post: dict[str, float] = {}
    floor = max(1e-6, float(likelihood_floor))

    for hyp in active_before:
        pred = experiment.predictions.get(hyp.id)
        p_match = (
            min(1.0, max(0.0, float(pred.pass_likelihood)))
            if pred is not None
            else DEFAULT_NEUTRAL_LIKELIHOOD
        )
        # Canonicalize likelihood to 12 decimal places so complementary encodings
        # (e.g. p vs 1.0 - (1.0 - p), such as 0.05 vs 1.0 - 0.95 = 0.050000000000000044)
        # evaluate to the exact same IEEE-754 float across all discrete status thresholds.
        likelihood = round(p_match if assertion_matched else (1.0 - p_match), 12)
        relation = _classify_likelihood(likelihood)
        evidence_record.hypothesis_impacts[hyp.id] = relation

        obs_entry = (
            f"[{evidence_record.evidence_id}] {experiment.id} ({experiment.title}): "
            f"{evidence_record.observed_outcome} (L={likelihood:.2f})"
        )

        if relation == EvidenceRelation.SUPPORTING:
            hyp.supporting_observations = [*hyp.supporting_observations, obs_entry]
            if evidence_record.evidence_id not in hyp.evidence_refs:
                hyp.evidence_refs = [*hyp.evidence_refs, evidence_record.evidence_id]
        elif relation == EvidenceRelation.CONTRADICTING:
            hyp.contradicting_observations = [*hyp.contradicting_observations, obs_entry]
            if evidence_record.evidence_id not in hyp.evidence_refs:
                hyp.evidence_refs = [*hyp.evidence_refs, evidence_record.evidence_id]
        elif hyp.id in tested_ids:
            if evidence_record.evidence_id not in hyp.evidence_refs:
                hyp.evidence_refs = [*hyp.evidence_refs, evidence_record.evidence_id]

        unnormalized_post[hyp.id] = prior_weights[hyp.id] * max(likelihood, floor)

    post_weights = normalize_weights(unnormalized_post)
    for hyp in working:
        if hyp.status == HypothesisStatus.CONTRADICTED:
            hyp.weight = 0.0
        else:
            hyp.weight = post_weights.get(hyp.id, 0.0)

    # Check CONTRADICTED transitions on active non-unknown hypotheses.
    newly_contradicted = False
    for hyp in working:
        if hyp.status == HypothesisStatus.CONTRADICTED or hyp.is_unknown_placeholder:
            continue
        n_supp = len(hyp.supporting_observations)
        n_contra = len(hyp.contradicting_observations)
        if (n_contra >= 1 and n_supp == 0) or (
            n_contra > n_supp and round(hyp.weight, 10) < CONTRADICTED_WEIGHT_CEILING
        ):
            hyp.status = HypothesisStatus.CONTRADICTED
            newly_contradicted = True

    # Redistribute active weights among remaining non-contradicted hypotheses (unless all are contradicted).
    remaining_active = [h for h in working if h.status != HypothesisStatus.CONTRADICTED]
    if newly_contradicted and remaining_active:
        redistributed = normalize_weights({h.id: h.weight for h in remaining_active})
        for hyp in working:
            if hyp.status == HypothesisStatus.CONTRADICTED:
                hyp.weight = 0.0
            else:
                hyp.weight = redistributed[hyp.id]

    has_untested_concrete = any(
        not h.is_unknown_placeholder
        and h.status == HypothesisStatus.UNTESTED
        and len(h.supporting_observations) == 0
        and len(h.contradicting_observations) == 0
        and len(h.evidence_refs) == 0
        for h in remaining_active
    )

    # Evaluate SUPPORTED / INCONCLUSIVE / INVESTIGATING statuses for remaining active hypotheses.
    for hyp in remaining_active:
        n_supp = len(hyp.supporting_observations)
        n_contra = len(hyp.contradicting_observations)
        other_max = max(
            (other.weight for other in remaining_active if other.id != hyp.id),
            default=0.0,
        )
        # Complement-invariant support gate:
        # 1) Pre-redistribution check prevents crossing SUPPORTED_MIN_WEIGHT solely because a
        #    rejected alternative's probability mass was redistributed in this step.
        # 2) Untested-competitor check prevents declaring victory from a single observation
        #    while another concrete hypothesis has never been tested at all.
        pre_w = post_weights.get(hyp.id, 0.0)
        pre_other_max = max(
            (post_weights.get(other.id, 0.0) for other in remaining_active if other.id != hyp.id),
            default=0.0,
        )
        passes_pre_redistribution = (
            pre_w >= SUPPORTED_MIN_WEIGHT - _FLOAT_TOL
            and (pre_w - pre_other_max) >= SUPPORTED_MIN_MARGIN - _FLOAT_TOL
        ) or n_supp >= 2
        sufficient_discrimination = (not has_untested_concrete) or n_supp >= 2

        if (
            not hyp.is_unknown_placeholder
            and n_supp >= 1
            and (n_contra == 0 or n_supp > n_contra)
            and hyp.weight >= SUPPORTED_MIN_WEIGHT - _FLOAT_TOL
            and (hyp.weight - other_max) >= SUPPORTED_MIN_MARGIN - _FLOAT_TOL
            and passes_pre_redistribution
            and sufficient_discrimination
        ):
            hyp.status = HypothesisStatus.SUPPORTED
        elif (n_supp > 0 and n_contra > 0) or (
            n_supp == 0 and n_contra == 0 and len(hyp.evidence_refs) > 0
        ):
            hyp.status = HypothesisStatus.INCONCLUSIVE
        elif n_supp > 0 or len(hyp.evidence_refs) > 0:
            hyp.status = HypothesisStatus.INVESTIGATING
        else:
            hyp.status = HypothesisStatus.UNTESTED

    return working
