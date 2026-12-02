"""Cross-tool checks: when two tools measure the same thing, compare them and say which to trust.

Each check lists every tool's number, the most trustworthy source (with the reason), the spread
against it, and any value that is physically impossible (above a hardware ceiling such as the
RAM's theoretical bandwidth). Severity is "info" when tools agree and "warning" when they don't;
a cross-check is never "throttling".
"""

from __future__ import annotations

from statistics import median


def _find(phases, tool: str, metric: str, phase: str | None = None, component: str | None = None):
    for ph in phases:
        if phase and ph["name"] != phase:
            continue
        if component and ph.get("component") != component:
            continue
        for r in ph.get("results", []):
            if r["tool"] == tool and r["metric"] == metric:
                return r["value"], ph
    return None, None


def _rows(samples, name):
    """A phase's samples without the boundary rows that span two phases (same rule as throttle.py)."""
    return [r for r in samples if r.get("phase") == name and not r.get("mixed")]


def _vals(rows, col):
    return [r[col] for r in rows if isinstance(r.get(col), (int, float))]


def _src(tool, metric, value, rank, trust, phase=None, note=None, unit=None):
    return {"tool": tool, "metric": metric, "value": round(value, 2), "rank": rank, "trust": trust,
            "phase": phase, "note": note, "unit": unit, "impossible": False}


def _finish(quantity: str, unit: str, sources: list[dict], threshold_pct: float,
            ceiling: dict | None = None, agree: str = "", disagree: str = "",
            comparable: bool = True) -> dict | None:
    sources = [s for s in sources if s and s.get("value") is not None]
    if len(sources) < 2 and not (ceiling and sources):
        return None
    sources.sort(key=lambda s: s["rank"])
    ref = sources[0]
    impossible = []
    if ceiling and ceiling.get("assumed"):   # a guessed ceiling can't prove a number impossible
        for s in sources:
            if s["value"] > ceiling["value"] * 1.05:
                s["note"] = (f"above the assumed {ceiling['value']:g} {unit} ceiling - the assumption is probably "
                             "wrong for this hardware") + (f"; {s['note']}" if s.get("note") else "")
    elif ceiling:
        for s in sources:
            if s["value"] > ceiling["value"] * 1.05:
                s["impossible"] = True
                s["note"] = (f"{s['value'] / ceiling['value']:.1f}x the {ceiling['value']:g} {unit} ceiling - "
                             "not physically possible for this hardware") + (f"; {s['note']}" if s.get("note") else "")
                impossible.append(s)
        if ref["impossible"]:   # never trust an impossible number, whatever its rank
            ok = [s for s in sources if not s["impossible"]]
            ref = ok[0] if ok else ref
    spread = 0.0
    for s in sources:
        if s is ref or not ref["value"]:
            continue
        s["vs_reference_pct"] = round(100 * (s["value"] - ref["value"]) / ref["value"], 1)
        if comparable:
            spread = max(spread, abs(s["vs_reference_pct"]))
    ref["reference"] = True
    disagree_flag = bool(impossible) or (comparable and spread > threshold_pct)
    if not comparable:
        verdict = agree
        if impossible:
            verdict = "; ".join(f"{s['tool']} {s['metric']} = {s['value']:g} {unit} is above the "
                                f"{ceiling['value']:g} {unit} ceiling" for s in impossible) + \
                f" ({ceiling['why']}), so it can't be right for this hardware. " + agree
    elif disagree_flag:
        verdict = f"Trust {ref['tool']} ({ref['trust']})."
        if impossible:
            verdict += " " + "; ".join(f"{s['tool']} {s['metric']} = {s['value']:g} {unit} is "
                                       f"{s['value'] / ceiling['value']:.0f}x over the ceiling" for s in impossible) + \
                       f" ({ceiling['why']})."
        if disagree:
            verdict += " " + disagree
    else:
        verdict = f"Tools agree within {threshold_pct:.0f}% (largest gap {spread:.1f}%). " + agree
    return {"quantity": quantity, "unit": unit, "sources": sources, "reference": ref["tool"],
            "spread_pct": round(spread, 1), "threshold_pct": threshold_pct, "ceiling": ceiling,
            "severity": "warning" if disagree_flag else "info", "verdict": verdict.strip()}


