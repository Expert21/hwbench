"""Scratch-space registry. Everything temporary lives here and is removed on exit,
including on Ctrl-C / SIGTERM. Logs (results/) and installed tools are never touched."""

from __future__ import annotations

import atexit
import os
import shutil
import signal
import subprocess
import tempfile
import threading

from .util import info, dim

_lock = threading.Lock()
_paths: list[str] = []
_procs: list[subprocess.Popen] = []
_installed = False


def _install_handlers() -> None:
    global _installed
    if _installed:
        return
    _installed = True
    atexit.register(cleanup)

    def on_term(signum, frame):
        # SIGTERM -> behave like Ctrl-C so the main loop's finally blocks run
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, on_term)


def make_dir(prefix: str = "hwbench-", parent: str | None = None) -> str:
    """Create and register a temporary directory."""
    _install_handlers()
    d = tempfile.mkdtemp(prefix=prefix, dir=parent)
    with _lock:
        _paths.append(d)
    return d


def register_path(path: str) -> None:
    _install_handlers()
    with _lock:
        _paths.append(path)


def register_proc(p: subprocess.Popen) -> None:
    _install_handlers()
    with _lock:
        _procs.append(p)


def stop_proc(p: subprocess.Popen, timeout: float = 5) -> None:
    if p.poll() is None:
        try:
            os.killpg(p.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                p.terminate()
            except OSError:
                pass
        try:
            p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            if getattr(p, "hwbench_sudo", False):
                # a root-owned monitor may refuse our signal; ask sudo to stop its group
                subprocess.call(["sudo", "-n", "kill", "-TERM", "--", f"-{p.pid}"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                try:
                    p.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    subprocess.call(["sudo", "-n", "kill", "-KILL", "--", f"-{p.pid}"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                try:
                    p.kill()
                except OSError:
                    pass
            try:
                p.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                pass
    with _lock:
        if p in _procs:
            _procs.remove(p)


def cleanup(verbose: bool = True) -> list[str]:
    """Idempotent. Stops helper processes, deletes registered temp paths."""
    with _lock:
        procs = list(_procs)
        paths = list(reversed(_paths))
        _paths.clear()
    for p in procs:
        stop_proc(p)
    removed = []
    for path in paths:
        try:
            if os.path.isdir(path) and not os.path.islink(path):
                shutil.rmtree(path, ignore_errors=True)
                removed.append(path)
            elif os.path.lexists(path):
                os.remove(path)
                removed.append(path)
        except OSError:
            pass
    if verbose and removed:
        info("cleaned up temporary files: " + dim(", ".join(removed)))
    return removed
