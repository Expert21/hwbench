"""CPU benchmarks: sysbench (required), stress-ng sustained (required), 7-Zip / y-cruncher (optional)."""

from __future__ import annotations

import os
import re
import time
from statistics import median

from .. import tools as T
from .. import stats
from .common import (num, strip_ansi, start_root_monitor, turbostat_args, parse_turbostat, repeats,
                     mark_repeat, run_repeated)

INTERVAL = re.compile(r"^\[\s*\d+s\s*\].*?\beps:\s*([\d.]+)", re.M)


# ------------------------------------------------------------------ parsers (pure: text in, values out)

def parse_sysbench_cpu(text: str) -> dict:
    """sysbench cpu output -> {"eps": events/s or None, "per_sec": [eps of each second after the first]}.
    Second 1 is warm-up (thread start, clock ramp), so it is left out of per_sec."""
    return {"eps": num(r"events per second:\s*([\d.]+)", text or ""),
            "per_sec": [float(x) for x in INTERVAL.findall(text or "")[1:]]}


def parse_7zip(text: str) -> float | None:
    """7-Zip `b` output -> the total rating (MIPS) from its last "Tot:" line."""
    tot = None
    for line in (text or "").splitlines():
        if line.startswith("Tot:"):
            nums = re.findall(r"\d+", line)
            if nums:
                tot = float(nums[-1])
    return tot


def parse_ycruncher(text: str) -> dict:
    """y-cruncher bench output -> {"secs", "eff" (multi-core efficiency %), "size"}; missing values are None."""
    out = strip_ansi(text or "")
    size = re.search(r"bench (\S+)", out)
    return {"secs": num(r"Total Computation Time:\s*([\d.]+)\s*seconds", out)
            or num(r"Wall Time:\s*([\d.]+)\s*seconds", out),
            "eff": num(r"Multi-core Efficiency:\s*([\d.]+)\s*%", out),
            "size": size.group(1) if size else None}


def parse_stress_ng_yaml(text: str) -> float | None:
    """stress-ng --yaml metrics -> bogo-ops per second (real time)."""
    return num(r"bogo-ops-per-second-real-time:\s*([\d.]+)", text or "")


def _threads() -> int:
    return os.cpu_count() or 1


def _p(ctx) -> dict:
    return ctx.plan.get("cpu", {})


def _sysbench_cpu(ctx, ph, threads: int, label: str) -> float | None:
    sb = T.avail(ctx.tools, "sysbench")
    secs = int(_p(ctx).get("sysbench_secs") or ctx.dur(10, 30))
    n = repeats(ctx)
    per_sec: list[float] = []

    def once(i):
        r = ctx.exec([sb, "cpu", "--cpu-max-prime=20000", f"--threads={threads}", f"--time={secs}",
                      "--report-interval=1", "run"], timeout=secs + 60, raw_name=f"{ph.name}_sysbench")
        parsed = parse_sysbench_cpu(r.stdout)
        if parsed["eps"] is None:
            ph.fail("sysbench", r.describe_failure() if not r.ok else "could not parse output")
        else:
            per_sec.extend(parsed["per_sec"])
        return parsed["eps"]

    eps, vals = run_repeated(n, once)
    if eps is None:
        return None
    mark_repeat(ph, n)
    ph.add(f"events/s ({label})", eps, "events/s", "sysbench",
           spread=stats.spread(vals) if n > 1 else stats.spread(per_sec))
    return eps


def _7zip(ctx, ph, single: bool) -> None:
    sz = T.avail(ctx.tools, "7zip")
    if not sz:
        return
    cmd = [sz, "b"] + (["-mmt1"] if single else [])
    n = repeats(ctx)

    def once(i):
        r = ctx.exec(cmd, timeout=900, raw_name=f"{ph.name}_7zip")
        tot = parse_7zip(r.stdout)
        if tot is None:
            ph.fail("7zip", r.describe_failure() if not r.ok else "could not parse output")
        return tot

    tot, vals = run_repeated(n, once)
    if tot is not None:
        mark_repeat(ph, n)
        ph.add("total rating", tot, "MIPS", "7zip", spread=stats.spread(vals) if n > 1 else None)


