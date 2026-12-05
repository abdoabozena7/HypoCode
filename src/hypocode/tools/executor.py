"""WorkspaceToolExecutor implementing all 11 typed HypoCode tools with sandboxing and artifact persistence."""

from __future__ import annotations

import fnmatch
import importlib.metadata
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from hypocode.contracts import (
    IsolationMode,
    OutputChunkCallback,
    PatchEdit,
    RawEvidenceArtifact,
    ToolName,
    ToolResult,
)
from hypocode.workspace.artifacts import ArtifactStore
from hypocode.workspace.manager import WorkspaceManager

_PROBE_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")

_SENSITIVE_ENV_SUBSTRINGS: tuple[str, ...] = (
    "API_KEY",
    "SECRET",
    "TOKEN",
    "PASSWORD",
    "CREDENTIAL",
    "PRIVATE_KEY",
)

_SENSITIVE_ENV_PREFIXES: tuple[str, ...] = (
    "OPENAI_",
    "ANTHROPIC_",
    "GITHUB_",
    "AWS_",
    "AZURE_",
)

_SAFE_GIT_SUBCOMMANDS: frozenset[str] = frozenset(
    {
        "status",
        "diff",
        "log",
        "show",
        "rev-parse",
        "ls-files",
        "branch",
    }
)

_DISALLOWED_GIT_FLAGS: frozenset[str] = frozenset(
    {
        "-C",
        "-c",
        "--git-dir",
        "--work-tree",
        "--exec-path",
    }
)

_DISALLOWED_PYTHON_SANDBOX_FLAGS: frozenset[str] = frozenset(
    {
        "-I",
        "-E",
        "-S",
    }
)

_SHELL_OPERATOR_TOKENS: frozenset[str] = frozenset(
    {
        "&&",
        "||",
        ";",
        "|",
        ">",
        ">>",
        "<",
        "<<",
        "&",
        "2>",
        "2>&1",
    }
)

_HIDDEN_LIST_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        "__pycache__",
        ".pytest_cache",
        ".venv",
        ".evaluator_vault",
    }
)

_SITECUSTOMIZE_SOURCE = r'''"""HypoCode subprocess C-runtime audit & network sandbox loaded automatically via PYTHONPATH."""

import os
import socket
import sys
import threading

_guard_state = threading.local()
_orig_connect = socket.socket.connect
_orig_connect_ex = socket.socket.connect_ex
_orig_create_connection = socket.create_connection
_orig_sendto = socket.socket.sendto
_orig_socketpair = getattr(socket, "socketpair", None)

_BLOCK_NET = os.environ.get("_HYPOCODE_SANDBOX_BLOCK_NET", "1") == "1"
_WS_RAW = os.environ.get("_HYPOCODE_SANDBOX_WORKSPACE", "").strip()
_TMP_RAW = os.environ.get("_HYPOCODE_SANDBOX_TMP", "").strip()
_WRITE_FLAGS = (
    getattr(os, "O_WRONLY", 1)
    | getattr(os, "O_RDWR", 2)
    | getattr(os, "O_CREAT", 0)
    | getattr(os, "O_TRUNC", 0)
    | getattr(os, "O_APPEND", 0)
)
_BLOCKED_SPAWN_BINARIES = frozenset(
    {
        "curl",
        "curl.exe",
        "wget",
        "wget.exe",
        "powershell",
        "powershell.exe",
        "pwsh",
        "pwsh.exe",
        "nc",
        "ncat",
        "netcat",
        "ssh",
        "ssh.exe",
        "scp",
        "scp.exe",
    }
)


def _collect_allowed_write_roots():
    roots = []
    for raw in (_WS_RAW, _TMP_RAW):
        if not raw:
            continue
        for fn in (os.path.abspath, os.path.realpath):
            try:
                norm = os.path.normcase(fn(raw)).rstrip(os.sep)
                if norm and norm not in roots:
                    roots.append(norm)
            except OSError:
                pass
    return tuple(roots)


_ALLOWED_WRITE_ROOTS = _collect_allowed_write_roots() if _WS_RAW else ()
_NULL_DEVICES = frozenset({os.path.normcase(os.devnull), "nul", r"\\.\nul", "/dev/null"})


def _is_null_device(text: str) -> bool:
    norm = os.path.normcase(text.strip())
    return norm in _NULL_DEVICES or norm.endswith("\\nul")



def _is_within_allowed_roots(norm_path: str) -> bool:
    for root in _ALLOWED_WRITE_ROOTS:
        if norm_path == root or norm_path.startswith(root + os.sep):
            return True
    return False


def _is_allowed_write_target(raw_target) -> bool:
    try:
        text = os.fsdecode(raw_target)
    except Exception:
        return False
    low = text.lower()
    if ".evaluator_vault" in low:
        return False
    if _is_null_device(text):
        return True
    if not _ALLOWED_WRITE_ROOTS:
        return True
    try:
        abs_norm = os.path.normcase(os.path.abspath(text))
        real_norm = os.path.normcase(os.path.realpath(text))
    except OSError:
        return False
    return _is_within_allowed_roots(abs_norm) and _is_within_allowed_roots(real_norm)


def _blocked_connect(self, address):
    if getattr(_guard_state, "in_socketpair", False):
        return _orig_connect(self, address)
    raise RuntimeError("Network access blocked by HypoCode sandbox")


def _blocked_connect_ex(self, address):
    if getattr(_guard_state, "in_socketpair", False):
        return _orig_connect_ex(self, address)
    raise RuntimeError("Network access blocked by HypoCode sandbox")


def _blocked_create_connection(address, *args, **kwargs):
    raise RuntimeError("Network access blocked by HypoCode sandbox")


def _blocked_sendto(self, data, *args):
    raise RuntimeError("Network access blocked by HypoCode sandbox")


def _guarded_socketpair(*args, **kwargs):
    _guard_state.in_socketpair = True
    try:
        return _orig_socketpair(*args, **kwargs)
    finally:
        _guard_state.in_socketpair = False


def _hypocode_audit_hook(event, args):
    if getattr(_guard_state, "in_audit", False):
        return
    _guard_state.in_audit = True
    try:
        if event in ("socket.connect", "socket.sendto"):
            if _BLOCK_NET and not getattr(_guard_state, "in_socketpair", False):
                raise RuntimeError("Network access blocked by HypoCode sandbox")
            return

        if event == "subprocess.Popen" and _BLOCK_NET and args:
            executable = args[0]
            cmd_args = args[1] if len(args) > 1 else None
            cand = ""
            if isinstance(executable, (str, bytes, os.PathLike)):
                cand = os.path.basename(os.fsdecode(executable)).lower()
            elif isinstance(cmd_args, (list, tuple)) and cmd_args:
                cand = os.path.basename(str(cmd_args[0])).lower()
            if cand in _BLOCKED_SPAWN_BINARIES:
                raise PermissionError(f"Subprocess executable {cand!r} blocked by HypoCode sandbox")
            return

        if event == "open" and args:
            path_arg = args[0]
            mode_arg = args[1] if len(args) > 1 else None
            flags_arg = args[2] if len(args) > 2 else 0
            if isinstance(path_arg, (str, bytes, os.PathLike)):
                path_str = os.fsdecode(path_arg)
                if ".evaluator_vault" in path_str.lower():
                    raise PermissionError("Access to .evaluator_vault blocked by HypoCode sandbox")
                is_write = (isinstance(mode_arg, str) and any(ch in mode_arg for ch in "wax+")) or (
                    isinstance(flags_arg, int) and bool(flags_arg & _WRITE_FLAGS)
                )
                if is_write and _WS_RAW and not _is_allowed_write_target(path_str):
                    raise PermissionError(
                        f"Filesystem write outside workspace blocked by HypoCode sandbox: {path_str}"
                    )
            return

        if event in ("os.remove", "os.unlink", "os.rmdir", "os.mkdir", "shutil.rmtree") and args:
            target = args[0]
            if _WS_RAW and isinstance(target, (str, bytes, os.PathLike)) and not _is_allowed_write_target(target):
                raise PermissionError(
                    f"Filesystem mutation ({event}) outside workspace blocked by HypoCode sandbox: "
                    f"{os.fsdecode(target)}"
                )
            return

        if event in ("os.rename", "os.replace") and len(args) >= 2:
            for target in (args[0], args[1]):
                if _WS_RAW and isinstance(target, (str, bytes, os.PathLike)) and not _is_allowed_write_target(target):
                    raise PermissionError(
                        f"Filesystem rename/replace outside workspace blocked by HypoCode sandbox: "
                        f"{os.fsdecode(target)}"
                    )
    finally:
        _guard_state.in_audit = False


if _BLOCK_NET:
    socket.socket.connect = _blocked_connect
    socket.socket.connect_ex = _blocked_connect_ex
    socket.create_connection = _blocked_create_connection
    socket.socket.sendto = _blocked_sendto
    if _orig_socketpair is not None:
        socket.socketpair = _guarded_socketpair

sys.addaudithook(_hypocode_audit_hook)
'''

