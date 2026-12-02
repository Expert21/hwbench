"""Storage benchmark with fio. Writes only to a temp file in a registered scratch dir."""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from statistics import median

from .. import cleanup
from .. import hw as HW
from .. import stats
from .. import tools as T
from .common import mark_repeat, repeats


def parse_size(s: str) -> int:
    s = s.strip().upper().rstrip("B").rstrip("I")
    mult = {"K": 1 << 10, "M": 1 << 20, "G": 1 << 30, "T": 1 << 40}
    if s and s[-1] in mult:
        return int(float(s[:-1]) * mult[s[-1]])
    return int(s)


JOBS = [
    # suffix, rw, bs, iodepth, title
    ("seqwrite", "write", "1M", 16, "sequential write (1M, QD16)"),
    ("seqread", "read", "1M", 16, "sequential read (1M, QD16)"),
    ("randread", "randread", "4k", 32, "random read (4K, QD32)"),
    ("randwrite", "randwrite", "4k", 32, "random write (4K, QD32)"),
]


READ_RAMP_S = 2          # fio --ramp_time for the time-based read jobs
SPREAD_SKIP_S = 2        # per-second disk rates: leading samples left out of the spread (ramp-up)


def parse_fio(stdout: str, rw: str) -> dict | None:
    """fio --output-format=json -> {mbs, iops, lat_us, p99_us, run_s} for the job's read or write side."""
    try:
        job = json.loads(stdout[stdout.find("{"):])["jobs"][0]
    except (ValueError, KeyError, IndexError):
        return None
    side = job["write" if "write" in rw else "read"]
    lat = side.get("clat_ns", {}).get("mean") or side.get("lat_ns", {}).get("mean")
    p99 = side.get("clat_ns", {}).get("percentile", {}).get("99.000000")
    return {"mbs": side.get("bw_bytes", side.get("bw", 0) * 1024) / 1e6, "iops": side.get("iops", 0),
            "lat_us": lat / 1000 if lat else None, "p99_us": p99 / 1000 if p99 else None,
            "run_s": (job.get("job_runtime") or 0) / 1000}


def _disk_spread(ctx, ph, disk: str, writes: bool) -> None:
    """Spread of the drive's per-second throughput (from /proc/diskstats via the sampler) during the job.
    Writes are not flagged as unstable: a falling write rate is the drive's cache running out, which
    the throttle analysis reports on its own."""
    col = f"disk_{disk}_{'wmbs' if writes else 'rmbs'}"
    v = [r[col] for r in ctx.sampler.snapshot()
         if r.get("phase") == ph.name and isinstance(r.get(col), (int, float))][SPREAD_SKIP_S:]
    v = [x for x in v if x > 0.5] if writes else v   # the idle tail after end_fsync isn't the drive's speed
    if len(v) < 5:
        return
    ph.set_spread("throughput", "fio", stats.spread(v), flag_unstable=not writes,
                  source="drive's per-second rate (kernel diskstats)")


FILEFRAG_FLAGS = ("encoded", "inline", "unwritten", "shared", "delalloc")


def parse_filefrag(text: str) -> dict | None:
    """filefrag -v -> {extents, flags: {flag: extents}}; None if it couldn't map the file."""
    m = re.search(r":\s*(\d+) extents? found", text or "")
    if not m:
        return None
    flags: dict = {}
    for line in text.splitlines():
        if re.match(r"\s*\d+:\s+\d+\.\.", line):
            for f in line.rsplit(":", 1)[-1].replace(",", " ").split():
                if f in FILEFRAG_FLAGS:
                    flags[f] = flags.get(f, 0) + 1
    return {"extents": int(m.group(1)), "flags": flags}


