"""Clean-room independent patch verifier isolated from agent workspaces and hidden tests."""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
import time
import uuid
from pathlib import Path, PurePosixPath
from typing import Callable

from hypocode.config import find_repo_root
from hypocode.contracts import (
    CaseManifest,
    EvaluatorSpec,
    IndependentVerifierCallback,
    IsolationMode,
    VerificationSummary,
)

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
    "HYPOCODE_",
)

_IGNORED_REPO_ENTRIES: frozenset[str] = frozenset(
    {
        ".git",
        "__pycache__",
        ".pytest_cache",
        ".venv",
        ".evaluator_vault",
        ".hypocode_probes",
    }
)

_PYTEST_FAILED_RE = re.compile(r"(\d+)\s+failed\b", re.IGNORECASE)
_PYTEST_ERRORS_RE = re.compile(r"(\d+)\s+errors?\b", re.IGNORECASE)

_NETGUARD_SITECUSTOMIZE = r'''"""Clean-room C-runtime audit & network guard blocking outbound sockets and out-of-tree writes."""

import os
import socket
import sys
import threading

_state = threading.local()
_orig_connect = socket.socket.connect
_orig_connect_ex = socket.socket.connect_ex
_orig_create_connection = socket.create_connection
_orig_sendto = socket.socket.sendto
_orig_socketpair = getattr(socket, "socketpair", None)
_CLEAN_ROOT = os.environ.get("_CLEANROOM_ROOT", "").strip()
_CLEAN_TMP = os.environ.get("_CLEANROOM_TMP", "").strip()
_WRITE_FLAGS = (
    getattr(os, "O_WRONLY", 1)
    | getattr(os, "O_RDWR", 2)
    | getattr(os, "O_CREAT", 0)
    | getattr(os, "O_TRUNC", 0)
    | getattr(os, "O_APPEND", 0)
)


def _build_allowed_roots():
    roots = []
    for raw in (_CLEAN_ROOT, _CLEAN_TMP):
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


_ALLOWED_ROOTS = _build_allowed_roots() if _CLEAN_ROOT else ()
_NULL_DEVS = frozenset({os.path.normcase(os.devnull), "nul", r"\\.\nul", "/dev/null"})


def _allowed_clean_write(raw_target) -> bool:
    try:
        text = os.fsdecode(raw_target)
    except Exception:
        return False
    low = text.lower()
    if ".evaluator_vault" in low:
        return False
    norm_txt = os.path.normcase(text.strip())
    if norm_txt in _NULL_DEVS or norm_txt.endswith("\\nul"):
        return True
    if not _ALLOWED_ROOTS:
        return True
    try:
        a = os.path.normcase(os.path.abspath(text))
        r = os.path.normcase(os.path.realpath(text))
    except OSError:
        return False
    return any(a == rt or a.startswith(rt + os.sep) for rt in _ALLOWED_ROOTS) and any(
        r == rt or r.startswith(rt + os.sep) for rt in _ALLOWED_ROOTS
    )


def _deny_connect(self, address):
    if getattr(_state, "allow_socketpair", False):
        return _orig_connect(self, address)
    raise RuntimeError("Outbound network access is disabled in HypoCode clean-room verifier")


def _deny_connect_ex(self, address):
    if getattr(_state, "allow_socketpair", False):
        return _orig_connect_ex(self, address)
    raise RuntimeError("Outbound network access is disabled in HypoCode clean-room verifier")


def _deny_create_connection(address, *args, **kwargs):
    raise RuntimeError("Outbound network access is disabled in HypoCode clean-room verifier")


def _deny_sendto(self, data, *args):
    raise RuntimeError("Outbound network access is disabled in HypoCode clean-room verifier")


def _safe_socketpair(*args, **kwargs):
    _state.allow_socketpair = True
    try:
        return _orig_socketpair(*args, **kwargs)
    finally:
        _state.allow_socketpair = False


def _cleanroom_audit_hook(event, args):
    if getattr(_state, "in_audit", False):
        return
    _state.in_audit = True
    try:
        if event in ("socket.connect", "socket.sendto") and not getattr(_state, "allow_socketpair", False):
            raise RuntimeError("Outbound network access is disabled in HypoCode clean-room verifier")
        if event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
            s = os.fsdecode(args[0])
            if ".evaluator_vault" in s.lower():
                raise PermissionError("Access to .evaluator_vault blocked in clean-room verifier")
            mode = args[1] if len(args) > 1 else None
            flags = args[2] if len(args) > 2 else 0
            is_w = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
                isinstance(flags, int) and bool(flags & _WRITE_FLAGS)
            )
            if is_w and _CLEAN_ROOT and not _allowed_clean_write(s):
                raise PermissionError(f"Clean-room write outside workspace blocked: {s}")
        elif event in ("os.remove", "os.unlink", "os.rmdir", "os.mkdir", "shutil.rmtree") and args:
            if _CLEAN_ROOT and isinstance(args[0], (str, bytes, os.PathLike)) and not _allowed_clean_write(args[0]):
                raise PermissionError(f"Clean-room mutation ({event}) outside workspace blocked")
    finally:
        _state.in_audit = False


socket.socket.connect = _deny_connect
socket.socket.connect_ex = _deny_connect_ex
socket.create_connection = _deny_create_connection
socket.socket.sendto = _deny_sendto
if _orig_socketpair is not None:
    socket.socketpair = _safe_socketpair
sys.addaudithook(_cleanroom_audit_hook)
'''