_PROBE_TRACE_RUNNER_SOURCE = r'''import ast
import atexit
import io
import json
import os
import runpy
import sys

def _extract_probe_comparison_constants(script_path: str) -> list:
    consts = []
    try:
        with open(script_path, "r", encoding="utf-8", errors="ignore") as fh:
            tree = ast.parse(fh.read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Compare):
                for side in [node.left, *node.comparators]:
                    if isinstance(side, ast.Constant) and isinstance(side.value, (int, float, str, bool)):
                        if side.value not in consts:
                            consts.append(side.value)
                    elif (
                        isinstance(side, ast.UnaryOp)
                        and isinstance(side.op, ast.USub)
                        and isinstance(side.operand, ast.Constant)
                        and isinstance(side.operand.value, (int, float))
                    ):
                        val = -side.operand.value
                        if val not in consts:
                            consts.append(val)
    except Exception:
        pass
    return consts[:6]

def _run_counterfactual_sweeps(probe_script: str, ws_root: str, ws_dir: str, executed_funcs: set[str]) -> list[dict]:
    # Discover loaded workspace modules and patchable callables / attributes
    try:
        with open(probe_script, "r", encoding="utf-8", errors="ignore") as fh:
            probe_src = fh.read()
        probe_code_obj = compile(probe_src, probe_script, "exec")
    except Exception:
        return []

    ws_modules = []
    probe_dir_prefix = os.path.normcase(os.path.join(ws_root, ".hypocode_probes"))
    for mod in list(sys.modules.values()):
        mf = getattr(mod, "__file__", None)
        if not mf:
            continue
        try:
            rmf = os.path.normcase(os.path.realpath(mf))
        except OSError:
            continue
        if (rmf == ws_root or rmf.startswith(ws_root + os.sep)) and not rmf.startswith(probe_dir_prefix):
            ws_modules.append(mod)

    if not ws_modules:
        return []

    called_short = {fn.split(":", 1)[-1] for fn in executed_funcs if ":" in fn}
    patch_targets = []  # (owner_obj, attr_name, orig_val, kind)
    seen_ids = set()

    for mod in ws_modules:
        for attr_name, val in list(vars(mod).items()):
            if attr_name.startswith("__"):
                continue
            if inspect_is_func := callable(val) and hasattr(val, "__code__"):
                if not called_short or attr_name in called_short or getattr(val.__code__, "co_name", "") in called_short:
                    key = (id(mod), attr_name)
                    if key not in seen_ids:
                        seen_ids.add(key)
                        patch_targets.append((mod, attr_name, val, "func"))
            elif isinstance(val, type) and getattr(val, "__module__", "") == getattr(mod, "__name__", ""):
                for m_name, m_val in list(vars(val).items()):
                    if m_name.startswith("__") and m_name not in ("__call__", "__len__", "__bool__", "__getitem__"):
                        continue
                    raw_fn = m_val.__func__ if isinstance(m_val, (staticmethod, classmethod)) else m_val
                    if callable(raw_fn) and hasattr(raw_fn, "__code__"):
                        if not called_short or m_name in called_short:
                            key = (id(val), m_name)
                            if key not in seen_ids:
                                seen_ids.add(key)
                                patch_targets.append((val, m_name, m_val, "method"))
            elif not executed_funcs and isinstance(val, (int, float, str, bool, list, dict, tuple)):
                key = (id(mod), attr_name)
                if key not in seen_ids:
                    seen_ids.add(key)
                    patch_targets.append((mod, attr_name, val, "const"))

    if not patch_targets:
        return []

    cmp_consts = _extract_probe_comparison_constants(probe_script)
    _det_noop_fn = lambda *x, **k: None
    stub_specs = [
        ("cf_zero", lambda *a, **kw: 0, -999991),
        ("cf_neg_int", lambda *a, **kw: -314159, -314159),
        ("cf_bool_false", lambda *a, **kw: False, False),
        ("cf_alt_str", lambda *a, **kw: "__CF_ALT__", "__CF_ALT__"),
        ("cf_noop_none", lambda *a, **kw: None, None),
        ("cf_noop_callable", lambda *a, **kw: _det_noop_fn, None),
        ("cf_arg_sensitive", lambda *a, **kw: repr((a, sorted(kw.items()))), "__CF_ARG__"),
    ]
    for idx, cval in enumerate(cmp_consts[:4]):
        stub_specs.append((f"cf_ast_{idx}", (lambda v: (lambda *a, **kw: v))(cval), cval))
    if len(cmp_consts) >= 2:
        def _make_seq_stub(vals):
            it = iter(vals)
            def _seq(*a, **kw):
                return next(it, vals[-1])
            return _seq
        stub_specs.append(("cf_ast_seq", _make_seq_stub(cmp_consts), cmp_consts[0]))

    results = []
    orig_out, orig_err = sys.stdout, sys.stderr
    for stub_name, stub_fn, stub_const in stub_specs:
        buf_out, buf_err = io.StringIO(), io.StringIO()
        rc = 0
        try:
            for owner, aname, orig_v, kind in patch_targets:
                if kind == "const":
                    setattr(owner, aname, stub_const)
                elif kind == "method":
                    setattr(owner, aname, (lambda f: (lambda self, *a, **kw: f(*a, **kw)))(stub_fn))
                else:
                    setattr(owner, aname, stub_fn)
            sys.stdout, sys.stderr = buf_out, buf_err
            ns = {"__name__": "__main__", "__file__": probe_script}
            try:
                exec(probe_code_obj, ns)
            except SystemExit as sexc:
                code_arg = sexc.code
                rc = 0 if code_arg is None else (code_arg if isinstance(code_arg, int) else 1)
            except AssertionError as aexc:
                rc = 1
                buf_err.write(f"AssertionError: {aexc}\n")
            except Exception as exc:
                rc = 2
                buf_err.write(f"Traceback (most recent call last):\n{type(exc).__name__}: {exc}\n")
        finally:
            sys.stdout, sys.stderr = orig_out, orig_err
            for owner, aname, orig_v, _kind in patch_targets:
                try:
                    setattr(owner, aname, orig_v)
                except Exception:
                    pass
            try:
                atexit._clear()
            except Exception:
                pass
        results.append(
            {
                "stub": stub_name,
                "exit_status": rc,
                "stdout": buf_out.getvalue()[:2000],
                "stderr": buf_err.getvalue()[:1000],
            }
        )
    return results

def _main() -> None:
    ws_root = os.path.normcase(os.path.realpath(sys.argv[1])).rstrip(os.sep)
    trace_out = sys.argv[2]
    probe_script = sys.argv[3]
    sys.argv = [probe_script, *sys.argv[4:]]
    ws_dir = os.path.realpath(ws_root)
    if ws_dir not in sys.path:
        sys.path.insert(0, ws_dir)
    src_dir = os.path.join(ws_dir, "src")
    if os.path.isdir(src_dir) and src_dir not in sys.path:
        sys.path.insert(0, src_dir)

    executed_files: set[str] = set()
    executed_funcs: set[str] = set()
    probe_dir_prefix = os.path.normcase(os.path.join(ws_root, ".hypocode_probes"))

    def _is_import_machinery_on_stack(f) -> bool:
        cur = f.f_back
        while cur is not None:
            cf = cur.f_code.co_filename or ""
            cn = cur.f_code.co_name or ""
            if "importlib" in cf and "_bootstrap" in cf and cn in ("_find_and_load", "_load_unlocked", "_exec"):
                return True
            cur = cur.f_back
        return False

    def _profiler(frame, event, _arg):
        if event != "call":
            return
        code = frame.f_code
        fname = code.co_filename
        if not fname or fname.startswith("<"):
            return
        try:
            real_f = os.path.normcase(os.path.realpath(fname))
        except OSError:
            return
        if not (real_f == ws_root or real_f.startswith(ws_root + os.sep)):
            return
        if real_f == probe_dir_prefix or real_f.startswith(probe_dir_prefix + os.sep):
            return
        try:
            rel = os.path.relpath(os.path.realpath(fname), ws_dir).replace("\\", "/")
        except ValueError:
            return
        if rel.startswith("..") or rel.startswith(".hypocode_probes/"):
            return
        executed_files.add(rel)
        fn_name = code.co_name
        # Exclude `<module>` top-level frames, `class Foo:` body frames (`__qualname__` in f_locals),
        # and any helper called strictly during `import` module initialization (`importlib._bootstrap`).
        is_class_body = "__qualname__" in frame.f_locals and "__module__" in frame.f_locals
        if (
            fn_name
            and fn_name != "<module>"
            and not is_class_body
            and not _is_import_machinery_on_stack(frame)
        ):
            executed_funcs.add(f"{rel}:{fn_name}")

    primary_exit: int | None = None
    sys.setprofile(_profiler)
    try:
        try:
            runpy.run_path(probe_script, run_name="__main__")
        except SystemExit as sexc:
            primary_exit = 0 if sexc.code is None else (sexc.code if isinstance(sexc.code, int) else 1)
    finally:
        sys.setprofile(None)
        cf_runs = []
        try:
            cf_runs = _run_counterfactual_sweeps(probe_script, ws_root, ws_dir, executed_funcs)
        except Exception:
            cf_runs = []
        try:
            with open(trace_out, "w", encoding="utf-8") as fh:
                json.dump(
                    {
                        "executed_workspace_files": sorted(executed_files),
                        "executed_workspace_functions": sorted(executed_funcs),
                        "counterfactual_runs": cf_runs,
                    },
                    fh,
                )
        except OSError:
            pass
    if primary_exit is not None:
        sys.exit(primary_exit)

if __name__ == "__main__":
    _main()
'''


@dataclass
class _ExecutionOutcome:
    exit_status: int
    raw_stdout: str = ""
    raw_stderr: str = ""
    affected_files: list[str] = field(default_factory=list)
    git_diff_after: str | None = None
    error_info: str | None = None
    execution_trace: dict[str, Any] | None = None


@dataclass
class _DiffHunk:
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    lines: list[str]


@dataclass
class _FilePatchSpec:
    old_path: str | None
    new_path: str | None
    hunks: list[_DiffHunk]