def _extent_check(ctx, ph, testfile: str) -> None:
    """How the test file actually landed on disk. On btrfs with compression, compressed ("encoded")
    extents would mean fio measured the compressor, not the drive."""
    ff = T.avail(ctx.tools, "filefrag")
    if not ff:
        return
    r = ctx.exec([ff, "-v", testfile], timeout=120, raw_name=f"{ph.name}_filefrag")
    e = parse_filefrag(r.stdout)
    if e is None:
        ph.note("extent check: filefrag could not map the test file" + (f" ({r.describe_failure()})" if not r.ok else ""))
        return
    ph.extra["extents"] = e
    enc = e["flags"].get("encoded", 0)
    if enc:
        ph.note(f"extent check: {enc} of {e['extents']} extents of the test file are compressed (btrfs), so "
                "this measured compression as well as the drive")
        for r_ in ph.results:
            if r_["tool"] == "fio" and r_["metric"] == "throughput":
                r_["confidence"] = "low"
                r_["why"] = (r_.get("why", "") + "; " if r_.get("why") else "") + \
                    "data was stored compressed, so this measures compression, not the drive"


def _label(target: dict) -> str:
    disks = target.get("disks") or []
    return disks[0] if disks else (target.get("dev") or "disk")


def run_disk(ctx, targets: list[dict]) -> None:
    """Benchmark every planned drive. Each drive gets its own phases (disk_<dev>_<job>), so
    results for one drive can never overwrite another's."""
    plan = ctx.plan.get("disk", {})
    for target in targets:
        label = _label(target)
        if not target.get("path"):
            ctx.skipped_phase(f"disk_{label}", "disk", f"Storage {label}",
                              target.get("skip") or "no writable mount on this drive")
            continue
        _run_one(ctx, target, label, plan)


def _run_one(ctx, target: dict, label: str, plan: dict) -> None:
    fio = T.avail(ctx.tools, "fio")
    base = os.path.abspath(target["path"])
    size = parse_size(plan.get("file_size") or ctx.args.disk_size)
    free = shutil.disk_usage(base).free
    margin = 1 << 30
    if free < size * 1.2 + margin:
        # trim the planned size to what this drive can spare rather than skipping it
        trimmed = int((free - margin) / 1.2) & ~((1 << 20) - 1)
        if trimmed < (512 << 20):
            ctx.skipped_phase(f"disk_{label}", "disk", f"Storage {label}",
                              f"not enough free space in {base} ({free >> 20} MiB free)")
            return
        size = trimmed
    scratch = cleanup.make_dir(prefix=".hwbench-fio-", parent=base)
    testfile = os.path.join(scratch, "fio-testfile")
    engine = "libaio"
    model = target.get("model")
    stack = HW.storage_stack(base)
    io_size = parse_size(str(plan.get("randwrite_io_size") or ("1G" if ctx.args.quick else "4G")))
    seq_io = max(size, parse_size(str(plan.get("seqwrite_io_size") or size)))
    cap_secs = int(plan.get("write_cap_secs") or 300)
    for suffix, rw, bs, qd, what in JOBS:
        name = f"disk_{label}_{suffix}"
        title = f"Storage {label}{' (' + model + ')' if model else ''} {what}"
        writes = rw in ("write", "randwrite")
        secs = cap_secs if writes else int(plan.get("other_secs") or ctx.dur(10, 30))
        with ctx.phase(name, "disk", title) as ph:
            ph.extra["target"] = {**target, "path": base, "file_size": size, "stack": stack}
            ph.extra["job"] = suffix
            # writes stop after a fixed amount of data (wear), reads after a fixed time; the drive's
            # model is part of the settings because kernel names (nvme0n1 ...) can swap between boots
            ph.extra["settings"] = {"file_size": size, "fs": stack.get("fs"), "encrypted": stack.get("encrypted"),
                                    "model": model, **({"io_mode": "size", "io_bytes": seq_io if rw == "write" else io_size}
                                                       if writes else {"io_mode": "time", "secs": secs, "ramp_s": READ_RAMP_S})}
            n = 1 if writes else repeats(ctx)   # writes are never repeated (wear)
            runs = []
            for _ in range(n):
                r = None
                for attempt in (engine, "psync"):
                    cmd = [fio, f"--name={name}", f"--filename={testfile}", f"--rw={rw}", f"--bs={bs}",
                           f"--iodepth={qd if attempt != 'psync' else 1}", f"--ioengine={attempt}",
                           "--direct=1", f"--size={size}", f"--runtime={secs}",
                           "--group_reporting", "--output-format=json"]
                    if writes:
                        cmd += [f"--io_size={seq_io if rw == 'write' else io_size}",
                                "--end_fsync=1"]   # size-bound; --runtime is only a safety cap
                    else:
                        # the first seconds (queue fill, drive power state) are not measured
                        cmd += ["--time_based", f"--ramp_time={READ_RAMP_S}"]
                    r = ctx.exec(cmd, timeout=secs + 300, raw_name=f"{name}_fio")
                    if r.ok:
                        engine = attempt
                        break
                parsed = parse_fio(r.stdout, rw)
                if parsed is None:
                    ph.fail("fio", r.describe_failure() if not r.ok else "could not parse JSON output")
                    continue
                runs.append(parsed)
            if not runs:
                continue
            mark_repeat(ph, n)

            def med(k):
                v = [x[k] for x in runs if x.get(k) is not None]
                return median(v) if v else None
            rep = stats.spread([x["mbs"] for x in runs]) if n > 1 else None
            if rw in ("randread", "randwrite"):
                ph.add("IOPS", med("iops"), "IOPS", "fio")
            ph.add("throughput", med("mbs"), "MB/s", "fio", spread=rep)
            ph.add("mean latency", med("lat_us"), "µs", "fio", better="lower")
            ph.add("p99 latency", med("p99_us"), "µs", "fio", better="lower")
            if n == 1:   # spread from the drive's own per-second rate, read after the phase ends
                ph.post.append(lambda ph=ph, d=label, w=writes: _disk_spread(ctx, ph, d, w))
            run_s = runs[0]["run_s"]
            if writes and 0 < run_s < 3:
                ph.note(f"short measurement ({run_s:.1f} s): the write finished quickly, so this number is "
                        "noisier than a longer test; compare it with care")
            if engine == "psync":
                ph.note("libaio unavailable; ran with psync (QD1) - numbers are not comparable")
            if rw == "write":
                _extent_check(ctx, ph, testfile)
    # remove the multi-GB test file right away rather than waiting for exit
    try:
        os.remove(testfile)
    except OSError:
        pass
    if target.get("slc_cap"):
        _slc_test(ctx, target, label, scratch, fio, stack)


