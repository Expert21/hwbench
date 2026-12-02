"""Helpers shared by benchmark modules."""

from __future__ import annotations

import re
from statistics import median

from .. import tools as T


_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b[()][0-9A-Za-z]")


def strip_ansi(text: str | None) -> str:
    """Remove terminal colour / cursor escape codes (y-cruncher, FurMark ... colour their output)."""
    return _ANSI.sub("", text or "")


def num(pattern: str, text: str, group: int = 1, flags: int = 0) -> float | None:
    m = re.search(pattern, strip_ansi(text), flags)
    if not m:
        return None
    try:
        return float(m.group(group).replace(",", ""))
    except ValueError:
        return None


def repeats(ctx) -> int:
    """How many times to run each short test (--repeat, 1-5)."""
    return max(1, min(5, int(getattr(ctx.args, "repeat", 1) or 1)))


def mark_repeat(ph, n: int) -> None:
    """Record a repeat count in the phase settings only when it isn't the default, so default runs
    still compare with runs made before --repeat existed, and N>1 runs are never mixed with N=1."""
    if n > 1:
        ph.extra.setdefault("settings", {})["repeat"] = n


def run_repeated(n: int, once) -> tuple[float | None, list[float]]:
    """Call once() n times; return (median of the values that came back, all values)."""
    vals = [v for v in (once(i) for i in range(n)) if v is not None]
    if not vals:
        return None, []
    return median(vals), vals


def start_root_monitor(ctx, key: str, args: list[str], raw: str):
    """Start a root-only background monitor (e.g. turbostat) if tool + sudo are available."""
    path = T.avail(ctx.tools, key)
    if not path:
        return None
    if not ctx.sudo:
        ctx.skip_tool(key, "needs root - sudo not available")
        return None
    # keep_tty: sudo's credential cache is per terminal; a new session would lose it
    return ctx.background(["sudo", "-n", path, *args], raw, keep_tty=True, tool=key)


def turbostat_args() -> list[str]:
    return ["--quiet", "--Summary", "--show", "PkgWatt,Busy%,Bzy_MHz,PkgTmp", "--interval", "1"]


def parse_turbostat(path: str) -> list[dict]:
    """Return per-interval dicts from a turbostat summary log file."""
    try:
        with open(path, errors="replace") as f:
            return parse_turbostat_text(f.read())
    except OSError:
        return []


def parse_turbostat_text(text: str) -> list[dict]:
    """Per-interval dicts from turbostat summary output (header lines repeat; rows must match them)."""
    rows, header = [], None
    for line in (text or "").splitlines():
        parts = line.split()
        if not parts:
            continue
        if "PkgWatt" in parts or "Busy%" in parts:
            header = parts
            continue
        if header and len(parts) == len(header):
            try:
                rows.append({h: float(v) for h, v in zip(header, parts)})
            except ValueError:
                continue
    return rows
