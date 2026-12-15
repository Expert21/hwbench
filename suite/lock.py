"""One hwbench run at a time, without writing a lock file.

Linux uses a per-user abstract Unix socket. Windows uses a named kernel object,
whose existence acts as the lock. The kernel drops either resource on process exit,
so recovery can recognise reports left behind by a dead run.
"""

from __future__ import annotations

import os
import socket
import struct
import sys

_held: socket.socket | None = None
_windows_handle = None


def _windows_lock() -> tuple[bool, int | None]:
    import ctypes
    from ctypes import wintypes

    global _windows_handle
    if _windows_handle is not None:
        return True, None
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateMutexW
    create.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    handle = create(None, False, r"Global\hwbench-run")
    err = ctypes.get_last_error()
    if not handle:
        raise ctypes.WinError(err)
    if err == 183:  # ERROR_ALREADY_EXISTS
        close(handle)
        return False, None
    _windows_handle = handle, close
    return True, None


def _name() -> str:
    return f"\0hwbench-{os.getuid()}"


def holder_pid() -> int | None:
    """PID of the process holding the lock, or None if it's free."""
    if sys.platform == "win32":
        return None
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.connect(_name())
        creds = s.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
        return struct.unpack("3i", creds)[0]
    except OSError:
        return None
    finally:
        s.close()


def acquire() -> tuple[bool, int | None]:
    """Take the lock for this process -> (True, None), or (False, pid of the run holding it)."""
    global _held
    if sys.platform == "win32":
        return _windows_lock()
    if _held is not None:
        return True, None
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.bind(_name())
        s.listen(4)   # so holder_pid() can connect and read our PID
    except OSError:
        s.close()
        return False, holder_pid()
    _held = s
    return True, None


def release() -> None:
    global _held, _windows_handle
    if _windows_handle is not None:
        handle, close = _windows_handle
        close(handle)
        _windows_handle = None
    if _held is not None:
        _held.close()
        _held = None