# ---------------------------------------------------------------- checks

def memory_bandwidth(phases, samples, specs, plan):
    """STREAM (mixed read+write) vs sysbench's read-only and write-only RAM rates. They measure different
    mixes, so they aren't expected to match; a mixed copy has to land between write-only and read-only."""
    m = specs.get("memory", {})
    ceiling = None
    if m.get("theoretical_gbs"):
        assumed = "assumed" in (m.get("channels_source") or "")
        ceiling = {"value": m["theoretical_gbs"], "assumed": assumed,
                   "why": f"{m['configured_mts']:.0f} MT/s x 8 bytes x {m['channels']} channels = "
                          f"{m['theoretical_gbs']:g} GB/s theoretical peak"
                          + (" (channel count assumed: dual-channel desktop)" if assumed else "")}
    elems = (plan.get("mem") or {}).get("stream_elements")
    stream_trust = "STREAM-style streams arrays much larger than the CPU caches" + \
        (f" ({elems * 8 / 2**20:.0f} MiB each)" if elems else "") + ", so it measures real DRAM traffic"
    srcs = []
    for k, rank in (("Triad", 1), ("Copy", 2)):
        v, ph = _find(phases, "STREAM-style", k)
        if v is not None:
            srcs.append(_src("STREAM-style", k, v, rank, stream_trust + "; reads and writes mixed",
                             ph["name"], unit="GB/s"))
    sb = {}
    for oper, rank in (("read", 3), ("write", 4)):
        v, ph = next(((v, ph) for t in _sweep_threads(phases)
                      for v, ph in [_find(phases, "sysbench", f"RAM {oper} ({t})", phase="mem")] if v is not None),
                     (None, None))
        if v is not None:
            sb[oper] = v
            srcs.append(_src("sysbench", f"RAM {oper}-only", v, rank,
                             f"sysbench block-size sweep, all threads, working set far larger than L3; "
                             f"{oper}s only", ph["name"], unit="GB/s"))
    if not srcs:
        return None
    if not sb:   # runs before the sweep: old fixed-block sysbench numbers were cache, not RAM
        for k, rank in (("write bandwidth", 5), ("read bandwidth", 6)):
            v, ph = _find(phases, "sysbench", k, phase="mem")
            if v is not None:
                srcs.append(_src("sysbench", k, v, rank, "sysbench memory (fixed 1 MiB block, before 0.4.1)",
                                 ph["name"], note="re-reads a small shared buffer, so it mostly measures CPU cache",
                                 unit="GB/s"))
        return _finish("Memory bandwidth", "GB/s", srcs, 35, ceiling,
                       agree="STREAM-style Triad is the number to quote.",
                       disagree="Quote the STREAM-style number for RAM bandwidth; sysbench memory is kept only "
                                "for comparison.")
    c = _finish("Memory bandwidth", "GB/s", srcs, 0, ceiling, comparable=False)
    if not c:
        return None
    copy = next((s["value"] for s in srcs if s["tool"] == "STREAM-style" and s["metric"] == "Copy"), None)
    lo, hi = sb.get("write"), sb.get("read")
    if any(s["impossible"] for s in srcs):
        c["severity"] = "warning"
    elif copy and lo and hi:
        if lo * 0.9 <= copy <= hi * 1.1:
            c["verdict"] = (f"Consistent: STREAM Copy ({copy:g} GB/s, half reads, half writes) lies between "
                            f"sysbench's write-only ({lo:g}) and read-only ({hi:g}) RAM rates, as it should. "
                            "Quote STREAM Triad for typical mixed traffic, sysbench read-only for read-heavy "
                            "work. Writes are slower because each written line is read first (write-allocate).")
        else:
            c["severity"] = "warning"
            c["verdict"] = (f"Inconsistent: STREAM Copy ({copy:g} GB/s) should lie between sysbench's "
                            f"write-only ({lo:g}) and read-only ({hi:g}) RAM rates but doesn't. Something else "
                            "was using memory during one of them, or a working set was still partly cached; "
                            "re-run before trusting either.")
    else:
        c["verdict"] = "Read-only, write-only and mixed rates measure different things; shown side by side."
    return c