def _remove_readonly_onexc(func: Callable[..., object], path: str, _exc: BaseException) -> None:
    try:
        os.chmod(path, stat.S_IWRITE)
    except OSError:
        pass
    func(path)


def _remove_readonly_onerror(func: Callable[..., object], path: str, _exc_info: object) -> None:
    try:
        os.chmod(path, stat.S_IWRITE)
    except OSError:
        pass
    func(path)


def safe_cleanup_dir(target: Path) -> None:
    """Safely remove a temporary clean-room directory on Windows, clearing read-only .git bits."""
    if not target.exists() and not target.is_symlink():
        return
    if sys.version_info >= (3, 12):
        shutil.rmtree(target, onexc=_remove_readonly_onexc)
    else:
        shutil.rmtree(target, onerror=_remove_readonly_onerror)


def _clean_patch_header_path(raw: str) -> str | None:
    token = raw.split("\t", 1)[0].strip()
    if len(token) >= 2 and token[0] == '"' and token[-1] == '"':
        token = token[1:-1]
    if not token or token == "/dev/null":
        return None
    normalized = token.replace("\\", "/")
    if normalized.startswith(("a/", "b/")):
        normalized = normalized[2:]
    return normalized.lstrip("./")


def extract_patched_paths(patch_text: str) -> list[str]:
    """Extract all candidate relative paths referenced by unified diff headers."""
    paths: list[str] = []
    seen: set[str] = set()
    for line in patch_text.splitlines():
        candidates: list[str | None] = []
        if line.startswith("diff --git "):
            rest = line[len("diff --git ") :].strip()
            parts = rest.split()
            if len(parts) >= 2:
                candidates.append(_clean_patch_header_path(parts[0]))
                candidates.append(_clean_patch_header_path(parts[1]))
        elif line.startswith("--- "):
            candidates.append(_clean_patch_header_path(line[4:]))
        elif line.startswith("+++ "):
            candidates.append(_clean_patch_header_path(line[4:]))
        elif line.startswith("rename from "):
            candidates.append(_clean_patch_header_path(line[len("rename from ") :]))
        elif line.startswith("rename to "):
            candidates.append(_clean_patch_header_path(line[len("rename to ") :]))

        for cand in candidates:
            if cand and cand not in seen:
                seen.add(cand)
                paths.append(cand)
    return paths


def is_protected_test_or_unsafe_path(
    relpath: str,
    extra_protected_files: set[str] | None = None,
) -> tuple[bool, str]:
    """Return (True, reason) if relpath is unsafe or targets a test file."""
    norm = relpath.replace("\\", "/")
    if "\x00" in norm or norm.startswith("/") or (len(norm) >= 2 and norm[1] == ":"):
        return True, f"Unsafe absolute path in patch: {relpath}"

    pure = PurePosixPath(norm)
    parts_low = [p.lower() for p in pure.parts]
    if ".." in parts_low:
        return True, f"Path traversal in patch: {relpath}"
    if any(p in {".git", ".evaluator_vault", ".hypocode_probes"} for p in parts_low):
        return True, f"Forbidden internal directory in patch: {relpath}"

    if extra_protected_files and norm.lower() in extra_protected_files:
        return True, "Patch attempted to modify test files"

    if any(p in {"tests", "test", "hidden_tests"} for p in parts_low):
        return True, "Patch attempted to modify test files"

    fname_low = pure.name.lower()
    if (
        (fname_low.startswith("test_") and fname_low.endswith(".py"))
        or (fname_low.endswith("_test.py"))
        or fname_low == "conftest.py"
    ):
        return True, "Patch attempted to modify test files"

    return False, ""


