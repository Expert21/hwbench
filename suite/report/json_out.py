"""JSON report + atomic writes + previous-run comparison."""

from __future__ import annotations

import glob
import json
import os
import statistics
import tempfile

from .. import stats


def atomic_write(path: str, text: str) -> None:
    d = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-", suffix=os.path.basename(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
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


SCHEMA_VERSION = 1          # layout of report.json; bump when a field the analysis reads changes shape
MAX_REPORT_BYTES = 50 * 2 ** 20


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def validate_report(data) -> list[str]:
    """Problems with a report.json read from disk (it is untrusted input: hand-edited, truncated, or
    from another tool). Checks only the shape of the fields the analysis reads. [] = usable."""
    if not isinstance(data, dict):
        return ["top level is not an object"]
    errs = []
    if not isinstance(data.get("meta", {}), dict):
        errs.append("meta is not an object")
    phases = data.get("phases")
    if not isinstance(phases, list):
        return errs + ["phases is missing or not a list"]
    for i, ph in enumerate(phases):
        where = f"phases[{i}]"
        if not isinstance(ph, dict):
            errs.append(f"{where} is not an object")
            continue
        for k in ("name", "title"):
            if not isinstance(ph.get(k), str):
                errs.append(f"{where}.{k} is not text")
        if not isinstance(ph.get("results", []), list):
            errs.append(f"{where}.results is not a list")
            continue
        if not isinstance(ph.get("notes", []), list):
            errs.append(f"{where}.notes is not a list")
        ex = ph.get("extra", {})
        if not isinstance(ex, dict):
            errs.append(f"{where}.extra is not an object")
        elif ex.get("settings") is not None and not isinstance(ex["settings"], dict):
            errs.append(f"{where}.extra.settings is not an object")
        for j, r in enumerate(ph.get("results", [])):
            if not isinstance(r, dict) or not all(isinstance(r.get(k), str) for k in ("metric", "tool", "unit")):
                errs.append(f"{where}.results[{j}] lacks metric / tool / unit text")
            elif r.get("value") is not None and not _num(r["value"]):
                errs.append(f"{where}.results[{j}].value is not a number")
    return errs[:20]


def load_report(path: str) -> tuple[dict | None, list[str]]:
    """Read and validate a report.json -> (data or None, problems)."""
    try:
        if os.path.getsize(path) > MAX_REPORT_BYTES:
            return None, [f"larger than {MAX_REPORT_BYTES // 2 ** 20} MB"]
        with open(path) as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        return None, [str(e)]
    errs = validate_report(data)
    return (None if errs else data), errs


def _key(phase: str, r: dict) -> str:
    return f"{phase}|{r['tool']}|{r['metric']}"


SKIPPED_REPORTS: dict[str, list[str]] = {}   # path -> why it was left out of comparisons (shown in reports)


def _complete_runs(results_root: str, current_dir: str, older_only: bool):
    """Completed earlier runs, newest first (run dirs are named by timestamp)."""
    cur = os.path.basename(os.path.abspath(current_dir))
    for p in sorted(glob.glob(os.path.join(results_root, "*", "report.json")), reverse=True):
        d_ = os.path.dirname(os.path.abspath(p))
        if d_ == os.path.abspath(current_dir) or (older_only and os.path.basename(d_) >= cur):
            continue
        d, errs = load_report(p)
        if d is None:   # unreadable or malformed reports are never compared against
            SKIPPED_REPORTS[p] = errs
            continue
        if d.get("meta", {}).get("status") == "complete":
            yield d


COMPARE_MAX_RUNS = 20   # earlier runs searched for a same-settings phase to compare against


def comparable_runs(results_root: str, current_dir: str, quick: bool, older_only: bool = False) -> list[dict]:
    """Earlier completed runs to compare against, newest first: the same mode (quick / full) if there is
    one, otherwise any."""
    cands = []
    for d in _complete_runs(results_root, current_dir, older_only):
        cands.append(d)
        if len(cands) >= 4 * COMPARE_MAX_RUNS:
            break
    same = [d for d in cands if d.get("meta", {}).get("quick") == quick]
    return (same or cands)[:COMPARE_MAX_RUNS]


def _settings(ph: dict | None):
    return ((ph or {}).get("extra") or {}).get("settings")


