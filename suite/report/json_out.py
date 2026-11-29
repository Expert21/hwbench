"""JSON report + atomic writes + previous-run comparison."""

from __future__ import annotations

import glob
import json
import os
import tempfile


def atomic_write(path: str, text: str) -> None:
    d = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-", suffix=os.path.basename(path))
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def write_json(path: str, data: dict) -> None:
    atomic_write(path, json.dumps(data, indent=2, default=str))


def _key(phase: str, r: dict) -> str:
    return f"{phase}|{r['tool']}|{r['metric']}"


def previous_run(results_root: str, current_dir: str, quick: bool) -> dict | None:
    """Most recent completed run, preferring the same mode (quick/full)."""
    cands = []
    for p in sorted(glob.glob(os.path.join(results_root, "*", "report.json")), reverse=True):
        if os.path.dirname(os.path.abspath(p)) == os.path.abspath(current_dir):
            continue
        try:
            d = json.load(open(p))
        except (OSError, ValueError):
            continue
        if d.get("meta", {}).get("status") != "complete":
            continue
        cands.append(d)
    same = [d for d in cands if d.get("meta", {}).get("quick") == quick]
    return (same or cands or [None])[0]


def compare(prev: dict | None, phases: list[dict]) -> dict:
    if not prev:
        return {}
    old = {}
    for ph in prev.get("phases", []):
        for r in ph.get("results", []):
            old[_key(ph["name"], r)] = r["value"]
    out = {}
    for ph in phases:
        for r in ph["results"]:
            k = _key(ph["name"], r)
            if k in old and old[k]:
                out[k] = {"prev": old[k], "delta_pct": round(100 * (r["value"] - old[k]) / abs(old[k]), 1)}
    return out
