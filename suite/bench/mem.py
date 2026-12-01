"""Memory benchmarks: sysbench memory block-size sweep (required), STREAM-style (optional, needs gcc)."""

from __future__ import annotations

import hashlib
import os

from .. import cleanup
from .. import memsweep as MS
from .. import tools as T
from ..util import run
from .common import num

SRC = os.path.join(os.path.dirname(os.path.dirname(__file__)), "vendor", "stream_lite.c")
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "sysbench-suite")


FLAGS = ["-O3", "-march=native", "-fopenmp"]


def _build_key(gcc: str) -> str:
    """Hash of everything that changes the binary: source, flags, compiler version and what
    -march=native resolves to on this CPU. A source edit, compiler update or CPU swap gets a new build."""
    h = hashlib.sha256()
    with open(SRC, "rb") as f:
        h.update(f.read())
    h.update(" ".join(FLAGS).encode())
    for probe in ([gcc, "-dumpfullversion"], [gcc, "-march=native", "-Q", "--help=target"]):
        r = run(probe, timeout=30)
        h.update(r.stdout.encode() if r.ok else b"?")
    return h.hexdigest()[:16]


def _trusted(path: str) -> bool:
    """Only run a cached binary we built: owned by us and not writable by anyone else."""
    try:
        st = os.stat(path)
    except OSError:
        return False
    return st.st_uid == os.getuid() and not st.st_mode & 0o022 and os.access(path, os.X_OK)


def _stream_binary(ctx, ph) -> str | None:
    """Compile the bundled kernel once per build key; the binary is kept in ~/.cache (an installed tool)."""
    gcc = T.avail(ctx.tools, "gcc")
    if not gcc:
        return None
    target = os.path.join(CACHE, f"stream_lite-{_build_key(gcc)}")
    if _trusted(target):
        return target
    if os.path.lexists(target):
        ph.note(f"ignored cached {os.path.basename(target)}: not owned by you or writable by others; rebuilt")
        os.remove(target)
    os.makedirs(CACHE, mode=0o700, exist_ok=True)
    # build next to the target (same filesystem) and rename atomically; register the
    # partial file so an interrupted build doesn't leave junk behind
    tmp_out = f"{target}.partial-{os.getpid()}"
    cleanup.register_path(tmp_out)
    r = run([gcc, *FLAGS, SRC, "-o", tmp_out], timeout=120)
    if not r.ok:
        ph.fail("STREAM-style", f"compile failed: {r.describe_failure()}")
        return None
    os.chmod(tmp_out, 0o700)
    os.replace(tmp_out, target)
    for old in os.listdir(CACHE):   # builds for an older source / compiler / CPU are never used again
        p = os.path.join(CACHE, old)
        if old.startswith("stream_lite-") and p != target and ".partial-" not in old:
            try:
                os.remove(p)
            except OSError:
                pass
    ph.extra["stream_build"] = {"key": os.path.basename(target), "flags": " ".join(FLAGS)}
    return target


def _sweep(ctx, ph, sb: str, plan: dict) -> None:
    """sysbench memory over a range of block sizes (see suite/memsweep.py for why and what it shows)."""
    caches = plan.get("caches") or MS.cache_sizes({})
    g = plan.get("sysbench_grid") or MS.grid(caches, os.cpu_count() or 1, ctx.args.quick, 1 << 30)
    secs = int(plan.get("sysbench_point_secs") or ctx.dur(1, 2))
    points: dict[str, list[dict]] = {}
    failed = 0
    for t, sizes in g.items():
        for block in sizes:
            for oper in ("read", "write"):
                r = ctx.exec([sb, "memory", f"--memory-block-size={block}", "--memory-total-size=100000G",
                              "--memory-scope=local", f"--memory-oper={oper}", "--memory-access-mode=seq",
                              f"--threads={t}", f"--time={secs}", "run"],
                             timeout=secs + 60, raw_name="mem_sysbench_sweep")
                mibs = num(r"\(([\d.]+) MiB/sec\)", r.stdout)
                if mibs is None:
                    failed += 1
                    if failed == 1:
                        ph.fail("sysbench", f"block {MS.human(block)}, {t} thread(s), {oper}: "
                                + (r.describe_failure() if not r.ok else "could not parse output"))
                    continue
                points.setdefault(t, []).append({"block": block, "oper": oper,
                                                 "gbs": round(mibs * 1.048576 / 1000, 3)})
    if failed > 1:
        ph.notes.append(f"sysbench: {failed} of the sweep points failed (first one shown above)")
    ph.extra["sysbench_sweep"] = {"points": points, "caches": caches, "secs": secs,
                                  "step": max(MS.grid_step(sz) for sz in g.values())}
    add_sweep_results(ph.add, ph.extra["sysbench_sweep"])


def add_sweep_results(add, sweep: dict) -> None:
    """Turn the sweep into result rows. Shared with --reanalyse (add = Phase.add or an equivalent)."""
    caches = sweep.get("caches") or {}
    if "step" not in sweep:   # older runs: recover the grid step from the 1-thread block sizes
        blocks = sorted({p["block"] for p in (sweep.get("points") or {}).get("1", [])})
        sweep["step"] = MS.grid_step(blocks)
    for t, pts in sorted((sweep.get("points") or {}).items(), key=lambda kv: int(kv[0])):
        a = MS.analyse_curve(pts, int(t), caches)
        sweep.setdefault("analysis", {})[t] = a
        who = "1 thread" if t == "1" else f"{t} threads"
        for oper in ("read", "write"):
            r = a.get(oper) or {}
            add(f"RAM {oper} ({who})", r.get("dram_gbs"), "GB/s", "sysbench", confidence="high",
                why=f"{oper}-only, working set >= {MS.DRAM_FACTOR}x L3, so every pass comes from RAM")
            add(f"in-cache {oper} ({who})", r.get("in_cache_gbs"), "GB/s", "sysbench", "info",
                confidence="low",
                why="data fits on-chip; sysbench's 8-byte loop is the limit here, not the cache, so this "
                    "is a CPU-loop figure - L1, L2 and L3 all give the same number")
        cliff = (a.get("read") or {}).get("cliff_bytes")
        if cliff:
            step = sweep.get("step") or 2
            add(f"cache-to-RAM drop point ({who})", cliff / MS.MIB, "MiB", "sysbench", "info",
                why="working-set size where read speed falls halfway from in-cache to RAM; "
                    + MS.cliff_explanation(cliff, caches, int(t))
                    + (f"; measured in x{step} steps, so only rough (quick run)" if step > 2 else ""))


def run_mem(ctx) -> None:
    sb = T.avail(ctx.tools, "sysbench")
    plan = ctx.plan.get("mem", {})
    with ctx.phase("mem", "mem", "Memory bandwidth") as ph:
        ph.extra["settings"] = {"stream_elements": plan.get("stream_elements"),
                                "sysbench_sweep": MS.settings_summary(plan.get("sysbench_grid") or {}),
                                "sysbench_point_secs": plan.get("sysbench_point_secs")}
        _sweep(ctx, ph, sb, plan)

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