# Settings that only one tool of a phase uses: a change to one doesn't stop the phase's other tools from
# being compared (STREAM's numbers don't depend on the sysbench sweep run before it). Settings not listed
# here apply to every tool of the phase. Kept here, not in each run, so it covers older runs too.
SETTING_TOOL = {
    "mem": {"stream_elements": "STREAM-style", "sysbench_sweep": "sysbench", "sysbench_point_secs": "sysbench",
            "sysbench_secs": "sysbench"},
    "gpu_graphics": {"vkmark_size": "vkmark", "glmark2_render_size": "glmark2",
                     "gravitymark_render_size": "gravitymark"},
}


def settings_diff(phase: str, tool: str, prev_s: dict | None, cur: dict | None) -> list[str]:
    """['key old -> new', ...] for the settings that differ between two runs of a phase and matter to tool."""
    scope = SETTING_TOOL.get(phase, {})
    p_, c_ = prev_s or {}, cur or {}
    return [f"{k} {p_.get(k)} -> {c_.get(k)}" for k in dict.fromkeys([*c_, *p_])
            if p_.get(k) != c_.get(k) and scope.get(k, tool) == tool]


def pick_previous(runs: list[dict], phases: list[dict], components=None) -> dict[str, dict]:
    """{phase name: the earlier run to compare that phase with}. Per phase, the newest run whose phase of
    the same name ran with the same settings and has results; if none did, the newest run that has the phase
    (its results are then shown as 'settings changed', not compared). Within each, a run of the same
    components comes first: idle and cool-down record no settings, but depend on what ran before them."""
    comps = sorted(components or [])
    out = {}
    for ph in phases:
        name, want = ph["name"], _settings(ph)
        have = [d for d in runs if any(p.get("name") == name and p.get("results") for p in d.get("phases", []))]
        same = [d for d in have if _settings(next(p for p in d["phases"] if p.get("name") == name)) == want]
        for group in (same, have):
            if group:
                same_c = [d for d in group if sorted(d.get("meta", {}).get("components") or []) == comps]
                out[name] = (same_c or group)[0]
                break
    return out


def previous_label(picked: dict[str, dict]) -> tuple[str | None, dict[str, str]]:
    """(newest run used, {phase: started} when the phases were compared with different runs, else {})."""
    started = {n: d.get("meta", {}).get("started") for n, d in picked.items()}
    if not started:
        return None, {}
    newest = max((s for s in started.values() if s), default=None)
    return newest, (started if len(set(started.values())) > 1 else {})


def history(results_root: str, current_dir: str, quick: bool, phases: list[dict], older_only: bool = False,
            n: int = 5) -> dict:
    """{result key: {n, median, min, max}} over up to n earlier runs of the same mode whose phase ran with
    the same recorded settings for that result's tool (SETTING_TOOL; a phase without recorded settings
    matches one without). Only keys with
    at least stats.HIST_MIN_RUNS earlier values are returned."""
    want = {ph["name"]: (ph.get("extra") or {}).get("settings") for ph in phases}
    vals: dict[str, list[float]] = {}
    for d in _complete_runs(results_root, current_dir, older_only):
        if d.get("meta", {}).get("quick") != quick:
            continue
        for ph in d.get("phases", []):
            if ph["name"] not in want:
                continue
            old_s = (ph.get("extra") or {}).get("settings")
            if (old_s is None) != (want[ph["name"]] is None):
                continue
            for r in ph.get("results", []):
                if settings_diff(ph["name"], r.get("tool"), old_s, want[ph["name"]]):
                    continue
                v = vals.setdefault(_key(ph["name"], r), [])
                if len(v) < n and isinstance(r.get("value"), (int, float)):
                    v.append(r["value"])
    out = {}
    for k, v in vals.items():
        if len(v) >= stats.HIST_MIN_RUNS:
            out[k] = {"n": len(v), "median": statistics.median(v), "min": min(v), "max": max(v)}
    return out