def _sweep_threads(phases) -> list[str]:
    """Labels of the sysbench sweep thread counts, most threads first."""
    for ph in phases:
        sw = (ph.get("extra") or {}).get("sysbench_sweep")
        if ph["name"] == "mem" and sw:
            ts = sorted((sw.get("points") or {}), key=int, reverse=True)
            return ["1 thread" if t == "1" else f"{t} threads" for t in ts]
    return []


def cache_cliff(phases, samples, specs, plan):
    """Where sysbench's read speed drops vs the cache sizes lscpu reports."""
    from .memsweep import cliff_explanation, mib
    ph = next((p for p in phases if p["name"] == "mem" and (p.get("extra") or {}).get("sysbench_sweep")), None)
    if not ph:
        return None
    caches = ph["extra"]["sysbench_sweep"].get("caches") or {}
    srcs = []
    for t in _sweep_threads(phases):
        v, _ = _find(phases, "sysbench", f"cache-to-RAM drop point ({t})", phase="mem")
        if v is not None:
            srcs.append(_src("sysbench", f"read drop, {t}", v, 1 if t != "1 thread" else 2,
                             "measured: halfway point between in-cache and RAM read speed", ph["name"],
                             note=cliff_explanation(int(v * 2**20), caches, int(t.split()[0])), unit="MiB"))
    if not srcs or not caches.get("l3"):
        return None
    srcs.append(_src("lscpu", "L3 (shared)", caches["l3"] / 2**20, 5, "cache size the CPU reports", unit="MiB"))
    if caches.get("l2_total"):
        srcs.append(_src("lscpu", "L2 (all cores) + L3", (caches["l2_total"] + caches["l3"]) / 2**20, 6,
                         "total on-chip data cache below RAM", unit="MiB"))
    c = _finish("On-chip cache capacity (where RAM takes over)", "MiB", srcs, 0, comparable=False)
    main = srcs[0]
    far = main["value"] < caches["l3"] / 2**20 / 2
    c["severity"] = "warning" if far else "info"
    nthreads = int(main["metric"].split(", ")[1].split()[0])
    step = ph["extra"]["sysbench_sweep"].get("step") or 2
    c["verdict"] = (("With all " + str(nthreads) + " threads busy, r" if nthreads > 1 else "R") + f"ead speed falls to RAM speed once the data passes "
                    f"~{mib(main['value'] * 2**20)}, {cliff_explanation(int(main['value'] * 2**20), caches, nthreads)}. "
                    + (f"(Quick run: measured in x{step} steps, so the position is rough.) " if step > 2 else "")
                    + ("That is much less than the L3 size: other programs may have been using the cache, "
                       "or part of it is disabled - re-run on an idle system." if far else
                       "Programs whose hot data fits under that size run at cache speed; past it they are "
                       "limited by RAM bandwidth."))
    return c


def cpu_scaling(phases, samples, specs, plan):
    cores = (plan.get("cpu") or {}).get("cores") or specs.get("cpu", {}).get("cores")
    threads = (plan.get("cpu") or {}).get("threads") or specs.get("cpu", {}).get("threads")
    if not cores:
        return None
    srcs = []
    x, ph = _find(phases, "sysbench", "scaling vs 1 thread")
    if x:
        srcs.append(_src("sysbench", "per-core scaling", 100 * x / cores, 1,
                         "prime-number loop, pure integer ALU work", ph["name"], unit="%"))
    s1, _ = _find(phases, "7zip", "total rating", phase="cpu_single")
    sn, ph = _find(phases, "7zip", "total rating", phase="cpu_multi")
    if s1 and sn:
        srcs.append(_src("7zip", "per-core scaling", 100 * sn / s1 / cores, 2,
                         "compression/decompression, cache and branch heavy (benefits most from SMT)",
                         ph["name"], unit="%"))
    # (y-cruncher's "multi-core efficiency" is thread utilisation, not speed-up, so it isn't used here;
    #  its single- and multi-thread runs also use different sizes)
    return _finish("CPU multi-core scaling (per physical core)", "%", srcs, 0, comparable=False,
                   agree="100% = each physical core adds one full single-thread's worth of work; anything above "
                         "100% is the SMT (hyper-threading) bonus. Workloads differ in how much SMT helps - "
                         "integer loops (sysbench) gain little, cache/branch-heavy code (7-Zip) gains a lot - so "
                         "these are expected to differ and neither is wrong.")