def _sanitized_subprocess_env(clean_room_dir: Path, netguard_dir: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    for key, value in os.environ.items():
        upper = key.upper()
        if any(sub in upper for sub in _SENSITIVE_ENV_SUBSTRINGS):
            continue
        if any(upper.startswith(pref) for pref in _SENSITIVE_ENV_PREFIXES):
            continue
        if upper in {"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"}:
            continue
        env[key] = value

    py_paths = [str(netguard_dir), str(clean_room_dir)]
    existing_py_path = env.get("PYTHONPATH", "").strip()
    if existing_py_path:
        py_paths.append(existing_py_path)
    env["PYTHONPATH"] = os.pathsep.join(py_paths)
    clean_tmp = (netguard_dir / "_tmp").resolve()
    clean_tmp.mkdir(parents=True, exist_ok=True)
    env["TEMP"] = str(clean_tmp)
    env["TMP"] = str(clean_tmp)
    env["TMPDIR"] = str(clean_tmp)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONNOUSERSITE"] = "1"
    env["PIP_NO_INDEX"] = "1"
    env.setdefault(
        "PYTHONWARNINGS",
        'ignore:The configuration option "asyncio_default_fixture_loop_scope" is unset',
    )
    env["_CLEANROOM_ROOT"] = str(clean_room_dir.resolve())
    env["_CLEANROOM_TMP"] = str(clean_tmp)
    return env


def _command_to_argv(command: str, python_exe: str) -> list[str]:
    """Convert a test command string into safe argv tokens using the target Python interpreter."""
    import shlex

    tokens = shlex.split(command, posix=True)
    if not tokens:
        raise ValueError("Verification test command must not be empty")

    head = Path(tokens[0]).name.lower()
    if head in {"pytest", "pytest.exe", "py.test", "py.test.exe"}:
        return [python_exe, "-m", "pytest", *tokens[1:]]
    if head in {"python", "python3", "python.exe", "python3.exe"}:
        return [python_exe, *tokens[1:]]
    return tokens


def _count_pytest_failures(stdout: str, stderr: str, exit_status: int) -> int:
    combined = f"{stdout}\n{stderr}"
    failures = 0
    for match in _PYTEST_FAILED_RE.finditer(combined):
        failures = max(failures, int(match.group(1)))
    errors = 0
    for match in _PYTEST_ERRORS_RE.finditer(combined):
        errors = max(errors, int(match.group(1)))
    total = failures + errors
    if total == 0 and exit_status != 0:
        return 1
    return total


def _redact_hidden_output(
    text: str,
    clean_room_dir: Path,
    hidden_test_relpath: str,
    hidden_source: str,
) -> str:
    """Scrub clean-room filesystem paths and all hidden test source/assertion lines."""
    if not text:
        return ""

    sanitized = text.replace(str(clean_room_dir), "<clean_room>")
    sanitized = sanitized.replace(clean_room_dir.as_posix(), "<clean_room>")

    hidden_norm = hidden_test_relpath.replace("\\", "/")
    hidden_win = hidden_norm.replace("/", "\\")
    hidden_stem = PurePosixPath(hidden_norm).stem

    sensitive_snippets: list[str] = []
    for raw_line in hidden_source.splitlines():
        stripped = raw_line.strip()
        if len(stripped) >= 6 and not stripped.startswith(("import ", "from ")):
            sensitive_snippets.append(stripped)

    redacted_lines: list[str] = []
    for line in sanitized.splitlines():
        trimmed = line.lstrip()
        if (
            trimmed.startswith(">")
            or trimmed.startswith("E ")
            or "hidden_tests" in line
            or hidden_norm in line
            or hidden_win in line
            or hidden_stem in line
            or any(snippet in line for snippet in sensitive_snippets)
        ):
            if trimmed.startswith(("FAILED ", "ERROR ")):
                redacted_lines.append("FAILED <hidden_regression_suite> [REDACTED]")
            else:
                redacted_lines.append("[REDACTED HIDDEN TEST DETAIL]")
        else:
            redacted_lines.append(line)
    return "\n".join(redacted_lines)


def _run_verification_command(
    command: str,
    clean_room_dir: Path,
    netguard_dir: Path,
    python_exe: str,
    timeout_seconds: float,
    isolation_mode: IsolationMode,
    docker_image: str,
) -> tuple[int, str, str, float]:
    start = time.perf_counter()
    if isolation_mode == IsolationMode.DOCKER_NONE_NET:
        import shlex

        inner_tokens = shlex.split(command, posix=True)
        if inner_tokens and Path(inner_tokens[0]).name.lower() in {"pytest", "pytest.exe"}:
            inner_tokens = ["python", "-m", "pytest", *inner_tokens[1:]]
        argv = [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--cap-drop=ALL",
            "--security-opt",
            "no-new-privileges",
            "--pids-limit",
            "128",
            "--memory",
            "512m",
            "-e",
            "PYTHONDONTWRITEBYTECODE=1",
            "-e",
            "PYTHONPATH=/workspace",
            "-v",
            f"{clean_room_dir}:/workspace",
            "-w",
            "/workspace",
            docker_image,
            *inner_tokens,
        ]
        env = _sanitized_subprocess_env(clean_room_dir, netguard_dir)
    else:
        argv = _command_to_argv(command, python_exe)
        env = _sanitized_subprocess_env(clean_room_dir, netguard_dir)

    try:
        proc = subprocess.run(
            argv,
            cwd=str(clean_room_dir),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            shell=False,
        )
        elapsed = time.perf_counter() - start
        return proc.returncode, proc.stdout, proc.stderr, elapsed
    except subprocess.TimeoutExpired as exc:
        elapsed = time.perf_counter() - start
        out = exc.stdout if isinstance(exc.stdout, str) else ""
        err = exc.stderr if isinstance(exc.stderr, str) else ""
        return 124, out, f"{err}\nTimed out after {timeout_seconds}s".strip(), elapsed


def verify_case_independently(
    case: CaseManifest,
    datasets_dir: Path,
    final_patch: str,
    python_executable: str | None = None,
    timeout_seconds: float = 60.0,
    run_artifacts_dir: Path | None = None,
    isolation_mode: IsolationMode = IsolationMode.SUBPROCESS_SANDBOX,
) -> VerificationSummary:
    """Verify ``final_patch`` in a fresh clean-room copy against visible and hidden tests."""
    if not isinstance(final_patch, str) or not final_patch.strip():
        return VerificationSummary(
            passed=False,
            command="",
            exit_status=1,
            is_independent=True,
            notes="Empty patch",
        )

    extra_protected = {
        str(p).replace("\\", "/").lstrip("./").lower()
        for p in case.external_metadata.get("test_files", [])
    }
    patched_paths = extract_patched_paths(final_patch)
    if not patched_paths:
        return VerificationSummary(
            passed=False,
            command="",
            exit_status=1,
            is_independent=True,
            notes="Malformed patch: no target file headers found",
        )

    for relpath in patched_paths:
        blocked, reason = is_protected_test_or_unsafe_path(relpath, extra_protected)
        if blocked:
            return VerificationSummary(
                passed=False,
                command="",
                exit_status=1,
                is_independent=True,
                notes=reason,
            )

    resolved_datasets = Path(datasets_dir).resolve()
    pristine_repo = (resolved_datasets / case.repo_relpath).resolve()
    if not pristine_repo.is_dir():
        return VerificationSummary(
            passed=False,
            command="",
            exit_status=1,
            is_independent=True,
            notes=f"Pristine repository not found at {pristine_repo}",
        )

    vault_dir = (resolved_datasets / ".evaluator_vault" / case.split.value / case.case_id).resolve()
    spec_file = vault_dir / "evaluator.json"
    if not spec_file.is_file():
        return VerificationSummary(
            passed=False,
            command="",
            exit_status=1,
            is_independent=True,
            notes=f"EvaluatorSpec missing for case {case.case_id}",
        )

    evaluator_spec = EvaluatorSpec.model_validate_json(spec_file.read_text(encoding="utf-8"))
    hidden_src_path = (vault_dir / evaluator_spec.independent_test_relpath).resolve()
    if not hidden_src_path.is_file():
        return VerificationSummary(
            passed=False,
            command="",
            exit_status=1,
            is_independent=True,
            notes=f"Hidden test suite missing for case {case.case_id}",
        )

    hidden_source_text = hidden_src_path.read_text(encoding="utf-8")
    python_exe = str(Path(python_executable).resolve()) if python_executable else sys.executable

    # Place clean-room root inside .hypocode_tmp/clean_room outside agent workspaces
    tmp_parent = find_repo_root(resolved_datasets) / ".hypocode_tmp" / "clean_room"
    session_root = (tmp_parent / f"verify_{case.case_id}_{uuid.uuid4().hex[:12]}").resolve()
    clean_room_dir = session_root / "repo"
    netguard_dir = session_root / "_netguard"
    patch_file = session_root / "candidate.patch"

    combined_cmd_label = f"{case.visible_test_command} && {evaluator_spec.independent_test_command}"
    start_all = time.perf_counter()

    try:
        session_root.mkdir(parents=True, exist_ok=True)
        netguard_dir.mkdir(parents=True, exist_ok=True)
        (netguard_dir / "sitecustomize.py").write_text(_NETGUARD_SITECUSTOMIZE, encoding="utf-8")

        def _ignore(_dir: str, names: list[str]) -> set[str]:
            return {n for n in names if n in _IGNORED_REPO_ENTRIES or n.lower() == ".evaluator_vault"}

        shutil.copytree(pristine_repo, clean_room_dir, symlinks=False, ignore=_ignore)
        for root_str, dirs, files in os.walk(clean_room_dir):
            rp = Path(root_str)
            for d in dirs:
                try:
                    os.chmod(rp / d, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
                except OSError:
                    pass
            for f in files:
                try:
                    os.chmod(rp / f, stat.S_IWRITE | stat.S_IREAD)
                except OSError:
                    pass

        git_env = _sanitized_subprocess_env(clean_room_dir, netguard_dir)
        git_env["GIT_TERMINAL_PROMPT"] = "0"
        for git_cmd in (
            ["git", "init", "-q"],
            ["git", "config", "core.autocrlf", "false"],
            ["git", "config", "core.safecrlf", "false"],
            ["git", "config", "user.name", "verifier"],
            ["git", "config", "user.email", "verifier@hypocode.local"],
            ["git", "add", "-A"],
            ["git", "commit", "-q", "--allow-empty", "-m", "pristine"],
        ):
            subprocess.run(
                git_cmd,
                cwd=str(clean_room_dir),
                env=git_env,
                check=True,
                capture_output=True,
                text=True,
                shell=False,
            )

        normalized_patch = final_patch.replace("\r\n", "\n")
        if not normalized_patch.endswith("\n"):
            normalized_patch += "\n"
        patch_file.write_bytes(normalized_patch.encode("utf-8"))

        apply_proc = subprocess.run(
            ["git", "apply", "--whitespace=nowarn", str(patch_file)],
            cwd=str(clean_room_dir),
            env=git_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
        )
        if apply_proc.returncode != 0:
            apply_proc = subprocess.run(
                [
                    "git",
                    "apply",
                    "--recount",
                    "--ignore-space-change",
                    "--whitespace=nowarn",
                    str(patch_file),
                ],
                cwd=str(clean_room_dir),
                env=git_env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                shell=False,
            )
        if apply_proc.returncode != 0:
            return VerificationSummary(
                passed=False,
                command="git apply",
                exit_status=apply_proc.returncode or 1,
                stdout="",
                stderr=apply_proc.stderr.strip(),
                duration_seconds=time.perf_counter() - start_all,
                is_independent=True,
                notes="Patch failed to apply cleanly to pristine repository",
            )

        # Post-apply check that git status touches zero test files
        changed_proc = subprocess.run(
            ["git", "--no-pager", "diff", "--name-only"],
            cwd=str(clean_room_dir),
            env=git_env,
            capture_output=True,
            text=True,
            shell=False,
        )
        for mutated in changed_proc.stdout.splitlines():
            if mutated.strip():
                blocked, reason = is_protected_test_or_unsafe_path(mutated.strip(), extra_protected)
                if blocked:
                    return VerificationSummary(
                        passed=False,
                        command="",
                        exit_status=1,
                        is_independent=True,
                        notes=reason,
                    )

        # Copy hidden tests into clean-room directory
        hidden_dst = (clean_room_dir / evaluator_spec.independent_test_relpath).resolve()
        if not hidden_dst.is_relative_to(clean_room_dir):
            raise ValueError("Invalid independent_test_relpath outside clean-room root")
        hidden_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(hidden_src_path, hidden_dst)

        raw_image = str(case.external_metadata.get("docker_image", "hypocode-sandbox:py312"))
        docker_image = (
            "hypocode-sandbox:py312"
            if raw_image in ("python:3.8-slim", "python:3.11-slim")
            else raw_image
        )

        vis_rc, vis_out, vis_err, vis_dur = _run_verification_command(
            case.visible_test_command,
            clean_room_dir=clean_room_dir,
            netguard_dir=netguard_dir,
            python_exe=python_exe,
            timeout_seconds=timeout_seconds,
            isolation_mode=isolation_mode,
            docker_image=docker_image,
        )
        ind_rc, ind_out, ind_err, ind_dur = _run_verification_command(
            evaluator_spec.independent_test_command,
            clean_room_dir=clean_room_dir,
            netguard_dir=netguard_dir,
            python_exe=python_exe,
            timeout_seconds=timeout_seconds,
            isolation_mode=isolation_mode,
            docker_image=docker_image,
        )

        vis_out_clean = vis_out.replace(str(clean_room_dir), "<clean_room>").replace(
            clean_room_dir.as_posix(), "<clean_room>"
        )
        vis_err_clean = vis_err.replace(str(clean_room_dir), "<clean_room>").replace(
            clean_room_dir.as_posix(), "<clean_room>"
        )
        ind_out_redacted = _redact_hidden_output(
            ind_out,
            clean_room_dir=clean_room_dir,
            hidden_test_relpath=evaluator_spec.independent_test_relpath,
            hidden_source=hidden_source_text,
        )
        ind_err_redacted = _redact_hidden_output(
            ind_err,
            clean_room_dir=clean_room_dir,
            hidden_test_relpath=evaluator_spec.independent_test_relpath,
            hidden_source=hidden_source_text,
        )

        vis_failures = _count_pytest_failures(vis_out, vis_err, vis_rc) if vis_rc != 0 else 0
        ind_failures = _count_pytest_failures(ind_out, ind_err, ind_rc) if ind_rc != 0 else 0
        total_reg_failures = vis_failures + ind_failures

        both_passed = vis_rc == 0 and ind_rc == 0
        final_rc = 0 if both_passed else (vis_rc if vis_rc != 0 else ind_rc)
        combined_stdout = (
            f"[visible] exit={vis_rc}\n{vis_out_clean.strip()}\n"
            f"[independent] exit={ind_rc}\n{ind_out_redacted.strip()}"
        ).strip()
        combined_stderr = "\n".join(
            part for part in (vis_err_clean.strip(), ind_err_redacted.strip()) if part
        )

        if both_passed:
            note = "Clean-room visible and independent regression suites passed"
        elif vis_rc != 0 and ind_rc != 0:
            note = "Both visible and independent clean-room suites failed"
        elif vis_rc != 0:
            note = "Visible test suite failed in clean-room verification"
        else:
            note = "Independent hidden regression suite failed"

        artifact_ref: str | None = None
        summary = VerificationSummary(
            passed=both_passed,
            command=combined_cmd_label,
            exit_status=final_rc,
            stdout=combined_stdout,
            stderr=combined_stderr,
            duration_seconds=round(vis_dur + ind_dur, 6),
            artifact_ref=None,
            is_independent=True,
            regression_failures=total_reg_failures,
            notes=note,
        )

        if run_artifacts_dir is not None:
            art_dir = Path(run_artifacts_dir).resolve()
            art_dir.mkdir(parents=True, exist_ok=True)
            art_path = art_dir / "independent_verification.json"
            artifact_ref = str(art_path)
            summary = summary.model_copy(update={"artifact_ref": artifact_ref})
            art_path.write_text(summary.model_dump_json(indent=2), encoding="utf-8")

        return summary
    finally:
        safe_cleanup_dir(session_root)


def make_independent_verifier(
    case: CaseManifest,
    datasets_dir: Path,
    python_executable: str | None = None,
    timeout_seconds: float = 60.0,
    isolation_mode: IsolationMode = IsolationMode.SUBPROCESS_SANDBOX,
) -> IndependentVerifierCallback:
    """Create a clean-room ``IndependentVerifierCallback`` bound to ``case`` and ``datasets_dir``."""

    def _verifier(final_patch: str, run_artifacts_dir: Path | None = None) -> VerificationSummary:
        return verify_case_independently(
            case=case,
            datasets_dir=datasets_dir,
            final_patch=final_patch,
            python_executable=python_executable,
            timeout_seconds=timeout_seconds,
            run_artifacts_dir=run_artifacts_dir,
            isolation_mode=isolation_mode,
        )

    return _verifier
