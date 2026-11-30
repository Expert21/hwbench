"""Storage benchmark with fio. Writes only to a temp file in a registered scratch dir."""

from __future__ import annotations

import json
import os
import shutil

from .. import cleanup
from .. import hw as HW
from .. import tools as T


def _parse_size(s: str) -> int:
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
    size = _parse_size(plan.get("file_size") or ctx.args.disk_size)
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
    for suffix, rw, bs, qd, what in JOBS:
        name = f"disk_{label}_{suffix}"
        title = f"Storage {label}{' (' + model + ')' if model else ''} {what}"
        secs = int(plan.get("seqwrite_secs") or ctx.dur(15, 60)) if rw == "write" else \
            int(plan.get("other_secs") or ctx.dur(10, 30))
        with ctx.phase(name, "disk", title) as ph:
            ph.extra["target"] = {**target, "path": base, "file_size": size, "stack": stack}
            ph.extra["job"] = suffix
            ph.extra["settings"] = {"file_size": size, "secs": secs, "fs": stack.get("fs"),
                                    "encrypted": stack.get("encrypted")}
            r = None
            for attempt in (engine, "psync"):
                cmd = [fio, f"--name={name}", f"--filename={testfile}", f"--rw={rw}", f"--bs={bs}",
                       f"--iodepth={qd if attempt != 'psync' else 1}", f"--ioengine={attempt}",
                       "--direct=1", f"--size={size}", f"--runtime={secs}", "--time_based",
                       "--group_reporting", "--output-format=json"]
                if rw in ("write", "randwrite"):
                    cmd.append("--end_fsync=1")
                r = ctx.exec(cmd, timeout=secs + 300, raw_name=f"{name}_fio")
                if r.ok:
                    engine = attempt
                    break
            try:
                start = r.stdout.find("{")
                job = json.loads(r.stdout[start:])["jobs"][0]
            except (ValueError, KeyError, IndexError):
                ph.fail("fio", r.describe_failure() if not r.ok else "could not parse JSON output")
                continue
            side = job["write" if "write" in rw else "read"]
            mbs = side.get("bw_bytes", side.get("bw", 0) * 1024) / 1e6
            if rw in ("write", "read"):
                ph.add("throughput", mbs, "MB/s", "fio")
            else:
                ph.add("IOPS", side.get("iops", 0), "IOPS", "fio")
                ph.add("throughput", mbs, "MB/s", "fio")
            lat = side.get("clat_ns", {}).get("mean") or side.get("lat_ns", {}).get("mean")
            if lat:
                ph.add("mean latency", lat / 1000, "µs", "fio", better="lower")
            pct = side.get("clat_ns", {}).get("percentile", {})
            p99 = pct.get("99.000000")
            if p99:
                ph.add("p99 latency", p99 / 1000, "µs", "fio", better="lower")
            if engine == "psync":
                ph.note("libaio unavailable; ran with psync (QD1) - numbers are not comparable")
    # remove the multi-GB test file right away rather than waiting for exit
    try:
        os.remove(testfile)
    except OSError:
        pass