def cpu_clock_power(phases, samples, specs, plan):
    out = []
    for name in ("cpu_sustained", "cpu_multi"):
        ph = next((p for p in phases if p["name"] == name), None)
        if not ph:
            continue
        rows = [r for r in _rows(samples, name) if (r.get("cpu_load") or 0) >= 85]
        t_mhz, _ = _find(phases, "turbostat", "busy clock avg", phase=name)
        s_mhz = _vals(rows, "cpu_mhz_avg")
        if t_mhz and s_mhz:
            out.append(_finish(f"CPU all-core clock ({ph['title']})", "MHz", [
                _src("turbostat", "busy clock avg", t_mhz, 1, "reads APERF/MPERF counters, only busy cycles",
                     name, unit="MHz"),
                _src("sensors", "cpufreq average", median(s_mhz), 2, "kernel cpufreq average across cores",
                     name, unit="MHz")], 5,
                agree="Clock readings are consistent.",
                disagree="cpufreq can include idle or stale samples; turbostat counts only cycles the cores "
                         "were actually running."))
        t_w, _ = _find(phases, "turbostat", "package power avg", phase=name)
        s_w = _vals(rows, "cpu_pkg_w")
        if t_w and s_w:
            out.append(_finish(f"CPU package power ({ph['title']})", "W", [
                _src("turbostat", "package power avg", t_w, 1, "reads the RAPL energy MSR directly", name, unit="W"),
                _src("sensors", "RAPL powercap average", sum(s_w) / len(s_w), 2, "powercap sysfs, 1 s deltas",
                     name, unit="W")], 10, agree="Power readings are consistent."))
        if out:
            break
    return out


def gpu_sensors(phases, samples, specs, plan):
    out = []
    ph = next((p for p in phases if p["name"] == "gpu_sustained"), None)
    if not ph:
        return out
    rows = _rows(samples, "gpu_sustained")
    peaks = ((ph.get("extra") or {}).get("vendor_monitor") or {}).get("peaks") or {}
    edge = _vals(rows, "gpu0_edge")
    fm_t, _ = _find(phases, "furmark", "max GPU temperature (FurMark's sensor)", phase="gpu_sustained")
    srcs = []
    if edge:
        srcs.append(_src("sensors", "edge temp max (hwmon)", max(edge), 1, "amdgpu hwmon read by this script every second",
                         "gpu_sustained", unit="°C"))
    if peaks.get("edge_c") is not None:
        srcs.append(_src("amdgpu_top", "edge temp max", peaks["edge_c"], 2, "SMU metrics table", "gpu_sustained",
                         unit="°C"))
    if fm_t is not None:
        srcs.append(_src("furmark", "max temperature", fm_t, 3, "FurMark's own GPU monitor plugin", "gpu_sustained",
                         unit="°C", note="FurMark reports the edge sensor, not the hotter junction/hotspot"))
    c = _finish("GPU peak edge temperature (sustained load)", "°C", srcs, 8,
                agree="Note: the junction (hotspot) sensor always reads higher than edge; throttling uses junction.",
                disagree="Small gaps come from different polling times; a large gap means one tool read a "
                         "different sensor or GPU.")
    if c:
        out.append(c)
    sclk = _vals(rows, "gpu0_sclk")
    fm_c, _ = _find(phases, "furmark", "max core clock (FurMark's sensor)", phase="gpu_sustained")
    srcs = []
    if sclk:
        srcs.append(_src("sensors", "core clock max (sysfs)", max(sclk), 1, "amdgpu pp_dpm_sclk / hwmon",
                         "gpu_sustained", unit="MHz"))
    if peaks.get("sclk_mhz") is not None:
        srcs.append(_src("amdgpu_top", "GFX_SCLK max", peaks["sclk_mhz"], 2, "SMU metrics table", "gpu_sustained",
                         unit="MHz"))
    if fm_c is not None:
        srcs.append(_src("furmark", "max core clock", fm_c, 3, "FurMark's own GPU monitor plugin", "gpu_sustained",
                         unit="MHz"))
    c = _finish("GPU peak core clock (sustained load)", "MHz", srcs, 6, agree="Clock readings are consistent.")
    if c:
        out.append(c)
    pw = _vals(rows, "gpu0_power_w")
    if pw and peaks.get("power_w") is not None:
        c = _finish("GPU peak board power (sustained load)", "W", [
            _src("sensors", "power max (hwmon)", max(pw), 1, "amdgpu hwmon power1_average/input", "gpu_sustained",
                 unit="W"),
            _src("amdgpu_top", "power max", peaks["power_w"], 2, "SMU metrics table", "gpu_sustained", unit="W")],
            10, agree="Power readings are consistent.")
        if c:
            out.append(c)
    return out