def _ycruncher(ctx, ph, single: bool) -> None:
    yc = T.avail(ctx.tools, "y-cruncher")
    if not yc:
        return
    if single:
        size, extra = _p(ctx).get("ycruncher_single", "25m"), ["-TD:1", "-PF:none"]
    else:
        size, extra = _p(ctx).get("ycruncher_multi") or ("100m" if ctx.args.quick else "1b"), []
    n = repeats(ctx)
    effs: list[float] = []

    def once(i):
        # runs in the scratch work dir, so its "Pi - <date>.txt" validation file is cleaned up
        r = ctx.exec([yc, "skip-warnings", "bench", size, *extra], timeout=3600,
                     raw_name=f"{ph.name}_ycruncher")
        y = parse_ycruncher(r.output)
        if y["secs"] is None:
            ph.fail("y-cruncher", r.describe_failure() if not r.ok else "could not parse output")
            return None
        if y["eff"] is not None:
            effs.append(y["eff"])
        return y["secs"]

    secs, vals = run_repeated(n, once)
    if secs is None:
        return
    mark_repeat(ph, n)
    ph.add(f"pi {size} time", secs, "s", "y-cruncher", better="lower", spread=stats.spread(vals) if n > 1 else None)
    if effs and not single:
        ph.add("multi-core efficiency", median(effs), "%", "y-cruncher", better="info")


def run_single(ctx) -> float | None:
    with ctx.phase("cpu_single", "cpu", "CPU single-thread") as ph:
        eps = _sysbench_cpu(ctx, ph, 1, "1 thread")
        _7zip(ctx, ph, single=True)
        _ycruncher(ctx, ph, single=True)
        return eps


def run_multi(ctx, single_eps: float | None) -> None:
    n = _threads()
    with ctx.phase("cpu_multi", "cpu", f"CPU multi-thread ({n} threads)") as ph:
        mon = start_root_monitor(ctx, "turbostat", turbostat_args(), "cpu_multi_turbostat")
        eps = _sysbench_cpu(ctx, ph, n, f"{n} threads")
        cores = _p(ctx).get("cores") or n
        if eps and single_eps:
            x = eps / single_eps
            ph.add("scaling vs 1 thread", x, "x", "sysbench")
            # per *physical core*: SMT threads share a core, so 8 cores -> ~8x is 100%
            ph.add("scaling efficiency per core", 100 * x / cores, "%", "sysbench", better="info",
                   why=f"{x:.2f}x over {cores} physical cores")
            if n > cores:
                ph.add("SMT uplift", 100 * (x / cores - 1), "%", "sysbench", better="info",
                       why=f"extra throughput from {n - cores} SMT threads beyond one thread per core")
        _7zip(ctx, ph, single=False)
        _ycruncher(ctx, ph, single=False)
        if mon:
            _turbostat_results(ctx, ph, "cpu_multi_turbostat")


def _turbostat_results(ctx, ph, raw: str) -> None:
    # the monitor is still running; stats are read after the phase stops it
    ph.extra["turbostat_raw"] = os.path.join(ctx.raw_dir, f"{raw}.txt")
    ph.post.append(lambda: finalize_turbostat(ph))


def finalize_turbostat(ph) -> None:
    path = ph.extra.get("turbostat_raw")
    if not path:
        return
    rows = parse_turbostat(path)
    w = [r["PkgWatt"] for r in rows if "PkgWatt" in r]
    if w:
        ph.extra["pkg_watts"] = w
        ph.add("package power avg", sum(w) / len(w), "W", "turbostat", better="info")
        ph.add("package power max", max(w), "W", "turbostat", better="info")
    busy = [r["Bzy_MHz"] for r in rows if "Bzy_MHz" in r and r.get("Busy%", 100) > 50]
    if busy:
        ph.add("busy clock avg", sum(busy) / len(busy), "MHz", "turbostat", better="info")
    if not rows:
        try:
            with open(path) as f:
                first = next((l.strip() for l in f if l.strip()), "no output")
        except OSError:
            first = "no output file"
        ph.fail("turbostat", f"no samples ({first[:120]})")


