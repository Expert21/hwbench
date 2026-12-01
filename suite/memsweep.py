"""sysbench memory as a block-size sweep: where the CPU caches end and RAM begins.

How sysbench memory works (1.0.x): each event is one pass over a buffer of --memory-block-size bytes,
read or written 8 bytes at a time; MiB/s = passes x block size. With --memory-scope=local every
thread walks its own buffer, so the working set is threads x block size. Sweeping the block size
moves the working set from L1 through L2 and L3 into RAM.

What that can and can't show (measured on a Ryzen 9700X, kept here so the report says it honestly):
- Small blocks (< ~32 KiB) mostly measure sysbench's per-pass overhead, not L1.
- While the working set fits on-chip, the 8-byte scalar loop is the limit, not the cache: L1, L2 and
  L3 give the same number (a flat "in-cache" plateau). Telling those levels apart needs a vectorised
  kernel; sysbench can't.
- Past the caches the rate drops to what RAM can deliver. That gives read-only and write-only RAM
  bandwidth (STREAM only measures mixed read+write), and the drop's position = how much data the CPU
  can really keep on-chip.
- `global` scope (sysbench's default) makes every thread share one buffer; writes then fight over
  the same cache lines, so it's never used here.

Everything below is a pure function of (points, cache sizes) so --reanalyse can rebuild it.
"""

from __future__ import annotations

import math
import re
from statistics import median

KIB, MIB = 1 << 10, 1 << 20
MIN_BLOCK = 4 * KIB
OVERHEAD_BELOW = 32 * KIB   # per-pass overhead dominates under this block size
DRAM_FACTOR = 16            # working set >= 16x L3 to be sure nothing is served from cache
#                             (8x was measured still partly cached: AMD's L3 doesn't evict like LRU)


def cache_sizes(cpu: dict) -> dict:
    """Per-core L1d / L2 and total L3 in bytes, from lscpu strings like '384 KiB (8 instances)'."""
    out = {}
    for k in ("l1d", "l2", "l3"):
        s = cpu.get(f"cache_{k}") or ""
        m = re.match(r"\s*([\d.]+)\s*([KMGT])i?B(?:.*?(\d+)\s+instance)?", s)
        if not m:
            continue
        total = int(float(m.group(1)) * {"K": KIB, "M": MIB, "G": 1 << 30, "T": 1 << 40}[m.group(2)])
        inst = int(m.group(3) or 1)
        out[k] = total // inst if k != "l3" else total
        out[f"{k}_total"] = total
        out[f"{k}_instances"] = inst
    return out


def _pow2_up(n: int) -> int:
    return 1 << max(0, math.ceil(math.log2(max(n, 1))))


def grid(caches: dict, threads: int, quick: bool, ram_budget: int) -> dict:
    """Block sizes per thread count. Each sweep runs from 4 KiB until the total working set is
    DRAM_FACTOR x L3, doubling (x4 on a quick run). ram_budget caps threads x block."""
    l3 = caches.get("l3") or 32 * MIB
    step = 4 if quick else 2
    out = {}
    for t in sorted({1, max(1, threads)}):
        top = _pow2_up(DRAM_FACTOR * l3 // t)
        while top * t > ram_budget and top > MIN_BLOCK:
            top //= 2
        sizes, b = [], MIN_BLOCK
        while b < top:
            sizes.append(b)
            b *= step
        sizes.append(top)
        out[str(t)] = sizes
    return out


def human(n: float) -> str:
    for unit, div in (("G", 1 << 30), ("M", MIB), ("K", KIB)):
        if n >= div:
            v = n / div
            return f"{v:.0f}{unit}" if v == int(v) else f"{v:.1f}{unit}"
    return f"{n:.0f}B"


def _interp_cross(pts: list[tuple[int, float]], level: float) -> float | None:
    """First working-set size (log2-interpolated) where the curve falls below `level`."""
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if y0 >= level > y1:
            f = (y0 - level) / (y0 - y1)
            return 2 ** (math.log2(x0) + f * (math.log2(x1) - math.log2(x0)))
    return None


def analyse_curve(points: list[dict], threads: int, caches: dict) -> dict:
    """points: [{"block": bytes, "oper": "read"|"write", "gbs": float}] for one thread count.
    Returns plateau / DRAM levels per operation and where the read curve drops."""
    l3 = caches.get("l3") or 32 * MIB
    res: dict = {"threads": threads}
    for oper in ("read", "write"):
        rows = sorted((p["block"], p["gbs"]) for p in points if p["oper"] == oper and p.get("gbs"))
        if not rows:
            continue
        pts = [(b * threads, g) for b, g in rows]
        on_chip = [g for b, g in rows if b * threads <= l3 // 2 and b >= OVERHEAD_BELOW]
        dram = [g for ws, g in pts if ws >= DRAM_FACTOR * l3]
        r = {"points": [[ws, round(g, 2)] for ws, g in pts]}
        if on_chip:
            r["in_cache_gbs"] = round(median(on_chip), 2)
        if dram:
            r["dram_gbs"] = round(median(dram), 2)
        if on_chip and dram:
            r["ratio"] = round(r["in_cache_gbs"] / r["dram_gbs"], 2)
            if r["ratio"] >= 1.5:   # a real drop, not noise
                cross = _interp_cross(pts, (r["in_cache_gbs"] + r["dram_gbs"]) / 2)
                if cross:
                    r["cliff_bytes"] = int(cross)
        res[oper] = r
    return res


def cliff_explanation(cliff: int, caches: dict, threads: int = 0) -> str:
    """Which cache capacity the drop lines up with. One thread can only use its own core's L2 on top of
    the shared L3; all threads together can use every core's L2."""
    l3 = caches.get("l3")
    if not l3:
        return ""
    cands = [("L3", l3)]
    if caches.get("l2"):
        inst = caches.get("l2_instances") or (caches.get("l2_total", 0) // caches["l2"]) or 1
        cores_used = min(max(threads, 1), inst)
        l2 = caches["l2"] * cores_used
        cands.append(("L2 + L3" if cores_used > 1 else "its core's L2 + L3", l2 + l3))
    name, size = min(cands, key=lambda c: abs(math.log2(cliff / c[1])))
    if abs(math.log2(cliff / size)) > 1:
        return f"well away from the CPU's caches (L3 {mib(l3)})"
    why = (" - L3 holds what L2 evicts (a victim cache, as on AMD Zen), so data in L2 and L3 adds up"
           if name == "L2 + L3" else "")
    return f"close to {name} = {mib(size)}{why}"


def mib(n: float) -> str:
    return f"{n / MIB:.0f} MiB" if n >= MIB else f"{n / KIB:.0f} KiB"


def grid_step(sizes: list[int]) -> int:
    return round(sizes[1] / sizes[0]) if len(sizes) > 1 else 2


def settings_summary(g: dict) -> str:
    """Short, comparable description of a sweep grid for 'vs last run'."""
    return "; ".join(f"{t}T {human(sz[0])}..{human(sz[-1])} x{grid_step(sz)}" for t, sz in sorted(g.items(), key=lambda kv: int(kv[0])))
