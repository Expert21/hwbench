"""One hwbench run at a time.

The lock is an abstract Unix socket (Linux): it lives only in the kernel, so taking it writes nothing to
disk, and the kernel drops it when the process dies however it dies (Ctrl+C, SIGKILL, OOM, power loss
never leaves a stale lock). Because of that, a report still marked "running" while we hold the lock
belongs to a run that is dead (suite/recovery.py).
"""

from __future__ import annotations

import os
import socket
import struct

_held: socket.socket | None = None


def _name() -> str:
    return f"\0hwbench-{os.getuid()}"


def holder_pid() -> int | None:
    """PID of the process holding the lock, or None if it's free."""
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
    global _held
    if _held is not None:
        _held.close()
        _held = None