def history_findings(phases: list[dict], hist: dict) -> list[dict]:
    """Info findings for results outside the range of earlier comparable runs."""
    out = []
    for ph in phases:
        for r in ph.get("results", []):
            if r.get("better") == "info":
                continue
            h = hist.get(_key(ph["name"], r))
            pct = stats.outside_usual(r["value"], h, (r.get("spread") or {}).get("cv_pct"))
            if pct is None:
                continue
            good = pct > 0 if r.get("better") == "higher" else pct < 0
            out.append({"component": ph.get("component", "").capitalize() or "System", "severity": "info",
                        "title": f"{ph['title']}: {r['tool']} {r['metric']} is {abs(pct):.0f}% "
                                 f"{'above' if pct > 0 else 'below'} your usual",
                        "detail": f"{r['value']:g} {r['unit']} vs {h['min']:g}-{h['max']:g} over your last {h['n']} "
                                  f"comparable runs ({'better' if good else 'worse'} than usual).",
                        "phase": ph["name"], "t": None, "rule": "history.outside_usual",
                        # outside the range by more than both 2% and 3x the run's own spread
                        "confidence": "probable",
                        "evidence": {"value": r["value"], "usual_min": h["min"], "usual_max": h["max"],
                                     "runs": h["n"], "outside_pct": round(pct, 1),
                                     "own_cv_pct": (r.get("spread") or {}).get("cv_pct")}})
    return out


START_TEMP_DIFF = 8.0   # °C: a phase starting this much warmer / colder than last time gets a note


def _start_note(prev_ph: dict | None, ph: dict) -> str | None:
    a = ((prev_ph or {}).get("extra") or {}).get("start_temps") or {}
    b = (ph.get("extra") or {}).get("start_temps") or {}
    diffs = [(k, b[k] - a[k]) for k in ("cpu_temp", "gpu0_edge") if k in a and k in b]
    model = lambda p: (((p or {}).get("extra") or {}).get("settings") or {}).get("model")  # noqa: E731
    # a drive's own temperature only matters for its own tests, and only against the same physical drive:
    # kernel names (nvme0n1 ...) can swap between boots, so the model has to match too
    if ph.get("component") == "disk" and model(ph) and model(ph) == model(prev_ph):
        disks = set(((ph.get("extra") or {}).get("target") or {}).get("disks") or [])
        diffs += [(k, b[k] - a[k]) for k in b if k.endswith("_temp") and k[:-5] in disks and k in a]
    big = [(k, d) for k, d in diffs if abs(d) >= START_TEMP_DIFF]
    if not big:
        return None
    name = {"cpu_temp": "CPU", "gpu0_edge": "GPU"}
    return "started " + ", ".join(f"{name.get(k, k.replace('_temp', ''))} {abs(d):.0f} °C "
                                  f"{'warmer' if d > 0 else 'colder'}" for k, d in big) + " than last run"


def compare(prev, phases: list[dict]) -> dict:
    """'vs last run' for every result. prev is one earlier run (used for every phase), or the
    {phase name: run} mapping from pick_previous()."""
    if not prev:
        return {}
    picked = prev if "meta" not in prev and "phases" not in prev else {ph["name"]: prev for ph in phases}
    out = {}
    for ph in phases:
        run = picked.get(ph["name"])
        if not run:
            continue
        old, old_set = {}, {}
        old_ph = {p["name"]: p for p in run.get("phases", [])}
        for p in run.get("phases", []):
            old_set[p["name"]] = (p.get("extra") or {}).get("settings")
            for r in p.get("results", []):
                old[_key(p["name"], r)] = r["value"]
        cur = (ph.get("extra") or {}).get("settings")
        prev_s = old_set.get(ph["name"])
        when = run.get("meta", {}).get("started")
        warm = _start_note(old_ph.get(ph["name"]), ph)
        for r in ph["results"]:
            k = _key(ph["name"], r)
            changed = None
            if ph["name"] in old_set and cur != prev_s:
                if prev_s is None:
                    changed = "not compared: previous run didn't record its settings"
                else:
                    diff = settings_diff(ph["name"], r["tool"], prev_s, cur)
                    changed = "not compared: settings changed (" + ", ".join(diff) + ")" if diff else None
            if k in old and old[k] and warm:
                out.setdefault(k, {})["start"] = warm
            if k in old and old[k]:
                if changed:
                    out[k] = {**out.get(k, {}), "prev": old[k], "changed": changed, "prev_started": when}
                else:
                    out[k] = {**out.get(k, {}), "prev": old[k], "prev_started": when, "delta_pct": round(100 * (r["value"] - old[k]) / abs(old[k]), 1)}
                    if r.get("unit") == "%":   # a percentage's change is in points, not percent-of-percent
                        out[k]["delta_pts"] = round(r["value"] - old[k], 2)
                    if r.get("confidence") == "low":
                        out[k]["low_confidence"] = True
    return out
