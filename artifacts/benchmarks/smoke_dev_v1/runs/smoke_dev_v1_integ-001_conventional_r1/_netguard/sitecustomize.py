"""HypoCode subprocess network guard loaded automatically via PYTHONPATH."""

import socket
import threading

_guard_state = threading.local()
_orig_connect = socket.socket.connect
_orig_connect_ex = socket.socket.connect_ex
_orig_create_connection = socket.create_connection
_orig_sendto = socket.socket.sendto
_orig_socketpair = getattr(socket, "socketpair", None)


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


socket.socket.connect = _blocked_connect
socket.socket.connect_ex = _blocked_connect_ex
socket.create_connection = _blocked_create_connection
socket.socket.sendto = _blocked_sendto
if _orig_socketpair is not None:
    socket.socketpair = _guarded_socketpair