def _json_safe_dict(data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, val in data.items():
        if isinstance(val, PatchEdit):
            out[str(key)] = val.model_dump()
        elif isinstance(val, Path):
            out[str(key)] = str(val)
        elif isinstance(val, list):
            out[str(key)] = [
                item.model_dump() if isinstance(item, PatchEdit) else (str(item) if isinstance(item, Path) else item)
                for item in val
            ]
        else:
            try:
                json.dumps(val)
                out[str(key)] = val
            except TypeError:
                out[str(key)] = repr(val)
    return out


def _split_command_string(command: str) -> list[str]:
    """Split a command string safely without shell expansion, preserving Windows backslashes and rejecting chaining."""
    if "\x00" in command:
        raise ValueError("Command must not contain null bytes")
    if "\n" in command or "\r" in command:
        raise ValueError("Multiline shell commands / newline chaining are not allowed")

    tokens: list[str] = []
    current: list[str] = []
    token_started = False
    in_single = False
    in_double = False
    i = 0
    n = len(command)

    while i < n:
        ch = command[i]
        if in_single:
            if ch == "'":
                in_single = False
            else:
                current.append(ch)
            i += 1
            continue

        if in_double:
            if ch == "\\" and i + 1 < n and command[i + 1] in ('"', "\\"):
                next_ch = command[i + 1]
                if next_ch == '"':
                    current.append('"')
                    i += 2
                    continue
                # Keep paired backslashes only when escaping a closing quote
                if i + 2 < n and command[i + 2] == '"':
                    current.append("\\")
                    i += 2
                    continue
            if ch == '"':
                in_double = False
            else:
                current.append(ch)
            i += 1
            continue

        # Unquoted context: reject shell chaining / redirection metacharacters
        two_char = command[i : i + 2]
        if two_char in ("&&", "||", ">>", "<<", "$(", "2>"):
            raise ValueError(f"Shell metacharacter {two_char!r} is not allowed in run_command")
        if ch in (";", "|", ">", "<", "&", "`"):
            raise ValueError(f"Shell metacharacter {ch!r} is not allowed in run_command")

        if ch.isspace():
            if token_started:
                tokens.append("".join(current))
                current = []
                token_started = False
            i += 1
            continue

        if ch == "'":
            in_single = True
            token_started = True
            i += 1
            continue

        if ch == '"':
            in_double = True
            token_started = True
            i += 1
            continue

        current.append(ch)
        token_started = True
        i += 1

    if in_single or in_double:
        raise ValueError("Unclosed quote in command string")

    if token_started:
        tokens.append("".join(current))

    if not tokens:
        raise ValueError("Command argv must be non-empty")
    return tokens


def _parse_unified_diff(diff_text: str) -> list[_FilePatchSpec]:
    """Parse a unified diff into per-file patch specifications, rejecting malformed headers or lines."""
    if not isinstance(diff_text, str) or not diff_text.strip():
        raise ValueError("unified_diff must be a non-empty string")

    lines = diff_text.splitlines()
    specs: list[_FilePatchSpec] = []
    idx = 0
    total = len(lines)

    def _clean_diff_path(header_val: str, prefix: str) -> str | None:
        cleaned = header_val.split("\t", 1)[0].strip()
        if len(cleaned) >= 2 and cleaned[0] == '"' and cleaned[-1] == '"':
            cleaned = cleaned[1:-1]
        if cleaned == "/dev/null":
            return None
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :]
        if not cleaned:
            raise ValueError(f"Invalid empty file path in diff header: {header_val!r}")
        return cleaned

    while idx < total:
        line = lines[idx]
        if not line.strip():
            idx += 1
            continue
        if line.startswith(
            (
                "diff --git ",
                "index ",
                "new file mode ",
                "deleted file mode ",
                "old mode ",
                "new mode ",
                "similarity index ",
            )
        ):
            idx += 1
            continue
        if line.startswith(("rename from ", "rename to ", "Binary files ")):
            raise ValueError(f"Unsupported binary or rename diff directive: {line}")

        if not line.startswith("--- "):
            raise ValueError(f"Malformed unified_diff: expected '--- ' file header, got {line!r}")

        old_path = _clean_diff_path(line[4:], "a/")
        idx += 1
        if idx >= total or not lines[idx].startswith("+++ "):
            raise ValueError("Malformed unified_diff: missing '+++ ' header after '--- '")
        new_path = _clean_diff_path(lines[idx][4:], "b/")
        idx += 1

        if old_path is None and new_path is None:
            raise ValueError("Malformed unified_diff: both old and new paths are /dev/null")

        hunks: list[_DiffHunk] = []
        while idx < total:
            hline = lines[idx]
            if hline.startswith(("diff --git ", "--- ")):
                break
            if not hline.strip() and hunks:
                # Trailing blank lines at the end of diff text
                if all(not rest.strip() for rest in lines[idx:]):
                    idx = total
                    break
            match = _HUNK_HEADER_RE.match(hline)
            if not match:
                raise ValueError(f"Malformed hunk header in unified_diff: {hline!r}")

            old_start = int(match.group(1))
            old_count = int(match.group(2)) if match.group(2) is not None else 1
            new_start = int(match.group(3))
            new_count = int(match.group(4)) if match.group(4) is not None else 1
            idx += 1

            hunk_lines: list[str] = []
            seen_old = 0
            seen_new = 0
            while idx < total:
                cline = lines[idx]
                if cline.startswith(("diff --git ", "--- ", "@@ ")):
                    break
                if cline.startswith("\\"):
                    hunk_lines.append(cline)
                    idx += 1
                    continue
                if cline == "" and seen_old >= old_count and seen_new >= new_count:
                    if all(not rest.strip() for rest in lines[idx:]):
                        idx = total
                        break
                if not cline or cline[0] not in (" ", "+", "-"):
                    raise ValueError(f"Malformed line inside diff hunk: {cline!r}")
                prefix_ch = cline[0]
                if prefix_ch == " ":
                    seen_old += 1
                    seen_new += 1
                elif prefix_ch == "-":
                    seen_old += 1
                elif prefix_ch == "+":
                    seen_new += 1
                hunk_lines.append(cline)
                idx += 1

            if not hunk_lines and (old_count > 0 or new_count > 0):
                raise ValueError("Empty diff hunk body")
            hunks.append(
                _DiffHunk(
                    old_start=old_start,
                    old_count=old_count,
                    new_start=new_start,
                    new_count=new_count,
                    lines=hunk_lines,
                )
            )

        if not hunks:
            raise ValueError("Malformed unified_diff: file section contains no @@ hunks")
        specs.append(_FilePatchSpec(old_path=old_path, new_path=new_path, hunks=hunks))

    if not specs:
        raise ValueError("Malformed unified_diff: no file patches found")
    return specs


def _apply_hunks_to_text(original_text: str, hunks: list[_DiffHunk], file_label: str) -> str:
    """Apply parsed unified diff hunks to file text, preserving newline convention."""
    newline = "\r\n" if "\r\n" in original_text else "\n"
    had_trailing_newline = original_text.endswith(("\n", "\r\n")) or original_text == ""
    src_lines = original_text.splitlines()

    line_offset = 0
    no_eof_newline = False

    for hunk in hunks:
        expected_old: list[str] = []
        replacement_new: list[str] = []
        last_op = ""
        saw_no_newline_for_new = False

        for hline in hunk.lines:
            if hline.startswith("\\"):
                if last_op in ("+", " "):
                    saw_no_newline_for_new = True
                continue
            tag = hline[0]
            body = hline[1:]
            last_op = tag
            saw_no_newline_for_new = False
            if tag == " ":
                expected_old.append(body)
                replacement_new.append(body)
            elif tag == "-":
                expected_old.append(body)
            elif tag == "+":
                replacement_new.append(body)

        if not expected_old:
            insert_at = max(0, min(len(src_lines), hunk.old_start + line_offset))
            src_lines[insert_at:insert_at] = replacement_new
            line_offset += len(replacement_new)
        else:
            preferred_idx = max(0, hunk.old_start - 1 + line_offset)
            old_len = len(expected_old)
            apply_idx: int | None = None

            if preferred_idx + old_len <= len(src_lines) and src_lines[preferred_idx : preferred_idx + old_len] == expected_old:
                apply_idx = preferred_idx
            else:
                matches = [
                    pos
                    for pos in range(0, len(src_lines) - old_len + 1)
                    if src_lines[pos : pos + old_len] == expected_old
                ]
                if len(matches) == 1:
                    apply_idx = matches[0]
                elif len(matches) > 1:
                    raise ValueError(f"Ambiguous hunk context in {file_label}: matched {len(matches)} positions")
                else:
                    raise ValueError(f"Patch hunk context mismatch in {file_label} around line {hunk.old_start}")

            if apply_idx + old_len == len(src_lines) and saw_no_newline_for_new:
                no_eof_newline = True
            src_lines[apply_idx : apply_idx + old_len] = replacement_new
            line_offset += len(replacement_new) - old_len

    if not src_lines:
        return ""
    joined = newline.join(src_lines)
    if had_trailing_newline and not no_eof_newline:
        joined += newline
    return joined


