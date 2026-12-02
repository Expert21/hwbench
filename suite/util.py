"""Small shared helpers: sysfs reads, subprocess wrapper, terminal output."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

# ---------------------------------------------------------------- terminal

_COLOR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def _c(code: str, s: str) -> str:
    return f"\033[{code}m{s}\033[0m" if _COLOR else s


def bold(s): return _c("1", s)
def dim(s): return _c("2", s)
def red(s): return _c("31", s)
def green(s): return _c("32", s)
def yellow(s): return _c("33", s)
def cyan(s): return _c("36", s)


def _clear_status() -> str:
    """Prefix that wipes a live status line first, so a message never lands in the middle of one."""
    return "\r\033[K" if sys.stdout.isatty() else ""


def info(msg: str) -> None:
    print(f"{_clear_status()}{cyan('::')} {msg}", flush=True)


def warn(msg: str) -> None:
    print(f"{_clear_status()}{yellow('!!')} {msg}", flush=True)


def error(msg: str) -> None:
    print(f"{red('xx')} {msg}", file=sys.stderr, flush=True)


def status_line(msg: str) -> None:
    """Overwrite the current terminal line (live status)."""
    if sys.stdout.isatty():
        width = shutil.get_terminal_size((100, 20)).columns
        sys.stdout.write("\r\033[K" + msg[: width - 1])
        sys.stdout.flush()


def end_status_line() -> None:
    if sys.stdout.isatty():
        sys.stdout.write("\r\033[K")
        sys.stdout.flush()


# ---------------------------------------------------------------- sysfs

def slurp(path: str | Path) -> str:
    """The whole file as text, closed again right away. Raises OSError like open() (for try blocks)."""
    with open(path, errors="replace") as f:
        return f.read()


def read(path: str | Path, default: str | None = None) -> str | None:
    try:
        return Path(path).read_text().strip()
    except (OSError, UnicodeDecodeError):
        return default


def read_int(path: str | Path, default: int | None = None) -> int | None:
    v = read(path)
    if v is None:
        return default
    try:
        return int(v.split()[0])
    except (ValueError, IndexError):
        return default


# ---------------------------------------------------------------- subprocess

@dataclass
class CmdResult:
    cmd: list[str]
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out and self.error is None

    @property
    def output(self) -> str:
        return (self.stdout or "") + (("\n" + self.stderr) if self.stderr else "")

    def describe_failure(self) -> str:
        if self.error:
            return self.error
        if self.timed_out:
            return "timed out"
        tail = (self.stderr or self.stdout or "").strip().splitlines()[-3:]
        return f"exit code {self.returncode}" + (f": {' | '.join(tail)}" if tail else "")


def run(cmd: list[str], timeout: float | None = 60, cwd: str | Path | None = None,
        env: dict | None = None, stdin=subprocess.DEVNULL) -> CmdResult:
    """Run a command, capture output, never raise."""
    full_env = None
    if env:
        full_env = os.environ.copy()
        full_env.update(env)
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           cwd=cwd, env=full_env, stdin=stdin, errors="replace")
        return CmdResult(cmd, p.returncode, p.stdout, p.stderr)
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        err = e.stderr.decode(errors="replace") if isinstance(e.stderr, bytes) else (e.stderr or "")
        return CmdResult(cmd, -1, out, err, timed_out=True)
    except (OSError, ValueError) as e:
        return CmdResult(cmd, -1, "", "", error=str(e))


def is_tty() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def ask(prompt: str, choices: str = "yn", default: str = "y") -> str:
    """Ask a single-letter question. choices e.g. 'yn' or 'yns'."""
    opts = "/".join(c.upper() if c == default else c for c in choices)
    while True:
        try:
            ans = input(f"{bold('??')} {prompt} [{opts}] ").strip().lower()
        except EOFError:
            return "n"
        if not ans:
            return default
        if ans[0] in choices:
            return ans[0]
        print(f"   please answer one of: {', '.join(choices)}")


def human_bytes(n: float | None) -> str:
    if n is None:
        return "?"
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(n) < 1024 or unit == "TiB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TiB"
