"""CPU benchmarks: sysbench (required), stress-ng sustained (required), 7-Zip / y-cruncher (optional)."""

from __future__ import annotations

import os
import re
import time

from .. import tools as T
from .common import num, strip_ansi, start_root_monitor, turbostat_args, parse_turbostat


def _threads() -> int:
    return os.cpu_count() or 1


def _p(ctx) -> dict:
    return ctx.plan.get("cpu", {})


def _sysbench_cpu(ctx, ph, threads: int, label: str) -> float | None:
    sb = T.avail(ctx.tools, "sysbench")
    secs = int(_p(ctx).get("sysbench_secs") or ctx.dur(10, 30))
    r = ctx.exec([sb, "cpu", "--cpu-max-prime=20000", f"--threads={threads}", f"--time={secs}", "run"],
                 timeout=secs + 60, raw_name=f"{ph.name}_sysbench")
    eps = num(r"events per second:\s*([\d.]+)", r.stdout)
    if eps is None:
        ph.fail("sysbench", r.describe_failure() if not r.ok else "could not parse output")
        return None
    ph.add(f"events/s ({label})", eps, "events/s", "sysbench")
    return eps


def _7zip(ctx, ph, single: bool) -> None:
    sz = T.avail(ctx.tools, "7zip")
    if not sz:
        return
    cmd = [sz, "b"] + (["-mmt1"] if single else [])
    r = ctx.exec(cmd, timeout=900, raw_name=f"{ph.name}_7zip")
    tot = None
    for line in r.stdout.splitlines():
        if line.startswith("Tot:"):
            nums = re.findall(r"\d+", line)
            if nums:
                tot = float(nums[-1])
    if tot is None:
        ph.fail("7zip", r.describe_failure() if not r.ok else "could not parse output")
    else:
        ph.add("total rating", tot, "MIPS", "7zip")


def _ycruncher(ctx, ph, single: bool) -> None:
    yc = T.avail(ctx.tools, "y-cruncher")
    if not yc:
        return
    if single:
        size, extra = _p(ctx).get("ycruncher_single", "25m"), ["-TD:1", "-PF:none"]
    else:
        size, extra = _p(ctx).get("ycruncher_multi") or ("100m" if ctx.args.quick else "1b"), []
    # runs in the scratch work dir, so its "Pi - <date>.txt" validation file is cleaned up
    r = ctx.exec([yc, "skip-warnings", "bench", size, *extra], timeout=3600,
                 raw_name=f"{ph.name}_ycruncher")
    out = strip_ansi(r.output)
    secs = num(r"Total Computation Time:\s*([\d.]+)\s*seconds", out) or \
        num(r"Wall Time:\s*([\d.]+)\s*seconds", out)
    if secs is None:
        ph.fail("y-cruncher", r.describe_failure() if not r.ok else "could not parse output")
        return
    ph.add(f"pi {size} time", secs, "s", "y-cruncher", better="lower")
    eff = num(r"Multi-core Efficiency:\s*([\d.]+)\s*%", out)
    if eff is not None and not single:
        ph.add("multi-core efficiency", eff, "%", "y-cruncher", better="info")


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
            first = next((l.strip() for l in open(path) if l.strip()), "no output")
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
                rate = num(r"bogo-ops-per-second-real-time:\s*([\d.]+)", open(yaml).read())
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
            ph.add("bogo-ops/s (average)", sum(full) / len(full), "ops/s", "stress-ng")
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
            rate = num(r"bogo-ops-per-second-real-time:\s*([\d.]+)", open(yaml).read())
        except OSError:
            pass
        if rate is None:
            ph.fail("stress-ng", r.describe_failure() if not r.ok else "could not parse metrics")
        else:
            ph.add("bogo-ops/s (all methods)", rate, "ops/s", "stress-ng")
        if not r.ok and rate is not None:
            ph.note(f"stress-ng exited non-zero ({r.describe_failure()})")