class WorkspaceToolExecutor:
    """Executes all 11 typed HypoCode tools inside an isolated WorkspaceManager."""

    def __init__(
        self,
        workspace_manager: WorkspaceManager,
        artifact_store: ArtifactStore,
        default_timeout_seconds: float = 30.0,
        max_context_output_chars: int = 12000,
        isolation_mode: IsolationMode = IsolationMode.SUBPROCESS_SANDBOX,
        block_network_in_subprocesses: bool = True,
        python_executable: str | None = None,
        allowed_executables: set[str] | None = None,
        docker_image: str = "hypocode-sandbox:py312",
    ) -> None:
        if default_timeout_seconds <= 0:
            raise ValueError("default_timeout_seconds must be > 0")
        if max_context_output_chars <= 0:
            raise ValueError("max_context_output_chars must be > 0")

        self._workspace_manager = workspace_manager
        self._artifact_store = artifact_store
        self._default_timeout_seconds = float(default_timeout_seconds)
        self._max_context_output_chars = int(max_context_output_chars)
        self._isolation_mode = IsolationMode(isolation_mode)
        self._block_network_in_subprocesses = bool(block_network_in_subprocesses)
        self._python_executable = str(Path(python_executable).resolve()) if python_executable else sys.executable
        self._allowed_executables = (
            {name.lower() for name in allowed_executables}
            if allowed_executables is not None
            else {
                "python",
                "python3",
                "python.exe",
                "python3.exe",
                "pytest",
                "pytest.exe",
                "git",
                "git.exe",
                "node",
                "node.exe",
                "npm",
                "npm.cmd",
                "npx",
                "npx.cmd",
                "go",
                "go.exe",
                "cargo",
                "cargo.exe",
                "dotnet",
                "dotnet.exe",
            }
        )
        self._docker_image = docker_image
        self._counter = 0
        self._counter_lock = threading.Lock()
        self._netguard_dir = self._artifact_store.artifacts_dir / "_netguard"
        self._ensure_netguard_dir()

    @property
    def workspace_path(self) -> Path:
        return self._workspace_manager.workspace_path

    @property
    def artifacts_dir(self) -> Path:
        return self._artifact_store.artifacts_dir

    @property
    def workspace_manager(self) -> WorkspaceManager:
        return self._workspace_manager

    @property
    def artifact_store(self) -> ArtifactStore:
        return self._artifact_store

    @property
    def python_executable(self) -> str:
        return self._python_executable

    @property
    def max_context_output_chars(self) -> int:
        return self._max_context_output_chars

    def _ensure_netguard_dir(self) -> Path:
        self._netguard_dir.mkdir(parents=True, exist_ok=True)
        sc_path = self._netguard_dir / "sitecustomize.py"
        if not sc_path.is_file() or sc_path.read_text(encoding="utf-8") != _SITECUSTOMIZE_SOURCE:
            sc_path.write_text(_SITECUSTOMIZE_SOURCE, encoding="utf-8")
        return self._netguard_dir

    def _next_ids(self) -> tuple[str, str]:
        with self._counter_lock:
            self._counter += 1
            seq = self._counter
        token = uuid.uuid4().hex[:8]
        return f"inv_{seq:04d}_{token}", f"art_{seq:04d}_{token}"

    def _truncate_for_context(self, text: str) -> tuple[str, bool]:
        limit = self._max_context_output_chars
        if len(text) <= limit:
            return text, False
        marker = "\n...[truncated]"
        if limit <= len(marker):
            return text[:limit], True
        return text[: limit - len(marker)] + marker, True

    def get_artifact(self, artifact_ref: str) -> RawEvidenceArtifact:
        """Retrieve a persisted RawEvidenceArtifact by ID or path."""
        return self._artifact_store.load(artifact_ref)

    def cleanup_probes(self) -> list[str]:
        """Remove all temporary probe files in .hypocode_probes/."""
        return self._workspace_manager.cleanup_probes()

    def snapshot_diff(self) -> str:
        """Return current workspace Git diff against baseline commit."""
        return self._workspace_manager.git_diff()

    def execute(
        self,
        tool_name: ToolName | str,
        arguments: dict[str, Any] | None = None,
        on_output_chunk: OutputChunkCallback | None = None,
    ) -> ToolResult:
        """Execute one of the 11 HypoCode tools and always persist a RawEvidenceArtifact."""
        resolved_tool = ToolName(tool_name)
        raw_args = dict(arguments) if isinstance(arguments, dict) else {}
        validated_args = _json_safe_dict(raw_args)
        invocation_id, artifact_id = self._next_ids()
        started = time.perf_counter()

        try:
            if arguments is not None and not isinstance(arguments, dict):
                raise ValueError(f"Tool arguments must be a dict or None, got {type(arguments).__name__}")
            outcome = self._dispatch(resolved_tool, raw_args, validated_args, on_output_chunk)
        except Exception as exc:
            outcome = _ExecutionOutcome(
                exit_status=1,
                raw_stdout="",
                raw_stderr=str(exc),
                error_info=str(exc),
            )

        duration = max(0.0, time.perf_counter() - started)
        ctx_stdout, stdout_trunc = self._truncate_for_context(outcome.raw_stdout)
        ctx_stderr, stderr_trunc = self._truncate_for_context(outcome.raw_stderr)

        artifact = RawEvidenceArtifact(
            artifact_id=artifact_id,
            invocation_id=invocation_id,
            tool_name=resolved_tool,
            validated_arguments=validated_args,
            exit_status=outcome.exit_status,
            raw_stdout=outcome.raw_stdout,
            raw_stderr=outcome.raw_stderr,
            stdout_truncated_in_context=stdout_trunc,
            stderr_truncated_in_context=stderr_trunc,
            duration_seconds=duration,
            affected_files=outcome.affected_files,
            git_diff_after=outcome.git_diff_after,
            error_info=outcome.error_info,
            execution_trace=outcome.execution_trace,
        )
        saved_ref = self._artifact_store.save(artifact)

        return ToolResult(
            invocation_id=invocation_id,
            tool_name=resolved_tool,
            validated_arguments=validated_args,
            exit_status=outcome.exit_status,
            stdout=ctx_stdout,
            stderr=ctx_stderr,
            duration_seconds=duration,
            affected_files=outcome.affected_files,
            error_info=outcome.error_info,
            execution_trace=outcome.execution_trace,
            evidence_artifact_ref=saved_ref,
        )

    def _dispatch(
        self,
        tool_name: ToolName,
        args: dict[str, Any],
        validated_args: dict[str, Any],
        on_output_chunk: OutputChunkCallback | None,
    ) -> _ExecutionOutcome:
        if tool_name == ToolName.LIST_FILES:
            return self._tool_list_files(args, validated_args)
        if tool_name == ToolName.READ_FILE:
            return self._tool_read_file(args, validated_args)
        if tool_name == ToolName.SEARCH_CODE:
            return self._tool_search_code(args, validated_args)
        if tool_name == ToolName.APPLY_PATCH:
            return self._tool_apply_patch(args, validated_args)
        if tool_name == ToolName.RUN_COMMAND:
            return self._tool_run_command(args, validated_args, on_output_chunk)
        if tool_name == ToolName.RUN_TESTS:
            return self._tool_run_tests(args, validated_args, on_output_chunk)
        if tool_name == ToolName.INSPECT_GIT_DIFF:
            return self._tool_inspect_git_diff(args, validated_args)
        if tool_name == ToolName.CREATE_PROBE:
            return self._tool_create_probe(args, validated_args)
        if tool_name == ToolName.RUN_PROBE:
            return self._tool_run_probe(args, validated_args, on_output_chunk)
        if tool_name == ToolName.RESET_WORKSPACE:
            return self._tool_reset_workspace(args, validated_args)
        if tool_name == ToolName.COLLECT_ENVIRONMENT_INFO:
            return self._tool_collect_environment_info(validated_args)
        raise ValueError(f"Unsupported tool: {tool_name}")

    # ------------------------------------------------------------------
    # 1. list_files
    # ------------------------------------------------------------------
    def _tool_list_files(self, args: dict[str, Any], validated_args: dict[str, Any]) -> _ExecutionOutcome:
        directory = str(args.get("directory", args.get("path", ".")))
        pattern = str(args.get("pattern", "*"))
        max_depth = int(args.get("max_depth", 4))
        if max_depth < 0:
            raise ValueError("max_depth must be >= 0")

        validated_args.update({"directory": directory, "pattern": pattern, "max_depth": max_depth})

        norm_dir = directory.replace("\\", "/").strip("/")
        requested_probes = (
            norm_dir == ".hypocode_probes"
            or norm_dir.startswith(".hypocode_probes/")
            or pattern.replace("\\", "/").startswith(".hypocode_probes")
        )

        target_dir = self._workspace_manager.resolve_safe_path(directory, allow_probe_dir=requested_probes)
        if not target_dir.exists():
            raise FileNotFoundError(f"Directory does not exist: {directory}")
        if not target_dir.is_dir():
            raise NotADirectoryError(f"Path is not a directory: {directory}")

        if max_depth == 0:
            return _ExecutionOutcome(exit_status=0, raw_stdout="")

        ws_root = self.workspace_path
        matched_files: list[str] = []

        for root, dirs, files in os.walk(target_dir):
            root_path = Path(root)
            rel_from_target = root_path.relative_to(target_dir)
            current_depth = len(rel_from_target.parts)

            filtered_dirs: list[str] = []
            for d_name in sorted(dirs):
                if d_name in _HIDDEN_LIST_DIRS:
                    continue
                if d_name == ".hypocode_probes" and not requested_probes:
                    continue
                d_candidate = root_path / d_name
                is_junc = getattr(d_candidate, "is_junction", None)
                is_reparse = d_candidate.is_symlink() or (bool(is_junc()) if callable(is_junc) else False)
                if is_reparse and not d_candidate.resolve(strict=False).is_relative_to(ws_root):
                    continue
                if current_depth + 1 < max_depth:
                    filtered_dirs.append(d_name)
            dirs[:] = filtered_dirs

            if current_depth >= max_depth:
                continue

            for f_name in sorted(files):
                f_path = root_path / f_name
                if f_path.is_symlink() and not f_path.resolve(strict=False).is_relative_to(ws_root):
                    continue
                rel_ws_posix = f_path.relative_to(ws_root).as_posix()
                rel_target_posix = f_path.relative_to(target_dir).as_posix()
                if (
                    fnmatch.fnmatch(f_name, pattern)
                    or fnmatch.fnmatch(rel_target_posix, pattern)
                    or fnmatch.fnmatch(rel_ws_posix, pattern)
                ):
                    matched_files.append(rel_ws_posix)

        matched_files.sort()
        return _ExecutionOutcome(exit_status=0, raw_stdout="\n".join(matched_files))

    # ------------------------------------------------------------------
    # 2. read_file
    # ------------------------------------------------------------------
    def _tool_read_file(self, args: dict[str, Any], validated_args: dict[str, Any]) -> _ExecutionOutcome:
        raw_fp = args.get("file_path", args.get("path"))
        if raw_fp is None or not str(raw_fp).strip():
            raise ValueError("file_path is required for read_file")
        file_path = str(raw_fp)
        start_line = int(args.get("start_line", 1))
        end_line_raw = args.get("end_line")
        end_line = int(end_line_raw) if end_line_raw is not None else None

        if start_line < 1:
            raise ValueError("start_line must be >= 1")
        if end_line is not None and end_line < start_line:
            raise ValueError("end_line must be >= start_line")

        validated_args.update({"file_path": file_path, "start_line": start_line, "end_line": end_line})

        target = self._workspace_manager.resolve_safe_path(file_path, allow_probe_dir=True)
        if not target.exists():
            raise FileNotFoundError(f"File does not exist: {file_path}")
        if not target.is_file():
            raise IsADirectoryError(f"Path is not a regular file: {file_path}")

        text = target.read_text(encoding="utf-8", errors="replace")
        all_lines = text.splitlines()
        selected = all_lines[start_line - 1 : end_line]
        numbered = [f"{line_no}: {content}" for line_no, content in enumerate(selected, start=start_line)]
        return _ExecutionOutcome(exit_status=0, raw_stdout="\n".join(numbered))

    # ------------------------------------------------------------------
    # 3. search_code
    # ------------------------------------------------------------------
    def _tool_search_code(self, args: dict[str, Any], validated_args: dict[str, Any]) -> _ExecutionOutcome:
        raw_pat = args.get("pattern", args.get("query"))
        if raw_pat is None or not str(raw_pat):
            raise ValueError("pattern is required for search_code")
        pattern = str(raw_pat)
        directory = str(args.get("directory", args.get("path", ".")))
        file_glob = str(args.get("file_glob", "*.py"))
        case_sensitive = bool(args.get("case_sensitive", True))

        validated_args.update(
            {
                "pattern": pattern,
                "directory": directory,
                "file_glob": file_glob,
                "case_sensitive": case_sensitive,
            }
        )

        flags = 0 if case_sensitive else re.IGNORECASE
        try:
            regex = re.compile(pattern, flags)
        except re.error as exc:
            raise ValueError(f"Invalid regular expression {pattern!r}: {exc}") from exc

        norm_dir = directory.replace("\\", "/").strip("/")
        requested_probes = norm_dir == ".hypocode_probes" or norm_dir.startswith(".hypocode_probes/")
        target_dir = self._workspace_manager.resolve_safe_path(directory, allow_probe_dir=requested_probes)
        if not target_dir.exists() or not target_dir.is_dir():
            raise NotADirectoryError(f"Search directory does not exist: {directory}")

        ws_root = self.workspace_path
        hits: list[str] = []

        for root, dirs, files in os.walk(target_dir):
            dirs[:] = sorted(
                d
                for d in dirs
                if d not in _HIDDEN_LIST_DIRS and (requested_probes or d != ".hypocode_probes")
            )
            root_path = Path(root)
            for fname in sorted(files):
                fpath = root_path / fname
                if fpath.is_symlink() and not fpath.resolve(strict=False).is_relative_to(ws_root):
                    continue
                rel_posix = fpath.relative_to(ws_root).as_posix()
                if not (fnmatch.fnmatch(fname, file_glob) or fnmatch.fnmatch(rel_posix, file_glob)):
                    continue
                try:
                    content = fpath.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                for line_idx, line_text in enumerate(content.splitlines(), start=1):
                    if regex.search(line_text):
                        hits.append(f"{rel_posix}:{line_idx}: {line_text}")

        return _ExecutionOutcome(exit_status=0, raw_stdout="\n".join(hits))

    # ------------------------------------------------------------------
    # 4. apply_patch
    # ------------------------------------------------------------------
    def _tool_apply_patch(self, args: dict[str, Any], validated_args: dict[str, Any]) -> _ExecutionOutcome:
        file_path_raw = args.get("file_path")
        old_text = args.get("old_text")
        new_text = args.get("new_text")
        edits_raw = args.get("edits")
        unified_diff = args.get("unified_diff")

        snapshot = self._workspace_manager.capture_snapshot()
        try:
            if unified_diff is not None:
                if file_path_raw is not None or old_text is not None or new_text is not None or edits_raw is not None:
                    raise ValueError("Provide either unified_diff OR file_path with old_text/new_text or edits")
                return self._apply_unified_diff_patch(str(unified_diff), snapshot, validated_args)

            if file_path_raw is None or not str(file_path_raw).strip():
                raise ValueError("apply_patch requires file_path (with old_text/new_text or edits) or unified_diff")

            file_path = str(file_path_raw)
            if edits_raw is not None:
                if old_text is not None or new_text is not None:
                    raise ValueError("Provide either edits list OR single old_text/new_text, not both")
                if not isinstance(edits_raw, list) or len(edits_raw) == 0:
                    raise ValueError("edits must be a non-empty list of {old_text, new_text} objects")
                parsed_edits = [
                    item if isinstance(item, PatchEdit) else PatchEdit.model_validate(item) for item in edits_raw
                ]
            else:
                if old_text is None or new_text is None or not isinstance(old_text, str) or not isinstance(new_text, str):
                    raise ValueError("old_text and new_text strings are required when edits/unified_diff are omitted")
                parsed_edits = [PatchEdit(old_text=old_text, new_text=new_text)]

            validated_args["file_path"] = file_path
            validated_args["edits"] = [e.model_dump() for e in parsed_edits]
            return self._apply_search_replace_edits(file_path, parsed_edits, snapshot)
        except Exception as exc:
            self._workspace_manager.restore_snapshot(snapshot)
            return _ExecutionOutcome(
                exit_status=1,
                raw_stdout="",
                raw_stderr=str(exc),
                error_info=str(exc),
            )

    @staticmethod
    def _apply_unique_text_edit(
        updated_text: str,
        old_text: str,
        new_text: str,
        file_path: str,
        idx: int,
    ) -> str:
        """Apply a single search-replace edit with exact match first, then unambiguous whitespace/indent fallback."""
        # 1. Exact literal match
        occurrences = updated_text.count(old_text)
        if occurrences == 1:
            return updated_text.replace(old_text, new_text, 1)
        if occurrences > 1:
            raise ValueError(
                f"Edit #{idx} failed: old_text matched {occurrences} locations in {file_path}; must be unique"
            )

        # 2. CRLF <-> LF line-ending normalization
        if "\r\n" in updated_text and "\r\n" not in old_text:
            crlf_old = old_text.replace("\n", "\r\n")
            crlf_occ = updated_text.count(crlf_old)
            if crlf_occ == 1:
                return updated_text.replace(crlf_old, new_text.replace("\n", "\r\n"), 1)
            if crlf_occ > 1:
                raise ValueError(
                    f"Edit #{idx} failed: old_text matched {crlf_occ} locations in {file_path}; must be unique"
                )
        elif "\r\n" in old_text and "\r\n" not in updated_text:
            lf_old = old_text.replace("\r\n", "\n")
            lf_occ = updated_text.count(lf_old)
            if lf_occ == 1:
                return updated_text.replace(lf_old, new_text.replace("\r\n", "\n"), 1)
            if lf_occ > 1:
                raise ValueError(
                    f"Edit #{idx} failed: old_text matched {lf_occ} locations in {file_path}; must be unique"
                )

        # 3. Line-oriented trailing-whitespace & uniform indentation-shift fallback (strictly unique == 1)
        newline = "\r\n" if "\r\n" in updated_text else "\n"
        raw_lines = updated_text.splitlines(keepends=True)
        file_lines = [ln.rstrip("\r\n") for ln in raw_lines]

        cand_variants: list[tuple[list[str], list[str]]] = []
        base_old_lines = old_text.replace("\r\n", "\n").split("\n")
        base_new_lines = new_text.replace("\r\n", "\n").split("\n")
        # Drop trailing empty element produced by trailing '\n' on multi-line blocks
        if len(base_old_lines) > 1 and base_old_lines[-1] == "":
            trimmed_old = base_old_lines[:-1]
            trimmed_new = base_new_lines[:-1] if (len(base_new_lines) > 1 and base_new_lines[-1] == "") else base_new_lines
            cand_variants.append((trimmed_old, trimmed_new))
        cand_variants.append((base_old_lines, base_new_lines))

        # Also allow stripping outer blank context lines if LLM wrapped snippet in blank lines
        for o_lns, n_lns in list(cand_variants):
            o_s = list(o_lns)
            n_s = list(n_lns)
            changed = False
            while o_s and not o_s[0].strip() and n_s and not n_s[0].strip():
                o_s.pop(0)
                n_s.pop(0)
                changed = True
            while o_s and not o_s[-1].strip() and n_s and not n_s[-1].strip():
                o_s.pop()
                n_s.pop()
                changed = True
            if changed and o_s:
                cand_variants.append((o_s, n_s))

        def _replace_line_slice(start_i: int, end_i: int, replacement_lines: list[str]) -> str:
            had_trailing_nl = raw_lines[end_i - 1].endswith(("\n", "\r")) if end_i > start_i else True
            joined = newline.join(replacement_lines)
            if had_trailing_nl and (replacement_lines or end_i < len(raw_lines)):
                joined += newline
            return "".join(raw_lines[:start_i]) + joined + "".join(raw_lines[end_i:])

        # Pass 3A: Trailing-whitespace-normalized line match (exact indentation preserved)
        for o_lines, n_lines in cand_variants:
            m = len(o_lines)
            if m == 0 or m > len(file_lines):
                continue
            if not any(ln.strip() for ln in o_lines):
                continue
            norm_old = [ln.rstrip() for ln in o_lines]
            hits_exact_indent = [
                i
                for i in range(len(file_lines) - m + 1)
                if [fl.rstrip() for fl in file_lines[i : i + m]] == norm_old
            ]
            if len(hits_exact_indent) == 1:
                return _replace_line_slice(hits_exact_indent[0], hits_exact_indent[0] + m, n_lines)
            if len(hits_exact_indent) > 1:
                raise ValueError(
                    f"Edit #{idx} failed: old_text matched {len(hits_exact_indent)} locations in {file_path}; must be unique"
                )

        # Pass 3B: Uniform space-indentation-shifted block match (preserves relative indentation)
        for o_lines, n_lines in cand_variants:
            m = len(o_lines)
            non_empty_old = [ln for ln in o_lines if ln.strip()]
            if not non_empty_old or m > len(file_lines):
                continue
            if len(non_empty_old) == 1 and len(non_empty_old[0].strip()) < 10:
                continue
            if any(ln.startswith("\t") for ln in non_empty_old):
                continue

            min_old_indent = min(len(ln) - len(ln.lstrip(" ")) for ln in non_empty_old)
            dedented_old = [ln[min_old_indent:].rstrip() if ln.strip() else "" for ln in o_lines]

            indent_hits: list[tuple[int, int]] = []
            for i in range(len(file_lines) - m + 1):
                window = file_lines[i : i + m]
                if any(bool(w.strip()) != bool(o.strip()) for w, o in zip(window, o_lines)):
                    continue
                non_empty_win = [w for w in window if w.strip()]
                if any(w.startswith("\t") for w in non_empty_win):
                    continue
                min_win_indent = min(len(w) - len(w.lstrip(" ")) for w in non_empty_win)
                dedented_win = [w[min_win_indent:].rstrip() if w.strip() else "" for w in window]
                if dedented_win == dedented_old:
                    indent_hits.append((i, min_win_indent - min_old_indent))

            if len(indent_hits) == 1:
                hit_idx, indent_delta = indent_hits[0]
                reindented_new: list[str] = []
                for nl in n_lines:
                    if not nl.strip():
                        reindented_new.append("")
                    elif indent_delta >= 0:
                        reindented_new.append((" " * indent_delta) + nl.rstrip())
                    else:
                        strip_n = min(-indent_delta, len(nl) - len(nl.lstrip(" ")))
                        reindented_new.append(nl[strip_n:].rstrip())
                return _replace_line_slice(hit_idx, hit_idx + m, reindented_new)
            if len(indent_hits) > 1:
                raise ValueError(
                    f"Edit #{idx} failed: old_text matched {len(indent_hits)} locations in {file_path}; must be unique"
                )

        # Build closest-window diagnostic snippet so retries see exact quotes/backslashes/lines
        closest_hint = ""
        if file_lines and base_old_lines:
            import difflib

            win_len = max(1, min(len(file_lines), max(len(base_old_lines), 4)))
            needle_joined = "\n".join(ln.strip() for ln in base_old_lines if ln.strip())[:400]
            best_score = 0.0
            best_start = 0
            step = 1 if len(file_lines) <= 400 else max(1, win_len // 2)
            for start_i in range(0, max(1, len(file_lines) - win_len + 1), step):
                cand_joined = "\n".join(ln.strip() for ln in file_lines[start_i : start_i + win_len] if ln.strip())[:400]
                if not cand_joined:
                    continue
                ratio = difflib.SequenceMatcher(None, needle_joined, cand_joined).quick_ratio()
                if ratio > best_score:
                    best_score = ratio
                    best_start = start_i
            if best_score >= 0.35:
                s0 = max(0, best_start - 1)
                s1 = min(len(file_lines), best_start + win_len + 2)
                snippet_txt = "\n".join(file_lines[s0:s1])
                closest_hint = (
                    f" (Closest verbatim lines {s0 + 1}-{s1} in {file_path}:\n{snippet_txt}\n"
                    "Ensure exact quotes and double-escaped JSON backslashes.)"
                )

        raise ValueError(f"Edit #{idx} failed: old_text not found in {file_path}{closest_hint}")

    def _apply_search_replace_edits(
        self,
        file_path: str,
        edits: list[PatchEdit],
        snapshot: dict[str, bytes],
    ) -> _ExecutionOutcome:
        target = self._workspace_manager.resolve_safe_path(file_path, allow_probe_dir=False)
        if not target.exists() or not target.is_file():
            raise FileNotFoundError(f"Target file for apply_patch does not exist: {file_path}")

        rel_posix = target.relative_to(self.workspace_path).as_posix()
        diff_before = self._workspace_manager.git_diff(file_path=rel_posix)
        before_bytes = target.read_bytes()
        before_text = before_bytes.decode("utf-8")
        updated_text = before_text

        was_valid_py = False
        if rel_posix.lower().endswith(".py"):
            import ast

            try:
                ast.parse(before_text)
                was_valid_py = True
            except SyntaxError:
                was_valid_py = False

        for idx, edit in enumerate(edits, start=1):
            if edit.old_text == "":
                raise ValueError(f"Edit #{idx} has empty old_text")
            if edit.old_text == edit.new_text:
                raise ValueError(f"Edit #{idx} is a no-op (old_text == new_text)")

            updated_text = self._apply_unique_text_edit(
                updated_text=updated_text,
                old_text=edit.old_text,
                new_text=edit.new_text,
                file_path=file_path,
                idx=idx,
            )

        if was_valid_py:
            import ast

            try:
                ast.parse(updated_text)
            except SyntaxError as syn_exc:
                raise ValueError(
                    f"Patch introduced Python SyntaxError in {file_path} at line {syn_exc.lineno}: "
                    f"{syn_exc.msg} (check indentation and JSON backslash escaping)"
                ) from syn_exc

        expected_bytes = updated_text.encode("utf-8")
        if expected_bytes == before_bytes:
            raise ValueError(f"No-op patch: content of {file_path} did not change")

        target.write_bytes(expected_bytes)
        return self._verify_persisted_mutations(
            expected_files={rel_posix: (before_bytes, expected_bytes, diff_before)},
            snapshot=snapshot,
        )

    def _apply_unified_diff_patch(
        self,
        unified_diff: str,
        snapshot: dict[str, bytes],
        validated_args: dict[str, Any],
    ) -> _ExecutionOutcome:
        validated_args["unified_diff"] = unified_diff
        specs = _parse_unified_diff(unified_diff)

        # Validate ALL target paths strictly BEFORE touching disk
        resolved_targets: list[tuple[_FilePatchSpec, Path | None, Path | None]] = []
        for spec in specs:
            old_target = (
                self._workspace_manager.resolve_safe_path(spec.old_path, allow_probe_dir=False)
                if spec.old_path is not None
                else None
            )
            new_target = (
                self._workspace_manager.resolve_safe_path(spec.new_path, allow_probe_dir=False)
                if spec.new_path is not None
                else None
            )
            if old_target is not None and new_target is not None and old_target != new_target:
                raise ValueError("File renames in unified_diff are not supported")
            resolved_targets.append((spec, old_target, new_target))

        expected_files: dict[str, tuple[bytes | None, bytes | None, str]] = {}

        for spec, old_target, new_target in resolved_targets:
            if old_target is None and new_target is not None:
                # Creating a brand-new file
                if new_target.exists():
                    raise ValueError(f"New-file diff target already exists: {spec.new_path}")
                rel_posix = new_target.relative_to(self.workspace_path).as_posix()
                diff_before = self._workspace_manager.git_diff(file_path=rel_posix)
                updated_text = _apply_hunks_to_text("", spec.hunks, spec.new_path or "<new>")
                expected_bytes = updated_text.encode("utf-8")
                new_target.parent.mkdir(parents=True, exist_ok=True)
                new_target.write_bytes(expected_bytes)
                expected_files[rel_posix] = (None, expected_bytes, diff_before)
            elif old_target is not None and new_target is None:
                # Deleting an existing file
                if not old_target.is_file():
                    raise FileNotFoundError(f"Delete-file diff target does not exist: {spec.old_path}")
                rel_posix = old_target.relative_to(self.workspace_path).as_posix()
                diff_before = self._workspace_manager.git_diff(file_path=rel_posix)
                before_bytes = old_target.read_bytes()
                _ = _apply_hunks_to_text(before_bytes.decode("utf-8"), spec.hunks, spec.old_path or "<deleted>")
                old_target.unlink()
                expected_files[rel_posix] = (before_bytes, None, diff_before)
            elif old_target is not None and new_target is not None:
                if not old_target.is_file():
                    raise FileNotFoundError(f"Target file in unified_diff does not exist: {spec.old_path}")
                rel_posix = new_target.relative_to(self.workspace_path).as_posix()
                diff_before = self._workspace_manager.git_diff(file_path=rel_posix)
                before_bytes = old_target.read_bytes()
                before_text = before_bytes.decode("utf-8")
                updated_text = _apply_hunks_to_text(before_text, spec.hunks, spec.new_path or "")
                expected_bytes = updated_text.encode("utf-8")
                if expected_bytes == before_bytes:
                    raise ValueError(f"No-op unified_diff: content of {spec.new_path} did not change")
                new_target.write_bytes(expected_bytes)
                expected_files[rel_posix] = (before_bytes, expected_bytes, diff_before)

        return self._verify_persisted_mutations(expected_files=expected_files, snapshot=snapshot)

    def _verify_persisted_mutations(
        self,
        expected_files: dict[str, tuple[bytes | None, bytes | None, str]],
        snapshot: dict[str, bytes],
    ) -> _ExecutionOutcome:
        """Mandatory re-read from disk + git_diff verification for apply_patch."""
        if not expected_files:
            self._workspace_manager.restore_snapshot(snapshot)
            return _ExecutionOutcome(
                exit_status=1,
                raw_stderr="No files were modified by patch",
                error_info="No files were modified by patch",
            )

        affected = sorted(expected_files.keys())

        for rel_posix, (before_bytes, expected_bytes, diff_before) in expected_files.items():
            disk_path = self._workspace_manager.resolve_safe_path(rel_posix, allow_probe_dir=False)
            if expected_bytes is None:
                if disk_path.exists():
                    self._workspace_manager.restore_snapshot(snapshot)
                    msg = f"Post-patch verification failed: deleted file {rel_posix} still exists on disk"
                    return _ExecutionOutcome(exit_status=1, raw_stderr=msg, error_info=msg)
            else:
                if not disk_path.is_file():
                    self._workspace_manager.restore_snapshot(snapshot)
                    msg = f"Post-patch verification failed: modified file {rel_posix} missing on disk"
                    return _ExecutionOutcome(exit_status=1, raw_stderr=msg, error_info=msg)
                persisted_bytes = disk_path.read_bytes()
                if persisted_bytes != expected_bytes or persisted_bytes == before_bytes:
                    self._workspace_manager.restore_snapshot(snapshot)
                    msg = f"Post-patch disk re-read verification failed for {rel_posix}: content not persisted"
                    return _ExecutionOutcome(exit_status=1, raw_stderr=msg, error_info=msg)

            per_file_diff = self._workspace_manager.git_diff(file_path=rel_posix)
            if not per_file_diff.strip() or per_file_diff == diff_before:
                self._workspace_manager.restore_snapshot(snapshot)
                msg = f"Post-patch git_diff verification failed for {rel_posix}: git diff did not reflect edit"
                return _ExecutionOutcome(exit_status=1, raw_stderr=msg, error_info=msg)

        full_diff = self._workspace_manager.git_diff()
        if not full_diff.strip():
            self._workspace_manager.restore_snapshot(snapshot)
            msg = "Post-patch git_diff verification failed: workspace git diff is empty"
            return _ExecutionOutcome(exit_status=1, raw_stderr=msg, error_info=msg)

        summary = f"Applied verified patch to {', '.join(affected)}\n{full_diff}"
        return _ExecutionOutcome(
            exit_status=0,
            raw_stdout=summary,
            raw_stderr="",
            affected_files=affected,
            git_diff_after=full_diff,
        )

    # ------------------------------------------------------------------
    # 5. run_command
    # ------------------------------------------------------------------
    def _tool_run_command(
        self,
        args: dict[str, Any],
        validated_args: dict[str, Any],
        on_output_chunk: OutputChunkCallback | None,
    ) -> _ExecutionOutcome:
        raw_argv = args.get("argv", args.get("command", args.get("cmd")))
        if raw_argv is None:
            raise ValueError("argv is required for run_command")
        if isinstance(raw_argv, str):
            tokens = _split_command_string(raw_argv)
        elif isinstance(raw_argv, list) and all(isinstance(item, str) for item in raw_argv):
            if not raw_argv:
                raise ValueError("argv list must be non-empty")
            tokens = list(raw_argv)
        else:
            raise ValueError("argv must be a command string or non-empty list[str]")

        cwd_relpath = str(args.get("cwd_relpath", "."))
        timeout_raw = args.get("timeout_seconds")
        timeout = float(timeout_raw) if timeout_raw is not None else self._default_timeout_seconds
        if timeout <= 0:
            raise ValueError("timeout_seconds must be > 0")

        cwd = self._workspace_manager.resolve_safe_path(cwd_relpath, allow_probe_dir=False)
        if not cwd.exists() or not cwd.is_dir():
            raise NotADirectoryError(f"cwd_relpath directory does not exist: {cwd_relpath}")

        exec_argv = self._validate_and_map_command_tokens(tokens)
        validated_args.update(
            {
                "argv": tokens,
                "resolved_argv": exec_argv,
                "cwd_relpath": cwd_relpath,
                "timeout_seconds": timeout,
            }
        )
        return self._execute_isolated_process(exec_argv, cwd=cwd, timeout=timeout, on_output_chunk=on_output_chunk)

    def _validate_and_map_command_tokens(self, tokens: list[str]) -> list[str]:
        if not tokens or not tokens[0].strip():
            raise ValueError("Command executable must be non-empty")

        for idx, tok in enumerate(tokens):
            if "\x00" in tok:
                raise ValueError("Null bytes are disallowed in command arguments")
            if ".evaluator_vault" in tok.lower():
                raise ValueError("Referencing .evaluator_vault in commands is forbidden")
            # Reject standalone shell chaining operators unless passed as code payload right after python -c
            is_python_code_arg = idx >= 2 and tokens[idx - 1] == "-c"
            if not is_python_code_arg and tok in _SHELL_OPERATOR_TOKENS:
                raise ValueError(f"Shell operator token {tok!r} is disallowed in run_command")

        exe_raw = tokens[0]
        exe_name = Path(exe_raw).name.lower()
        rest = tokens[1:]

        is_configured_python = False
        try:
            if Path(exe_raw).is_absolute() and Path(exe_raw).resolve() == Path(self._python_executable).resolve():
                is_configured_python = True
        except OSError:
            pass

        if not is_configured_python and exe_name not in self._allowed_executables and exe_raw.lower() not in self._allowed_executables:
            raise ValueError(
                f"Executable {exe_raw!r} is not in the HypoCode safe debugging allowlist"
            )

        # Python / Python3 mapping (always block flags that ignore PYTHONPATH/sitecustomize sandbox)
        if is_configured_python or exe_name in ("python", "python3", "python.exe", "python3.exe"):
            for arg in rest:
                if arg in ("-c", "-m") or not arg.startswith("-"):
                    break
                if arg in _DISALLOWED_PYTHON_SANDBOX_FLAGS or arg == "--isolated":
                    raise ValueError(
                        f"Python flag {arg!r} is disallowed by HypoCode subprocess sandbox"
                    )
                if arg.startswith("-") and not arg.startswith("--") and any(
                    ch in arg[1:] for ch in ("I", "E", "S")
                ):
                    raise ValueError(
                        f"Python flag {arg!r} is disallowed by HypoCode subprocess sandbox"
                    )
            if self._isolation_mode == IsolationMode.DOCKER_NONE_NET:
                return ["python3", *rest]
            return [self._python_executable, *rest]

        # Pytest mapping
        if exe_name in ("pytest", "pytest.exe"):
            if self._isolation_mode == IsolationMode.DOCKER_NONE_NET:
                return ["python3", "-m", "pytest", *rest]
            return [self._python_executable, "-m", "pytest", *rest]

        # Git read-only subcommands check
        if exe_name in ("git", "git.exe"):
            subcmd: str | None = None
            for arg in rest:
                if arg in _DISALLOWED_GIT_FLAGS or arg.startswith(("--git-dir=", "--work-tree=")):
                    raise ValueError(f"Git flag {arg!r} is disallowed in run_command")
                if arg == "--no-pager" or arg.startswith("-"):
                    continue
                subcmd = arg
                break
            if subcmd not in _SAFE_GIT_SUBCOMMANDS:
                raise ValueError(
                    f"Git subcommand {subcmd!r} is not allowed in run_command; allowed read-only subcommands: "
                    f"{sorted(_SAFE_GIT_SUBCOMMANDS)}"
                )
            return ["git", "--no-pager", *rest]

        return [exe_raw, *rest]

    def _build_sanitized_env(self) -> dict[str, str]:
        env: dict[str, str] = {}
        for key, val in os.environ.items():
            upper = key.upper()
            if any(sub in upper for sub in _SENSITIVE_ENV_SUBSTRINGS):
                continue
            if any(upper.startswith(pref) for pref in _SENSITIVE_ENV_PREFIXES):
                continue
            if upper in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY"):
                continue
            env[key] = val

        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PIP_NO_INDEX"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env.setdefault(
            "PYTHONWARNINGS",
            'ignore:The configuration option "asyncio_default_fixture_loop_scope" is unset',
        )
        env["GIT_CEILING_DIRECTORIES"] = str(self.workspace_path.parent)
        env["GIT_TERMINAL_PROMPT"] = "0"
        sandbox_tmp = (self._netguard_dir / "_tmp").resolve()
        sandbox_tmp.mkdir(parents=True, exist_ok=True)
        env["TEMP"] = str(sandbox_tmp)
        env["TMP"] = str(sandbox_tmp)
        env["TMPDIR"] = str(sandbox_tmp)
        env["_HYPOCODE_SANDBOX_WORKSPACE"] = str(self.workspace_path.resolve())
        env["_HYPOCODE_SANDBOX_TMP"] = str(sandbox_tmp)
        env["_HYPOCODE_SANDBOX_BLOCK_NET"] = "1" if self._block_network_in_subprocesses else "0"

        py_paths: list[str] = []
        py_paths.append(str(self._ensure_netguard_dir()))
        py_paths.append(str(self.workspace_path))
        src_dir = self.workspace_path / "src"
        if src_dir.is_dir():
            py_paths.append(str(src_dir))
        existing_py = env.get("PYTHONPATH", "").strip()
        if existing_py:
            py_paths.append(existing_py)
        env["PYTHONPATH"] = os.pathsep.join(py_paths)
        return env

    def _execute_isolated_process(
        self,
        exec_argv: list[str],
        cwd: Path,
        timeout: float,
        on_output_chunk: OutputChunkCallback | None,
    ) -> _ExecutionOutcome:
        if self._isolation_mode == IsolationMode.DOCKER_NONE_NET:
            return self._execute_docker_process(exec_argv, cwd=cwd, timeout=timeout, on_output_chunk=on_output_chunk)
        return self._execute_local_subprocess(exec_argv, cwd=cwd, timeout=timeout, on_output_chunk=on_output_chunk)

    def _execute_docker_process(
        self,
        container_argv: list[str],
        cwd: Path,
        timeout: float,
        on_output_chunk: OutputChunkCallback | None,
    ) -> _ExecutionOutcome:
        docker_bin = shutil.which("docker")
        if not docker_bin:
            msg = "Docker isolation mode (docker_none_net) requested, but 'docker' CLI is not installed or on PATH"
            return _ExecutionOutcome(exit_status=126, raw_stderr=msg, error_info=msg)

        rel_cwd = cwd.relative_to(self.workspace_path).as_posix()
        workdir = "/workspace" if rel_cwd in ("", ".") else f"/workspace/{rel_cwd}"
        container_name = f"hypocode_sbx_{uuid.uuid4().hex[:12]}"
        docker_cmd = [
            docker_bin,
            "run",
            "--rm",
            "--name",
            container_name,
            "--network",
            "none",
            "--cap-drop=ALL",
            "--security-opt",
            "no-new-privileges",
            "--pids-limit",
            "128",
            "--memory",
            "512m",
            "-v",
            f"{self.workspace_path}:/workspace",
            "-w",
            workdir,
            "-e",
            "PYTHONDONTWRITEBYTECODE=1",
            "-e",
            "PIP_NO_INDEX=1",
            "-e",
            "PYTHONUNBUFFERED=1",
            "-e",
            "_HYPOCODE_SANDBOX_WORKSPACE=/workspace",
            "-e",
            "_HYPOCODE_SANDBOX_BLOCK_NET=1",
            "-e",
            "PYTHONPATH=/workspace:/workspace/src",
            self._docker_image,
            *container_argv,
        ]
        outcome = self._execute_local_subprocess(
            docker_cmd,
            cwd=self.workspace_path,
            timeout=timeout,
            on_output_chunk=on_output_chunk,
        )
        if outcome.exit_status == 124:
            try:
                subprocess.run(
                    [docker_bin, "rm", "-f", container_name],
                    capture_output=True,
                    timeout=5.0,
                    shell=False,
                    check=False,
                )
            except Exception:
                pass
        if outcome.exit_status == 125 and outcome.error_info is None:
            outcome.error_info = f"Docker container execution failed (exit 125): {outcome.raw_stderr.strip()}"
        return outcome

    def _execute_local_subprocess(
        self,
        exec_argv: list[str],
        cwd: Path,
        timeout: float,
        on_output_chunk: OutputChunkCallback | None,
    ) -> _ExecutionOutcome:
        env = self._build_sanitized_env()
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0

        proc = subprocess.Popen(
            exec_argv,
            cwd=str(cwd),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            shell=False,
            creationflags=creationflags,
        )

        stdout_chunks: list[str] = []
        stderr_chunks: list[str] = []
        chunk_lock = threading.Lock()

        def _drain_stream(stream: Any, bucket: list[str]) -> None:
            if stream is None:
                return
            try:
                for line in iter(stream.readline, ""):
                    bucket.append(line)
                    if on_output_chunk is not None:
                        with chunk_lock:
                            on_output_chunk(line)
            except (OSError, ValueError):
                pass

        t_out = threading.Thread(target=_drain_stream, args=(proc.stdout, stdout_chunks), daemon=True)
        t_err = threading.Thread(target=_drain_stream, args=(proc.stderr, stderr_chunks), daemon=True)
        t_out.start()
        t_err.start()

        timed_out = False
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                import psutil

                parent_proc = psutil.Process(proc.pid)
                for child_proc in parent_proc.children(recursive=True):
                    try:
                        child_proc.kill()
                    except psutil.Error:
                        pass
            except Exception:
                pass
            proc.kill()
            try:
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                pass
            if proc.stdout is not None:
                try:
                    proc.stdout.close()
                except OSError:
                    pass
            if proc.stderr is not None:
                try:
                    proc.stderr.close()
                except OSError:
                    pass

        t_out.join(timeout=2.0)
        t_err.join(timeout=2.0)
        if proc.stdout is not None:
            try:
                proc.stdout.close()
            except OSError:
                pass
        if proc.stderr is not None:
            try:
                proc.stderr.close()
            except OSError:
                pass

        raw_stdout = "".join(stdout_chunks)
        raw_stderr = "".join(stderr_chunks)
        changed = self._workspace_manager.changed_files()

        if timed_out:
            timeout_msg = f"Command timed out after {timeout:.2f}s"
            return _ExecutionOutcome(
                exit_status=124,
                raw_stdout=raw_stdout,
                raw_stderr=raw_stderr,
                affected_files=changed,
                error_info=timeout_msg,
            )

        return _ExecutionOutcome(
            exit_status=int(proc.returncode if proc.returncode is not None else 1),
            raw_stdout=raw_stdout,
            raw_stderr=raw_stderr,
            affected_files=changed,
            error_info=None,
        )

    # ------------------------------------------------------------------
    # 6. run_tests
    # ------------------------------------------------------------------
    def _tool_run_tests(
        self,
        args: dict[str, Any],
        validated_args: dict[str, Any],
        on_output_chunk: OutputChunkCallback | None,
    ) -> _ExecutionOutcome:
        target = str(args.get("target", "")).strip()
        extra_raw = args.get("extra_args")
        timeout_raw = args.get("timeout_seconds")
        timeout = float(timeout_raw) if timeout_raw is not None else self._default_timeout_seconds
        if timeout <= 0:
            raise ValueError("timeout_seconds must be > 0")

        if extra_raw is None:
            extra_args: list[str] = []
        elif isinstance(extra_raw, list) and all(isinstance(x, str) for x in extra_raw):
            extra_args = list(extra_raw)
        elif isinstance(extra_raw, str):
            extra_args = _split_command_string(extra_raw) if extra_raw.strip() else []
        else:
            raise ValueError("extra_args must be list[str] or None")

        if target:
            if ".evaluator_vault" in target.lower():
                raise ValueError("Referencing .evaluator_vault in test target is forbidden")
            file_part = target.split("::", 1)[0]
            if file_part:
                _ = self._workspace_manager.resolve_safe_path(file_part, allow_probe_dir=False)

        for arg in extra_args:
            if ".evaluator_vault" in arg.lower():
                raise ValueError("Referencing .evaluator_vault in extra_args is forbidden")
            if arg in _SHELL_OPERATOR_TOKENS:
                raise ValueError(f"Shell operator {arg!r} is disallowed in extra_args")

        pytest_args = ["pytest"]
        if target:
            pytest_args.append(target)
        pytest_args.extend(extra_args)

        exec_argv = self._validate_and_map_command_tokens(pytest_args)
        validated_args.update(
            {
                "target": target,
                "extra_args": extra_args,
                "timeout_seconds": timeout,
                "resolved_argv": exec_argv,
            }
        )
        return self._execute_isolated_process(
            exec_argv,
            cwd=self.workspace_path,
            timeout=timeout,
            on_output_chunk=on_output_chunk,
        )

    # ------------------------------------------------------------------
    # 7. inspect_git_diff
    # ------------------------------------------------------------------
    def _tool_inspect_git_diff(self, args: dict[str, Any], validated_args: dict[str, Any]) -> _ExecutionOutcome:
        file_path_raw = args.get("file_path")
        file_path = str(file_path_raw) if file_path_raw is not None and str(file_path_raw).strip() else None
        stat_only = bool(args.get("stat_only", False))
        validated_args.update({"file_path": file_path, "stat_only": stat_only})

        diff_output = self._workspace_manager.git_diff(file_path=file_path, stat_only=stat_only)
        full_diff = diff_output if not stat_only and file_path is None else self._workspace_manager.git_diff()
        return _ExecutionOutcome(
            exit_status=0,
            raw_stdout=diff_output,
            affected_files=self._workspace_manager.changed_files(),
            git_diff_after=full_diff,
        )

    # ------------------------------------------------------------------
    # 8. create_probe
    # ------------------------------------------------------------------
    def _tool_create_probe(self, args: dict[str, Any], validated_args: dict[str, Any]) -> _ExecutionOutcome:
        probe_name = str(args.get("probe_name", "")).strip()
        if not probe_name or not _PROBE_NAME_RE.fullmatch(probe_name):
            raise ValueError(
                f"Invalid probe_name {probe_name!r}: must match [A-Za-z0-9_-]+"
            )

        python_code = args.get("python_code")
        if not isinstance(python_code, str) or not python_code.strip():
            raise ValueError("python_code must be a non-empty string")

        description = str(args.get("description", ""))
        validated_args.update(
            {
                "probe_name": probe_name,
                "python_code": python_code,
                "description": description,
            }
        )

        status_before = self._workspace_manager.git_status_porcelain()
        probe_rel = f".hypocode_probes/{probe_name}.py"
        probe_path = self._workspace_manager.resolve_safe_path(probe_rel, allow_probe_dir=True)
        probe_path.parent.mkdir(parents=True, exist_ok=True)
        probe_path.write_text(python_code, encoding="utf-8")

        if not probe_path.is_file() or probe_path.read_text(encoding="utf-8") != python_code:
            raise RuntimeError(f"Failed to persist probe file on disk: {probe_rel}")

        probe_git_status = self._workspace_manager.git_status_porcelain(".hypocode_probes")
        status_after = self._workspace_manager.git_status_porcelain()
        if probe_git_status.strip() or status_after != status_before:
            probe_path.unlink(missing_ok=True)
            raise RuntimeError("Probe file contaminated Git status instead of remaining excluded")

        msg = f"Created diagnostic probe {probe_rel}"
        if description:
            msg += f" ({description})"
        return _ExecutionOutcome(
            exit_status=0,
            raw_stdout=msg,
            affected_files=[probe_rel],
            git_diff_after=self._workspace_manager.git_diff(),
        )

    # ------------------------------------------------------------------
    # 9. run_probe
    # ------------------------------------------------------------------
    def _tool_run_probe(
        self,
        args: dict[str, Any],
        validated_args: dict[str, Any],
        on_output_chunk: OutputChunkCallback | None,
    ) -> _ExecutionOutcome:
        probe_name = str(args.get("probe_name", "")).strip()
        if not probe_name or not _PROBE_NAME_RE.fullmatch(probe_name):
            raise ValueError(f"Invalid probe_name {probe_name!r}: must match [A-Za-z0-9_-]+")

        raw_probe_args = args.get("args")
        if raw_probe_args is None:
            probe_args: list[str] = []
        elif isinstance(raw_probe_args, list) and all(isinstance(x, str) for x in raw_probe_args):
            probe_args = list(raw_probe_args)
        else:
            raise ValueError("args must be list[str] or None")

        for item in probe_args:
            if ".evaluator_vault" in item.lower():
                raise ValueError("Referencing .evaluator_vault in probe args is forbidden")

        timeout_raw = args.get("timeout_seconds")
        timeout = float(timeout_raw) if timeout_raw is not None else self._default_timeout_seconds
        if timeout <= 0:
            raise ValueError("timeout_seconds must be > 0")

        probe_rel = f".hypocode_probes/{probe_name}.py"
        probe_path = self._workspace_manager.resolve_safe_path(probe_rel, allow_probe_dir=True)
        if not probe_path.is_file():
            raise FileNotFoundError(f"Probe script does not exist: {probe_rel}")

        runner_rel = ".hypocode_probes/_hypocode_trace_runner.py"
        runner_path = self._workspace_manager.resolve_safe_path(runner_rel, allow_probe_dir=True)
        runner_path.parent.mkdir(parents=True, exist_ok=True)
        runner_path.write_text(_PROBE_TRACE_RUNNER_SOURCE, encoding="utf-8")
        trace_rel = f".hypocode_probes/{probe_name}.trace.json"
        trace_path = self._workspace_manager.resolve_safe_path(trace_rel, allow_probe_dir=True)
        trace_path.unlink(missing_ok=True)

        if self._isolation_mode == IsolationMode.DOCKER_NONE_NET:
            exec_argv = ["python3", runner_rel, "/workspace", trace_rel, probe_rel, *probe_args]
        else:
            exec_argv = [
                self._python_executable,
                runner_rel,
                str(self.workspace_path),
                str(trace_path),
                probe_rel,
                *probe_args,
            ]

        validated_args.update(
            {
                "probe_name": probe_name,
                "args": probe_args,
                "timeout_seconds": timeout,
                "resolved_argv": exec_argv,
            }
        )
        outcome = self._execute_isolated_process(
            exec_argv,
            cwd=self.workspace_path,
            timeout=timeout,
            on_output_chunk=on_output_chunk,
        )
        trace_data: dict[str, Any] | None = None
        if trace_path.is_file():
            try:
                parsed_trace = json.loads(trace_path.read_text(encoding="utf-8"))
                if isinstance(parsed_trace, dict):
                    trace_data = parsed_trace
            except Exception:
                trace_data = None
            finally:
                trace_path.unlink(missing_ok=True)
        runner_path.unlink(missing_ok=True)
        outcome.execution_trace = trace_data
        return outcome

    # ------------------------------------------------------------------
    # 10. reset_workspace
    # ------------------------------------------------------------------
    def _tool_reset_workspace(self, args: dict[str, Any], validated_args: dict[str, Any]) -> _ExecutionOutcome:
        clean_probes = bool(args.get("clean_probes", True))
        validated_args["clean_probes"] = clean_probes
        self._workspace_manager.reset(clean_probes=clean_probes)
        diff_after = self._workspace_manager.git_diff()
        return _ExecutionOutcome(
            exit_status=0,
            raw_stdout=(
                f"Workspace reset to baseline commit {self._workspace_manager.baseline_commit} "
                f"(clean_probes={clean_probes})"
            ),
            affected_files=[],
            git_diff_after=diff_after,
        )

    # ------------------------------------------------------------------
    # 11. collect_environment_info
    # ------------------------------------------------------------------
    def _tool_collect_environment_info(self, validated_args: dict[str, Any]) -> _ExecutionOutcome:
        validated_args.clear()
        packages: list[str] = []
        seen_names: set[str] = set()
        for dist in importlib.metadata.distributions():
            name = dist.metadata.get("Name")
            version = dist.version
            if name and name.lower() not in seen_names:
                seen_names.add(name.lower())
                packages.append(f"{name}=={version}")
        packages.sort(key=str.lower)

        py_ver = platform.python_version()
        if Path(self._python_executable).resolve() != Path(sys.executable).resolve():
            try:
                proc = subprocess.run(
                    [self._python_executable, "-c", "import platform; print(platform.python_version())"],
                    capture_output=True,
                    text=True,
                    timeout=5.0,
                    shell=False,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    py_ver = proc.stdout.strip()
            except OSError:
                pass

        info = {
            "python_version": py_ver,
            "python_executable": self._python_executable,
            "platform": platform.platform(),
            "system": platform.system(),
            "machine": platform.machine(),
            "isolation_mode": self._isolation_mode.value,
            "block_network_in_subprocesses": self._block_network_in_subprocesses,
            "workspace_path": str(self.workspace_path),
            "baseline_commit": self._workspace_manager.baseline_commit,
            "installed_packages": packages,
        }
        return _ExecutionOutcome(exit_status=0, raw_stdout=json.dumps(info, indent=2))
