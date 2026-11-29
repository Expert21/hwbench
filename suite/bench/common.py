"""Helpers shared by benchmark modules."""

from __future__ import annotations

import re

from .. import tools as T


def num(pattern: str, text: str, group: int = 1, flags: int = 0) -> float | None:
    m = re.search(pattern, text or "", flags)
    if not m:
        return None
    try:
        return float(m.group(group).replace(",", ""))
    except ValueError:
        return None


def start_root_monitor(ctx, key: str, args: list[str], raw: str):
    """Start a root-only background monitor (e.g. turbostat) if tool + sudo are available."""
    path = T.avail(ctx.tools, key)
    if not path:
        return None
    if not ctx.sudo:
        return None
    return ctx.background(["sudo", "-n", path, *args], raw)


def turbostat_args() -> list[str]:
    return ["--quiet", "--Summary", "--show", "PkgWatt,Busy%,Bzy_MHz,PkgTmp", "--interval", "1"]


def parse_turbostat(path: str) -> list[dict]:
    """Return per-interval dicts from a turbostat summary log."""
    rows, header = [], None
    try:
        lines = open(path).read().splitlines()
    except OSError:
        return rows
    for line in lines:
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
