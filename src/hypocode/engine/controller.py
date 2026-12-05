"""Explicit 11-state scientific debugging controller shared by Strategies B and C."""

from __future__ import annotations

import ast
import json
import os
import random
import re
import shlex
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Literal

from hypocode.contracts import (
    DatasetSourceType,
    DatasetSplit,
    EventCallback,
    EventType,
    EvidenceRecord,
    ExperimentPlan,
    ExperimentStatus,
    ExperimentValidity,
    FinalStatus,
    Hypothesis,
    HypothesisStatus,
    IndependentVerifierCallback,
    InvestigationBudget,
    InvestigationReport,
    ModelProviderProtocol,
    ModelResponse,
    PatchEdit,
    RunControl,
    RunMetrics,
    StrategyName,
    ToolExecutorProtocol,
    ToolName,
    ToolResult,
    VerificationSummary,
    WorkflowPhase,
)
from hypocode.engine.events import EventRecorder
from hypocode.engine.evidence import (
    assess_experiment_validity,
    evaluate_observable_check,
    update_hypotheses_with_evidence,
)
from hypocode.engine.experiments import (
    mark_remaining_candidates_skipped,
    parse_candidate_experiments,
)
from hypocode.engine.hypotheses import (
    build_hypotheses_from_payload,
    find_supported_hypothesis,
    should_revise_hypotheses,
)
from hypocode.engine.information_gain import rank_experiments, score_experiment
from hypocode.providers.base import ProviderError

SelectionMode = Literal[
    "information_gain",
    "damped_eig_cost",
    "llm",
    "eig_only",
    "cheapest_first",
    "random",
]

_LINE_NUMBER_PREFIX_RE = re.compile(r"^\s*(\d+)\s*(?:\||:|\t) ?(.*)$")
_DIFF_FILE_RE = re.compile(r"^(?:diff --git a/(.+?) b/(.+?)|\+\+\+ b/(.+?)|--- a/(.+?))$")
_PYTEST_FAILED_COUNT_RE = re.compile(r"(\d+)\s+failed\b", re.IGNORECASE)
_TRACEBACK_PATH_RE = re.compile(r'File "([^"]+\.py)"')
_BENIGN_PY_WARNING_LINE_RE = re.compile(
    r"^[^\n]*?:\d+:\s*(?:SyntaxWarning|DeprecationWarning|PendingDeprecationWarning|ResourceWarning):",
    re.IGNORECASE,
)
_DOTTED_IDENT_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+)\b")
_IDENT_TOKEN_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]{2,})\b")
_TEST_FILE_TOKEN_RE = re.compile(r"([A-Za-z0-9_./\\-]+test[A-Za-z0-9_./\\-]*\.py)\b")
_PYTHON_IMPORT_RE = re.compile(
    r"^\s*(?:from\s+([A-Za-z_][A-Za-z0-9_.]*)\s+import\s+([^\n#]+)|import\s+([A-Za-z_][A-Za-z0-9_.,\s]*))",
    re.MULTILINE,
)
_GENERIC_STOP_TOKENS: frozenset[str] = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "when",
        "from",
        "that",
        "this",
        "into",
        "instead",
        "returns",
        "return",
        "true",
        "false",
        "none",
        "null",
        "pytest",
        "unittest",
        "python",
        "test",
        "tests",
        "assert",
        "assertionerror",
        "error",
        "failed",
        "line",
        "file",
        "def",
        "class",
        "self",
    }
)


class _CancelledRunError(Exception):
    """Raised internally when RunControl signals cancellation."""


class _BudgetExhaustedError(Exception):
    """Raised internally when a bounded investigation budget is reached."""


class _BlockedEnvironmentError(Exception):
    """Raised internally when execution isolation or environment prerequisites are blocked."""


def split_command_argv(command: str) -> list[str]:
    """Parse a command string into an argument vector without shell expansion."""
    stripped = command.strip()
    if not stripped:
        return []
    if os.name == "nt":
        parts = shlex.split(stripped, posix=False)
        cleaned: list[str] = []
        for token in parts:
            if len(token) >= 2 and token[0] == token[-1] and token[0] in ("'", '"'):
                cleaned.append(token[1:-1])
            else:
                cleaned.append(token)
        return cleaned
    return shlex.split(stripped, posix=True)


_SOURCE_EXTENSIONS: tuple[str, ...] = (
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".go",
    ".rs",
    ".java",
    ".kt",
    ".cs",
    ".c",
    ".cpp",
    ".h",
    ".hpp",
    ".rb",
    ".php",
)


def is_test_file_path(file_path: str) -> bool:
    """Return True if ``file_path`` refers to a test module, conftest, or test directory."""
    norm = file_path.strip().replace("\\", "/").lstrip("./")
    if not norm:
        return False
    p = PurePosixPath(norm)
    name = p.name
    name_low = name.lower()
    lower_parts = {part.lower() for part in p.parts[:-1]}
    if lower_parts & {"tests", "test", "hidden_tests", "__tests__", "spec"}:
        return True
    return (
        (name_low.startswith("test_") and name_low.endswith(".py"))
        or name_low.endswith("_test.py")
        or name_low == "conftest.py"
        or name_low.endswith((".test.ts", ".spec.ts", ".test.tsx", ".spec.tsx", ".test.js", ".spec.js", "_test.go"))
    )


def extract_diff_paths(diff_text: str) -> list[str]:
    """Extract modified or deleted relative file paths from a unified git diff."""
    paths: set[str] = set()
    for line in diff_text.splitlines():
        m = _DIFF_FILE_RE.match(line.strip())
        if not m:
            continue
        for group in m.groups():
            if group and group != "/dev/null":
                paths.add(group.strip().replace("\\", "/").lstrip("./"))
    return sorted(paths)


def find_tampered_test_files(
    patch_payload: dict[str, Any] | None = None,
    affected_files: list[str] | None = None,
    diff_text: str = "",
) -> list[str]:
    """Identify any test files targeted or mutated by a proposed repair patch."""
    candidates: set[str] = set()
    if isinstance(patch_payload, dict):
        fp = patch_payload.get("file_path")
        if isinstance(fp, str) and fp.strip():
            candidates.add(fp.strip())
        patches = patch_payload.get("patches")
        if isinstance(patches, list):
            for item in patches:
                if isinstance(item, dict) and isinstance(item.get("file_path"), str):
                    candidates.add(item["file_path"].strip())
        udiff = patch_payload.get("unified_diff")
        if isinstance(udiff, str) and udiff.strip():
            candidates.update(extract_diff_paths(udiff))

    for af in affected_files or []:
        if isinstance(af, str) and af.strip():
            candidates.add(af.strip())

    if diff_text:
        candidates.update(extract_diff_paths(diff_text))

    return sorted(
        {
            p.replace("\\", "/").lstrip("./")
            for p in candidates
            if is_test_file_path(p)
        }
    )


def normalize_read_file_output(stdout: str) -> str:
    """Strip sequential line-number prefixes from ``read_file`` output when present."""
    if not stdout:
        return ""
    raw_lines = stdout.splitlines()
    non_empty_checked = 0
    expected_num: int | None = None
    stripped_lines: list[str] = []

    for line in raw_lines:
        if not line.strip():
            stripped_lines.append(line)
            if expected_num is not None:
                expected_num += 1
            continue
        m = _LINE_NUMBER_PREFIX_RE.match(line)
        if not m:
            return stdout
        num = int(m.group(1))
        if expected_num is not None and num != expected_num:
            return stdout
        expected_num = num + 1
        non_empty_checked += 1
        stripped_lines.append(m.group(2))

    if non_empty_checked == 0:
        return stdout
    trailing_newline = "\n" if stdout.endswith("\n") else ""
    return "\n".join(stripped_lines) + trailing_newline


def parse_list_files_output(stdout: str) -> list[str]:
    """Parse relative workspace file paths from ``list_files`` stdout."""
    text = (stdout or "").strip()
    if not text:
        return []
    if text.startswith("[") or text.startswith("{"):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return [
                    str(x).replace("\\", "/").lstrip("./")
                    for x in parsed
                    if isinstance(x, str) and not str(x).endswith("/")
                ]
            if isinstance(parsed, dict) and isinstance(parsed.get("files"), list):
                return [
                    str(x).replace("\\", "/").lstrip("./")
                    for x in parsed["files"]
                    if isinstance(x, str) and not str(x).endswith("/")
                ]
        except json.JSONDecodeError:
            pass

    files: list[str] = []
    for raw_line in text.splitlines():
        item = raw_line.strip().lstrip("-* ").strip()
        if not item or item.endswith("/") or item.startswith("#"):
            continue
        norm = item.replace("\\", "/").lstrip("./")
        if norm and (" " not in norm or norm.endswith(".py")):
            files.append(norm)
    return files


def count_regression_failures(output_text: str, exit_status: int) -> int:
    """Extract failure count from pytest/unittest output or default to 1 on non-zero exit."""
    if exit_status == 0:
        return 0
    m = _PYTEST_FAILED_COUNT_RE.search(output_text or "")
    if m:
        return max(1, int(m.group(1)))
    return 1


def strip_benign_python_warnings(output_text: str) -> str:
    """Remove unrelated SyntaxWarning/DeprecationWarning lines so they do not pollute file ranking."""
    if not output_text:
        return ""
    cleaned: list[str] = []
    skip_echo = False
    for line in output_text.splitlines():
        if _BENIGN_PY_WARNING_LINE_RE.match(line.strip()):
            skip_echo = True
            continue
        if skip_echo and line.startswith("  ") and not line.lstrip().startswith("File "):
            skip_echo = False
            continue
        skip_echo = False
        cleaned.append(line)
    return "\n".join(cleaned)


def extract_candidate_symbols(
    bug_report: str = "",
    reproduction_command: str = "",
    reproduction_output: str = "",
    test_source: str = "",
) -> tuple[list[str], list[str]]:
    """Extract candidate `(module_relpaths, symbol_names)` from bug context and failing test text."""
    clean_repro = strip_benign_python_warnings(reproduction_output)
    combined = "\n".join(x for x in (bug_report, reproduction_command, clean_repro[:4000]) if x)
    module_hints: list[str] = []
    symbols: list[str] = []

    def _add_mod(mod_dotted: str) -> None:
        cleaned = mod_dotted.strip().strip(".")
        if not cleaned:
            return
        parts = [p for p in cleaned.split(".") if p]
        for end_i in range(len(parts), 0, -1):
            cand = "/".join(parts[:end_i]) + ".py"
            if cand not in module_hints:
                module_hints.append(cand)
            init_cand = "/".join(parts[:end_i]) + "/__init__.py"
            if init_cand not in module_hints:
                module_hints.append(init_cand)

    def _add_sym(sym: str) -> None:
        s = sym.strip()
        if len(s) < 3 or s.lower() in _GENERIC_STOP_TOKENS or s.isdigit():
            return
        if s.startswith("test_") or s.startswith("Test"):
            return
        if s not in symbols:
            symbols.append(s)

    for m in _DOTTED_IDENT_RE.finditer(combined):
        dotted = m.group(1)
        if dotted.lower().endswith(".py"):
            rel = dotted.replace("\\", "/").lstrip("./")
            if rel not in module_hints:
                module_hints.append(rel)
            continue
        segs = dotted.split(".")
        _add_mod(dotted)
        if len(segs) >= 2:
            _add_mod(".".join(segs[:-1]))
        for seg in reversed(segs[-2:]):
            _add_sym(seg)

    if test_source:
        for imp_m in _PYTHON_IMPORT_RE.finditer(test_source):
            from_mod, imported_names, plain_mods = imp_m.groups()
            if from_mod:
                _add_mod(from_mod)
                for raw_item in (imported_names or "").split(","):
                    base = raw_item.strip().split(" as ")[0].strip(" ()")
                    if base and base != "*":
                        _add_sym(base)
                        _add_mod(f"{from_mod}.{base}")
            elif plain_mods:
                for raw_mod in plain_mods.split(","):
                    base_mod = raw_mod.strip().split(" as ")[0].strip()
                    if base_mod:
                        _add_mod(base_mod)

    for tok_m in _IDENT_TOKEN_RE.finditer(f"{bug_report}\n{reproduction_command}"):
        tok = tok_m.group(1)
        if "_" in tok or any(c.isupper() for c in tok[1:]) or tok.startswith("_"):
            _add_sym(tok)

    # Also capture snake_case / CamelCase function references in reproduction_output assertions
    for tok_m in _IDENT_TOKEN_RE.finditer(clean_repro[:3000]):
        tok = tok_m.group(1)
        if ("_" in tok or any(c.isupper() for c in tok[1:])) and not tok.lower().startswith("pytest"):
            _add_sym(tok)

    return module_hints, symbols[:20]


