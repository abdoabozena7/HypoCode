"""HypoCode subprocess C-runtime audit & network sandbox loaded automatically via PYTHONPATH."""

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
