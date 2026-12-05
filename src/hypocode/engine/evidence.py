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
import shlex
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
    const_str_vars: dict[str, str] | None = None,
) -> bool:
    needle_cmp = needle if case_sensitive else needle.lower()
    cmap = const_str_vars or {}
    if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
        fn = stmt.value.func
        if isinstance(fn, ast.Name) and fn.id == "print":
            static_parts: list[str] = []
            for arg in stmt.value.args:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    static_parts.append(arg.value)
                elif isinstance(arg, ast.Name) and arg.id in cmap:
                    static_parts.append(cmap[arg.id])
                elif isinstance(arg, ast.JoinedStr):
                    # Concatenate static literal fragments + known constant string vars of f-string:
                    lit_chunks: list[str] = []
                    for val in arg.values:
                        if isinstance(val, ast.Constant) and isinstance(val.value, str):
                            lit_chunks.append(val.value)
                        elif (
                            isinstance(val, ast.FormattedValue)
                            and isinstance(val.value, ast.Name)
                            and val.value.id in cmap
                        ):
                            lit_chunks.append(cmap[val.value.id])
                    static_parts.append("".join(lit_chunks))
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
            _stmt_unconditionally_prints_needle(
                s, needle, case_sensitive=case_sensitive, is_regex=is_regex, const_str_vars=cmap
            )
            for s in stmt.body
        )
        else_prints = any(
            _stmt_unconditionally_prints_needle(
                s, needle, case_sensitive=case_sensitive, is_regex=is_regex, const_str_vars=cmap
            )
            for s in stmt.orelse
        )
        return body_prints and else_prints
    if isinstance(stmt, ast.If) and isinstance(stmt.test, ast.Constant) and bool(stmt.test.value):
        return any(
            _stmt_unconditionally_prints_needle(
                s, needle, case_sensitive=case_sensitive, is_regex=is_regex, const_str_vars=cmap
            )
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
            if isinstance(node.ops[0], (ast.Is, ast.IsNot)):
                for side in (node.left, node.comparators[0]):
                    if isinstance(side, (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)) or (
                        isinstance(side, ast.Call)
                        and isinstance(side.func, ast.Name)
                        and side.func.id in {"object", "list", "dict", "set"}
                    ):
                        return "non_diagnostic: identity comparison (`is`/`is not`) against a fresh allocation is tautological"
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
    has_dynamic_importlib = False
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
                if node.func.value.id == "importlib" and node.func.attr == "import_module":
                    has_dynamic_importlib = True
                    has_project_import = True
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
        # 3a. Unreachable synthetic marker check (comment-proof via AST string constants!):
        # If `needle` is a diagnostic sentinel (e.g. `DIAG_H1_BUG`, `PROBE_MATCH`) on `stdout_contains`
        # / `stdout_not_contains` and never appears in any AST string literal, mismatch is predetermined!
        if (
            (require_project_interaction or has_project_import)
            and check.kind in (ObservableCheckKind.STDOUT_CONTAINS, ObservableCheckKind.STDOUT_NOT_CONTAINS)
            and re.match(r"^(?:DIAG|PROBE|MARKER|CHECK|BUG|CLEAN|FAKE|REAL|H\d)[_A-Z0-9-]*$", needle.strip(), re.IGNORECASE)
        ):
            ast_string_literals = "\n".join(
                node.value
                for node in ast.walk(tree)
                if isinstance(node, ast.Constant) and isinstance(node.value, str)
            )
            hay = ast_string_literals if check.case_sensitive else ast_string_literals.lower()
            ndl = needle if check.case_sensitive else needle.lower()
            if ndl not in hay:
                return (
                    f"non_diagnostic: target sentinel {needle!r} never appears in any AST string literal, "
                    "making mismatch predetermined"
                )

        # 3b. Unconditional top-level or all-branch emission of `needle` (including via constant string variables!).
        top_const_strs: dict[str, str] = {}
        for s in tree.body:
            if (
                isinstance(s, ast.Assign)
                and len(s.targets) == 1
                and isinstance(s.targets[0], ast.Name)
            ):
                if isinstance(s.value, ast.Constant) and isinstance(s.value.value, str):
                    top_const_strs[s.targets[0].id] = s.value.value
                else:
                    top_const_strs.pop(s.targets[0].id, None)
            if (require_project_interaction or has_project_import) and _stmt_unconditionally_prints_needle(
                s,
                needle,
                case_sensitive=check.case_sensitive,
                is_regex=is_rx,
                const_str_vars=top_const_strs,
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

    # 5. Full-AST target-dataflow & return-value inspection gate (closes nested discarded calls,
    # constant-variable prints, unused module-metadata attributes, and `real-013` E2 uninspected returns!):
    _METADATA_DUNDERS = {
        "__name__",
        "__file__",
        "__doc__",
        "__package__",
        "__spec__",
        "__loader__",
        "__cached__",
        "__all__",
        "__dict__",
        "__version__",
    }
    if has_project_import and project_imported_names and not has_dynamic_importlib:
        # Unwrap outermost attribute chains (`billing.discounts.__name__` -> root='billing', leaf='__name__')
        parent_attr_values = {
            node.value for node in ast.walk(tree) if isinstance(node, ast.Attribute)
        }
        non_dunder_proj_uses = 0
        dunder_proj_uses = 0
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node not in parent_attr_values:
                cur: ast.AST = node
                while isinstance(cur, ast.Attribute):
                    cur = cur.value
                if isinstance(cur, ast.Name) and cur.id in project_imported_names:
                    if node.attr in _METADATA_DUNDERS:
                        dunder_proj_uses += 1
                    else:
                        non_dunder_proj_uses += 1
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in project_imported_names:
                non_dunder_proj_uses += 1
        if dunder_proj_uses > 0 and non_dunder_proj_uses == 0:
            return "non_diagnostic: probe only inspects Python module metadata dunder attributes rather than software behavior"
        if non_dunder_proj_uses == 0 and dunder_proj_uses == 0:
            return "non_diagnostic: decoy import — probe imported project module(s) without invoking or inspecting any software behavior"

        # Collect all Name(ctx=Load) counts across the entire AST (including nested blocks).
        all_loaded_names: set[str] = {
            n.id
            for n in ast.walk(tree)
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
        }
        # Collect variables whose elements/attributes are read (`c['total']`, `obj.val`) after in-place mutation.
        mutated_inspected_vars: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and isinstance(node.ctx, ast.Load):
                mutated_inspected_vars.add(node.value.id)
            elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.attr not in _METADATA_DUNDERS:
                mutated_inspected_vars.add(node.value.id)

        # Propagate taint from project symbols, file reads (`open`/`read_text`/`read_bytes`), and mutated objects.
        tainted: set[str] = set(project_imported_names)

        def _expr_uses_taint_or_io(expr: ast.AST) -> bool:
            for sub in ast.walk(expr):
                if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load) and sub.id in tainted:
                    if not any(
                        isinstance(p, ast.Attribute) and p.value is sub and p.attr in _METADATA_DUNDERS
                        for p in ast.walk(expr)
                    ):
                        return True
                if isinstance(sub, ast.Call):
                    if isinstance(sub.func, ast.Name) and sub.func.id == "open":
                        return True
                    if isinstance(sub.func, ast.Attribute) and sub.func.attr in {"read_text", "read_bytes"}:
                        return True
            return False

        def _walk_stmt_block(stmts: list[ast.stmt]) -> str | None:
            for idx, st in enumerate(stmts):
                if (
                    isinstance(st, ast.Assign)
                    and len(st.targets) == 1
                    and isinstance(st.targets[0], ast.Name)
                    and isinstance(st.value, ast.Call)
                ):
                    lhs = st.targets[0].id
                    call_names = {n.id for n in ast.walk(st.value) if isinstance(n, ast.Name)}
                    if call_names & tainted:
                        # Check if immediately overwritten by an untainted constant before any Load!
                        overwritten = False
                        seen_load = False
                        for later in stmts[idx + 1 :]:
                            if (
                                isinstance(later, ast.Assign)
                                and len(later.targets) == 1
                                and isinstance(later.targets[0], ast.Name)
                                and later.targets[0].id == lhs
                            ):
                                rhs_loads = {
                                    n.id
                                    for n in ast.walk(later.value)
                                    if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
                                }
                                if lhs not in rhs_loads and not seen_load:
                                    overwritten = True
                                break
                            later_loads = {
                                n.id
                                for n in ast.walk(later)
                                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
                            }
                            if lhs in later_loads:
                                seen_load = True
                        if overwritten or (lhs != "_" and lhs not in all_loaded_names):
                            return (
                                "non_diagnostic: probe discarded the return value of project call "
                                f"assigned to {lhs!r} without inspecting, printing, or asserting on it"
                            )
                        tainted.add(lhs)
                elif isinstance(st, ast.Assign):
                    if _expr_uses_taint_or_io(st.value):
                        for tgt in st.targets:
                            for nm in ast.walk(tgt):
                                if isinstance(nm, ast.Name):
                                    tainted.add(nm.id)
                    else:
                        # Untainted assignment overwrites taint on LHS!
                        for tgt in st.targets:
                            if isinstance(tgt, ast.Name):
                                tainted.discard(tgt.id)
                elif isinstance(st, ast.Expr) and isinstance(st.value, ast.Call):
                    fn = st.value.func
                    is_print = isinstance(fn, ast.Name) and fn.id == "print"
                    if not is_print and _expr_uses_taint_or_io(st.value):
                        arg_names = {
                            n.id
                            for a in [*st.value.args, *(kw.value for kw in st.value.keywords)]
                            for n in ast.walk(a)
                            if isinstance(n, ast.Name)
                        }
                        mutated_args = arg_names & mutated_inspected_vars
                        if mutated_args:
                            tainted.update(mutated_args)

                # Recurse into nested statement blocks (`if`, `for`, `while`, `with`, `try`).
                for child_attr in ("body", "orelse", "finalbody"):
                    sub_stmts = getattr(st, child_attr, None)
                    if isinstance(sub_stmts, list):
                        err = _walk_stmt_block([x for x in sub_stmts if isinstance(x, ast.stmt)])
                        if err:
                            return err
                if isinstance(st, ast.Try):
                    try_has_proj_call = any(
                        isinstance(sub, ast.Call) and _expr_uses_taint_or_io(sub)
                        for sub in ast.walk(ast.Module(body=st.body, type_ignores=[]))
                    )
                    for hnd in st.handlers:
                        if try_has_proj_call and hnd.name:
                            tainted.add(hnd.name)
                        err = _walk_stmt_block(hnd.body)
                        if err:
                            return err
            return None

        # Run two passes for fixed-point taint propagation, validating discarded returns on pass 1.
        first_err = _walk_stmt_block(tree.body)
        if first_err is not None:
            return first_err
        _walk_stmt_block(tree.body)

        # For stdout-based checks, verify at least one `print(...)` statement causally depends on
        # `tainted` / IO data or sits inside a non-constant target-dependent branch or typed handler!
        if check.kind in (
            ObservableCheckKind.STDOUT_CONTAINS,
            ObservableCheckKind.STDOUT_NOT_CONTAINS,
            ObservableCheckKind.STDOUT_REGEX,
        ):
            def _has_tainted_print(stmts: list[ast.stmt], *, under_tainted_guard: bool) -> bool:
                for st in stmts:
                    if isinstance(st, ast.Expr) and isinstance(st.value, ast.Call):
                        fn = st.value.func
                        if isinstance(fn, ast.Name) and fn.id == "print":
                            if under_tainted_guard:
                                return True
                            for arg in [*st.value.args, *(kw.value for kw in st.value.keywords)]:
                                if isinstance(arg, ast.IfExp):
                                    if not isinstance(arg.test, ast.Constant) and _expr_uses_taint_or_io(arg.test):
                                        return True
                                elif _expr_uses_taint_or_io(arg):
                                    return True
                    elif isinstance(st, ast.If):
                        cond_tainted = not isinstance(st.test, ast.Constant) and _expr_uses_taint_or_io(st.test)
                        next_guard = under_tainted_guard or cond_tainted
                        if _has_tainted_print(st.body, under_tainted_guard=next_guard):
                            return True
                        if _has_tainted_print(st.orelse, under_tainted_guard=next_guard):
                            return True
                    elif isinstance(st, ast.Try):
                        try_calls_proj = any(
                            isinstance(sub, ast.Call)
                            and not (isinstance(sub.func, ast.Name) and sub.func.id == "print")
                            and _expr_uses_taint_or_io(sub)
                            for sub in ast.walk(ast.Module(body=st.body, type_ignores=[]))
                        )
                        if _has_tainted_print(st.body, under_tainted_guard=under_tainted_guard):
                            return True
                        for hnd in st.handlers:
                            is_typed = hnd.type is not None and not (
                                isinstance(hnd.type, ast.Name) and hnd.type.id in {"Exception", "BaseException"}
                            )
                            if _has_tainted_print(
                                hnd.body,
                                under_tainted_guard=(under_tainted_guard or (try_calls_proj and is_typed)),
                            ):
                                return True
                        if _has_tainted_print(st.orelse, under_tainted_guard=under_tainted_guard):
                            return True
                        if _has_tainted_print(st.finalbody, under_tainted_guard=under_tainted_guard):
                            return True
                    else:
                        for child_attr in ("body", "orelse"):
                            sub_s = getattr(st, child_attr, None)
                            if isinstance(sub_s, list) and _has_tainted_print(
                                [x for x in sub_s if isinstance(x, ast.stmt)],
                                under_tainted_guard=under_tainted_guard,
                            ):
                                return True
                return False

            if not _has_tainted_print(tree.body, under_tainted_guard=False):
                return (
                    "non_diagnostic: probe called project code without inspecting/using its output "
                    "(discarded the return value and printed an independent predetermined string)"
                )

    return None


def assess_experiment_validity(
    experiment: ExperimentPlan,
    tool_result: ToolResult,
    assertion_matched: bool | None,
    hypotheses: list[Hypothesis],
    *,
    require_runtime_trace: bool = False,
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

    is_probe_execution = (
        experiment.tool_name == ToolName.RUN_PROBE
        or tool_result.tool_name == ToolName.RUN_PROBE
        or bool((experiment.probe_code or "").strip())
    )

    if (
        is_probe_execution
        and check.kind in (
            ObservableCheckKind.STDOUT_CONTAINS,
            ObservableCheckKind.STDOUT_NOT_CONTAINS,
            ObservableCheckKind.STDOUT_REGEX,
        )
        and not (tool_result.stdout or "").strip()
        and tool_result.exit_status == 0
    ):
        return (
            ExperimentValidity.NON_DIAGNOSTIC,
            f"non_diagnostic: probe produced empty stdout on {check.kind.value} check",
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

    # Check 2b: Ad-hoc `run_command` with `python -c` / `-uc` (or string argv) must NOT bypass `run_probe` witness gates.
    if experiment.tool_name == ToolName.RUN_COMMAND or tool_result.tool_name == ToolName.RUN_COMMAND:
        for raw_argv in (tool_result.validated_arguments.get("argv"), experiment.tool_arguments.get("argv")):
            if not raw_argv:
                continue
            if isinstance(raw_argv, str):
                try:
                    tokens = shlex.split(raw_argv, posix=True)
                except ValueError:
                    tokens = raw_argv.split()
            elif isinstance(raw_argv, list):
                tokens = [str(x) for x in raw_argv]
            else:
                tokens = []
            c_idx: int | None = None
            for ti, tok in enumerate(tokens):
                if tok == "-c" or (
                    tok.startswith("-")
                    and not tok.startswith("--")
                    and len(tok) >= 2
                    and tok.endswith("c")
                    and all(ch.isalpha() for ch in tok[1:])
                ):
                    c_idx = ti
                    break
            if c_idx is not None:
                inline_code = tokens[c_idx + 1] if c_idx + 1 < len(tokens) else ""
                ast_issue = _validate_probe_ast(inline_code, check, require_project_interaction=True)
                if ast_issue is not None:
                    return (ExperimentValidity.NON_DIAGNOSTIC, ast_issue)
                if require_runtime_trace:
                    return (
                        ExperimentValidity.NON_DIAGNOSTIC,
                        "non_diagnostic: inline `python -c` via run_command lacks a runtime execution witness; use run_probe",
                    )

    # Check 3: Probe static AST + fail-closed dynamic runtime execution trace witness (`sys.setprofile`).
    trace = tool_result.execution_trace
    has_live_trace = isinstance(trace, dict)

    if is_probe_execution and require_runtime_trace and not has_live_trace:
        return (
            ExperimentValidity.NON_DIAGNOSTIC,
            "non_diagnostic: missing runtime execution witness (probe exited abnormally or bypassed profiler)",
        )

    if is_probe_execution and experiment.probe_code:
        ast_issue = _validate_probe_ast(
            experiment.probe_code,
            check,
            require_project_interaction=(has_live_trace or require_runtime_trace),
        )
        if ast_issue is not None:
            return (ExperimentValidity.NON_DIAGNOSTIC, ast_issue)

    if is_probe_execution and has_live_trace:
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

        # If zero functions inside workspace ran (import-only decoy), allow ONLY if probe AST
        # explicitly reads an attribute on an imported workspace module (e.g. `settings.TIMEOUT`)
        # or inspects an imported module via `importlib.import_module`!
        if not exec_funcs:
            reads_project_module_attr = False
            if experiment.probe_code:
                try:
                    ptree = ast.parse(experiment.probe_code)
                    proj_aliases: set[str] = set()
                    uses_importlib = False
                    for n in ast.walk(ptree):
                        if isinstance(n, ast.Import):
                            for al in n.names:
                                top = al.name.split(".")[0]
                                if top and top not in _STDLIB_AND_TEST_TOP_MODULES:
                                    proj_aliases.add(al.asname or top)
                        elif isinstance(n, ast.ImportFrom):
                            top = (n.module or "").split(".")[0]
                            if n.level > 0 or (top and top not in _STDLIB_AND_TEST_TOP_MODULES):
                                for al in n.names:
                                    if al.name != "*":
                                        proj_aliases.add(al.asname or al.name)
                        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
                            if isinstance(n.func.value, ast.Name) and n.func.value.id == "importlib" and n.func.attr == "import_module":
                                uses_importlib = True
                    _META_DUNDERS = {
                        "__name__", "__file__", "__doc__", "__package__", "__spec__",
                        "__loader__", "__cached__", "__all__", "__dict__", "__version__",
                    }
                    attr_parents = {
                        n.value for n in ast.walk(ptree) if isinstance(n, ast.Attribute)
                    }
                    def _is_real_proj_attr(node: ast.AST) -> bool:
                        if not isinstance(node, ast.Attribute) or node in attr_parents:
                            return False
                        if node.attr in _META_DUNDERS:
                            return False
                        cur: ast.AST = node
                        while isinstance(cur, ast.Attribute):
                            cur = cur.value
                        return isinstance(cur, ast.Name) and cur.id in proj_aliases

                    reads_project_module_attr = uses_importlib or any(
                        _is_real_proj_attr(n) for n in ast.walk(ptree)
                    )
                except SyntaxError:
                    reads_project_module_attr = False
            if not reads_project_module_attr:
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
        if hyp.is_unknown_placeholder or hyp.id == "H_UNK":
            p_match = DEFAULT_NEUTRAL_LIKELIHOOD
        else:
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