# ------------------------------------------------------------------ SLC cache exhaustion (opt-in)

class _WriteRate:
    """Bytes written to one whole disk per second, from /proc/diskstats (what the drive itself
    receives, below encryption / filesystem)."""

    def __init__(self, disk: str):
        self.disk = disk
        self.t0 = self.last_t = time.monotonic()
        self.start = self.last = self._sectors()
        self.rates: list[float] = []      # MB/s, one per poll
        self.written: list[int] = []      # cumulative bytes at each poll

    def _sectors(self) -> int:
        try:
            with open("/proc/diskstats") as f:
                for line in f:
                    p = line.split()
                    if p[2] == self.disk:
                        return int(p[9])   # sectors written (always 512 bytes)
        except (OSError, IndexError, ValueError):
            pass
        return self.last if hasattr(self, "last") else 0

    def tick(self) -> None:
        now, cur = time.monotonic(), self._sectors()
        dt = max(now - self.last_t, 1e-3)
        self.rates.append((cur - self.last) * 512 / dt / 1e6)
        self.written.append((cur - self.start) * 512)
        self.last, self.last_t = cur, now


class SlcDetector:
    """Watch the write rate: remember the best 5 s median; once the rate stays below half of it for
    `hold` seconds, the fast cache is used up. Pure logic, fed one sample per second (testable)."""

    def __init__(self, warmup: int = 3, window: int = 5, hold: int = 10, ratio: float = 0.5):
        self.warmup, self.window, self.hold, self.ratio = warmup, window, hold, ratio
        self.peak = 0.0
        self.below_since: int | None = None
        self.drop_index: int | None = None

    def feed(self, rates: list[float]) -> bool:
        i = len(rates) - 1
        if i < self.warmup + self.window:
            return False
        cur = median(rates[-self.window:])
        if self.below_since is None or cur >= self.ratio * self.peak:
            self.peak = max(self.peak, cur)
        if cur < self.ratio * self.peak:
            if self.below_since is None:
                self.below_since = i - self.window // 2   # a median flips at the window's middle sample
            if i - self.below_since >= self.hold:
                self.drop_index = self.below_since
                return True
        else:
            self.below_since = None
        return False


