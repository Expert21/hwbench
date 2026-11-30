"""Memory benchmarks: sysbench memory (required), STREAM-style (optional, needs gcc)."""

from __future__ import annotations

import hashlib
import os

from .. import cleanup
from .. import tools as T
from ..util import run
from .common import num

SRC = os.path.join(os.path.dirname(os.path.dirname(__file__)), "vendor", "stream_lite.c")
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "sysbench-suite")


def _stream_binary(ctx, ph) -> str | None:
    """Compile the bundled kernel once; the binary is kept in ~/.cache (an installed tool)."""
    gcc = T.avail(ctx.tools, "gcc")
    if not gcc:
        return None
    digest = hashlib.sha256(open(SRC, "rb").read()).hexdigest()[:12]
    target = os.path.join(CACHE, f"stream_lite-{digest}")
    if os.access(target, os.X_OK):
        return target
    os.makedirs(CACHE, exist_ok=True)
    # build next to the target (same filesystem) and rename atomically; register the
    # partial file so an interrupted build doesn't leave junk behind
    tmp_out = f"{target}.partial-{os.getpid()}"
    cleanup.register_path(tmp_out)
    r = run([gcc, "-O3", "-march=native", "-fopenmp", SRC, "-o", tmp_out], timeout=120)
    if not r.ok:
        ph.fail("STREAM-style", f"compile failed: {r.describe_failure()}")
        return None
    os.replace(tmp_out, target)
    return target


def run_mem(ctx) -> None:
    sb = T.avail(ctx.tools, "sysbench")
    n = os.cpu_count() or 1
    plan = ctx.plan.get("mem", {})
    secs = int(plan.get("sysbench_secs") or ctx.dur(8, 20))
    low = ("sysbench's memory test repeatedly walks one small per-thread buffer, so it mostly "
           "measures CPU cache, not RAM - see Cross-checks")
    with ctx.phase("mem", "mem", "Memory bandwidth") as ph:
        ph.extra["settings"] = {"stream_elements": plan.get("stream_elements"), "sysbench_secs": secs}
        for oper in ("read", "write"):
            r = ctx.exec([sb, "memory", "--memory-block-size=1M", "--memory-total-size=100000G",
                          f"--memory-oper={oper}", "--memory-access-mode=seq", f"--threads={n}",
                          f"--time={secs}", "run"], timeout=secs + 60, raw_name="mem_sysbench")
            mibs = num(r"\(([\d.]+) MiB/sec\)", r.stdout)
            if mibs is None:
                ph.fail("sysbench", r.describe_failure() if not r.ok else "could not parse output")
            else:
                ph.add(f"{oper} bandwidth", mibs * 1.048576 / 1000, "GB/s", "sysbench",
                       confidence="low", why=low)
        # latency-ish: single thread random 4K access
        r = ctx.exec([sb, "memory", "--memory-block-size=4K", "--memory-total-size=100000G",
                      "--memory-oper=read", "--memory-access-mode=rnd", "--threads=1",
                      f"--time={max(5, secs // 2)}", "run"], timeout=secs + 60, raw_name="mem_sysbench")
        mibs = num(r"\(([\d.]+) MiB/sec\)", r.stdout)
        if mibs is not None:
            ph.add("random 4K read (1 thread)", mibs * 1.048576 / 1000, "GB/s", "sysbench",
                   confidence="low", why=low)

        binary = _stream_binary(ctx, ph)
        if binary:
            # arrays must dwarf the caches; 3 arrays x N doubles, keep under 1/3 of free RAM
            avail = 0
            try:
                for line in open("/proc/meminfo"):
                    if line.startswith("MemAvailable"):
                        avail = int(line.split()[1]) * 1024
            except OSError:
                pass
            elems = int(plan.get("stream_elements") or (80_000_000 if not ctx.args.quick else 40_000_000))
            while elems > 4_000_000 and elems * 8 * 3 > avail / 3:   # free RAM may have shrunk since planning
                elems //= 2
            reps = int(plan.get("stream_reps") or (10 if not ctx.args.quick else 5))
            r = ctx.exec([binary, str(elems), str(reps)], timeout=900, tool="gcc",
                         env={"OMP_PROC_BIND": "spread", "OMP_PLACES": "cores"},
                         raw_name="mem_stream")
            got = False
            for k in ("Copy", "Scale", "Add", "Triad"):
                v = num(rf"{k}:\s*([\d.]+)", r.stdout)
                if v is not None:
                    ph.add(f"{k}", v / 1000, "GB/s", "STREAM-style", confidence="high",
                           why=f"streams {elems * 8 / 2**20:.0f} MiB arrays, far larger than the CPU caches")
                    got = True
            if not got:
                ph.fail("STREAM-style", r.describe_failure() if not r.ok else "could not parse output")
            else:
                ph.extra["stream_elements"] = elems
