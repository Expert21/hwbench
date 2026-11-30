"""Run plan: picks every tool's options from the detected hardware, once, before benchmarking.

The plan is pure data (saved to report.json and shown in the reports) so the user can see which
options were chosen and why. Full runs pick the most thorough options the hardware supports;
--quick picks short, small variants. Nothing here asks the user anything.
"""

from __future__ import annotations

import os
import re

from . import hw as HW
from . import tools as T

GIB = 1 << 30


def _size_bytes(s: str | None) -> int | None:
    """'32 MiB (1 instance)' -> bytes."""
    m = re.match(r"\s*([\d.]+)\s*([KMGT])i?B", s or "")
    if not m:
        return None
    return int(float(m.group(1)) * {"K": 1 << 10, "M": 1 << 20, "G": 1 << 30, "T": 1 << 40}[m.group(2)])


def _mem_available() -> int:
    try:
        for line in open("/proc/meminfo"):
            if line.startswith("MemAvailable"):
                return int(line.split()[1]) * 1024
    except OSError:
        pass
    return 0


def _why(d: dict, key: str, value, reason: str) -> None:
    d[key] = value
    d.setdefault("why", {})[key] = reason


def cpu_plan(specs: dict, quick: bool) -> dict:
    c = specs.get("cpu", {})
    threads = os.cpu_count() or 1
    cores = c.get("cores") or threads
    avail = _mem_available()
    p: dict = {}
    _why(p, "threads", threads, "all logical CPUs")
    _why(p, "cores", cores, "physical cores (lscpu); used for per-core scaling efficiency")
    _why(p, "sysbench_secs", 10 if quick else 30, "quick" if quick else "full run")
    # y-cruncher needs roughly 4.7 bytes / digit for pi
    sizes = [("100m", 100e6), ("1b", 1e9), ("2.5b", 2.5e9), ("5b", 5e9)]
    if quick:
        yc = "100m"
        why = "quick run"
    else:
        fit = [s for s, digits in sizes if digits * 4.7 <= avail * 0.45]
        yc = fit[-1] if fit else "100m"
        why = f"largest size whose ~4.7 B/digit fits in 45% of {avail / GIB:.1f} GiB available RAM"
    _why(p, "ycruncher_multi", yc, why)
    _why(p, "ycruncher_single", "25m", "single-thread size, a few seconds")
    _why(p, "stress_secs", 60 if quick else 300, "long enough to heat-soak the cooler" if not quick else "quick")
    _why(p, "stress_methods", ["matrixprod"] if quick else ["matrixprod", "all"],
         "matrixprod is a steady FPU/cache heat load; 'all' then cycles every CPU stressor (full run)")
    _why(p, "stress_all_secs", 60, "second pass with every stressor method")
    return p


