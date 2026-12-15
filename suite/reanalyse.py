"""`hwbench.py --reanalyse RUN_DIR`: re-read a stored run's raw output with the current parsers and
re-run the analysis, then rewrite its reports. Old runs gain fixes made after they were recorded."""

from __future__ import annotations

import csv
import os
from datetime import datetime

from . import specs as SPECS
from .analysis import analyse_run
from .bench import cpu, disk, gpu, mem, net
from .report import html as HTML, md as MD
from .report.json_out import atomic_write, load_report, write_json
from .util import bold, error, info

REPARSERS = {"cpu": cpu.reparse, "mem": mem.reparse, "gpu": gpu.reparse, "disk": disk.reparse, "net": net.reparse}


def load_samples(path: str) -> list[dict]:
    """samples.csv -> rows; empty cells are None (unavailable, never zero)."""
    rows = []
    try:
        with open(path, newline="") as f:
            for r in csv.DictReader(f):
                row = {}
                for k, v in r.items():
                    if k in ("time", "phase"):
                        row[k] = v
                    elif v in ("", None):
                        row[k] = None
                    else:
                        try:
                            row[k] = float(v)
                        except ValueError:
                            row[k] = v
                rows.append(row)
    except OSError:
        pass
    return rows


def _has(ph, tool, metric):
    return any(r["tool"] == tool and r["metric"] == metric for r in ph["results"])


def _add(ph, metric, value, unit, tool, better="higher", **kw):
    """Add a result found in raw output, unless the run already recorded it."""
    if value is not None and not _has(ph, tool, metric):
        r = {"metric": metric, "value": round(float(value), 3), "unit": unit, "tool": tool, "better": better}
        r.update({k: v for k, v in kw.items() if v})
        ph["results"].append(r)


def reparse(data: dict, raw_dir: str) -> None:
    """Hand each phase to its bench module's reparse hook."""
    specs = data.get("specs", {})
    for ph in data.get("phases", []):
        ph.setdefault("failed_tools", [])
        ph.setdefault("notes", [])
        ph.setdefault("results", [])
        fn = REPARSERS.get(ph.get("component"))
        if fn and os.path.isdir(raw_dir):
            fn(ph, raw_dir, specs, _add)


def settings_fallback(data: dict) -> None:
    """Settings that decide whether a result can be compared with the previous run. Versions before
    0.4.1 didn't record them in the phase; the run's plan has them."""
    plan = data.get("plan") or {}
    gp = plan.get("gpu") or {}

    def res_s(k: str) -> str:
        return "x".join(map(str, gp.get(k) or [])) or "default"
    for ph in data.get("phases", []):
        ex = ph.setdefault("extra", {})
        if "settings" in ex or not plan:
            continue
        if ph["name"] == "gpu_graphics" and gp:
            ex["settings"] = {"resolution": res_s("resolution"), "vkmark_size": res_s("vkmark_size")}
        elif ph["name"] == "gpu_sustained" and gp:
            ex["settings"] = {"resolution": res_s("resolution"), "secs": gp.get("sustained_secs")}
        elif ph["name"] == "mem" and plan.get("mem"):
            ex["settings"] = {"stream_elements": plan["mem"].get("stream_elements"),
                              "sysbench_secs": plan["mem"].get("sysbench_secs")}
        elif ph["name"] == "cooldown":
            # the duration wasn't recorded by this run: leave it unknown rather than guess
            ex["settings"] = {"after": ",".join(sorted(data.get("meta", {}).get("components") or [])),
                              "secs": None}
        elif ph.get("component") == "disk" and plan.get("disk") and ex.get("target", {}).get("file_size"):
            dp, st = plan["disk"], ex["target"].get("stack") or {}
            secs = dp.get("seqwrite_secs") if ex.get("job") == "seqwrite" else dp.get("other_secs")
            ex["settings"] = {"file_size": ex["target"]["file_size"], "secs": secs, "fs": st.get("fs"),
                              "encrypted": st.get("encrypted")}


def infer_ledger(data: dict, raw_dir: str) -> dict:
    """Runs from versions without a tool ledger: infer which tools ran from their raw output files."""
    ledger: dict = {}
    keys = sorted((t["tool"] for t in data.get("tools", [])), key=len, reverse=True)
    for fn in sorted(os.listdir(raw_dir)) if os.path.isdir(raw_dir) else []:
        stem = fn.rsplit(".", 1)[0].replace("ycruncher", "y-cruncher")
        key = next((k for k in keys if stem.endswith("_" + k) or f"_{k}_" in stem), None)
        if key:
            e = ledger.setdefault(key, {"attempts": 0, "ok": 0, "phases": [], "skipped": []})
            e["attempts"] += 1
            e["ok"] += os.path.getsize(os.path.join(raw_dir, fn)) > 200
    return ledger


def reanalyse_data(data: dict, samples: list[dict], run_dir: str) -> dict:
    """Everything reanalyse does except reading and writing files (tests call this directly)."""
    if (data.get("meta") or {}).get("os") == "windows":
        # Native workloads record their measurements directly in report.json.
        return analyse_run(data, samples, os.path.dirname(run_dir), run_dir, older_only=True)
    raw_dir = os.path.join(run_dir, "raw")
    reparse(data, raw_dir)
    specs = data.get("specs", {})
    m = specs.get("memory", {})
    if m.get("dimms"):
        m.update(SPECS.theoretical_bandwidth(m["dimms"]))
    plan = data.get("plan") or {}
    if not plan.get("cpu") and specs.get("cpu"):
        plan["cpu"] = {"cores": specs["cpu"].get("cores"), "threads": specs["cpu"].get("threads")}
    data["plan"] = plan
    settings_fallback(data)
    for ph in data.get("phases", []):
        gpu.reparse_render_sizes(ph, raw_dir)
    if data.get("ledger") is None:
        data["ledger"] = infer_ledger(data, raw_dir)
    return analyse_run(data, samples, os.path.dirname(run_dir), run_dir, older_only=True)


def reanalyse(run_dir: str, args=None) -> int:
    run_dir = os.path.abspath(run_dir)
    path = os.path.join(run_dir, "report.json")
    data, errs = load_report(path)
    if data is None:
        error(f"cannot use {path}: " + "; ".join(errs))
        return 1
    samples = load_samples(os.path.join(run_dir, "samples.csv"))
    reanalyse_data(data, samples, run_dir)
    data["meta"]["reanalysed"] = datetime.now().isoformat(timespec="seconds")
    write_json(path, data)
    atomic_write(os.path.join(run_dir, "report.md"), MD.render(data))
    atomic_write(os.path.join(run_dir, "report.html"), HTML.render(data, samples))
    info(f"re-analysed {run_dir}")
    print(bold("Verdict: ") + (data["verdict"] or ""))
    for f in data["findings"]:
        if f["severity"] in ("throttling", "warning"):
            print(f"  {f['severity'].upper():<11} {f['component']}: {f['title']}")
    return 0