def disk_vs_kernel(phases, samples, specs, plan):
    """fio's own throughput vs the kernel's per-disk byte counters during the same phase."""
    out = []
    for ph in phases:
        ex = ph.get("extra") or {}
        job = ex.get("job")
        if ph.get("component") != "disk" or job not in ("seqread", "seqwrite"):
            continue
        fio, _ = _find(phases, "fio", "throughput", phase=ph["name"])
        disks = (ex.get("target") or {}).get("disks") or []
        if not fio or not disks:
            continue
        col = f"disk_{disks[0]}_{'r' if job == 'seqread' else 'w'}mbs"
        active = [v for v in _vals(_rows(samples, ph["name"]), col) if v > fio * 0.05]
        if len(active) < 3:
            continue
        # mean (= total bytes / active seconds, same basis as fio), not median: a write burst into the
        # SLC cache followed by a slower tail would otherwise skew it. The kernel counts MiB/s; fio MB/s.
        kern = sum(active) / len(active) * 1.048576
        c = _finish(f"{disks[0]} {('sequential read' if job == 'seqread' else 'sequential write')}", "MB/s", [
            _src("fio", "throughput", fio, 1, "measured by the benchmark itself at the file level", ph["name"],
                 unit="MB/s"),
            _src("kernel", "/proc/diskstats mean", kern, 2, "bytes the drive actually transferred, per second",
                 ph["name"], unit="MB/s")], 20,
            agree="The drive moved as much data as fio reports.",
            disagree="A gap usually comes from filesystem compression (btrfs zstd shrinks writes), encryption "
                     "or RAID layers between the file and the drive, or a drive that pauses for garbage "
                     "collection (the median hides bursts).")
        if c:
            out.append(c)
    return out


def gpu_scores(phases, samples, specs, plan):
    srcs = []
    rank = 1
    for ph in phases:
        if ph["name"] != "gpu_graphics":
            continue
        for r in ph.get("results", []):
            if "score" in r["metric"]:
                srcs.append(_src(r["tool"], r["metric"], r["value"], rank, "", ph["name"], unit="points"))
                rank += 1
    if len(srcs) < 2:
        return None
    return _finish("GPU graphics scores", "points", srcs, 0, comparable=False,
                   agree="Each suite uses its own scale, so these can't be compared with each other. "
                         "Compare each one with your previous runs or other systems running the same version "
                         "and settings.")


