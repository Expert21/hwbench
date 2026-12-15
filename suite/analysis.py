"""The analysis chain, shared by a live run's final report and `--reanalyse`.

Both paths call analyse_run() on the same report dict, so a run analysed live and the same run
re-analysed later give identical findings, comparisons and sensor statistics (tested in
tests/test_equivalence.py).
"""

from __future__ import annotations

import os

from . import crosscheck as CC
from . import throttle
from .report import json_out as J
from .runner import build_coverage

SEVERITY_ORDER = {"throttling": 0, "warning": 1, "info": 2, "ok": 3}


def finalize_findings(phases, samples, thresholds, specs, checks, hist=None, telemetry=None):
    findings, verdict = throttle.analyse(phases, samples, thresholds, specs, telemetry)
    extra = CC.as_findings(checks)
    findings = sorted(findings + J.history_findings(phases, hist or {}) + extra,
                      key=lambda f: SEVERITY_ORDER.get(f["severity"], 9))
    if extra:
        n = len(extra)
        verdict += f"; {n} tool disagreement{'s' if n != 1 else ''} (see Cross-checks)"
    return findings, verdict


def analyse_run(data: dict, samples: list[dict], results_root: str, run_dir: str, older_only: bool) -> dict:
    """Fill in every derived field of a report from its phases, samples and specs (in place)."""
    meta = data.setdefault("meta", {})
    phases = data.get("phases", [])
    specs = data.get("specs", {})
    quick = bool(meta.get("quick"))
    J.SKIPPED_REPORTS.clear()
    picked = J.pick_previous(J.comparable_runs(results_root, run_dir, quick, older_only=older_only), phases,
                             meta.get("components"))
    data["previous_run"], data["previous_runs"] = J.previous_label(picked)
    data["comparison"] = J.compare(picked, phases)
    data["history"] = J.history(results_root, run_dir, quick, phases, older_only=older_only)
    data["crosschecks"] = CC.analyse(phases, samples, specs, data.get("plan") or {})
    data["findings"], data["verdict"] = finalize_findings(
        phases, samples, data.get("thresholds", {}), specs, data["crosschecks"], data["history"],
        meta.get("telemetry"))
    if meta.get("os") == "windows":
        data["verdict"] = "Thermal throttling assessment unavailable with Windows CPU utilization telemetry"
    if J.SKIPPED_REPORTS:
        data["findings"].append(throttle._f(
            "System", "info", f"{len(J.SKIPPED_REPORTS)} earlier report(s) left out of comparisons",
            "; ".join(f"{os.path.basename(os.path.dirname(p))}: {e[0]}" for p, e in J.SKIPPED_REPORTS.items()),
            rule="report.invalid_history", confidence="confirmed",
            evidence={"reports": {os.path.basename(os.path.dirname(p)): e for p, e in J.SKIPPED_REPORTS.items()}}))
    status = meta.get("status")
    if status and status not in ("complete", "running") and "incomplete run" not in data["verdict"]:
        data["verdict"] += f" (incomplete run: {status})"
    data["sensor_stats"] = throttle.sensor_stats(phases, samples, data.get("columns", []))
    data["coverage"] = build_coverage(data.get("tools", []), phases, data.get("ledger") or {},
                                      meta.get("components", []))
    meta["schema_version"] = J.SCHEMA_VERSION
    meta["rules_version"] = throttle.RULES_VERSION
    return data
