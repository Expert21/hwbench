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

from .util import info, dim, warn

_lock = threading.Lock()
_paths: list[str] = []
_procs: list[subprocess.Popen] = []
_undo: list = []   # (label, callable) - system changes to revert, e.g. a tc qdisc on lo
_installed = False


_console_log: str | None = None
OWNER = ".hwbench-owner"   # marks a scratch dir as ours (suite/recovery.py reads it)


def set_console_log(path: str | None) -> None:
    """Where console output goes if the terminal disappears (SIGHUP)."""
    global _console_log
    _console_log = path


def _detach_console() -> None:
    """The terminal is gone: printing to it would raise EIO in the middle of cleanup. Send stdout /
    stderr to the run's console.log (or nowhere, before the run folder exists)."""
    import sys
    try:
        f = open(_console_log, "a", errors="replace") if _console_log else open(os.devnull, "w")
    except OSError:
        f = open(os.devnull, "w")
    for fd in (1, 2):
        try:
            os.dup2(f.fileno(), fd)
        except OSError:
            pass
    sys.stdout = sys.stderr = f
    f.write("--- terminal closed (SIGHUP): stopping and writing reports ---\n")
    f.flush()


def _install_handlers() -> None:
    global _installed
    if _installed:
        return
    _installed = True
    atexit.register(cleanup)

    def on_term(signum, frame):
        # SIGTERM -> behave like Ctrl-C so the main loop's finally blocks run
        raise KeyboardInterrupt

    def on_hup(signum, frame):
        _detach_console()
        signal.signal(signal.SIGHUP, signal.SIG_IGN)   # once is enough
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, on_term)
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, on_hup)


def install_signal_handlers() -> None:
    """SIGTERM and SIGHUP (terminal closed) raise KeyboardInterrupt, so the run stops like Ctrl+C:
    system changes reverted, temp files removed, reports written with what was collected."""
    _install_handlers()


def make_dir(prefix: str = "hwbench-", parent: str | None = None) -> str:
    """Create and register a temporary directory."""
    _install_handlers()
    d = tempfile.mkdtemp(prefix=prefix, dir=parent)
    try:   # the run's stamp: lets a later run recognise this dir as a leftover of ours
        with open(os.path.join(d, OWNER), "w") as f:
            f.write(os.environ.get("HWBENCH_RUN", "") + "\n")
    except OSError:
        pass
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


def register_undo(label: str, fn) -> tuple:
    """Register a system change to revert on exit / Ctrl-C (newest first). Returns a handle for
    undo_now()."""
    _install_handlers()
    item = (label, fn)
    with _lock:
        _undo.append(item)
    return item


def _undo_ok(result) -> tuple[bool, str]:
    """An undo function may return a CmdResult (checked via .ok), False, or nothing (= success)."""
    if result is False:
        return False, "the undo step reported failure"
    if getattr(result, "ok", True) is False:
        msg = (getattr(result, "stderr", "") or getattr(result, "stdout", "") or "").strip()
        return False, msg[:160] or "command failed"
    return True, ""


def undo_now(item: tuple) -> tuple[bool, str]:
    """Revert one registered change immediately (and forget it). Returns (ok, why-not)."""
    with _lock:
        if item not in _undo:
            return True, ""
        _undo.remove(item)
    try:
        return _undo_ok(item[1]())
    except Exception as e:
        return False, str(e)


def stop_proc(p: subprocess.Popen, timeout: float = 5) -> None:
    if p.poll() is not None and not getattr(p, "hwbench_sudo", False):
        # the tool itself exited, but anything it started is still in its process group: stop that too
        try:
            os.killpg(p.pid, signal.SIGTERM)
        except OSError:
            pass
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
        undo = list(reversed(_undo))
        _paths.clear()
        _undo.clear()
    for label, fn in undo:   # system changes first: they matter more than temp files
        try:
            ok, why = _undo_ok(fn())
            if not ok:
                warn(f"could not revert {label}: {why}")
            elif verbose:
                info(f"reverted: {label}")
        except Exception as e:
            warn(f"could not revert {label}: {e}")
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