def run_sustained(ctx) -> None:
    sng = T.avail(ctx.tools, "stress-ng")
    n = _threads()
    total = _p(ctx).get("stress_secs") or ctx.dur(60, 300)
    chunk = 10
    with ctx.phase("cpu_sustained", "cpu", f"CPU sustained load ({int(total)} s, stress-ng)") as ph:
        mon = start_root_monitor(ctx, "turbostat", turbostat_args(), "cpu_sustained_turbostat")
        rates = []
        yaml = os.path.join(ctx.work_dir, "stress-ng.yaml")
        deadline = time.monotonic() + total
        while time.monotonic() < deadline - 1:
            secs = max(2, min(chunk, int(deadline - time.monotonic())))
            if os.path.exists(yaml):
                os.remove(yaml)
            r = ctx.exec([sng, "--cpu", str(n), "--cpu-method", "matrixprod", "--timeout", f"{secs}s",
                          "--metrics-brief", "--yaml", yaml], timeout=secs + 30,
                         raw_name="cpu_sustained_stress-ng")
            rate = None
            try:
                with open(yaml) as f:
                    rate = parse_stress_ng_yaml(f.read())
            except OSError:
                pass
            if rate is None:
                ph.fail("stress-ng", r.describe_failure() if not r.ok else "could not parse metrics")
                break
            rates.append({"t": ctx.sampler.now(), "rate": rate, "secs": secs})
        if rates:
            ph.extra["chunks"] = rates
            full = [x["rate"] for x in rates if x["secs"] >= chunk * 0.8] or [x["rate"] for x in rates]
            ph.add("bogo-ops/s (first 10 s)", full[0], "ops/s", "stress-ng")
            ph.add("bogo-ops/s (last 10 s)", full[-1], "ops/s", "stress-ng")
            ph.add("bogo-ops/s (average)", sum(full) / len(full), "ops/s", "stress-ng",
                   spread=stats.spread(full), flag_unstable=False)
            if full[0]:
                ph.add("throughput change", 100 * (full[-1] - full[0]) / full[0], "%", "stress-ng",
                       better="info")
        if mon:
            _turbostat_results(ctx, ph, "cpu_sustained_turbostat")
    if "all" in (_p(ctx).get("stress_methods") or []):
        _stress_all(ctx, sng, n, int(_p(ctx).get("stress_all_secs") or 60))


def _stress_all(ctx, sng, n: int, secs: int) -> None:
    """Second pass cycling every CPU stressor method (integer, FP, bit ops, crypto ...)."""
    with ctx.phase("cpu_stress_all", "cpu", f"CPU every-method stress ({secs} s, stress-ng)") as ph:
        yaml = os.path.join(ctx.work_dir, "stress-ng-all.yaml")
        r = ctx.exec([sng, "--cpu", str(n), "--cpu-method", "all", "--timeout", f"{secs}s",
                      "--metrics-brief", "--yaml", yaml], timeout=secs + 60, raw_name="cpu_stress_all_stress-ng")
        rate = None
        try:
            with open(yaml) as f:
                rate = parse_stress_ng_yaml(f.read())
        except OSError:
            pass
        if rate is None:
            ph.fail("stress-ng", r.describe_failure() if not r.ok else "could not parse metrics")
        else:
            ph.add("bogo-ops/s (all methods)", rate, "ops/s", "stress-ng")
        if not r.ok and rate is not None:
            ph.note(f"stress-ng exited non-zero ({r.describe_failure()})")


# ------------------------------------------------------------------ reanalysis of stored runs

def reparse(ph: dict, raw_dir: str, specs: dict, add) -> None:
    """Re-read a stored cpu phase's raw output with the current parsers (runs made by older versions)."""
    cores = (specs.get("cpu") or {}).get("cores")
    threads = (specs.get("cpu") or {}).get("threads")
    p = os.path.join(raw_dir, f"{ph['name']}_ycruncher.txt")
    if ph["name"] in ("cpu_single", "cpu_multi") and os.path.exists(p):
        with open(p, errors="replace") as f:
            y = parse_ycruncher(f.read())
        if y["secs"]:
            ph["notes"] = [n for n in ph["notes"] if not n.startswith("y-cruncher failed")]
            add(ph, f"pi {y['size'] or '?'} time", y["secs"], "s", "y-cruncher", "lower")
            if ph["name"] == "cpu_multi" and y["eff"]:
                add(ph, "multi-core efficiency", y["eff"], "%", "y-cruncher", "info")
            if ph["status"] == "partial" and not any("failed" in n for n in ph["notes"]):
                ph["status"] = "ok"
    if ph["name"] == "cpu_multi" and cores:
        x = next((r["value"] for r in ph["results"] if r["metric"] == "scaling vs 1 thread"), None)
        ph["results"] = [r for r in ph["results"] if r["metric"] != "scaling efficiency"]
        if x:
            add(ph, "scaling efficiency per core", 100 * x / cores, "%", "sysbench", "info")
            if threads and threads > cores:
                add(ph, "SMT uplift", 100 * (x / cores - 1), "%", "sysbench", "info")
