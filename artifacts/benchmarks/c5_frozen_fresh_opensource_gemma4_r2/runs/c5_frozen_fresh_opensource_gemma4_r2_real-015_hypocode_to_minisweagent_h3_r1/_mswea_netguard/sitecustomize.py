"""Clean-room C-runtime audit & network guard blocking outbound sockets and out-of-tree writes."""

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
