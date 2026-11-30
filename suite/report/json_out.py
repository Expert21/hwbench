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


def previous_run(results_root: str, current_dir: str, quick: bool, older_only: bool = False,
                 components=None) -> dict | None:
    """Most recent completed run, preferring the same mode (quick/full).

    older_only: only runs that started before current_dir (run dirs are named by timestamp) -
    used when re-analysing an old run."""
    cands = []
    cur = os.path.basename(os.path.abspath(current_dir))
    for p in sorted(glob.glob(os.path.join(results_root, "*", "report.json")), reverse=True):
        d_ = os.path.dirname(os.path.abspath(p))
        if d_ == os.path.abspath(current_dir) or (older_only and os.path.basename(d_) >= cur):
            continue
        try:
            d = json.load(open(p))
        except (OSError, ValueError):
            continue
        if d.get("meta", {}).get("status") != "complete":
            continue
        cands.append(d)
    same = [d for d in cands if d.get("meta", {}).get("quick") == quick]
    comps = sorted(components or [])
    same_c = [d for d in same if sorted(d.get("meta", {}).get("components") or []) == comps]
    return (same_c or same or cands or [None])[0]


def compare(prev: dict | None, phases: list[dict]) -> dict:
    if not prev:
        return {}
    old, old_set = {}, {}
    for ph in prev.get("phases", []):
        old_set[ph["name"]] = (ph.get("extra") or {}).get("settings")
        for r in ph.get("results", []):
            old[_key(ph["name"], r)] = r["value"]
    out = {}
    for ph in phases:
        cur = (ph.get("extra") or {}).get("settings")
        changed = None
        if cur is not None and old_set.get(ph["name"]) != cur:
            prev_s = old_set.get(ph["name"])
            if prev_s is None:
                changed = "not compared: previous run didn't record its settings"
            else:
                diff = [f"{k} {prev_s.get(k)} -> {v}" for k, v in cur.items() if prev_s.get(k) != v]
                changed = "not compared: settings changed (" + ", ".join(diff) + ")"
        for r in ph["results"]:
            k = _key(ph["name"], r)
            if k in old and old[k]:
                if changed:
                    out[k] = {"prev": old[k], "changed": changed}
                else:
                    out[k] = {"prev": old[k], "delta_pct": round(100 * (r["value"] - old[k]) / abs(old[k]), 1)}
                    if r.get("unit") == "%":   # a percentage's change is in points, not percent-of-percent
                        out[k]["delta_pts"] = round(r["value"] - old[k], 2)
                    if r.get("confidence") == "low":
                        out[k]["low_confidence"] = True
    return out