def _slc_test(ctx, target: dict, label: str, scratch: str, fio: str, stack: dict) -> None:
    disk = (target.get("disks") or [label])[0]
    model = target.get("model")
    base = os.path.abspath(target["path"])
    free = shutil.disk_usage(base).free
    cap = min(int(target["slc_cap"]), max(0, free - (2 << 30)))
    name = f"disk_{label}_slc"
    title = f"Storage {label}{' (' + model + ')' if model else ''} SLC cache test (opt-in)"
    if cap < (4 << 30):
        ctx.skipped_phase(name, "disk", title, f"not enough free space for a meaningful test ({free >> 30} GiB free)")
        return
    testfile = os.path.join(scratch, "fio-slc-testfile")
    with ctx.phase(name, "disk", title) as ph:
        ph.extra["target"] = {**target, "path": base, "stack": stack}
        ph.extra["job"] = "slc"
        ph.extra["settings"] = {"cap_bytes": cap, "model": model, "fs": stack.get("fs"),
                                "encrypted": stack.get("encrypted")}
        meter, det = _WriteRate(disk), SlcDetector()

        def poll() -> bool:
            meter.tick()
            return det.feed(meter.rates)
        cmd = [fio, f"--name={name}", f"--filename={testfile}", "--rw=write", "--bs=1M", "--iodepth=16",
               "--ioengine=libaio", "--direct=1", f"--size={cap}", "--group_reporting", "--output-format=json"]
        r, stopped = ctx.watch(cmd, timeout=cap / 100e6 + 120, poll=poll, raw_name=f"{name}_fio", tool="fio")
        meter.tick()
        try:
            os.remove(testfile)
        except OSError:
            pass
        total = meter.written[-1] if meter.written else 0
        rates = meter.rates
        res = {"cap_bytes": cap, "written_bytes": total, "stopped_after_drop": stopped,
               "rates_mbs": [round(x) for x in rates]}
        ph.extra["slc"] = res
        if not rates or total < (1 << 30):
            ph.fail("fio", r.describe_failure() if not r.ok else "almost nothing was written")
            return
        ph.add("GB written", total / 1e9, "GB", "fio", "info",
               why="total this test wrote to the drive (from the kernel's own counters)")
        if stopped and det.drop_index is not None:
            i = det.drop_index
            in_cache = median(rates[det.warmup:i]) if i > det.warmup else det.peak
            after = median(rates[i:]) if rates[i:] else None
            res.update({"cache_bytes": meter.written[i], "in_cache_mbs": in_cache, "after_mbs": after})
            ph.add("SLC cache size", meter.written[i] / 1e9, "GB", "fio", "info",
                   why="data written before the speed fell below half of its peak; dynamic SLC caches "
                       "shrink as the drive fills up, so this depends on free space")
            ph.add("write speed in cache", in_cache, "MB/s", "fio")
            ph.add("write speed after cache", after, "MB/s", "fio")
        else:
            ph.add("write speed (no drop seen)", median(rates[3:]) if len(rates) > 3 else median(rates), "MB/s", "fio")
            ph.note(f"no drop within {total / 1e9:.0f} GB (limit {cap / 1e9:.0f} GB): the cache is larger, "
                    "or this drive keeps its full speed")


# ------------------------------------------------------------------ reanalysis of stored runs

def reparse(ph: dict, raw_dir: str, specs: dict, add) -> None:
    """Fill in what older runs didn't record: the job name and the storage stack under the test path."""
    if ph.get("component") != "disk":
        return
    ex = ph.setdefault("extra", {})
    if "job" not in ex:
        ex["job"] = ph["name"].rsplit("_", 1)[-1]
    tgt = ex.get("target")
    if tgt and tgt.get("path") and "stack" not in tgt and os.path.isdir(tgt["path"]):
        tgt["stack"] = HW.storage_stack(tgt["path"])