def rank_relevant_files(
    file_list: list[str],
    *,
    bug_report: str = "",
    reproduction_command: str = "",
    reproduction_output: str = "",
    test_source: str = "",
    limit: int = 40,
) -> list[str]:
    """Rank workspace files by lexical, traceback, and import relevance for large repositories."""
    if not file_list:
        return []

    clean_repro = strip_benign_python_warnings(reproduction_output)
    mod_hints, symbols = extract_candidate_symbols(
        bug_report=bug_report,
        reproduction_command=reproduction_command,
        reproduction_output=clean_repro,
        test_source=test_source,
    )
    tb_paths = [p.replace("\\", "/") for p in _TRACEBACK_PATH_RE.findall(clean_repro)]
    sym_low = {s.lower() for s in symbols}
    word_tokens = {
        m.group(1).lower()
        for m in _IDENT_TOKEN_RE.finditer(f"{bug_report}\n{reproduction_command}")
        if m.group(1).lower() not in _GENERIC_STOP_TOKENS
    }
    for s in list(sym_low):
        for piece in s.split("_"):
            if len(piece) >= 3 and piece not in _GENERIC_STOP_TOKENS:
                word_tokens.add(piece)

    scored: list[tuple[float, int, str]] = []
    for idx, raw_path in enumerate(file_list):
        norm = raw_path.replace("\\", "/").lstrip("./")
        low = norm.lower()
        p = PurePosixPath(norm)
        stem_low = p.stem.lower()
        score = 0.0

        is_src = any(low.endswith(ext) for ext in _SOURCE_EXTENSIONS) and not is_test_file_path(norm)
        if is_src:
            score += 5.0
        if low.startswith(("devscripts/", "docs/", "doc/", "examples/", ".github/")):
            score -= 8.0

        for tb in tb_paths:
            tb_low = tb.lower()
            if tb_low == low or tb_low.endswith("/" + low):
                score += 120.0 if is_src else 35.0
                break

        for mh in mod_hints:
            mh_low = mh.lower()
            if low == mh_low or low.endswith("/" + mh_low):
                score += 95.0
                break

        if stem_low in sym_low or stem_low.lstrip("_") in sym_low:
            score += 45.0

        path_pieces = {
            seg
            for part in p.parts
            for seg in PurePosixPath(part).stem.lower().split("_")
            if len(seg) >= 3
        }
        overlap = path_pieces & word_tokens
        score += 14.0 * len(overlap)

        if stem_low in ("common", "utils", "core", "main", "base", "resolver", "loader") and is_src:
            score += 4.0

        scored.append((score, idx, norm))

    scored.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in scored[: max(1, limit)]]


