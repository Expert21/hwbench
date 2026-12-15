"""Run plan: picks every tool's options from the detected hardware, once, before benchmarking.

The plan is pure data (saved to report.json and shown in the reports) so the user can see which
options were chosen and why. Full runs pick the most thorough options the hardware supports;
--quick picks short, small variants. Nothing here asks the user anything.
"""

from __future__ import annotations

import glob
import json
import os
import re

from . import hw as HW
from . import memsweep as MS
from . import tools as T
from .util import slurp

GIB = 1 << 30


def _size_bytes(s: str | None) -> int | None:
    """'32 MiB (1 instance)' -> bytes."""
    m = re.match(r"\s*([\d.]+)\s*([KMGT])i?B", s or "")
    if not m:
        return None
    return int(float(m.group(1)) * {"K": 1 << 10, "M": 1 << 20, "G": 1 << 30, "T": 1 << 40}[m.group(2)])


def _meminfo(key: str) -> int:
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith(key + ":"):
                    return int(line.split()[1]) * 1024
    except OSError:
        pass
    return 0


def _mem_available() -> int:
    return _meminfo("MemAvailable")


def mem_total() -> int:
    return _meminfo("MemTotal") or 8 * GIB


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
    caches = MS.cache_sizes(c)
    threads = c.get("threads") or os.cpu_count() or 1
    g = MS.grid(caches, threads, quick, ram_budget=avail // 4)
    _why(p, "caches", {k: caches[k] for k in ("l1d", "l2", "l3", "l2_total", "l2_instances") if k in caches},
         "per-core L1d / L2 and shared L3 from lscpu; the sweep is laid out around them")
    _why(p, "sysbench_grid", g,
         f"block size per thread (local scope), {MS.human(MS.MIN_BLOCK)} up to a working set of "
         f"{MS.DRAM_FACTOR}x L3 so the last points come from RAM only; 1 thread, then all {threads}; "
         f"{'x4' if quick else 'x2'} steps; capped at 1/4 of available RAM")
    _why(p, "sysbench_point_secs", 1 if quick else 2, "per point, read and write each")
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
        size, size_why = f"{gib}G", "large enough to get past the drive's DRAM buffer and small write caches " \
                                    "(2x RAM, max 16 GiB; fio uses direct I/O, so the OS page cache isn't " \
                                    "involved); trimmed to free space per drive"
    p = {"targets": targets}
    _why(p, "file_size", size, size_why)
    _why(p, "seqwrite_io_size", "8G" if quick else size,
         "sequential write stops after this much data, not after a fixed time: one pass over the test file "
         "(quick runs loop the small file to 8 GiB so the measurement lasts a few seconds). The SLC cache "
         "running out is a separate opt-in test")
    _why(p, "randwrite_io_size", "1G" if quick else "4G", "random 4K writes stop after this much data, not after "
                                                          "a fixed time")
    _why(p, "write_cap_secs", 300, "safety limit so a failing drive can't hang the run")
    _why(p, "other_secs", 10 if quick else 30, "read phases run for a fixed time (reads don't wear the drive)")
    _why(p, "read_ramp_secs", 2, "the first seconds of each read (queue filling, drive waking up) aren't measured")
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
    _why(p, "furmark_window", "fullscreen", "fullscreen on the benchmarked GPU's monitor: a tiled window's size "
         "varies with what else is open, and FurMark's FPS scales with the pixel count")
    _why(p, "clpeak_tests", ["fp32", "fp16", "bandwidth"] +
         ([] if quick else ["fp64", "mixed", "int8", "matrix", "transfer"]),
         "full run adds double/mixed precision, int8 dot product, matrix cores and PCIe transfer; "
         "runs on the benchmarked GPU only, through every API clpeak supports (Vulkan, OpenCL)")
    return p


def net_route(host: str) -> dict:
    """Interface, link speed and type used to reach host (from `ip route get` + sysfs)."""
    from .util import run
    out: dict = {"iface": None, "link_mbps": None, "wireless": False, "local": False}
    r = run(["ip", "route", "get", host], timeout=5)
    m = re.search(r"\bdev\s+(\S+)", r.stdout or "")
    if not m:
        return out
    iface = out["iface"] = m.group(1)
    out["local"] = iface == "lo" or r.stdout.startswith("local ")
    out["wireless"] = os.path.isdir(f"/sys/class/net/{iface}/wireless")
    try:
        sp = int(slurp(f"/sys/class/net/{iface}/speed").strip())
        out["link_mbps"] = sp if sp > 0 else None
    except (OSError, ValueError):
        pass
    try:
        out["mtu"] = int(slurp(f"/sys/class/net/{iface}/mtu").strip())
    except (OSError, ValueError):
        pass
    return out


def physical_nics() -> list[dict]:
    """Real network adapters (have a backing device): name, wired/Wi-Fi, state, driver."""
    out = []
    for path in sorted(glob.glob("/sys/class/net/*")):
        name = os.path.basename(path)
        if not os.path.exists(os.path.join(path, "device")):
            continue   # lo, bridges, veth, tun ...
        drv = os.path.basename(os.path.realpath(os.path.join(path, "device", "driver")))
        try:
            state = slurp(os.path.join(path, "operstate")).strip()
        except OSError:
            state = "unknown"
        out.append({"name": name, "wireless": os.path.isdir(os.path.join(path, "wireless")),
                    "state": state, "driver": drv,
                    "pci": os.path.basename(os.path.realpath(os.path.join(path, "device")))})
    return out


def default_route() -> dict:
    """The default route the kernel actually uses (lowest metric), plus any others."""
    from .util import run
    r = run(["ip", "-j", "route", "show", "default"], timeout=5)
    try:
        routes = json.loads(r.stdout) if r.ok else []
    except ValueError:
        routes = []
    routes = [x for x in routes if x.get("gateway") and x.get("dev")]
    routes.sort(key=lambda x: x.get("metric", 0))
    if not routes:
        return {}
    best = routes[0]
    return {"gateway": best["gateway"], "dev": best["dev"], "metric": best.get("metric", 0),
            "others": [{"gateway": x["gateway"], "dev": x["dev"], "metric": x.get("metric", 0)}
                       for x in routes[1:]]}


def _tcp_max(link_mbps: int, mtu: int) -> int:
    # TCP payload (MTU - 52 B IP/TCP headers+timestamps) per MTU + 38 B Ethernet framing
    return round(link_mbps * (mtu - 52) / (mtu + 38))


def net_plan(args, quick: bool, tools) -> dict:
    """Local tests always (this PC + its default gateway); a server test only with --iperf HOST."""
    p: dict = {}
    nics = physical_nics()
    _why(p, "interfaces", [n["name"] for n in nics], "physical network adapters (virtual bridges / lo excluded)")
    rt = default_route()
    if rt:
        dev = rt["dev"]
        _why(p, "default_iface", dev, f"lowest-metric default route (metric {rt['metric']})" +
             ("; also: " + ", ".join(f"{o['dev']} metric {o['metric']}" for o in rt["others"])
              if rt["others"] else ""))
        _why(p, "gateway", rt["gateway"], "your router; the only machine the local test sends packets to "
                                          "(ping + ARP). Nothing goes past it")
        rr = net_route(rt["gateway"])
        if rr.get("link_mbps") and not rr.get("wireless"):
            _why(p, "link_mbps", rr["link_mbps"], f"negotiated speed of {dev}")
            _why(p, "tcp_max_mbps", _tcp_max(rr["link_mbps"], rr.get("mtu") or 1500),
                 "best possible TCP throughput on that link after Ethernet/IP/TCP overhead")
        p["wireless"] = rr.get("wireless", False)
        if rt.get("others"):
            p["other_routes"] = rt["others"]
    else:
        p.setdefault("why", {})["gateway"] = "no default route: gateway tests skipped"
    _why(p, "gateway_pings", 10 if quick else 50, "LAN latency / jitter / loss samples (0.2 s apart)")
    _why(p, "loopback_secs", 5 if quick else 15,
         "iperf3 against a private server on 127.0.0.1: the kernel network stack's own speed limit")
    _why(p, "loopback_streams", [1] if quick else [1, 4], "single connection, then parallel streams (full run)")
    _why(p, "loopback_udp", not quick, "UDP flood on loopback: shows socket buffer overflows (full run)")
    _why(p, "netem_rtts", [20] if quick else [20, 50],
         "emulated round-trip times for the latency test (needs consent + root): can TCP's buffers fill "
         "your link over a long-distance connection?")
    _why(p, "netem_secs", 10 if quick else 15, "per emulated latency")
    if getattr(args, "iperf", None):
        p["remote"] = remote_plan(args, quick)
    return p


def remote_plan(args, quick: bool) -> dict:
    host = args.iperf
    rt = net_route(host)
    p: dict = {"host": host}
    _why(p, "iface", rt["iface"], "interface the kernel routes to the server through")
    if rt.get("link_mbps"):
        mtu = rt.get("mtu") or 1500
        _why(p, "link_mbps", rt["link_mbps"], f"negotiated link speed of {rt['iface']} (sysfs)")
        _why(p, "tcp_max_mbps", _tcp_max(rt["link_mbps"], mtu), f"best possible TCP throughput on a "
             f"{rt['link_mbps']} Mbit/s link with MTU {mtu} after Ethernet/IP/TCP overhead")
    _why(p, "wireless", rt["wireless"], "Wi-Fi speed varies with signal; no fixed ceiling" if rt["wireless"]
         else "wired link")
    p["local"] = rt["local"]
    _why(p, "secs", 10 if quick else 30, "per direction and stream count; first 2 s (TCP ramp-up) omitted")
    _why(p, "streams", [1] if quick else [1, 4],
         "1 stream = one connection's speed; 4 parallel streams = what the link can carry (full run)")
    _why(p, "ping_count", 10 if quick else 30, "latency / jitter / packet loss samples")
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
    if "net" in comps:
        plan["net"] = net_plan(args, quick, tools)
    plan["method"] = method_plan(args, quick)
    return plan


def method_plan(args, quick: bool) -> dict:
    """How results are measured, across components (order, cool-down, repeats, spread)."""
    p: dict = {}
    _why(p, "order", "short tests first, sustained tests last",
         "CPU / memory / disk / GPU / network tests run while everything is cool; the CPU and GPU heat-soak "
         "tests come last so no short test inherits their heat")
    _why(p, "settle", f"until within 3 °C of idle, max {60 if quick else 180} s",
         "before each sustained test, wait for the CPU (and GPU) to cool back to the idle baseline")
    n = int(getattr(args, "repeat", 1) or 1)
    _why(p, "repeat", n, "short tests run once; their spread comes from per-second data within the run"
         if n == 1 else "--repeat: short tests run this many times; the median is reported")
    _why(p, "unstable_cv", "5%", "results whose spread (coefficient of variation) is above this are marked "
                                 "low confidence")
    return p


def summary_rows(plan: dict) -> list[tuple[str, str, str]]:
    """(component, option, 'value - why') rows for the reports."""
    rows = []
    for comp in ("method", "cpu", "mem", "disk", "gpu", "net", "consent"):
        p = plan.get(comp)
        if not p:
            continue
        why = p.get("why", {})
        for k, v in p.items():
            if k in ("why", "local", "wireless"):
                continue
            if k == "targets":
                for t in v:
                    val = t["path"] or "skipped"
                    model = ((t.get("info") or {}).get("model"))
                    slc = f"; SLC test up to {t['slc_cap'] / 1e9:.0f} GB" if t.get("slc_cap") else ""
                    device = "/".join(t.get("disks") or [])
                    label = f"drive {device}" if device else "test directory"
                    rows.append((comp, label + (f" ({model})" if model else ""),
                                 f"{val} - {t.get('skip') or t.get('why')}{slc}"))
                continue
            if k == "caches":
                v = ", ".join(f"{kk.replace('_total', ' total').upper()} {MS.human(vv)}" for kk, vv in v.items())
            elif k == "sysbench_grid":
                v = "; ".join(f"{t} thread{'s' if t != '1' else ''}: {MS.human(sz[0])}..{MS.human(sz[-1])} "
                              f"({len(sz)} points)" for t, sz in v.items())
            if k in ("caches", "sysbench_grid"):
                rows.append((comp, k, f"{v} - {why[k]}" if k in why else str(v)))
                continue
            if isinstance(v, dict):
                sub_why = v.get("why", {})
                for kk, vv in v.items():
                    if kk in ("why", "local"):
                        continue
                    vv = ", ".join(map(str, vv)) if isinstance(vv, list) else vv
                    rows.append((comp, f"{k}.{kk}", f"{vv}" + (f" - {sub_why[kk]}" if kk in sub_why else "")))
                continue
            if k == "other_routes":
                v = "; ".join(f"{o['dev']} via {o['gateway']} (metric {o['metric']})" for o in v)
            elif k == "gravitymark_modes":
                v = ", ".join(m["name"] for m in v)
            elif isinstance(v, list):
                v = "x".join(map(str, v)) if k in ("resolution", "vkmark_size") else ", ".join(map(str, v))
            elif k in ("file_size", "seqwrite_io_size", "randwrite_io_size") and isinstance(v, str) \
                    and v[-1:] in "KMGT":
                v = f"{v[:-1]} {v[-1]}iB"   # fio sizes are binary: 16G = 16 GiB
            rows.append((comp, k, f"{v}" + (f" - {why[k]}" if k in why else "")))
    return rows