def mem_plan(specs: dict, quick: bool) -> dict:
    c, m = specs.get("cpu", {}), specs.get("memory", {})
    avail = _mem_available()
    l3 = _size_bytes(c.get("cache_l3")) or 32 << 20
    # each STREAM array >= 8x L3 (total over 3 arrays = 24x) so the caches can't hold it
    need = max(8 * l3 // 8, 40_000_000 if quick else 80_000_000)   # elements (8 bytes each)
    cap = int(avail / 3 / 3 / 8)                                    # 3 arrays in <= 1/3 of free RAM
    elems = max(4_000_000, min(need * (1 if quick else 2), cap))
    p: dict = {}
    _why(p, "stream_elements", elems,
         f"{elems * 8 / 2**20:.0f} MiB per array = {elems * 8 / l3:.0f}x the {l3 >> 20} MiB L3, "
         f"limited to 1/3 of available RAM")
    _why(p, "stream_reps", 5 if quick else 20, "best-of-N repetitions")
    _why(p, "sysbench_secs", 8 if quick else 20, "kept as a cross-check against STREAM")
    if m.get("theoretical_gbs"):
        _why(p, "theoretical_gbs", m["theoretical_gbs"],
             f"{m['configured_mts']:.0f} MT/s x 8 bytes x {m['channels']} channels")
    return p


def disk_plan(args, quick: bool, ram: int) -> dict:
    explicit = getattr(args, "disk_path_given", False)
    mounts = HW.writable_mounts_per_disk(prefer=[args.disk_path])
    targets = []
    if explicit or quick:
        info = HW.block_device_for_path(args.disk_path)
        targets.append({"path": os.path.abspath(args.disk_path), "dev": info.get("dev"),
                        "disks": info.get("disks", []),
                        "why": "--disk-path given" if explicit else "quick run tests one drive"})
    else:
        for disk, m in sorted(mounts.items()):
            if m.get("path"):
                targets.append({"path": m["path"], "dev": m.get("dev"), "disks": m.get("disks") or [disk],
                                "why": f"writable {m.get('fs')} mount with {m['free'] / GIB:.0f} GiB free"})
            else:
                targets.append({"path": None, "disks": [disk], "skip": m.get("reason")})
    if args.disk_size_given:
        size_why = "--disk-size given"
        size = args.disk_size
    elif quick:
        size, size_why = "1G", "quick run"
    else:
        gib = int(max(2, min(16, 2 * ram / GIB)))
        size, size_why = f"{gib}G", "2x RAM (max 16 GiB) so the OS page cache and the drive's SLC " \
                                    "cache can't hide the real write speed; trimmed to free space per drive"
    p = {"targets": targets}
    _why(p, "file_size", size, size_why)
    _why(p, "seqwrite_secs", 30 if quick else 90, "long sequential write exposes SLC-cache exhaustion")
    _why(p, "other_secs", 10 if quick else 30, "read / random phases")
    return p


def gpu_plan(hw, specs: dict, tools, quick: bool) -> dict:
    g = hw.primary_gpu
    feats = ((specs.get("gpu", {}).get("vulkan") or {}).get("primary_features")) or {}
    res = HW.native_resolution(g)
    p: dict = {}
    if res:
        _why(p, "resolution", list(res), "native mode of the largest monitor on the benchmarked GPU")
    else:
        _why(p, "resolution", [1920, 1080], "no connected monitor found on this GPU; 1080p default")
    w, h = p["resolution"]
    if quick:
        _why(p, "vkmark_size", [1280, 720], "quick run")
    else:
        _why(p, "vkmark_size", [w, h], "same as the monitor")

    modes = [("vulkan", ["-vk"], "Vulkan rasterisation")]
    if not quick:
        modes.append(("vulkan-compute", ["-vk", "-raster", "1"], "Vulkan compute-shader rasteriser"))
        if feats.get("mesh_shader"):
            modes.append(("vulkan-mesh", ["-vk", "-meshlet", "1"], "VK_EXT_mesh_shader supported"))
        if feats.get("ray_query") or feats.get("ray_tracing_pipeline"):
            modes.append(("vulkan-rt", ["-vk", "-raytracing", "1"], "hardware ray tracing supported"))
        modes.append(("opengl", ["-gl"], "OpenGL path, for comparison with Vulkan"))
    p["gravitymark_modes"] = [{"name": n, "args": a, "why": why} for n, a, why in modes]
    p.setdefault("why", {})["gravitymark_modes"] = (
        "every renderer this GPU supports (from vulkaninfo)" if not quick else "quick run: Vulkan only")

    _why(p, "sustained_secs", 60 if quick else 300, "heat-soak length")
    _why(p, "clpeak_tests", ["fp32", "fp16", "bandwidth"] +
         ([] if quick else ["fp64", "mixed", "int8", "matrix", "transfer"]),
         "full run adds double/mixed precision, int8 dot product, matrix cores and PCIe transfer; "
         "runs on the benchmarked GPU only, through every API clpeak supports (Vulkan, OpenCL)")
    return p


def build(hw, specs: dict, tools, args) -> dict:
    quick = bool(args.quick)
    comps = args.components
    ram = specs.get("memory", {}).get("total_bytes") or 8 * GIB
    plan: dict = {"mode": "quick" if quick else "full"}
    if "cpu" in comps:
        plan["cpu"] = cpu_plan(specs, quick)
    if "mem" in comps:
        plan["mem"] = mem_plan(specs, quick)
    if "disk" in comps:
        plan["disk"] = disk_plan(args, quick, ram)
    if "gpu" in comps and hw.gpus:
        plan["gpu"] = gpu_plan(hw, specs, tools, quick)
    return plan


def summary_rows(plan: dict) -> list[tuple[str, str, str]]:
    """(component, option, 'value - why') rows for the reports."""
    rows = []
    for comp in ("cpu", "mem", "disk", "gpu"):
        p = plan.get(comp)
        if not p:
            continue
        why = p.get("why", {})
        for k, v in p.items():
            if k in ("why",):
                continue
            if k == "targets":
                for t in v:
                    val = t["path"] or "skipped"
                    rows.append((comp, f"drive {'/'.join(t.get('disks') or [])}", f"{val} - {t.get('why') or t.get('skip')}"))
                continue
            if k == "gravitymark_modes":
                v = ", ".join(m["name"] for m in v)
            elif isinstance(v, list):
                v = "x".join(map(str, v)) if all(isinstance(x, int) for x in v) else ", ".join(map(str, v))
            rows.append((comp, k, f"{v}" + (f" - {why[k]}" if k in why else "")))
    return rows