def gpu_compute(phases, samples, specs, plan):
    """clpeak through Vulkan vs OpenCL on the same GPU: same silicon, so they should agree."""
    ph = next((p for p in phases if p["name"] == "gpu_compute"), None)
    if not ph:
        return None
    res = {r["metric"]: r["value"] for r in ph.get("results", []) if r["tool"] == "clpeak"}
    out = []
    peak_bw = ((ph.get("extra", {}).get("vendor_monitor") or {}).get("peaks") or {}).get("vram_peak_gbs")
    trust = {"Vulkan": "RADV/Vulkan compute is the mature, game-tested path on Mesa",
             "OpenCL": "OpenCL (rusticl / vendor runtime); a younger path on Mesa, may trail Vulkan"}
    for label, unit, ceiling, thr in (
            ("global memory bandwidth", "GB/s",
             {"value": peak_bw, "why": f"amdgpu reports {peak_bw:g} GB/s peak VRAM bandwidth "
                                       "(bus width x memory clock)"} if peak_bw else None, 15),
            ("fp32 compute", "GFLOPS", None, 15)):
        srcs = []
        for rank, api in enumerate(("Vulkan", "OpenCL"), 1):
            v = res.get(f"{label} ({api})")
            if v is not None:
                note = (f"{100 * v / peak_bw:.0f}% of the theoretical peak (80-95% is typical)"
                        if ceiling and peak_bw else None)
                srcs.append(_src("clpeak", f"{label} ({api})", v, rank, trust[api], ph["name"], note, unit))
        c = _finish(f"GPU {label}", unit, srcs, thr, ceiling,
                    agree="Both compute APIs reach the same hardware limit.",
                    disagree="A large gap between APIs on the same GPU points at the driver for the "
                             "slower API, not the hardware.")
        if c:
            out.append(c)
    return out


def network(phases, samples, specs, plan):
    """iperf3 results vs the link's TCP ceiling: a value above it means the traffic didn't use that link."""
    ph = next((p for p in phases if p["name"] == "net"), None)
    rt = ((ph or {}).get("extra") or {}).get("route") or {}
    if not ph or not rt.get("tcp_max_mbps") or rt.get("wireless") or rt.get("local"):
        return None
    srcs = []
    for rank, r in enumerate((r for r in ph.get("results", []) if r["tool"] == "iperf3"
                              and r["unit"] == "Mbit/s"), 1):
        srcs.append(_src("iperf3", r["metric"], r["value"], rank,
                         "TCP payload actually delivered", ph["name"],
                         f"{100 * r['value'] / rt['tcp_max_mbps']:.0f}% of the TCP maximum", "Mbit/s"))
    ceiling = {"value": rt["tcp_max_mbps"],
               "why": f"{rt['link_mbps']} Mbit/s link on {rt.get('iface')} minus Ethernet/IP/TCP overhead"}
    return _finish("Network throughput vs link", "Mbit/s", srcs, 0, ceiling, comparable=False,
                   agree="Upload, download and stream counts measure different things, so they aren't "
                         "compared with each other; each is shown against the link's TCP maximum.")


def network_counters(phases, samples, specs, plan):
    """Server test: what iperf3 says it moved vs what the NIC and the kernel counted."""
    ph = next((p for p in phases if p["name"] == "net"), None)
    ex = (ph or {}).get("extra") or {}
    c, pl = ex.get("counters"), ex.get("payload")
    if not c or not pl or not (pl.get("up") or pl.get("down")):
        return None
    iface = ((ex.get("route") or {}).get("iface"))
    ip = (c.get("ip") or {}).get(iface) or {}
    mss = pl.get("mss") or 1448
    frame = mss + 52 + 14          # TCP payload + IP/TCP headers (with timestamps) + Ethernet header
    ack = 66 / (2 * mss)           # one 66-byte ACK per two full segments, sent the other way
    out = []
    for dirn, own, other in (("tx", "up", "down"), ("rx", "down", "up")):
        nic = (ip.get(f"{dirn}_bytes") or {}).get("delta")
        exp = pl[own] * frame / mss + pl[other] * ack
        if not nic or not exp:
            continue
        srcs = [_src("NIC counters", f"{iface} {dirn}_bytes (ip -s link)", nic / 1e6, 1,
                     "bytes the adapter actually put on / took off the wire", ph["name"], unit="MB"),
                _src("iperf3", f"{'sent' if dirn == 'tx' else 'received'} payload + header/ACK overhead",
                     exp / 1e6, 2, "", ph["name"],
                     f"{pl[own] / 1e6:.0f} MB payload x {frame}/{mss} framing + ACKs for {pl[other] / 1e6:.0f} MB",
                     "MB")]
        r = _finish(f"Network bytes {dirn.upper()} ({iface}): NIC vs iperf3", "MB", srcs, 10,
                    agree="The adapter moved what iperf3 reports; the small surplus is pings, iperf3's control "
                          "connection and other traffic during the test.",
                    disagree="A large gap means other traffic shared the link during the test, or the test went "
                             "over a different interface.")
        if r:
            out.append(r)
    ns = (c.get("nstat") or {}).get("TcpRetransSegs")
    if ns is not None and pl.get("iperf_retrans") is not None:
        srcs = [_src("nstat", "TcpRetransSegs delta (whole system)", ns, 1,
                     "every TCP retransmit on this PC during the test", ph["name"], unit="segments"),
                _src("iperf3", "upload retransmits (its own sockets)", pl["iperf_retrans"], 2,
                     "retransmits on iperf3's sockets only", ph["name"], unit="segments")]
        out.append(_finish("TCP retransmits: kernel vs iperf3", "segments", srcs, 0, comparable=False,
                           agree="The kernel count covers every program, so it should be at least iperf3's. "
                                 "Download retransmits happen on the server and aren't counted here."))
    return out