def extract_focused_file_snippet(
    path: str,
    content: str,
    max_chars: int,
    focus_symbols: list[str] | tuple[str, ...] = (),
    reproduction_output: str = "",
) -> str:
    """Extract line-aligned source window(s) focused on candidate symbols (plus enclosing class __init__) or tracebacks."""
    if len(content) <= max_chars:
        return content

    # Attempt multi-symbol + enclosing-class `__init__` AST-aligned extraction for Python files first
    if path.endswith(".py") and focus_symbols:
        try:
            tree = ast.parse(content)
            lines = content.splitlines(keepends=True)
            n_lines = len(lines)
            wanted_pairs: list[tuple[str | None, str]] = []
            for sym in focus_symbols:
                s = sym.replace("::", ".").strip()
                if not s:
                    continue
                parts = [p.strip() for p in s.split(".") if p.strip()]
                if len(parts) >= 2:
                    wanted_pairs.append((parts[-2], parts[-1]))
                elif len(parts) == 1:
                    wanted_pairs.append((None, parts[0]))

            spans: list[tuple[int, int]] = []  # 1-based inclusive line ranges
            matched_classes: list[ast.ClassDef] = []

            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if any(cls_n is None and node.name == fn_n for cls_n, fn_n in wanted_pairs):
                        end_ln = getattr(node, "end_lineno", node.lineno)
                        spans.append((max(1, node.lineno - 3), min(n_lines, end_ln + 2)))
                elif isinstance(node, ast.ClassDef):
                    if any(node.name == fn_n for _, fn_n in wanted_pairs):
                        end_ln = getattr(node, "end_lineno", node.lineno)
                        spans.append((max(1, node.lineno - 2), min(n_lines, min(node.lineno + 90, end_ln))))
                    for sub in node.body:
                        if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            if any(
                                (cls_n is None or cls_n == node.name) and sub.name == fn_n
                                for cls_n, fn_n in wanted_pairs
                            ):
                                end_ln = getattr(sub, "end_lineno", sub.lineno)
                                spans.append((max(1, sub.lineno - 2), min(n_lines, end_ln + 2)))
                                if node not in matched_classes:
                                    matched_classes.append(node)

            # When a method on a large class is targeted (e.g. `tqdm.__len__` or `tqdm.__enter__`),
            # include the enclosing class signature + `__init__` so instance attribute contracts are visible!
            for cls_node in matched_classes[:1]:
                spans.append((cls_node.lineno, min(n_lines, cls_node.lineno + 3)))
                for sub in cls_node.body:
                    if isinstance(sub, ast.FunctionDef) and sub.name == "__init__":
                        init_end = getattr(sub, "end_lineno", sub.lineno)
                        spans.append((sub.lineno, min(n_lines, min(sub.lineno + 85, init_end))))
                        break

            if spans:
                # Prioritize primary matched spans, sort & merge overlapping line intervals
                capped_spans = spans[:5]
                capped_spans.sort(key=lambda iv: (iv[0], iv[1]))
                merged: list[list[int]] = []
                for s_ln, e_ln in capped_spans:
                    if merged and s_ln <= merged[-1][1] + 4:
                        merged[-1][1] = max(merged[-1][1], e_ln)
                    else:
                        merged.append([s_ln, e_ln])

                header_chars = min(750, max_chars // 7)
                header_lines: list[str] = []
                used_chars = 0
                header_end_ln = 0
                for idx, ln_txt in enumerate(lines, start=1):
                    if used_chars + len(ln_txt) > header_chars:
                        break
                    header_lines.append(ln_txt)
                    used_chars += len(ln_txt)
                    header_end_ln = idx

                chunks: list[str] = ["".join(header_lines).rstrip("\n")]
                rem_budget = max_chars - len(chunks[0])
                for s_ln, e_ln in merged:
                    adj_s = max(header_end_ln + 1, s_ln)
                    if adj_s > e_ln:
                        continue
                    sep = f"\n# ... [omitted lines up to L{adj_s}] ...\n"
                    blk = "".join(lines[adj_s - 1 : e_ln]).rstrip("\n")
                    if len(sep) + len(blk) <= rem_budget:
                        chunks.append(sep + blk)
                        rem_budget -= len(sep) + len(blk)
                    elif rem_budget > len(sep) + 250:
                        chunks.append(sep + blk[: rem_budget - len(sep)])
                        break
                if len(chunks) > 1:
                    return "".join(chunks)
        except SyntaxError:
            pass

    anchor_idx = -1
    for sym in focus_symbols:
        clean_sym = sym.split(".")[-1].strip()
        if not clean_sym:
            continue
        for pat in (
            f"def {clean_sym}(",
            f"def {clean_sym} ",
            f"async def {clean_sym}(",
            f"class {clean_sym}(",
            f"class {clean_sym}:",
            f"function {clean_sym}",
            f"{clean_sym}(",
        ):
            pos = content.find(pat)
            if pos != -1:
                anchor_idx = pos
                break
        if anchor_idx != -1:
            break

    if anchor_idx == -1 and reproduction_output:
        fname = PurePosixPath(path).name
        tb_line_match = re.search(
            rf'(?:{re.escape(fname)}"?,\s*line\s*(\d+)|{re.escape(fname)}:(\d+))',
            reproduction_output,
        )
        if tb_line_match:
            line_no = int(tb_line_match.group(1) or tb_line_match.group(2))
            lines = content.splitlines(keepends=True)
            if 1 <= line_no <= len(lines):
                anchor_idx = sum(len(ln) for ln in lines[: max(0, line_no - 1)])

    if anchor_idx <= max_chars // 2:
        return content[:max_chars]

    # Expand anchor backward if the matched function delegates immediately to an adjacent
    # intra-file helper `def _helper(` defined earlier in the same module (e.g. `_match_one`
    # above `match_str` or `valid_hook`/`find_hook` near `run_hook`).
    body_preview = content[anchor_idx : min(len(content), anchor_idx + 1800)]
    called_helpers = [
        m.group(1)
        for m in re.finditer(r"\b([A-Za-z_][A-Za-z0-9_]{2,})\s*\(", body_preview)
        if m.group(1) not in _GENERIC_STOP_TOKENS
    ]
    earliest_related = anchor_idx
    for helper_name in called_helpers[:6]:
        h_pos = content.find(f"def {helper_name}(")
        if h_pos != -1 and h_pos < anchor_idx and (anchor_idx - h_pos) <= int(max_chars * 0.65):
            earliest_related = min(earliest_related, h_pos)

    header_budget = min(1000, max_chars // 6)
    marker = "\n# ... [omitted middle lines] ...\n"
    window_budget = max(400, max_chars - header_budget - len(marker))
    effective_anchor = earliest_related
    back_pad = min(1200, window_budget // 3)
    win_start = max(header_budget, effective_anchor - back_pad)
    nl_pos = content.rfind("\n", header_budget, win_start)
    if nl_pos != -1:
        win_start = nl_pos + 1
    win_end = min(len(content), win_start + window_budget)
    return content[:header_budget].rstrip("\n") + marker + content[win_start:win_end]


class InvestigationController:
    """11-state finite-state controller for scientific hypothesis-driven debugging."""

    def __init__(
        self,
        *,
        strategy: StrategyName,
        selection_mode: SelectionMode,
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
        initial_snapshot: dict[str, Any] | None = None,
        random_seed: int = 42,
        diagnostic_only: bool = False,
    ) -> None:
        self.strategy = strategy
        self.selection_mode: SelectionMode = selection_mode
        self._initial_snapshot = initial_snapshot
        self._rng = random.Random(random_seed)
        self.diagnostic_only = bool(diagnostic_only)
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
        self.run_id = run_id or f"run-{uuid.uuid4().hex[:10]}"
        self.run_control = run_control or RunControl()
        self.independent_verifier = independent_verifier

        self.run_artifacts_dir.mkdir(parents=True, exist_ok=True)
        self._events_path = self.run_artifacts_dir / "events.jsonl"
        self._recorder = EventRecorder(
            self.run_id,
            self._events_path,
            is_scripted_provider=bool(self.provider.is_scripted),
            on_event=on_event,
        )

        self._phase: WorkflowPhase = WorkflowPhase.INITIALIZE
        self._started_at: str = datetime.now(timezone.utc).isoformat()
        self._start_perf: float = time.perf_counter()

        # Tracked investigation artifacts & state
        self._file_list: list[str] = []
        self._workspace_files: dict[str, str] = {}
        self._reproduction_test_snippet: str = ""
        self._candidate_symbols: list[str] = []
        self._reproduction_output: str = ""
        self._reproduction_evidence_ref: str | None = None
        self._hypotheses: list[Hypothesis] = []
        self._experiments: list[ExperimentPlan] = []
        self._evidence_records: list[EvidenceRecord] = []
        self._selected_experiment_id: str | None = None
        self._last_experiment_result: ToolResult | None = None
        self._revision_round: int = 0
        self._repair_attempts: int = 0
        self._format_retry_count: int = 0
        self._executed_probe_fingerprints: set[str] = set()
        self._failed_patches: list[dict[str, Any]] = []
        self._last_verification_feedback: str = ""

        # Final outcomes & metrics
        self._final_status: FinalStatus = FinalStatus.INCONCLUSIVE
        self._status_reason: str = ""
        self._final_patch: str = ""
        self._root_cause_explanation: str = ""
        self._suspected_files: list[str] = []
        self._suspected_functions: list[str] = []
        self._visible_verification: VerificationSummary | None = None
        self._independent_verification: VerificationSummary | None = None

        self._experiments_executed: int = 0
        self._tool_calls: int = 0
        self._model_calls: int = 0
        self._source_code_edits: int = 0
        self._time_to_supported_seconds: float | None = None
        self._input_tokens: int | None = None
        self._output_tokens: int | None = None
        self._total_tokens: int | None = None
        self._estimated_cost_usd: float | None = None
        self._regression_failures: int = 0

    def run(self) -> InvestigationReport:
        """Execute the 11-state finite-state investigation loop until ``REPORT``."""
        self._started_at = datetime.now(timezone.utc).isoformat()
        self._start_perf = time.perf_counter()

        try:
            while self._phase != WorkflowPhase.REPORT:
                self._checkpoint()
                self._check_wall_and_token_budget()

                if self._phase == WorkflowPhase.INITIALIZE:
                    self._handle_initialize()
                elif self._phase == WorkflowPhase.REPRODUCE:
                    self._handle_reproduce()
                elif self._phase == WorkflowPhase.HYPOTHESIZE:
                    self._handle_hypothesize()
                elif self._phase == WorkflowPhase.PLAN_EXPERIMENTS:
                    self._handle_plan_experiments()
                elif self._phase == WorkflowPhase.SELECT_EXPERIMENT:
                    self._handle_select_experiment()
                elif self._phase == WorkflowPhase.EXECUTE:
                    self._handle_execute()
                elif self._phase == WorkflowPhase.UPDATE_EVIDENCE:
                    self._handle_update_evidence()
                elif self._phase == WorkflowPhase.DECIDE:
                    self._handle_decide()
                elif self._phase == WorkflowPhase.REPAIR:
                    self._handle_repair()
                elif self._phase == WorkflowPhase.VERIFY:
                    self._handle_verify()
                else:
                    self._transition(WorkflowPhase.REPORT)

        except _CancelledRunError as exc:
            self.tool_executor.cleanup_probes()
            self._final_status = FinalStatus.CANCELLED
            self._status_reason = str(exc)
            self._transition(WorkflowPhase.REPORT)
        except _BlockedEnvironmentError as exc:
            self.tool_executor.cleanup_probes()
            self._final_status = FinalStatus.BLOCKED
            self._status_reason = str(exc)
            self._transition(WorkflowPhase.REPORT)
        except _BudgetExhaustedError as exc:
            self.tool_executor.cleanup_probes()
            self._experiments = mark_remaining_candidates_skipped(self._experiments)
            if self._repair_attempts > 0 and self._visible_verification is not None and not self._visible_verification.passed:
                self._final_status = FinalStatus.FAILED_VERIFICATION
            elif self._repair_attempts > 0 and self._independent_verification is not None and not self._independent_verification.passed:
                self._final_status = FinalStatus.FAILED_VERIFICATION
            else:
                self._final_status = FinalStatus.INCONCLUSIVE
            self._status_reason = str(exc)
            self._transition(WorkflowPhase.REPORT)
        except ProviderError as exc:
            self.tool_executor.cleanup_probes()
            self._recorder.emit(
                self._phase,
                EventType.RUN_ERROR,
                f"Provider infrastructure error: {exc}",
                {"error": str(exc), "phase": self._phase.value},
            )
            self._final_status = FinalStatus.INFRASTRUCTURE_ERROR
            self._status_reason = f"Provider error in {self._phase.value}: {exc}"
            self._transition(WorkflowPhase.REPORT)
        except Exception as exc:
            self.tool_executor.cleanup_probes()
            self._recorder.emit(
                self._phase,
                EventType.RUN_ERROR,
                f"Unexpected runtime error: {exc}",
                {"error": str(exc), "phase": self._phase.value},
            )
            self._final_status = FinalStatus.INFRASTRUCTURE_ERROR
            self._status_reason = f"Unexpected infrastructure error in {self._phase.value}: {exc}"
            self._transition(WorkflowPhase.REPORT)

        return self._handle_report()

    # ------------------------------------------------------------------
    # FSM State Handlers
    # ------------------------------------------------------------------

    def _handle_initialize(self) -> None:
        self._recorder.emit(
            WorkflowPhase.INITIALIZE,
            EventType.RUN_STARTED,
            f"Starting {self.strategy.value} investigation for {self.case_id}.",
            {
                "strategy": self.strategy.value,
                "selection_mode": self.selection_mode,
                "case_id": self.case_id,
                "split": self.split.value,
                "provider_kind": self.provider.provider_kind.value,
                "model_name": self.provider.model_name,
                "is_scripted_provider": bool(self.provider.is_scripted),
                "bug_report": self.bug_report,
                "reproduction_command": self.reproduction_command,
            },
        )
        self._transition(WorkflowPhase.REPRODUCE)

    def _handle_reproduce(self) -> None:
        list_res = self._invoke_tool(
            ToolName.LIST_FILES,
            {"directory": ".", "pattern": "*", "max_depth": 4},
        )
        if list_res.error_info and list_res.error_info.lower().startswith("blocked"):
            raise _BlockedEnvironmentError(list_res.error_info)
        list_raw = self._read_untruncated_file_text(list_res) if list_res.evidence_artifact_ref else list_res.stdout
        self._file_list = parse_list_files_output(list_raw or list_res.stdout)

        repro_res = self._invoke_tool(
            ToolName.RUN_COMMAND,
            {
                "argv": split_command_argv(self.reproduction_command),
                "timeout_seconds": self.budget.command_timeout_seconds,
            },
        )
        if repro_res.error_info and repro_res.error_info.lower().startswith("blocked"):
            raise _BlockedEnvironmentError(repro_res.error_info)

        self._reproduction_evidence_ref = repro_res.evidence_artifact_ref
        self._reproduction_output = (
            f"STDOUT:\n{repro_res.stdout}\nSTDERR:\n{repro_res.stderr}".strip()
        )

        repro_ev = EvidenceRecord(
            evidence_id="EV-REPRO",
            experiment_id=None,
            stage=WorkflowPhase.REPRODUCE,
            summary=(
                f"Reproduction command exited with status {repro_res.exit_status}."
            ),
            artifact_ref=repro_res.evidence_artifact_ref,
            invocation_id=repro_res.invocation_id,
            exit_status=repro_res.exit_status,
            observed_outcome=(
                "reproduced_failure" if repro_res.exit_status != 0 else "unreproducible_zero_exit"
            ),
        )
        self._evidence_records.append(repro_ev)

        reproduced = repro_res.exit_status != 0
        self._recorder.emit(
            WorkflowPhase.REPRODUCE,
            EventType.BUG_REPRODUCED,
            (
                f"Failure reproduced (exit={repro_res.exit_status})."
                if reproduced
                else "Reproduction command succeeded (exit=0); bug is unreproducible."
            ),
            {
                "reproduced": reproduced,
                "exit_status": repro_res.exit_status,
                "artifact_ref": repro_res.evidence_artifact_ref,
                "reproduction_evidence_ref": repro_res.evidence_artifact_ref,
                "evidence": repro_ev.model_dump(mode="json"),
                "tool_result": repro_res.model_dump(mode="json"),
                "stdout": repro_res.stdout,
                "stderr": repro_res.stderr,
            },
        )

        if not reproduced:
            self._final_status = FinalStatus.UNREPRODUCIBLE
            self._status_reason = (
                "Reproduction command exited with status 0; reported bug could not be reproduced."
            )
            self._transition(WorkflowPhase.REPORT)
            return

        # Pre-read relevant source files when tool budget comfortably allows.
        self._preload_relevant_source_files()
        if (
            self._initial_snapshot is not None
            and isinstance(self._initial_snapshot.get("hypotheses"), list)
            and isinstance(self._initial_snapshot.get("experiments"), list)
        ):
            self._hypotheses = [
                Hypothesis.model_validate(h) for h in self._initial_snapshot["hypotheses"]
            ]
            seeded_exps = [
                score_experiment(ExperimentPlan.model_validate(e), self._hypotheses)
                for e in self._initial_snapshot["experiments"]
            ]
            self._experiments = seeded_exps
            self._recorder.emit(
                WorkflowPhase.HYPOTHESIZE,
                EventType.HYPOTHESES_GENERATED,
                f"Loaded {len(self._hypotheses)} snapshot hypotheses (revision_round=0).",
                {
                    "revision_round": 0,
                    "hypotheses": [h.model_dump(mode="json") for h in self._hypotheses],
                    "from_snapshot": True,
                },
            )
            self._recorder.emit(
                WorkflowPhase.PLAN_EXPERIMENTS,
                EventType.EXPERIMENTS_PLANNED,
                f"Loaded {len(self._experiments)} snapshot candidate experiments.",
                {
                    "experiments": [e.model_dump(mode="json") for e in self._experiments],
                    "all_experiments": [e.model_dump(mode="json") for e in self._experiments],
                    "from_snapshot": True,
                },
            )
            self._initial_snapshot = None
            self._transition(WorkflowPhase.SELECT_EXPERIMENT)
            return
        self._transition(WorkflowPhase.HYPOTHESIZE)

    def _handle_hypothesize(self) -> None:
        system_prompt = (
            "You are HypoCode's scientific root-cause hypothesis generator. "
            "Treat the bug report and reproduction test assertions as ground-truth requirements "
            "(NEVER hypothesize that a test file is wrong; in pytest `assert actual == expected`, the LEFT value in `AssertionError: assert X == Y` is the buggy actual return value and the RIGHT value in the test source is the expected value). "
            "Suspect distinct production modules and cross-file caller/callee contracts. "
            "Propose up to 3 distinct, competing, falsifiable root-cause hypotheses in JSON format: "
            '{"hypotheses": [{"id": "H1", "description": "...", '
            '"suspected_files": ["..."], "suspected_functions": ["..."]}]}.'
        )
        user_prompt = self._build_hypothesize_prompt()
        meta = self._build_context_metadata()

        resp = self._invoke_model(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            task_tag="generate_hypotheses",
            context_metadata=meta,
        )
        assert resp.parsed_json is not None

        self._hypotheses = build_hypotheses_from_payload(
            resp.parsed_json,
            existing_hypotheses=self._hypotheses if self._revision_round > 0 else None,
            revision_round=self._revision_round,
            max_concrete=3,
        )
        self._recorder.emit(
            WorkflowPhase.HYPOTHESIZE,
            EventType.HYPOTHESES_GENERATED,
            f"Formulated {len(self._hypotheses)} hypotheses (revision_round={self._revision_round}).",
            {
                "revision_round": self._revision_round,
                "hypotheses": [h.model_dump(mode="json") for h in self._hypotheses],
            },
        )
        self._transition(WorkflowPhase.PLAN_EXPERIMENTS)

    def _handle_plan_experiments(self) -> None:
        if not self._can_run_another_experiment() or self._model_calls >= self.budget.max_model_calls:
            self._transition(WorkflowPhase.DECIDE)
            return

        system_prompt = (
            "You are HypoCode's diagnostic experiment planner. "
            "Propose 2 to 3 concise, low-cost, falsifiable experiments in JSON format that discriminate among ALL active concrete hypotheses.\n"
            "CRITICAL SCIENTIFIC POLARITY & PROBE HYGIENE RULES:\n"
            "1. Probes run against the CURRENT UNPATCHED BUGGY CODEBASE (not the fixed state) with stdin CLOSED.\n"
            "2. Design each probe to compare a WORKING CONTROL input against the FAILING BUG-TRIGGER input on the suspected function, "
            "printing `'DIAG_H1_BUG'` ONLY when an actual contract violation occurs (`actual != expected_correct_value`), "
            "NEVER printing `'DIAG_H1_BUG'` when observing normal working behavior, and NEVER using `assert`, `locals()`, or unconditional prints.\n"
            "3. Always use `tempfile.TemporaryDirectory()` for any temporary files/directories (NEVER hardcode non-existent paths like `'/path/to/foo.log'`). "
            "If testing a bug that raises a specific exception (e.g. `NameError`, `ValueError`), catch that specific exception (`try: ... except NameError: print('DIAG_H1_BUG')`) so the probe exits 0. "
            "If mocking interactive prompts (`click.prompt`/`input`), include `from unittest.mock import patch` at the top of `probe_code`.\n"
            "4. Set `observable_check` to match `'DIAG_H1_BUG'`, give the hypothesis that predicts that buggy marker high `pass_likelihood` (0.85-0.95), "
            "and include explicit low `pass_likelihood` (0.05-0.20) for EVERY OTHER active concrete hypothesis (`H1`, `H2`, `H3`) where that specific internal bug would NOT occur.\n"
            "Schema:\n"
            '{"experiments": [{"title": "...", "what_is_tested": "...", '
            '"distinguishes_hypotheses": ["H1", "H2", "H3"], '
            '"predictions": {"H1": {"pass_likelihood": 0.9, "expected_observation": "..."}, '
            '"H2": {"pass_likelihood": 0.1, "expected_observation": "..."}, '
            '"H3": {"pass_likelihood": 0.1, "expected_observation": "..."}}, '
            '"tool_name": "run_probe", '
            '"tool_arguments": {}, '
            '"probe_code": "from pkg.mod import fn\\nres = fn(...)\\nprint(\'DIAG_H1_BUG\' if ... else \'DIAG_H1_CLEAN\')", '
            '"estimated_cost": 0.35, '
            '"temporarily_modifies_code": false, '
            '"observable_check": {"kind": "stdout_contains", "value": "DIAG_H1_BUG", "case_sensitive": true}, '
            '"observable_assertion": "Probe prints DIAG_H1_BUG on current buggy code if H1 holds"}]}'
        )
        user_prompt = self._build_plan_experiments_prompt()
        meta = self._build_context_metadata()

        resp = self._invoke_model(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            task_tag="plan_experiments",
            context_metadata=meta,
        )
        assert resp.parsed_json is not None

        new_candidates = parse_candidate_experiments(
            resp.parsed_json,
            hypotheses=self._hypotheses,
            existing_experiments=self._experiments,
            max_candidates=5,
        )
        # Filter out exact duplicate probes that already ran earlier in this investigation.
        deduped_candidates: list[ExperimentPlan] = []
        seen_batch: set[str] = set()
        for cand in new_candidates:
            if cand.probe_code:
                fp = re.sub(r"\s+", " ", cand.probe_code.strip())
                if fp in self._executed_probe_fingerprints or fp in seen_batch:
                    continue
                seen_batch.add(fp)
            deduped_candidates.append(cand)

        # Pre-populate EIG telemetry on candidates so UI/reports inspect scores cleanly.
        scored_new = [score_experiment(exp, self._hypotheses) for exp in deduped_candidates]
        self._experiments.extend(scored_new)

        self._recorder.emit(
            WorkflowPhase.PLAN_EXPERIMENTS,
            EventType.EXPERIMENTS_PLANNED,
            f"Planned {len(scored_new)} candidate experiments.",
            {
                "experiments": [e.model_dump(mode="json") for e in scored_new],
                "all_experiments": [e.model_dump(mode="json") for e in self._experiments],
            },
        )

        if not scored_new:
            self._transition(WorkflowPhase.DECIDE)
        else:
            self._transition(WorkflowPhase.SELECT_EXPERIMENT)

    def _handle_select_experiment(self) -> None:
        candidates = [e for e in self._experiments if e.status == ExperimentStatus.CANDIDATE]
        if not candidates or not self._can_run_another_experiment():
            self._transition(WorkflowPhase.DECIDE)
            return

        if self.selection_mode == "information_gain":
            ranked = rank_experiments(self._experiments, self._hypotheses)
            for scored in ranked:
                self._replace_experiment(scored)
            selected = ranked[0]
        elif self.selection_mode == "damped_eig_cost":
            # Damped cost-aware EIG: Score = EIG / (Cost + 0.50), accounting for fixed orchestration
            # overhead (~0.50) so noisy 0.30 vs 0.35 estimates do not invert higher-EIG probes while
            # genuinely expensive full-suite runs (cost 1.50-5.00) are still penalized.
            scored_cands = [score_experiment(cand, self._hypotheses) for cand in candidates]
            for sc in scored_cands:
                self._replace_experiment(sc)
            scored_cands.sort(
                key=lambda e: (
                    -round((e.expected_information_gain or 0.0) / (max(0.05, e.estimated_cost) + 0.50), 9),
                    -round(e.expected_information_gain or 0.0, 9),
                    round(e.estimated_cost, 9),
                    e.id,
                )
            )
            selected = scored_cands[0]
        elif self.selection_mode == "eig_only":
            scored_cands = [score_experiment(cand, self._hypotheses) for cand in candidates]
            for sc in scored_cands:
                self._replace_experiment(sc)
            scored_cands.sort(
                key=lambda e: (
                    -round(e.expected_information_gain or 0.0, 9),
                    round(e.estimated_cost, 9),
                    e.id,
                )
            )
            selected = scored_cands[0]
        elif self.selection_mode == "cheapest_first":
            scored_cands = [score_experiment(cand, self._hypotheses) for cand in candidates]
            for sc in scored_cands:
                self._replace_experiment(sc)
            scored_cands.sort(
                key=lambda e: (
                    round(e.estimated_cost, 9),
                    e.id,
                )
            )
            selected = scored_cands[0]
        elif self.selection_mode == "random":
            scored_cands = [score_experiment(cand, self._hypotheses) for cand in candidates]
            for sc in scored_cands:
                self._replace_experiment(sc)
            selected = self._rng.choice(scored_cands)
        else:
            # Strategy B: LLM selects which candidate experiment to run next.
            for cand in candidates:
                self._replace_experiment(score_experiment(cand, self._hypotheses))
            refreshed_candidates = [
                e for e in self._experiments if e.status == ExperimentStatus.CANDIDATE
            ]
            system_prompt = (
                "Select the single most helpful diagnostic experiment from the candidate list. "
                'Return JSON: {"selected_experiment_id": "E1", "rationale": "..."}.'
            )
            user_prompt = self._build_select_experiment_prompt(refreshed_candidates)
            meta = self._build_context_metadata()
            meta["candidate_experiments"] = [
                c.model_dump(mode="json") for c in refreshed_candidates
            ]
            resp = self._invoke_model(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                task_tag="select_experiment",
                context_metadata=meta,
            )
            chosen_id = ""
            if isinstance(resp.parsed_json, dict):
                chosen_id = str(
                    resp.parsed_json.get("selected_experiment_id")
                    or resp.parsed_json.get("experiment_id")
                    or resp.parsed_json.get("id")
                    or ""
                ).strip()
            selected = next(
                (c for c in refreshed_candidates if c.id == chosen_id),
                refreshed_candidates[0],
            )

        selected = selected.model_copy(update={"status": ExperimentStatus.SELECTED})
        self._replace_experiment(selected)
        self._selected_experiment_id = selected.id

        self._recorder.emit(
            WorkflowPhase.SELECT_EXPERIMENT,
            EventType.EXPERIMENT_SELECTED,
            (
                f"Selected experiment {selected.id} ({selected.title}) via {self.selection_mode} "
                f"[score={selected.selection_score or 0.0:.3f}, EIG={selected.expected_information_gain or 0.0:.3f}]."
            ),
            {
                "experiment": selected.model_dump(mode="json"),
                "selection_mode": self.selection_mode,
            },
        )
        self._transition(WorkflowPhase.EXECUTE)

    def _handle_execute(self) -> None:
        selected = self._get_selected_experiment()
        if selected is None:
            self._transition(WorkflowPhase.DECIDE)
            return

        running_exp = selected.model_copy(update={"status": ExperimentStatus.RUNNING})
        self._replace_experiment(running_exp)
        self._experiments_executed += 1
        if running_exp.probe_code:
            self._executed_probe_fingerprints.add(
                re.sub(r"\s+", " ", running_exp.probe_code.strip())
            )

        needs_workspace_restore = bool(
            running_exp.temporarily_modifies_code
            or running_exp.tool_name == ToolName.APPLY_PATCH
        )

        try:
            if running_exp.probe_code:
                if self._tool_calls + 2 > self.budget.max_tool_calls:
                    raise _BudgetExhaustedError(
                        "Tool call budget insufficient to create and execute diagnostic probe."
                    )
                probe_name = (
                    running_exp.probe_name
                    or f"probe_{running_exp.id.lower()}"
                ).removesuffix(".py")
                create_res = self._invoke_tool(
                    ToolName.CREATE_PROBE,
                    {
                        "probe_name": probe_name,
                        "python_code": running_exp.probe_code,
                        "description": running_exp.title,
                    },
                )
                if create_res.succeeded:
                    run_args: dict[str, Any] = {"probe_name": probe_name}
                    if isinstance(running_exp.tool_arguments.get("args"), list):
                        run_args["args"] = running_exp.tool_arguments["args"]
                    if running_exp.tool_arguments.get("timeout_seconds") is not None:
                        run_args["timeout_seconds"] = running_exp.tool_arguments["timeout_seconds"]
                    else:
                        run_args["timeout_seconds"] = self.budget.command_timeout_seconds
                    exec_res = self._invoke_tool(ToolName.RUN_PROBE, run_args)
                else:
                    exec_res = create_res
            else:
                exec_res = self._invoke_tool(
                    running_exp.tool_name,
                    running_exp.tool_arguments,
                )
                if (
                    running_exp.tool_name == ToolName.READ_FILE
                    and exec_res.succeeded
                    and isinstance(running_exp.tool_arguments.get("file_path"), str)
                ):
                    rel = running_exp.tool_arguments["file_path"].replace("\\", "/").lstrip("./")
                    if not is_test_file_path(rel):
                        start_ln = int(running_exp.tool_arguments.get("start_line", 1) or 1)
                        end_ln = running_exp.tool_arguments.get("end_line")
                        full_txt = self._read_untruncated_file_text(exec_res)
                        if start_ln == 1 and end_ln is None:
                            self._workspace_files[rel] = full_txt
                        elif rel not in self._workspace_files:
                            self._workspace_files[rel] = full_txt
                        elif full_txt.strip():
                            # Append explicitly requested line range if file exceeded default prompt window
                            existing = self._workspace_files[rel]
                            if len(existing) > 4000 and full_txt[:120] not in existing[:4000]:
                                self._workspace_files[f"{rel} (lines {start_ln}-{end_ln or 'EOF'})"] = full_txt
        finally:
            if needs_workspace_restore:
                # Immediately restore tracked source files so experiments never contaminate repairs.
                self.tool_executor.execute(
                    ToolName.RESET_WORKSPACE,
                    {"clean_probes": False},
                )

        self._last_experiment_result = exec_res
        self._transition(WorkflowPhase.UPDATE_EVIDENCE)

    def _handle_update_evidence(self) -> None:
        selected = self._get_selected_experiment()
        exec_res = self._last_experiment_result
        if selected is None or exec_res is None:
            self._transition(WorkflowPhase.DECIDE)
            return

        check_target = exec_res
        if exec_res.evidence_artifact_ref:
            try:
                raw_art = self.tool_executor.get_artifact(exec_res.evidence_artifact_ref)
                if raw_art is not None:
                    check_target = exec_res.model_copy(
                        update={
                            "stdout": raw_art.raw_stdout,
                            "stderr": raw_art.raw_stderr,
                            "execution_trace": raw_art.execution_trace
                            if raw_art.execution_trace is not None
                            else exec_res.execution_trace,
                        }
                    )
            except Exception:
                pass
        from hypocode.tools.executor import WorkspaceToolExecutor

        matched, outcome_label = evaluate_observable_check(selected.observable_check, check_target)
        exp_validity, validity_reason = assess_experiment_validity(
            selected,
            check_target,
            matched,
            self._hypotheses,
            require_runtime_trace=isinstance(self.tool_executor, WorkspaceToolExecutor),
        )
        trace_dict = check_target.execution_trace if isinstance(check_target.execution_trace, dict) else {}
        traced_files = [str(f) for f in (trace_dict.get("executed_workspace_files") or []) if str(f)]
        traced_funcs = [str(fn) for fn in (trace_dict.get("executed_workspace_functions") or []) if str(fn)]
        func_files: list[str] = []
        for fn_entry in traced_funcs:
            if ":" in fn_entry:
                fp_cand = fn_entry.split(":", 1)[0]
                if not is_test_file_path(fp_cand) and fp_cand not in func_files:
                    func_files.append(fp_cand)
        if func_files:
            self._ensure_files_loaded(func_files[:2])

        ev_id = f"EV-{len(self._evidence_records) + 1:03d}"
        effective_label = (
            outcome_label
            if exp_validity == ExperimentValidity.VALID_EVIDENCE
            else f"{outcome_label} [{exp_validity.value}]"
        )

        evidence_record = EvidenceRecord(
            evidence_id=ev_id,
            experiment_id=selected.id,
            stage=WorkflowPhase.UPDATE_EVIDENCE,
            summary=(
                f"Experiment {selected.id} ({selected.title}) -> {effective_label} "
                f"(exit={exec_res.exit_status}; {validity_reason})"
            ),
            artifact_ref=exec_res.evidence_artifact_ref,
            invocation_id=exec_res.invocation_id,
            exit_status=exec_res.exit_status,
            observed_outcome=effective_label,
            validity=exp_validity,
            validity_reason=validity_reason,
        )

        self._hypotheses = update_hypotheses_with_evidence(
            self._hypotheses,
            selected,
            matched,
            evidence_record,
            validity=exp_validity,
            validity_reason=validity_reason,
        )
        self._evidence_records.append(evidence_record)

        completed_exp = selected.model_copy(
            update={
                "status": ExperimentStatus.FAILED if matched is None else ExperimentStatus.COMPLETED,
                "validity": exp_validity,
                "validity_reason": validity_reason,
                "executed_workspace_files": traced_files,
                "executed_workspace_functions": traced_funcs,
                "assertion_matched": matched,
                "actual_outcome": f"{effective_label} (exit={exec_res.exit_status})",
                "evidence_ref": ev_id,
            }
        )
        self._replace_experiment(completed_exp)
        self._selected_experiment_id = None
        self._last_experiment_result = None

        supported = find_supported_hypothesis(self._hypotheses)
        if supported is not None and self._time_to_supported_seconds is None:
            self._time_to_supported_seconds = round(time.perf_counter() - self._start_perf, 6)

        self._recorder.emit(
            WorkflowPhase.UPDATE_EVIDENCE,
            EventType.EVIDENCE_RECORDED,
            f"Recorded {ev_id} for {completed_exp.id}: {effective_label} (matched={matched}).",
            {
                "evidence": evidence_record.model_dump(mode="json"),
                "assertion_matched": matched,
                "validity": exp_validity.value,
                "validity_reason": validity_reason,
                "executed_workspace_files": traced_files,
                "executed_workspace_functions": traced_funcs,
                "failed": matched is None,
                "actual_outcome": completed_exp.actual_outcome,
                "outcome_label": effective_label,
                "experiment_id": completed_exp.id,
            },
        )
        self._recorder.emit(
            WorkflowPhase.UPDATE_EVIDENCE,
            EventType.HYPOTHESIS_UPDATED,
            (
                f"Updated hypothesis weights; supported={supported.id}."
                if supported is not None
                else "Updated hypothesis weights from deterministic evidence check."
            ),
            {
                "hypotheses": [h.model_dump(mode="json") for h in self._hypotheses],
                "supported_hypothesis_id": supported.id if supported else None,
            },
        )
        self._transition(WorkflowPhase.DECIDE)

    def _handle_decide(self) -> None:
        supported = find_supported_hypothesis(self._hypotheses)
        if supported is not None:
            if self.diagnostic_only:
                self._experiments = mark_remaining_candidates_skipped(self._experiments)
                self._root_cause_explanation = supported.description
                self._suspected_files = list(supported.suspected_files)
                self._suspected_functions = list(supported.suspected_functions)
                self._final_status = FinalStatus.INCONCLUSIVE
                self._status_reason = (
                    f"Diagnostic-only investigation supported {supported.id}: {supported.description}"
                )
                self._transition(WorkflowPhase.REPORT)
                return
            if (
                self._repair_attempts < self.budget.max_repair_attempts
                and self._model_calls < self.budget.max_model_calls
                and self._tool_calls < self.budget.max_tool_calls
            ):
                self._experiments = mark_remaining_candidates_skipped(self._experiments)
                self._transition(WorkflowPhase.REPAIR)
                return
            self._experiments = mark_remaining_candidates_skipped(self._experiments)
            self._final_status = FinalStatus.INCONCLUSIVE
            self._status_reason = (
                f"Hypothesis {supported.id} supported, but insufficient budget remained for repair."
            )
            self._transition(WorkflowPhase.REPORT)
            return

        # Bounded hypothesis revision check (at most budget.max_revision_rounds, default 1).
        if should_revise_hypotheses(
            self._hypotheses,
            self._revision_round,
            self.budget.max_revision_rounds,
        ):
            if (
                self._can_run_another_experiment()
                and self._model_calls < self.budget.max_model_calls
            ):
                self._experiments = mark_remaining_candidates_skipped(self._experiments)
                self._revision_round += 1
                self._transition(WorkflowPhase.HYPOTHESIZE)
                return

        # If all concrete hypotheses are contradicted and no revision rounds remain, stop honestly.
        concrete_active = [
            h
            for h in self._hypotheses
            if not h.is_unknown_placeholder and h.status != HypothesisStatus.CONTRADICTED
        ]
        if not concrete_active:
            self._experiments = mark_remaining_candidates_skipped(self._experiments)
            self._final_status = FinalStatus.INCONCLUSIVE
            self._status_reason = (
                "All concrete root-cause hypotheses were contradicted and revision budget was exhausted."
            )
            self._transition(WorkflowPhase.REPORT)
            return

        # Continue experimenting if budget permits.
        if self._can_run_another_experiment():
            candidates = [e for e in self._experiments if e.status == ExperimentStatus.CANDIDATE]
            if self.selection_mode in ("information_gain", "damped_eig_cost", "eig_only") and candidates:
                ranked = rank_experiments(self._experiments, self._hypotheses)
                if ranked and (ranked[0].expected_information_gain or 0.0) > 0.0:
                    self._transition(WorkflowPhase.SELECT_EXPERIMENT)
                    return
                if self._model_calls < self.budget.max_model_calls:
                    self._experiments = mark_remaining_candidates_skipped(self._experiments)
                    self._transition(WorkflowPhase.PLAN_EXPERIMENTS)
                    return
                if ranked:
                    self._transition(WorkflowPhase.SELECT_EXPERIMENT)
                    return
            elif self.selection_mode in ("cheapest_first", "random") and candidates:
                self._transition(WorkflowPhase.SELECT_EXPERIMENT)
                return
            elif self.selection_mode == "llm" and candidates:
                if self._model_calls < self.budget.max_model_calls:
                    self._transition(WorkflowPhase.SELECT_EXPERIMENT)
                    return

            if self._model_calls < self.budget.max_model_calls:
                self._transition(WorkflowPhase.PLAN_EXPERIMENTS)
                return

        # Recovery path when standalone diagnostic probes repeatedly hit execution barriers
        # (e.g. interactive CLI fixtures) while uncontradicted concrete hypotheses remain:
        # keep `supported_hypothesis_id = None` (honest diagnostic status) and allow bounded
        # repair verification if budget permits.
        exec_fail_count = sum(
            1 for e in self._experiments if e.validity == ExperimentValidity.EXECUTION_FAILED
        )
        if (
            not self.diagnostic_only
            and exec_fail_count >= 2
            and concrete_active
            and self._repair_attempts == 0
            and self._model_calls < self.budget.max_model_calls
            and self._tool_calls + 3 <= self.budget.max_tool_calls
        ):
            self._experiments = mark_remaining_candidates_skipped(self._experiments)
            self._transition(WorkflowPhase.REPAIR)
            return

        # Investigation budget exhausted without a supported root-cause hypothesis.
        if self.diagnostic_only and concrete_active:
            lead = max(concrete_active, key=lambda h: (h.weight, -h.initial_rank))
            self._root_cause_explanation = lead.description
            self._suspected_files = list(lead.suspected_files)
            self._suspected_functions = list(lead.suspected_functions)
        self._experiments = mark_remaining_candidates_skipped(self._experiments)
        self._final_status = FinalStatus.INCONCLUSIVE
        self._status_reason = (
            "Investigation budget exhausted without supporting a root-cause hypothesis."
        )
        self._transition(WorkflowPhase.REPORT)

    def _handle_repair(self) -> None:
        # Always purge diagnostic probes before preparing or applying any repair.
        self.tool_executor.cleanup_probes()

        if self._repair_attempts >= self.budget.max_repair_attempts:
            self._final_status = FinalStatus.FAILED_VERIFICATION
            self._status_reason = "Maximum repair attempts exhausted."
            self._transition(WorkflowPhase.REPORT)
            return

        if self._repair_attempts > 0:
            # Restore clean baseline before attempting an updated patch.
            self._invoke_tool(ToolName.RESET_WORKSPACE, {"clean_probes": True})
            self._final_patch = ""

        self._repair_attempts += 1
        supported = find_supported_hypothesis(self._hypotheses)
        lead_candidate = supported
        if lead_candidate is None:
            active_conc = [
                h
                for h in self._hypotheses
                if not h.is_unknown_placeholder and h.status != HypothesisStatus.CONTRADICTED
            ]
            if active_conc:
                lead_candidate = max(active_conc, key=lambda h: (h.weight, -h.initial_rank))

        extra_target_files: list[str] = []
        if lead_candidate is not None:
            extra_target_files.extend(lead_candidate.suspected_files)
        for exp in self._experiments:
            if exp.status == ExperimentStatus.COMPLETED and exp.executed_workspace_functions:
                for fn_item in exp.executed_workspace_functions[:6]:
                    ef = fn_item.split(":", 1)[0]
                    if not is_test_file_path(ef) and ef not in extra_target_files:
                        extra_target_files.append(ef)
        if extra_target_files:
            self._ensure_files_loaded(extra_target_files[:3])

        system_prompt = (
            "You are HypoCode's minimal targeted repair generator. "
            "Based strictly on the supported root-cause hypothesis, recorded experimental probe evidence, "
            "and observed file contents, produce a minimal general patch that fixes the true root cause "
            "WITHOUT modifying any test files and WITHOUT hardcoding literal test inputs or special-case values. "
            "Check cross-file caller/callee interfaces carefully (e.g. tuple unpacking order, types, defaults). "
            "Copy `old_text` verbatim from Exact Current Source Files (never equal to `new_text`).\n"
            "Return JSON in one of these forms:\n"
            '1) Single edit: {"file_path": "path/to/module.py", "old_text": "...", "new_text": "...", '
            '"root_cause_explanation": "...", "suspected_files": ["..."], "suspected_functions": ["..."]}\n'
            '2) Multi-hunk in one file: {"file_path": "path/to/module.py", '
            '"edits": [{"old_text": "...", "new_text": "..."}], "root_cause_explanation": "...", '
            '"suspected_files": ["..."], "suspected_functions": ["..."]}\n'
            '3) Multi-file fix: {"patches": [{"file_path": "path/a.py", "old_text": "...", "new_text": "..."}, '
            '{"file_path": "path/b.py", "old_text": "...", "new_text": "..."}], '
            '"root_cause_explanation": "...", "suspected_files": ["..."], "suspected_functions": ["..."]}'
        )
        user_prompt = self._build_repair_prompt(lead_candidate)
        meta = self._build_context_metadata()
        if supported is not None:
            meta["supported_hypothesis"] = supported.model_dump(mode="json")

        resp = self._invoke_model(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            task_tag="propose_repair",
            context_metadata=meta,
        )
        patch_payload = resp.parsed_json if isinstance(resp.parsed_json, dict) else {}

        self._update_root_cause_metadata(patch_payload, supported)

        # Pre-apply anti-test-tampering check.
        tampered_pre = find_tampered_test_files(patch_payload=patch_payload)
        if tampered_pre:
            self._record_failed_patch(
                patch_payload,
                f"Rejected patch targeting protected test file(s): {', '.join(tampered_pre)}",
            )
            self._retry_repair_or_fail(
                f"Repair attempt {self._repair_attempts} rejected for modifying test files: {', '.join(tampered_pre)}."
            )
            return

        apply_ok, affected_files, apply_err = self._apply_repair_payload(patch_payload)
        if not apply_ok:
            self._record_failed_patch(patch_payload, apply_err)
            # If zero files were mutated on disk (schema typo or old_text mismatch), allow up to 2
            # lightweight formatting self-corrections without burning a full test-verification slot.
            if not affected_files and self._format_retry_count < 2 and (
                self._model_calls < self.budget.max_model_calls
                and self._tool_calls + 2 <= self.budget.max_tool_calls
            ):
                self._format_retry_count += 1
                self._repair_attempts -= 1
                self._transition(WorkflowPhase.REPAIR)
                return
            self._retry_repair_or_fail(
                f"Repair attempt {self._repair_attempts} failed to apply cleanly: {apply_err}"
            )
            return

        diff_res = self._invoke_tool(ToolName.INSPECT_GIT_DIFF, {})
        diff_text = diff_res.stdout if diff_res.stdout.strip() else self.tool_executor.snapshot_diff()

        # Post-apply anti-test-tampering check against actual git diff & affected_files.
        tampered_post = find_tampered_test_files(
            patch_payload=patch_payload,
            affected_files=affected_files,
            diff_text=diff_text,
        )
        if tampered_post:
            self._invoke_tool(ToolName.RESET_WORKSPACE, {"clean_probes": True})
            self._final_patch = ""
            self._record_failed_patch(
                patch_payload,
                f"Post-patch diff modified test file(s): {', '.join(tampered_post)}",
            )
            self._retry_repair_or_fail(
                f"Repair attempt {self._repair_attempts} reverted because diff touched test files: {', '.join(tampered_post)}."
            )
            return

        if not diff_text.strip():
            self._record_failed_patch(patch_payload, "Resulting git diff was empty.")
            self._retry_repair_or_fail(
                f"Repair attempt {self._repair_attempts} produced an empty git diff."
            )
            return

        self._final_patch = diff_text
        self._recorder.emit(
            WorkflowPhase.REPAIR,
            EventType.REPAIR_APPLIED,
            f"Applied minimal repair patch (attempt {self._repair_attempts}).",
            {
                "attempt": self._repair_attempts,
                "affected_files": affected_files,
                "patch": diff_text,
            },
        )
        self._transition(WorkflowPhase.VERIFY)

    def _handle_verify(self) -> None:
        self.tool_executor.cleanup_probes()

        # 1. Verify reproduction command passes.
        repro_res = self._invoke_tool(
            ToolName.RUN_COMMAND,
            {
                "argv": split_command_argv(self.reproduction_command),
                "timeout_seconds": self.budget.command_timeout_seconds,
            },
        )
        repro_ver = VerificationSummary(
            passed=repro_res.exit_status == 0,
            command=self.reproduction_command,
            exit_status=repro_res.exit_status,
            stdout=repro_res.stdout,
            stderr=repro_res.stderr,
            duration_seconds=repro_res.duration_seconds,
            artifact_ref=repro_res.evidence_artifact_ref,
            is_independent=False,
            regression_failures=count_regression_failures(
                f"{repro_res.stdout}\n{repro_res.stderr}",
                repro_res.exit_status,
            ),
        )
        self._recorder.emit(
            WorkflowPhase.VERIFY,
            EventType.VERIFICATION_RESULT,
            f"Reproduction verification {'passed' if repro_ver.passed else 'failed'} (exit={repro_ver.exit_status}).",
            {"kind": "reproduction", "verification": repro_ver.model_dump(mode="json")},
        )

        if not repro_ver.passed:
            self._visible_verification = repro_ver
            self._last_verification_feedback = (
                f"Reproduction command still failed (exit={repro_ver.exit_status}):\n"
                f"{repro_ver.stdout}\n{repro_ver.stderr}"
            )
            self._retry_repair_or_fail("Reproduction command failed after applying repair patch.")
            return

        # 2. Verify full visible test command if distinct from reproduction_command.
        if (
            self.visible_test_command
            and self.visible_test_command.strip()
            and self.visible_test_command.strip() != self.reproduction_command.strip()
        ):
            vis_res = self._invoke_tool(
                ToolName.RUN_COMMAND,
                {
                    "argv": split_command_argv(self.visible_test_command),
                    "timeout_seconds": self.budget.command_timeout_seconds,
                },
            )
            reg_fails = count_regression_failures(
                f"{vis_res.stdout}\n{vis_res.stderr}",
                vis_res.exit_status,
            )
            vis_ver = VerificationSummary(
                passed=vis_res.exit_status == 0,
                command=self.visible_test_command,
                exit_status=vis_res.exit_status,
                stdout=vis_res.stdout,
                stderr=vis_res.stderr,
                duration_seconds=vis_res.duration_seconds,
                artifact_ref=vis_res.evidence_artifact_ref,
                is_independent=False,
                regression_failures=reg_fails,
            )
            self._visible_verification = vis_ver
            self._recorder.emit(
                WorkflowPhase.VERIFY,
                EventType.VERIFICATION_RESULT,
                f"Visible test suite {'passed' if vis_ver.passed else 'failed'} (exit={vis_ver.exit_status}).",
                {"kind": "visible_tests", "verification": vis_ver.model_dump(mode="json")},
            )
            if not vis_ver.passed:
                self._regression_failures += reg_fails
                self._last_verification_feedback = (
                    f"Visible test suite failed (exit={vis_ver.exit_status}):\n"
                    f"{vis_ver.stdout}\n{vis_ver.stderr}"
                )
                self._retry_repair_or_fail("Visible regression test suite failed after repair.")
                return
        else:
            self._visible_verification = repro_ver

        # Persist current final.patch prior to invoking independent clean-room verifier.
        (self.run_artifacts_dir / "final.patch").write_text(self._final_patch, encoding="utf-8")

        # 3. Independent clean-room verification (if provided) vs local project visible-only pass.
        if self.independent_verifier is not None:
            ind_ver = self.independent_verifier(self._final_patch, self.run_artifacts_dir)
            ind_ver = ind_ver.model_copy(update={"is_independent": True})
            self._independent_verification = ind_ver
            self._recorder.emit(
                WorkflowPhase.VERIFY,
                EventType.VERIFICATION_RESULT,
                f"Independent clean-room verification {'passed' if ind_ver.passed else 'failed'} (exit={ind_ver.exit_status}).",
                {"kind": "independent", "verification": ind_ver.model_dump(mode="json")},
            )
            if ind_ver.passed:
                self._final_status = FinalStatus.VERIFIED_FIXED
                self._status_reason = (
                    "Reproduction, visible tests, and independent clean-room verification all passed."
                )
                self._transition(WorkflowPhase.REPORT)
                return

            ind_reg_fails = max(
                1,
                ind_ver.regression_failures
                or count_regression_failures(
                    f"{ind_ver.stdout}\n{ind_ver.stderr}",
                    ind_ver.exit_status,
                ),
            )
            self._regression_failures += ind_reg_fails
            self._last_verification_feedback = (
                "Independent regression verification failed on edge/regression cases; "
                "ensure the repair addresses the general root cause rather than overfitting."
            )
            self._retry_repair_or_fail("Independent clean-room verification failed.")
            return

        self._final_status = FinalStatus.VISIBLE_TESTS_PASSED
        self._status_reason = (
            "Reproduction and visible project tests passed (no independent verifier configured)."
        )
        self._transition(WorkflowPhase.REPORT)

    def _handle_report(self) -> InvestigationReport:
        self.tool_executor.cleanup_probes()
        completed_at = datetime.now(timezone.utc).isoformat()
        total_duration = max(0.0, time.perf_counter() - self._start_perf)

        patch_path = self.run_artifacts_dir / "final.patch"
        patch_path.write_text(self._final_patch, encoding="utf-8")

        supported = find_supported_hypothesis(self._hypotheses)
        if supported is not None:
            if not self._root_cause_explanation:
                self._root_cause_explanation = supported.description
            if not self._suspected_files:
                self._suspected_files = list(supported.suspected_files)
            if not self._suspected_functions:
                self._suspected_functions = list(supported.suspected_functions)
            root_cause_refs = list(supported.evidence_refs)
        else:
            root_cause_refs = []

        if self._reproduction_evidence_ref and self._reproduction_evidence_ref not in root_cause_refs and supported is not None:
            root_cause_refs.insert(0, self._reproduction_evidence_ref)

        metrics = RunMetrics(
            experiments_executed=self._experiments_executed,
            tool_calls=self._tool_calls,
            model_calls=self._model_calls,
            source_code_edits=self._source_code_edits,
            time_to_supported_root_cause_seconds=self._time_to_supported_seconds,
            total_duration_seconds=round(total_duration, 6),
            input_tokens=self._input_tokens,
            output_tokens=self._output_tokens,
            total_tokens=self._total_tokens,
            estimated_cost_usd=self._estimated_cost_usd,
            regression_failures=self._regression_failures,
        )

        report = InvestigationReport(
            run_id=self.run_id,
            case_id=self.case_id,
            split=self.split,
            source_type=self.source_type,
            strategy=self.strategy,
            provider_kind=self.provider.provider_kind,
            model_name=self.provider.model_name,
            is_scripted_provider=bool(self.provider.is_scripted),
            bug_report=self.bug_report,
            reproduction_command=self.reproduction_command,
            started_at=self._started_at,
            completed_at=completed_at,
            final_status=self._final_status,
            status_reason=self._status_reason,
            reproduction_evidence_ref=self._reproduction_evidence_ref,
            hypotheses=self._hypotheses,
            experiments=self._experiments,
            evidence_records=self._evidence_records,
            supported_hypothesis_id=supported.id if supported else None,
            root_cause_explanation=self._root_cause_explanation,
            root_cause_evidence_refs=root_cause_refs,
            suspected_root_cause_files=self._suspected_files,
            suspected_root_cause_functions=self._suspected_functions,
            final_patch=self._final_patch,
            visible_verification=self._visible_verification,
            independent_verification=self._independent_verification,
            metrics=metrics,
            artifacts_dir=str(self.run_artifacts_dir),
            events_jsonl_path=str(self._events_path),
        )

        self._recorder.emit(
            WorkflowPhase.REPORT,
            EventType.RUN_COMPLETED,
            f"Run completed with status '{self._final_status.value}'.",
            {
                "final_status": self._final_status.value,
                "status_reason": self._status_reason,
                "final_patch": self._final_patch,
                "root_cause_explanation": self._root_cause_explanation,
                "total_duration_seconds": metrics.total_duration_seconds,
                "metrics": metrics.model_dump(mode="json"),
                "supported_hypothesis_id": report.supported_hypothesis_id,
                "report": report.model_dump(mode="json"),
            },
        )

        report_path = self.run_artifacts_dir / "report.json"
        report_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        return report

    # ------------------------------------------------------------------
    # Internal Helpers
    # ------------------------------------------------------------------

    def _transition(self, next_phase: WorkflowPhase) -> None:
        if self._phase == next_phase:
            return
        prev = self._phase
        self._phase = next_phase
        self._recorder.emit(
            next_phase,
            EventType.PHASE_CHANGED,
            f"Transitioned {prev.value} -> {next_phase.value}.",
            {
                "from_phase": prev.value,
                "to_phase": next_phase.value,
                "phase": next_phase.value,
                "revision_round": self._revision_round,
            },
        )

    def _checkpoint(self) -> None:
        ok = self.run_control.checkpoint(
            on_paused=lambda: self._recorder.emit(
                self._phase,
                EventType.PAUSED,
                f"Investigation paused in phase {self._phase.value}.",
                {"phase": self._phase.value},
            ),
            on_resumed=lambda: self._recorder.emit(
                self._phase,
                EventType.RESUMED,
                f"Investigation resumed in phase {self._phase.value}.",
                {"phase": self._phase.value},
            ),
        )
        if not ok:
            raise _CancelledRunError("Investigation cancelled via RunControl.")

    def _check_wall_and_token_budget(self) -> None:
        elapsed = time.perf_counter() - self._start_perf
        if elapsed > self.budget.max_wall_clock_seconds:
            raise _BudgetExhaustedError(
                f"Wall-clock budget of {self.budget.max_wall_clock_seconds}s exceeded ({elapsed:.2f}s)."
            )
        if (
            self.budget.max_total_tokens is not None
            and self._total_tokens is not None
            and self._total_tokens >= self.budget.max_total_tokens
        ):
            raise _BudgetExhaustedError(
                f"Token budget of {self.budget.max_total_tokens} tokens exhausted ({self._total_tokens})."
            )

    def _can_run_another_experiment(self) -> bool:
        if self._experiments_executed >= self.budget.max_experiments:
            return False
        if self._tool_calls >= self.budget.max_tool_calls:
            return False
        if (time.perf_counter() - self._start_perf) > self.budget.max_wall_clock_seconds:
            return False
        if (
            self.budget.max_total_tokens is not None
            and self._total_tokens is not None
            and self._total_tokens >= self.budget.max_total_tokens
        ):
            return False
        return True

    def _invoke_tool(
        self,
        tool_name: ToolName,
        arguments: dict[str, Any] | None = None,
    ) -> ToolResult:
        self._checkpoint()
        self._check_wall_and_token_budget()
        if self._tool_calls >= self.budget.max_tool_calls:
            raise _BudgetExhaustedError(
                f"Tool call budget of {self.budget.max_tool_calls} calls exhausted."
            )

        args = dict(arguments or {})
        rem_wall = self.budget.max_wall_clock_seconds - (time.perf_counter() - self._start_perf)
        if rem_wall <= 0.0:
            raise _BudgetExhaustedError(
                f"Wall-clock budget of {self.budget.max_wall_clock_seconds}s exhausted."
            )
        if tool_name in (ToolName.RUN_COMMAND, ToolName.RUN_TESTS, ToolName.RUN_PROBE):
            cur_to = float(args.get("timeout_seconds") or self.budget.command_timeout_seconds)
            args["timeout_seconds"] = min(cur_to, rem_wall)
        self._tool_calls += 1
        self._recorder.emit(
            self._phase,
            EventType.TOOL_CALLED,
            f"Invoking tool {tool_name.value}.",
            {"tool_name": tool_name.value, "arguments": args, "phase": self._phase.value},
        )

        streamed_any = False

        def _on_chunk(chunk: str) -> None:
            nonlocal streamed_any
            if chunk:
                streamed_any = True
                self._recorder.emit(
                    self._phase,
                    EventType.TERMINAL_OUTPUT,
                    chunk,
                    {"chunk": chunk, "tool_name": tool_name.value},
                )

        result = self.tool_executor.execute(tool_name, args, on_output_chunk=_on_chunk)

        if not streamed_any and tool_name in (
            ToolName.RUN_COMMAND,
            ToolName.RUN_TESTS,
            ToolName.RUN_PROBE,
        ):
            combined_stream = "\n".join(x for x in (result.stdout, result.stderr) if x)
            if combined_stream:
                self._recorder.emit(
                    self._phase,
                    EventType.TERMINAL_OUTPUT,
                    combined_stream[:2000],
                    {
                        "chunk": combined_stream[:2000],
                        "tool_name": tool_name.value,
                        "invocation_id": result.invocation_id,
                    },
                )

        self._recorder.emit(
            self._phase,
            EventType.TOOL_COMPLETED,
            f"Tool {tool_name.value} completed (exit={result.exit_status}).",
            {
                "tool_result": result.model_dump(mode="json"),
                "invocation_id": result.invocation_id,
                "tool_name": tool_name.value,
                "exit_status": result.exit_status,
                "duration_seconds": result.duration_seconds,
                "artifact_ref": result.evidence_artifact_ref,
                "evidence_artifact_ref": result.evidence_artifact_ref,
                "affected_files": result.affected_files,
                "error_info": result.error_info,
            },
        )
        return result

    def _accumulate_usage(self, usage: Any) -> None:
        if usage is None:
            return
        if usage.input_tokens is not None:
            self._input_tokens = (self._input_tokens or 0) + usage.input_tokens
        if usage.output_tokens is not None:
            self._output_tokens = (self._output_tokens or 0) + usage.output_tokens
        if usage.total_tokens is not None:
            self._total_tokens = (self._total_tokens or 0) + usage.total_tokens
        elif usage.input_tokens is not None and usage.output_tokens is not None:
            self._total_tokens = (
                (self._total_tokens or 0) + usage.input_tokens + usage.output_tokens
            )
        if usage.estimated_cost_usd is not None:
            self._estimated_cost_usd = (
                (self._estimated_cost_usd or 0.0) + usage.estimated_cost_usd
            )

    def _invoke_model(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        task_tag: str,
        context_metadata: dict[str, Any] | None = None,
    ) -> ModelResponse:
        self._checkpoint()
        self._check_wall_and_token_budget()
        if self._model_calls >= self.budget.max_model_calls:
            raise _BudgetExhaustedError(
                f"Model call budget of {self.budget.max_model_calls} calls exhausted."
            )

        rem_wall = self.budget.max_wall_clock_seconds - (time.perf_counter() - self._start_perf)
        if rem_wall <= 0.0:
            raise _BudgetExhaustedError(
                f"Wall-clock budget of {self.budget.max_wall_clock_seconds}s exhausted."
            )
        self._model_calls += 1
        effective_meta = dict(context_metadata or {})
        prior_to = effective_meta.get("timeout_seconds")
        effective_meta["timeout_seconds"] = min(float(prior_to), rem_wall) if prior_to is not None else rem_wall
        try:
            response = self.provider.complete_json(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                task_tag=task_tag,
                context_metadata=effective_meta,
            )
        except ProviderError as exc:
            # Record any tokens consumed by a malformed response before retrying or failing
            self._accumulate_usage(getattr(exc, "usage", None))
            err_low = str(exc).lower()
            if "timed out" in err_low and (time.perf_counter() - self._start_perf) >= self.budget.max_wall_clock_seconds - 1.5:
                raise _BudgetExhaustedError("Wall-clock budget exceeded during model call.") from exc
            is_json_format_err = (
                "parse valid json" in err_low
                or "empty response content" in err_low
                or "expected json object" in err_low
            )
            rem_after = self.budget.max_wall_clock_seconds - (time.perf_counter() - self._start_perf)
            if (
                not self.provider.is_scripted
                and is_json_format_err
                and self._model_calls < self.budget.max_model_calls
                and rem_after > 2.0
            ):
                self._model_calls += 1
                retry_meta = dict(effective_meta)
                retry_meta["timeout_seconds"] = rem_after
                repair_prompt = (
                    f"{user_prompt}\n\n"
                    "IMPORTANT: Your previous output could not be parsed as JSON. "
                    "Respond ONLY with a single valid JSON object matching the required schema (no prose, no truncated strings)."
                )
                try:
                    response = self.provider.complete_json(
                        system_prompt=system_prompt,
                        user_prompt=repair_prompt,
                        task_tag=task_tag,
                        context_metadata=retry_meta,
                    )
                except ProviderError as retry_exc:
                    self._accumulate_usage(getattr(retry_exc, "usage", None))
                    if "timed out" in str(retry_exc).lower() and (time.perf_counter() - self._start_perf) >= self.budget.max_wall_clock_seconds - 1.5:
                        raise _BudgetExhaustedError("Wall-clock budget exceeded during JSON retry.") from retry_exc
                    raise
            else:
                raise

        self._accumulate_usage(response.usage)

        if response.parsed_json is None:
            raise ProviderError(
                f"Provider returned None parsed_json for task_tag={task_tag!r}.",
                provider_kind=self.provider.provider_kind,
                raw_content=response.content,
            )
        return response

    def _read_untruncated_file_text(self, res: ToolResult) -> str:
        raw_text = res.stdout
        if res.evidence_artifact_ref:
            try:
                art = self.tool_executor.get_artifact(res.evidence_artifact_ref)
                if art.raw_stdout:
                    raw_text = art.raw_stdout
            except Exception:
                pass
        return normalize_read_file_output(raw_text)

    def _locate_reproduction_test_file(self) -> str | None:
        test_files = [p for p in self._file_list if is_test_file_path(p)]
        if not test_files:
            return None
        # 1. Prioritize explicit file or dotted unittest module in reproduction_command first!
        for m in _TEST_FILE_TOKEN_RE.finditer(self.reproduction_command):
            cand = m.group(1).replace("\\", "/").lstrip("./")
            for tf in test_files:
                if tf == cand or tf.endswith("/" + cand) or PurePosixPath(tf).name == PurePosixPath(cand).name:
                    return tf
        for m in _DOTTED_IDENT_RE.finditer(self.reproduction_command):
            segs = m.group(1).split(".")
            for i in range(len(segs), 0, -1):
                mod_rel = "/".join(segs[:i]) + ".py"
                for tf in test_files:
                    if tf == mod_rel or tf.endswith("/" + mod_rel):
                        return tf
        # 2. Fallback to cleaned traceback output if command ran an entire suite directory.
        clean_out = strip_benign_python_warnings(self._reproduction_output[:3000])
        for m in _TEST_FILE_TOKEN_RE.finditer(clean_out):
            cand = m.group(1).replace("\\", "/").lstrip("./")
            for tf in test_files:
                if tf == cand or tf.endswith("/" + cand) or PurePosixPath(tf).name == PurePosixPath(cand).name:
                    return tf
        return None

    def _preload_relevant_source_files(self) -> None:
        remaining_tools = self.budget.max_tool_calls - self._tool_calls
        if remaining_tools <= 6:
            return

        py_sources = [
            p
            for p in self._file_list
            if any(p.lower().endswith(ext) for ext in _SOURCE_EXTENSIONS) and not is_test_file_path(p)
        ]
        if not py_sources:
            return

        # 1. Read the failing reproduction test (read-only context) when budget comfortably allows,
        # revealing imported production modules and exact assertion semantics on large or multi-file repos.
        test_file = self._locate_reproduction_test_file()
        test_full_text = ""
        if test_file and (self.budget.max_tool_calls - self._tool_calls) >= 12:
            test_res = self._invoke_tool(ToolName.READ_FILE, {"file_path": test_file})
            if test_res.succeeded:
                test_full_text = self._read_untruncated_file_text(test_res)
                _, initial_syms = extract_candidate_symbols(
                    bug_report=self.bug_report,
                    reproduction_command=self.reproduction_command,
                    reproduction_output=self._reproduction_output,
                )
                # Also focus around any test method named in reproduction_command
                cmd_test_syms = [
                    tok
                    for tok in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", self.reproduction_command)
                    if tok.startswith("test_")
                ]
                self._reproduction_test_snippet = extract_focused_file_snippet(
                    path=test_file,
                    content=test_full_text,
                    max_chars=2400,
                    focus_symbols=[*cmd_test_syms, *initial_syms],
                    reproduction_output=self._reproduction_output,
                )

        mod_hints, cand_syms = extract_candidate_symbols(
            bug_report=self.bug_report,
            reproduction_command=self.reproduction_command,
            reproduction_output=self._reproduction_output,
            test_source=test_full_text,
        )
        self._candidate_symbols = cand_syms

        prioritized = rank_relevant_files(
            py_sources,
            bug_report=self.bug_report,
            reproduction_command=self.reproduction_command,
            reproduction_output=self._reproduction_output,
            test_source=test_full_text,
            limit=max(len(py_sources), 1),
        )

        # 2. For larger repositories (>6 source files), run a single targeted symbol search if top
        # candidate symbols are not already uniquely matched by module filename.
        if (
            len(py_sources) > 6
            and cand_syms
            and (self.budget.max_tool_calls - self._tool_calls) >= 12
        ):
            top_stems = {PurePosixPath(p).stem.lower() for p in prioritized[:3]}
            unmatched_syms = [
                s for s in cand_syms[:4] if s.lower() not in top_stems and len(s) >= 4
            ]
            if unmatched_syms:
                escaped = [re.escape(s) for s in unmatched_syms[:3]]
                pattern = rf"(?:def|class)\s+(?:{'|'.join(escaped)})\b"
                search_res = self._invoke_tool(
                    ToolName.SEARCH_CODE,
                    {"pattern": pattern, "directory": ".", "file_glob": "*.py"},
                )
                if search_res.succeeded and search_res.stdout.strip():
                    hit_files: list[str] = []
                    for line in search_res.stdout.splitlines():
                        hit_path = line.split(":", 1)[0].strip().replace("\\", "/").lstrip("./")
                        if hit_path in py_sources and hit_path not in hit_files:
                            hit_files.append(hit_path)
                    if hit_files:
                        prioritized = [
                            *hit_files,
                            *[p for p in prioritized if p not in hit_files],
                        ]

        del mod_hints
        remaining_after = self.budget.max_tool_calls - self._tool_calls
        max_preload = min(6, max(0, (remaining_after - 5) // 2))
        for target in prioritized[:max_preload]:
            res = self._invoke_tool(ToolName.READ_FILE, {"file_path": target})
            if res.succeeded:
                self._workspace_files[target] = self._read_untruncated_file_text(res)

    def _ensure_files_loaded(self, file_paths: list[str]) -> None:
        for raw_path in file_paths:
            norm = raw_path.replace("\\", "/").lstrip("./")
            if not norm or norm in self._workspace_files or is_test_file_path(norm):
                continue
            if self._tool_calls + 3 >= self.budget.max_tool_calls:
                break
            res = self._invoke_tool(ToolName.READ_FILE, {"file_path": norm})
            if res.succeeded:
                self._workspace_files[norm] = self._read_untruncated_file_text(res)

    def _apply_repair_payload(
        self,
        patch_payload: dict[str, Any],
    ) -> tuple[bool, list[str], str]:
        patch_specs: list[dict[str, Any]] = []
        if isinstance(patch_payload.get("patches"), list):
            patch_specs = [p for p in patch_payload["patches"] if isinstance(p, dict)]
        else:
            patch_specs = [patch_payload]

        all_affected: list[str] = []
        for spec in patch_specs:
            args: dict[str, Any] = {}
            if isinstance(spec.get("unified_diff"), str) and spec["unified_diff"].strip():
                args["unified_diff"] = spec["unified_diff"]
                if isinstance(spec.get("file_path"), str) and spec["file_path"].strip():
                    args["file_path"] = spec["file_path"].strip()
            elif isinstance(spec.get("file_path"), str) and spec["file_path"].strip():
                args["file_path"] = spec["file_path"].strip()
                if isinstance(spec.get("edits"), list) and spec["edits"]:
                    edits_list = [
                        PatchEdit(
                            old_text=str(e.get("old_text", "")),
                            new_text=str(e.get("new_text", "")),
                        ).model_dump()
                        for e in spec["edits"]
                        if isinstance(e, dict) and str(e.get("old_text", "")) != ""
                    ]
                    if not edits_list:
                        return (False, all_affected, "Empty 'edits' list in repair proposal.")
                    args["edits"] = edits_list
                elif isinstance(spec.get("old_text"), str) and spec["old_text"] != "":
                    args["old_text"] = spec["old_text"]
                    args["new_text"] = str(spec.get("new_text", ""))
                else:
                    return (False, all_affected, "Repair proposal missing non-empty old_text/edits/unified_diff.")
            else:
                return (False, all_affected, "Repair proposal missing target file_path or unified_diff.")

            res = self._invoke_tool(ToolName.APPLY_PATCH, args)
            if not res.succeeded:
                err_msg = res.error_info or res.stderr or f"apply_patch exited with {res.exit_status}"
                return (False, all_affected, err_msg)
            self._source_code_edits += 1
            for af in res.affected_files:
                if af not in all_affected:
                    all_affected.append(af)

        return (True, all_affected, "")

    def _record_failed_patch(self, patch_payload: dict[str, Any], reason: str) -> None:
        entry = dict(patch_payload)
        entry["failure_reason"] = reason
        self._failed_patches.append(entry)
        self._last_verification_feedback = reason

    def _retry_repair_or_fail(self, failure_reason: str) -> None:
        if (
            self._repair_attempts < self.budget.max_repair_attempts
            and self._model_calls < self.budget.max_model_calls
            and self._tool_calls + 2 <= self.budget.max_tool_calls
        ):
            self._transition(WorkflowPhase.REPAIR)
        else:
            self._final_status = FinalStatus.FAILED_VERIFICATION
            self._status_reason = failure_reason
            self._transition(WorkflowPhase.REPORT)

    def _update_root_cause_metadata(
        self,
        patch_payload: dict[str, Any],
        supported: Hypothesis | None,
    ) -> None:
        expl = str(patch_payload.get("root_cause_explanation", "") or "").strip()
        if expl:
            self._root_cause_explanation = expl
        elif supported is not None and not self._root_cause_explanation:
            self._root_cause_explanation = supported.description

        raw_files = patch_payload.get("suspected_files")
        if isinstance(raw_files, list) and raw_files:
            self._suspected_files = [str(f).strip() for f in raw_files if str(f).strip()]
        elif isinstance(patch_payload.get("file_path"), str) and patch_payload["file_path"].strip():
            self._suspected_files = [patch_payload["file_path"].strip()]
        elif supported is not None and supported.suspected_files:
            self._suspected_files = list(supported.suspected_files)

        raw_funcs = patch_payload.get("suspected_functions")
        if isinstance(raw_funcs, list) and raw_funcs:
            self._suspected_functions = [str(fn).strip() for fn in raw_funcs if str(fn).strip()]
        elif supported is not None and supported.suspected_functions:
            self._suspected_functions = list(supported.suspected_functions)

    def _replace_experiment(self, updated_exp: ExperimentPlan) -> None:
        for idx, existing in enumerate(self._experiments):
            if existing.id == updated_exp.id:
                self._experiments[idx] = updated_exp
                return
        self._experiments.append(updated_exp)

    def _get_selected_experiment(self) -> ExperimentPlan | None:
        if self._selected_experiment_id is None:
            return None
        return next(
            (e for e in self._experiments if e.id == self._selected_experiment_id),
            None,
        )

    # ------------------------------------------------------------------
    # Prompt & Metadata Builders
    # ------------------------------------------------------------------

    def _build_context_metadata(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "strategy": self.strategy.value,
            "selection_mode": self.selection_mode,
            "revision_round": self._revision_round,
            "repair_attempts": self._repair_attempts,
            "bug_report": self.bug_report,
            "reproduction_command": self.reproduction_command,
            "reproduction_output": self._reproduction_output,
            "file_list": list(self._file_list),
            "workspace_files": dict(self._workspace_files),
            "existing_hypotheses": [h.model_dump(mode="json") for h in self._hypotheses],
            "hypotheses": [h.model_dump(mode="json") for h in self._hypotheses],
            "experiments": [e.model_dump(mode="json") for e in self._experiments],
            "evidence_records": [ev.model_dump(mode="json") for ev in self._evidence_records],
            "failed_patches": list(self._failed_patches),
            "last_verification_feedback": self._last_verification_feedback,
        }

    def _extract_focused_file_snippet(
        self,
        path: str,
        content: str,
        max_chars: int,
        focus_symbols: list[str] | tuple[str, ...] = (),
    ) -> str:
        merged_syms = [*focus_symbols, *[s for s in self._candidate_symbols if s not in focus_symbols]]
        return extract_focused_file_snippet(
            path=path,
            content=content,
            max_chars=max_chars,
            focus_symbols=merged_syms,
            reproduction_output=self._reproduction_output,
        )

    def _ranked_workspace_files_header(self, limit: int = 40) -> str:
        ranked = rank_relevant_files(
            self._file_list,
            bug_report=self.bug_report,
            reproduction_command=self.reproduction_command,
            reproduction_output=self._reproduction_output,
            test_source=self._reproduction_test_snippet,
            limit=limit,
        )
        suffix = f" (+{len(self._file_list) - len(ranked)} more files)" if len(self._file_list) > len(ranked) else ""
        return ", ".join(ranked) + suffix

    def _format_workspace_files_block(
        self,
        max_chars_per_file: int = 4000,
        focus_symbols: list[str] | tuple[str, ...] = (),
        priority_files: list[str] | tuple[str, ...] = (),
        max_total_chars: int = 11500,
    ) -> str:
        if not self._workspace_files:
            return "(no source files read yet)"

        ranked_order = rank_relevant_files(
            list(self._workspace_files.keys()),
            bug_report=self.bug_report,
            reproduction_command=self.reproduction_command,
            reproduction_output=self._reproduction_output,
            limit=max(len(self._workspace_files), 1),
        )
        ordered_paths: list[str] = []
        for pf in priority_files:
            norm_pf = pf.replace("\\", "/").lstrip("./")
            for existing_p in self._workspace_files:
                base_p = existing_p.split(" (lines ", 1)[0]
                if (base_p == norm_pf or base_p.endswith("/" + norm_pf)) and existing_p not in ordered_paths:
                    ordered_paths.append(existing_p)
        for rp in ranked_order:
            if rp in self._workspace_files and rp not in ordered_paths:
                ordered_paths.append(rp)
        for p in sorted(self._workspace_files.keys()):
            if p not in ordered_paths:
                ordered_paths.append(p)

        sections: list[str] = []
        used_chars = 0
        combined_syms = list(dict.fromkeys([*focus_symbols, *self._candidate_symbols]))
        for idx, path in enumerate(ordered_paths):
            remaining = max_total_chars - used_chars
            if remaining < 450:
                break
            file_cap = min(
                max_chars_per_file if idx < 2 else min(max_chars_per_file, 2200),
                remaining,
            )
            snippet = self._extract_focused_file_snippet(
                path=path.split(" (lines ", 1)[0],
                content=self._workspace_files[path],
                max_chars=file_cap,
                focus_symbols=combined_syms,
            )
            sec = f"--- {path} ---\n{snippet}"
            sections.append(sec)
            used_chars += len(sec)
        return "\n\n".join(sections)

    def _build_hypothesize_prompt(self) -> str:
        prior_block = ""
        if self._hypotheses:
            prior_lines = [
                f"- {h.id} [{h.status.value}, w={h.weight:.2f}]: {h.description} "
                f"(contra={len(h.contradicting_observations)}, supp={len(h.supporting_observations)})"
                for h in self._hypotheses
            ]
            prior_block = "\nPrior Hypotheses (revise away from contradicted causes):\n" + "\n".join(prior_lines)
        test_block = (
            f"Failing Reproduction Test (Read-Only Specification — DO NOT MODIFY):\n{self._reproduction_test_snippet[:1800]}\n\n"
            if self._reproduction_test_snippet
            else ""
        )

        return (
            f"Case ID: {self.case_id}\n"
            f"Revision Round: {self._revision_round}\n"
            f"Bug Report:\n{self.bug_report}\n\n"
            f"Reproduction Command: {self.reproduction_command}\n"
            f"Reproduction Output:\n{strip_benign_python_warnings(self._reproduction_output)[:1800]}\n\n"
            f"{test_block}"
            f"Workspace Files (Ranked): {self._ranked_workspace_files_header(40)}\n\n"
            f"Visible Source Contents:\n{self._format_workspace_files_block(max_chars_per_file=4200, focus_symbols=self._candidate_symbols, max_total_chars=8500)}\n"
            f"{prior_block}"
        )

    def _build_plan_experiments_prompt(self) -> str:
        active_hyps = [h for h in self._hypotheses if h.status != HypothesisStatus.CONTRADICTED]
        hyp_lines = [
            f"- {h.id} [{h.status.value}, weight={h.weight:.3f}]: {h.description} "
            f"(files={h.suspected_files}, funcs={h.suspected_functions})"
            for h in active_hyps
        ]
        hyp_syms = [
            fn
            for h in active_hyps
            for fn in h.suspected_functions
            if fn
        ]
        hyp_files = [
            sf
            for h in active_hyps
            for sf in h.suspected_files
            if sf
        ]
        ev_lines: list[str] = []
        recovery_hints: list[str] = []
        for ev in self._evidence_records[-8:]:
            detail = ""
            if ev.stage != WorkflowPhase.REPRODUCE and ev.artifact_ref:
                try:
                    art = self.tool_executor.get_artifact(ev.artifact_ref)
                    out_txt = "\n".join(
                        s.strip() for s in (art.raw_stdout, art.raw_stderr) if s and s.strip()
                    )
                    if out_txt:
                        compact = out_txt[-320:].replace("\n", " | ")
                        detail = f" -> output: {compact}"
                except Exception:
                    pass
            ev_lines.append(f"- {ev.evidence_id}: {ev.summary}{detail}")
            if ev.validity == ExperimentValidity.EXECUTION_FAILED and "interactive stdin" in ev.validity_reason:
                hint = (
                    "RECOVERY: Previous probe aborted reading stdin (`click.prompt`/`input`). "
                    "Include `from unittest.mock import patch` at the top of `probe_code` and wrap the call "
                    "with `with patch('click.prompt', return_value=...) as m:` to inspect passed arguments."
                )
                if hint not in recovery_hints:
                    recovery_hints.append(hint)
            elif ev.validity == ExperimentValidity.NON_DIAGNOSTIC and ev.validity_reason:
                hint = (
                    f"VALIDITY WARNING: {ev.validity_reason}. "
                    "You MUST call the real target function and branch `print(...)` on its actual return value or raised exception (never `locals()` or unconditional prints)."
                )
                if hint not in recovery_hints:
                    recovery_hints.append(hint)

        recovery_block = (
            "\nCRITICAL PROBE RECOVERY GUIDANCE:\n" + "\n".join(f"- {h}" for h in recovery_hints) + "\n"
            if recovery_hints
            else ""
        )
        test_ref_block = (
            f"\nFailing Reproduction Test Snippet (Reference for Exact Call Signatures & Mocks):\n{self._reproduction_test_snippet[:1400]}\n"
            if self._reproduction_test_snippet
            else ""
        )
        return (
            f"Bug Report:\n{self.bug_report}\n\n"
            f"Active Hypotheses:\n" + "\n".join(hyp_lines) + "\n\n"
            f"Recorded Evidence:\n" + ("\n".join(ev_lines) if ev_lines else "(none)") + "\n"
            f"{recovery_block}"
            f"{test_ref_block}\n"
            f"Workspace Files (Ranked): {self._ranked_workspace_files_header(40)}\n\n"
            f"Visible Source Contents:\n{self._format_workspace_files_block(max_chars_per_file=3500, focus_symbols=hyp_syms, priority_files=hyp_files, max_total_chars=10500)}\n"
        )

    def _build_select_experiment_prompt(self, candidates: list[ExperimentPlan]) -> str:
        hyp_lines = [
            f"- {h.id} [{h.status.value}, weight={h.weight:.3f}]: {h.description}"
            for h in self._hypotheses
            if h.status != HypothesisStatus.CONTRADICTED
        ]
        cand_lines: list[str] = []
        for c in candidates:
            preds_str = ", ".join(
                f"{hid}:p={p.pass_likelihood:.2f}"
                + (f" ({p.expected_observation})" if p.expected_observation else "")
                for hid, p in sorted(c.predictions.items())
            )
            check_str = (
                f"{c.observable_check.kind.value}"
                f"({c.observable_check.value!r}, case_sensitive={c.observable_check.case_sensitive})"
            )
            exec_spec = (
                f"\n  probe_code:\n{c.probe_code}"
                if c.probe_code
                else f"\n  tool_arguments: {c.tool_arguments}"
            )
            cand_lines.append(
                f"- {c.id}: {c.title} | tool={c.tool_name.value} | cost={c.estimated_cost:.2f} "
                f"| temporarily_modifies_code={c.temporarily_modifies_code} "
                f"| check={check_str} | predictions={{{preds_str}}} | tests={c.what_is_tested}{exec_spec}"
            )
        return (
            "Active Hypotheses:\n"
            + "\n".join(hyp_lines)
            + "\n\nCandidate Experiments (Full Information-Matched Specification):\n"
            + "\n".join(cand_lines)
        )

    def _build_repair_prompt(self, supported: Hypothesis | None) -> str:
        is_confirmed = supported is not None and supported.status == HypothesisStatus.SUPPORTED
        hyp_heading = (
            "Supported Root-Cause Hypothesis"
            if is_confirmed
            else "Leading Uncontradicted Candidate Hypothesis (Verification-Only Recovery)"
        )
        supp_desc = (
            f"{supported.id}: {supported.description} "
            f"(files={supported.suspected_files}, funcs={supported.suspected_functions})"
            if supported is not None
            else "Candidate root cause from reproduction context"
        )
        focus_syms = list(supported.suspected_functions) if supported is not None else []
        priority_files = list(supported.suspected_files) if supported is not None else []
        for exp in self._experiments:
            if exp.status == ExperimentStatus.COMPLETED:
                for ef in exp.executed_workspace_files:
                    if not is_test_file_path(ef) and ef not in priority_files:
                        priority_files.append(ef)
                for efn in exp.executed_workspace_functions:
                    fn_short = efn.split(":", 1)[-1].strip()
                    if fn_short and fn_short not in focus_syms:
                        focus_syms.append(fn_short)
        ev_blocks: list[str] = []
        for ev in self._evidence_records:
            if ev.stage == WorkflowPhase.REPRODUCE:
                continue
            out_preview = ""
            if ev.artifact_ref:
                try:
                    art = self.tool_executor.get_artifact(ev.artifact_ref)
                    combined_out = "\n".join(x.strip() for x in (art.raw_stdout, art.raw_stderr) if x and x.strip())
                    if combined_out:
                        out_preview = f"\n  Output: {combined_out[:600]}"
                except Exception:
                    pass
            ev_blocks.append(f"- [{ev.evidence_id}] {ev.summary}{out_preview}")
        evidence_section = (
            "\nRecorded Diagnostic Probe Evidence:\n" + "\n".join(ev_blocks) + "\n"
            if ev_blocks
            else ""
        )
        feedback = (
            f"\nPrevious Repair Attempt Feedback:\n{self._last_verification_feedback}\n"
            if self._last_verification_feedback
            else ""
        )
        test_block = (
            f"\nFailing Reproduction Test (Read-Only Specification — DO NOT MODIFY):\n{self._reproduction_test_snippet}\n"
            if self._reproduction_test_snippet
            else ""
        )
        return (
            f"Bug Report:\n{self.bug_report}\n\n"
            f"{hyp_heading}:\n{supp_desc}\n"
            f"{evidence_section}\n"
            f"Reproduction Failure:\n{strip_benign_python_warnings(self._reproduction_output)[:2200]}\n"
            f"{test_block}"
            f"{feedback}\n"
            f"Exact Current Source Files:\n"
            f"{self._format_workspace_files_block(max_chars_per_file=6500, focus_symbols=focus_syms, priority_files=priority_files, max_total_chars=13500)}\n"
        )