def netem_window(phases, samples, specs, plan):
    """Latency test: measured single-stream TCP vs the socket-buffer ceiling buffer/RTT."""
    from .throttle import window_limit_mbps
    ph = next((p for p in phases if p["name"] == "net_local"), None)
    ex = (ph or {}).get("extra") or {}
    out = []
    for rtt, v in sorted((ex.get("netem") or {}).items(), key=lambda kv: float(kv[0])):
        lim = window_limit_mbps(ex.get("sysctl") or {}, float(rtt))
        if not lim:
            continue
        srcs = [_src("iperf3", f"1 stream through tc netem, {rtt} ms RTT", v["mbps"], 1,
                     "measured through the emulated delay", ph["name"], unit="Mbit/s")]
        ceiling = {"value": lim["mbps"] * 1.15, "why": lim["why"] + " (+15% for the estimate's slack)"}
        r = _finish(f"TCP at {rtt} ms RTT vs socket-buffer limit", "Mbit/s", srcs, 0, ceiling, comparable=False,
                    agree=f"Estimated ceiling ~{lim['mbps']} Mbit/s ({lim['why']}); measured "
                          f"{100 * v['mbps'] / lim['mbps']:.0f}% of it. Near 100% means the buffers are the limit.")
        if r:
            out.append(r)
    return out


CHECKS = (memory_bandwidth, cache_cliff, cpu_scaling, cpu_clock_power, gpu_sensors, disk_vs_kernel, gpu_compute,
          gpu_scores, network, network_counters, netem_window)


def analyse(phases: list[dict], samples: list[dict], specs: dict, plan: dict) -> list[dict]:
    out = []
    for fn in CHECKS:
        try:
            r = fn(phases, samples, specs, plan or {})
        except Exception as e:   # a broken check must never break the report
            r = {"quantity": fn.__name__, "unit": "", "sources": [], "severity": "info",
                 "verdict": f"check failed: {type(e).__name__}: {e}"}
        if isinstance(r, list):
            out += [x for x in r if x]
        elif r:
            out.append(r)
    return out


def as_findings(checks: list[dict]) -> list[dict]:
    """Disagreements also show up in the findings list, so they aren't missed. The full comparison (every
    source with why it is trusted) is in the Cross-checks section; the finding keeps just the numbers."""
    out = []
    for c in checks:
        if c.get("severity") != "warning":
            continue
        unit = c.get("unit") or ""
        ev = {f"{s['tool']} {s['metric']}": f"{s['value']:g} {s.get('unit') or unit}".strip()
              + (" (impossible)" if s.get("impossible") else "") for s in c.get("sources") or []}
        out.append({"component": "Cross-check", "severity": "warning", "title": f"Tools disagree: {c['quantity']}",
                    "detail": c["verdict"], "phase": None, "t": None, "rule": "crosscheck.disagreement",
                    "confidence": "confirmed", "evidence": ev or None})
    return out
