#!/usr/bin/env python3
"""hwbench - log your hardware, benchmark it, record temperatures and flag throttling.

    python3 hwbench.py            # full run (~45-60 min)
    python3 hwbench.py --quick    # quick run (~10 min)
    python3 hwbench.py --help
"""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime

sys.dont_write_bytecode = True   # "nothing written to disk" includes __pycache__
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from suite import VERSION, cleanup, crosscheck as CC, hw as HW, installer, plan as PLAN, specs as SPECS, throttle  # noqa: E402
from suite import tools as T  # noqa: E402
from suite import consent as CONSENT  # noqa: E402
from suite.bench import disk as DISK  # noqa: E402
from suite.bench import cpu, disk, gpu, mem, net, netlocal  # noqa: E402
from suite.report import html as HTML, md as MD  # noqa: E402
from suite.report.json_out import atomic_write, write_json, previous_run, compare  # noqa: E402
from suite.runner import Context, ReportWriter, guarded, build_coverage  # noqa: E402
from suite.sensors import Sampler  # noqa: E402
from suite.util import info, warn, error, bold, green, red, yellow, dim, is_tty, ask, run  # noqa: E402

COMPONENTS = ("cpu", "mem", "disk", "gpu", "net")


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        prog="hwbench", description="Hardware inventory, benchmarks, temperature logging and throttle detection.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Tool pools: required tools must be present (you'll be offered an install); optional and\n"
               "hardware-specific tools are used when available. Results go to results/<timestamp>/.")
    p.add_argument("--quick", action="store_true", help="shorter tests (~10 min instead of ~45-60)")
    p.add_argument("--only", metavar="LIST", help=f"comma list of components to run ({','.join(COMPONENTS)})")
    p.add_argument("--skip", metavar="LIST", help="comma list of components to skip")
    p.add_argument("--iperf", metavar="HOST",
                   help="also test against this iperf3 server (start it with `iperf3 -s -J`); without it the "
                        "network test is local only: this PC and its default gateway")
    p.add_argument("--allow-disruptive", action="store_true",
                   help="agree in advance to tests that can briefly disrupt connectivity (NIC self-test, "
                        "latency emulation on lo) instead of being asked")
    p.add_argument("--no-disruptive", action="store_true", help="never run tests that can disrupt connectivity")
    p.add_argument("--allow-drive", action="append", default=[], metavar="DEV|MOUNT",
                   help="agree in advance to test files on this extra drive (e.g. /mnt/games or nvme1n1; a "
                        "mount path is safer - kernel drive names can change between boots); repeatable")
    p.add_argument("--no-extra-drives", action="store_true",
                   help="only ever write to the drive holding --disk-path")
    p.add_argument("--slc-test", action="store_true",
                   help="agree in advance to the SLC cache exhaustion test on every tested drive (writes "
                        "up to min(200 GB, 25%% of free space) per drive)")
    p.add_argument("--no-slc-test", action="store_true", help="never run the SLC cache exhaustion test")
    p.add_argument("--disk-path", default=None,
                   help="benchmark only the drive holding this directory (default: full runs test every "
                        "drive with a writable mount; quick runs test the drive holding this folder)")
    p.add_argument("--disk-size", default=None,
                   help="fio test file size (default 1G quick / 2x RAM up to 16G full, trimmed to free space)")
    p.add_argument("--tool-path", action="append", default=[], metavar="NAME=PATH",
                   help="use a manually downloaded tool binary, e.g. furmark=/opt/FurMark2/furmark")
    p.add_argument("--results-dir", default=os.path.join(HERE, "results"), help="where run folders are created")
    p.add_argument("--interval", type=float, default=1.0, help="sensor sampling interval in seconds")
    p.add_argument("--yes", "-y", action="store_true",
                   help="install missing repo (pacman) packages without asking; AUR packages still need "
                        "--yes-aur or an interactive install")
    p.add_argument("--yes-aur", action="store_true",
                   help="with --yes, also install AUR packages without reviewing their PKGBUILDs")
    p.add_argument("--no-install", action="store_true", help="never install; missing required tools = error")
    p.add_argument("--no-sudo", action="store_true", help="don't ask for sudo for root-only extras")
    p.add_argument("--no-open", action="store_true", help="don't open the HTML report at the end")
    p.add_argument("--reanalyse", metavar="RUN_DIR",
                   help="rebuild findings, cross-checks and reports of an existing run from its raw files "
                        "(no benchmarks run)")
    p.add_argument("--version", action="version", version=f"hwbench {VERSION}")
    a = p.parse_args(argv)
    a.disk_path_given = a.disk_path is not None
    a.disk_size_given = a.disk_size is not None
    if a.disk_path is None:
        a.disk_path = HERE

    comps = set(COMPONENTS)
    if a.only:
        comps = {c.strip() for c in a.only.split(",") if c.strip()}
    if a.skip:
        comps -= {c.strip() for c in a.skip.split(",")}
    bad = comps - set(COMPONENTS)
    if bad:
        p.error(f"unknown component(s): {', '.join(sorted(bad))}")
    skipped = {c.strip() for c in (a.skip or "").split(",")}
    if a.iperf and "net" not in comps and "net" not in skipped:
        comps.add("net")   # --iperf HOST implies the network component
    if a.allow_disruptive and a.no_disruptive:
        p.error("--allow-disruptive and --no-disruptive contradict each other")
    if a.slc_test and a.no_slc_test:
        p.error("--slc-test and --no-slc-test contradict each other")
    if a.allow_drive and a.no_extra_drives:
        p.error("--allow-drive and --no-extra-drives contradict each other")
    a.components = comps

    a.overrides = {}
    for tp in a.tool_path:
        if "=" not in tp:
            p.error(f"--tool-path expects NAME=PATH, got {tp!r}")
        k, v = tp.split("=", 1)
        a.overrides[k.strip()] = os.path.abspath(os.path.expanduser(v.strip()))
    if a.disk_size is None:
        a.disk_size = "1G" if a.quick else "2G"   # fallback only; the run plan picks the real size
    if "disk" in comps and not os.path.isdir(a.disk_path):
        p.error(f"--disk-path {a.disk_path} is not a directory")
    if a.interval < 0.25:
        p.error("--interval must be at least 0.25 s")
    if not is_tty() and not a.yes:
        a.no_install = True
    return a


def print_gpus(hw) -> None:
    if not hw.gpus:
        return
    print(bold("\nGraphics found:"))
    for g in sorted(hw.gpus, key=lambda g: not g.primary):
        mem = (f"{(g.vram_total or 0) / 2**30:.0f} GiB VRAM" if g.kind != "integrated"
               else f"{(g.vram_total or 0) / 2**20:.0f} MiB borrowed from system RAM")
        tag = green("  <- benchmarked") if g.primary and len(hw.gpus) > 1 else ""
        print(f"  {g.name or g.vendor:<28} {g.kind_label:<42} {dim(mem)}{tag}")
    kinds = {g.kind for g in hw.gpus}
    if {"integrated", "discrete"} <= kinds:
        print(dim("  Two entries is normal: your CPU has its own small graphics chip in addition to your "
                  "graphics card.\n  All GPU benchmarks and GPU charts use the graphics card."))


DISRUPTIVE = {
    "nic_selftest": "NIC hardware self-test (ethtool -t {ifaces} offline): runs the network card's built-in "
                    "diagnostics. The link usually drops for a few seconds, so downloads, calls or SSH "
                    "sessions may stall or disconnect. Needs root.",
    "netem": "Latency emulation (tc netem on lo, ~{secs} s): adds {rtts} ms of artificial round-trip delay "
             "to this PC's loopback interface to test TCP over long distances. While it runs, programs "
             "talking to local services (127.0.0.1) are slowed by the same delay; your real network is "
             "not touched. Removed automatically, even on Ctrl+C. Needs root.",
}


def network_offers(tools, np: dict) -> tuple[list, dict]:
    """(offers, decisions already made because a test can't run here)."""
    from suite.bench.netlocal import nic_supports_test
    offers, out = [], {}
    eth = T.avail(tools, "ethtool")
    label = "NIC self-test"
    if eth:
        sup = [i for i in np.get("interfaces", []) if nic_supports_test(eth, i)]
        if sup:
            offers.append(CONSENT.Offer("nic_selftest", label, "disruptive",
                                        DISRUPTIVE["nic_selftest"].format(ifaces=", ".join(sup)), needs_root=True))
        else:
            out |= CONSENT.not_offered("nic_selftest", label, "disruptive",
                                       "no adapter's driver supports the ethtool self-test")
    else:
        out |= CONSENT.not_offered("nic_selftest", label, "disruptive", "ethtool not installed")
    label = "latency emulation on lo"
    has_netem = run(["modinfo", "-n", "sch_netem"], timeout=5).ok or os.path.exists("/sys/module/sch_netem")
    if T.avail(tools, "iproute2") and T.avail(tools, "iperf3") and has_netem:
        rtts = np.get("netem_rtts") or [20]
        offers.append(CONSENT.Offer("netem", label, "disruptive", DISRUPTIVE["netem"].format(
            rtts=" / ".join(map(str, rtts)), secs=len(rtts) * (int(np.get("netem_secs") or 15) + 5)), needs_root=True))
    else:
        out |= CONSENT.not_offered("netem", label, "disruptive", "needs iperf3, tc and the sch_netem kernel module")
    return offers, out


def _primary_disks(args) -> list[str]:
    return HW.block_device_for_path(args.disk_path).get("disks") or []


def _drive_write_bytes(dp: dict, t: dict) -> int:
    size = DISK.parse_size(str(dp.get("file_size") or "1G"))
    try:
        size = min(size, int(os.statvfs(t["path"]).f_bavail * os.statvfs(t["path"]).f_frsize * 0.8))
    except OSError:
        pass
    return size + DISK.parse_size(str(dp.get("randwrite_io_size") or "0"))


def setup_consent(args, tools, pre_plan: dict) -> dict:
    """Ask, once at the start, before every test that reaches beyond this run's own scratch space:
    disruptive network tests, test files on drives other than --disk-path, the SLC wear test."""
    out: dict = {}
    if "net" in pre_plan:
        offers, out = network_offers(tools, pre_plan["net"])
        out |= CONSENT.decide(offers, args)
    dp = pre_plan.get("disk")
    if dp:
        primary = set(_primary_disks(args))
        tested = []
        drive_offers = []
        for t in dp.get("targets", []):
            if not t.get("path"):
                continue
            t["info"] = CONSENT.drive_info((t.get("disks") or ["?"])[0])
            if primary & set(t.get("disks") or []):
                tested.append(t)          # the --disk-path drive: the run's own drive, no question
            else:
                drive_offers.append((t, CONSENT.drive_offer(t, _drive_write_bytes(dp, t))))
        out |= CONSENT.decide([o for _, o in drive_offers], args)
        tested += [t for t, o in drive_offers if out[o.key]["granted"]]
        if args.quick:
            for t in tested:
                d = (t.get("disks") or ["?"])[0]
                out |= CONSENT.not_offered(CONSENT.slc_key(d), f"SLC cache test on {d}", "high_wear",
                                           "quick run")
        else:
            slc = []
            for t in tested:
                try:
                    st = os.statvfs(t["path"])
                    free = st.f_bavail * st.f_frsize
                except OSError:
                    continue
                cap = CONSENT.slc_cap(free)
                t["slc_cap"] = cap
                slc.append(CONSENT.slc_offer(t, cap))
            out |= CONSENT.decide(slc, args)
    return out


def apply_drive_consent(plan: dict, consent: dict, pre_plan: dict, args) -> None:
    """Carry the start-up decisions into the final disk plan: drives you declined become skipped
    targets (with the reason); agreed SLC tests get their write cap."""
    dp = plan.get("disk")
    if not dp:
        return
    pre = {tuple(t.get("disks") or []): t for t in (pre_plan.get("disk") or {}).get("targets", [])}
    primary = set(_primary_disks(args))
    for t in dp.get("targets", []):
        disk = (t.get("disks") or ["?"])[0]
        p = pre.get(tuple(t.get("disks") or []), {})
        t["info"] = p.get("info") or t.get("info")
        if t.get("path") and not primary & set(t.get("disks") or []):
            c = consent.get(CONSENT.drive_key(disk))
            if not c or not c["granted"]:
                t["skip"] = "writing to this drive needs your OK: " + (c["why"] if c else "not asked")
                t["path"] = None
                continue
        s = consent.get(CONSENT.slc_key(disk))
        if t.get("path") and s and s["granted"] and p.get("slc_cap"):
            t["slc_cap"] = p["slc_cap"]


SUDO_STOP = threading.Event()


def setup_sudo(args, tools, extra: list[str] | None = None) -> bool:
    root_tools = [t.key for t in tools if t.needs_root and t.available] + (extra or [])
    if not root_tools or args.no_sudo:
        return False
    if run(["sudo", "-n", "true"], timeout=5).ok:
        ok = True
    elif is_tty() and ask(f"{', '.join(root_tools)} need root (RAM sticks, drive health, CPU power, the "
                          "network tests you agreed to). Use sudo?", "yn", "y") == "y":
        ok = subprocess.call(["sudo", "-v"]) == 0
    else:
        ok = False
    if ok:
        def keepalive():
            while not SUDO_STOP.wait(60):   # refresh sudo's timestamp until the run ends
                subprocess.call(["sudo", "-n", "-v"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        SUDO_STOP.clear()
        threading.Thread(target=keepalive, name="sudo-keepalive", daemon=True).start()
    return ok


def idle_phase(ctx, name: str, title: str, secs: float) -> None:
    with ctx.phase(name, "system", title) as ph:
        ph.extra["no_results_expected"] = True
        if name == "cooldown":   # how hot things start depends on which benchmarks ran before it
            ph.extra["settings"] = {"after": ",".join(sorted(ctx.args.components)), "secs": int(secs)}
        end = time.monotonic() + secs
        while time.monotonic() < end:
            time.sleep(0.5)

        def summarise():
            rows = [r for r in ctx.sampler.snapshot() if r.get("phase") == name]
            for col, label, unit in (("cpu_temp", "CPU temp", "°C"), ("gpu0_junction", "GPU hotspot", "°C"),
                                     ("gpu0_edge", "GPU edge", "°C"), ("cpu_mhz_avg", "CPU clock", "MHz"),
                                     ("cpu_load", "CPU load", "%")):
                v = [r[col] for r in rows if isinstance(r.get(col), (int, float))]
                if v:
                    tail = v[-max(3, len(v) // 3):]
                    ph.add(f"{label} ({'end' if name == 'cooldown' else 'avg'})",
                           sum(tail) / len(tail) if name == "cooldown" else sum(v) / len(v), unit, "sensors",
                           better="info")
            if name == "cooldown":
                base = next((p for p in ctx.phases if p.name == "idle"), None)
                base_t = next((r["value"] for r in (base.results if base else [])
                               if r["metric"].startswith("CPU temp")), None)
                if base_t is not None:
                    hit = next((r["t"] for r in rows if (r.get("cpu_temp") or 999) <= base_t + 3), None)
                    if hit is not None:
                        ph.add("CPU time to idle+3 °C", hit - rows[0]["t"], "s", "sensors", better="lower")
                    else:
                        ph.note(f"CPU did not return within 3 °C of idle ({base_t:.0f} °C) in {secs:.0f} s")
        ph.post.append(summarise)


def finalize_findings(phases, samples, thresholds, specs, checks):
    findings, verdict = throttle.analyse(phases, samples, thresholds, specs)
    extra = CC.as_findings(checks)
    if extra:
        order = {"throttling": 0, "warning": 1, "info": 2, "ok": 3}
        findings = sorted(findings + extra, key=lambda f: order.get(f["severity"], 9))
        n = len(extra)
        verdict += f"; {n} tool disagreement{'s' if n != 1 else ''} (see Cross-checks)"
    return findings, verdict


def _read(path: str) -> str:
    with open(path, errors="replace") as f:
        return f.read()


def _load_samples(path: str) -> list[dict]:
    import csv
    rows = []
    try:
        with open(path, newline="") as f:
            for r in csv.DictReader(f):
                row = {}
                for k, v in r.items():
                    if k in ("time", "phase"):
                        row[k] = v
                    elif v in ("", None):
                        row[k] = None
                    else:
                        try:
                            row[k] = float(v)
                        except ValueError:
                            row[k] = v
                rows.append(row)
    except OSError:
        pass
    return rows


def _reparse(data: dict, raw_dir: str) -> None:
    """Re-read raw tool output with the current parsers (fixes for runs made by older versions)."""
    from suite.bench.common import num as _num, strip_ansi
    from suite.bench import gpu as G
    cores = (data.get("specs", {}).get("cpu") or {}).get("cores")
    threads = (data.get("specs", {}).get("cpu") or {}).get("threads")
    gname = next((g.get("name") for g in data.get("specs", {}).get("gpu", {}).get("gpus", []) if g.get("primary")), None)
    gpci = next((g.get("pci") for g in data.get("specs", {}).get("gpu", {}).get("gpus", []) if g.get("primary")), None)

    def has(ph, tool, metric):
        return any(r["tool"] == tool and r["metric"] == metric for r in ph["results"])

    def add(ph, metric, value, unit, tool, better="higher", **kw):
        if value is not None and not has(ph, tool, metric):
            r = {"metric": metric, "value": round(float(value), 3), "unit": unit, "tool": tool, "better": better}
            r.update({k: v for k, v in kw.items() if v})
            ph["results"].append(r)

    for ph in data.get("phases", []):
        ph.setdefault("failed_tools", [])

        def raw(n: str) -> str:
            return os.path.join(raw_dir, f"{n}.txt")
        if ph["name"] in ("cpu_single", "cpu_multi") and os.path.exists(raw(f"{ph['name']}_ycruncher")):
            out = strip_ansi(_read(raw(f"{ph['name']}_ycruncher")))
            secs = _num(r"Total Computation Time:\s*([\d.]+)\s*seconds", out)
            size = re.search(r"bench (\S+)", out)
            if secs:
                ph["notes"] = [n for n in ph["notes"] if not n.startswith("y-cruncher failed")]
                add(ph, f"pi {size.group(1) if size else '?'} time", secs, "s", "y-cruncher", "lower")
                eff = _num(r"Multi-core Efficiency:\s*([\d.]+)\s*%", out)
                if ph["name"] == "cpu_multi" and eff:
                    add(ph, "multi-core efficiency", eff, "%", "y-cruncher", "info")
                if ph["status"] == "partial" and not any("failed" in n for n in ph["notes"]):
                    ph["status"] = "ok"
        if ph["name"] == "cpu_multi" and cores:
            x = next((r["value"] for r in ph["results"] if r["metric"] == "scaling vs 1 thread"), None)
            ph["results"] = [r for r in ph["results"] if r["metric"] != "scaling efficiency"]
            if x:
                add(ph, "scaling efficiency per core", 100 * x / cores, "%", "sysbench", "info")
                if threads and threads > cores:
                    add(ph, "SMT uplift", 100 * (x / cores - 1), "%", "sysbench", "info")
        if ph["name"] == "mem":
            sweep = (ph.get("extra") or {}).get("sysbench_sweep")
            if sweep:   # rebuild the sweep's rows with the current analysis
                ph["results"] = [r for r in ph["results"] if r["tool"] != "sysbench"]
                mem.add_sweep_results(lambda m, v, u, t, better="higher", **kw: add(ph, m, v, u, t, better, **kw),
                                      sweep)
            for r in ph["results"]:
                if r["tool"] == "sysbench" and not sweep:
                    r["confidence"] = "low"   # pre-sweep runs: fixed 1 MiB shared block = CPU cache
                elif r["tool"] == "STREAM-style":
                    r["confidence"] = "high"
        if ph["name"] == "gpu_sustained" and os.path.exists(raw("gpu_sustained_furmark")):
            f = G.parse_furmark(_read(raw("gpu_sustained_furmark")), gname)
            add(ph, "avg FPS", f.get("fps_avg"), "FPS", "furmark")
            add(ph, "min FPS", f.get("fps_min"), "FPS", "furmark")
            add(ph, "max FPS", f.get("fps_max"), "FPS", "furmark")
            add(ph, "max GPU temperature (FurMark's sensor)", f.get("max_temp"), "°C", "furmark", "info")
            add(ph, "max core clock (FurMark's sensor)", f.get("max_clock"), "MHz", "furmark", "info")
        if ph["name"] in ("gpu_graphics", "gpu_sustained", "gpu_compute"):
            ph.setdefault("extra", {})["vendor_monitor"] = G.monitor_findings(raw_dir, ph["name"], gpci)
        if ph.get("component") == "disk" and "job" not in ph.get("extra", {}):
            ph.setdefault("extra", {})["job"] = ph["name"].rsplit("_", 1)[-1]
        if ph["name"] == "net" and not (ph.get("extra") or {}).get("steps"):
            _reparse_net(ph, raw_dir, add)
        tgt = (ph.get("extra") or {}).get("target")
        if ph.get("component") == "disk" and tgt and tgt.get("path") and "stack" not in tgt \
                and os.path.isdir(tgt["path"]):
            tgt["stack"] = HW.storage_stack(tgt["path"])
        if ph["name"] == "gpu_compute" and os.path.exists(raw("gpu_compute_clpeak")) and not ph["results"]:
            # clpeak 3.x output (older versions of this script couldn't parse it); keep only the
            # benchmarked GPU - an unrestricted fallback run also covered the iGPU and the CPU
            res = G.clpeak3_parse(_read(raw("gpu_compute_clpeak")))
            key = (gname or "").lower().replace("amd radeon ", "").replace("nvidia geforce ", "")
            res = {d: v for d, v in res.items() if key and key in d.lower()}
            if res:
                for dev, v in res.items():
                    api = dev.split(":", 1)[0]
                    for k, label, unit in G.CLPEAK3_METRICS:
                        add(ph, f"{label} ({api})", v.get(k), unit, "clpeak")
                ph["extra"]["all_devices"] = res
                ph["failed_tools"] = [t for t in ph.get("failed_tools", []) if t.get("tool") != "clpeak"]
                ph["notes"] = [n for n in ph["notes"] if not n.startswith("clpeak failed")] + [
                    "re-parsed clpeak 3.x output; this run's clpeak also benchmarked the iGPU and CPU "
                    "(fixed: now only the graphics card runs)"]
                ph["status"] = "ok"


def _raw_result(path: str):
    """Last command recorded in a raw/<name>.txt file -> CmdResult."""
    from suite.util import CmdResult
    txt = _read(path)
    blocks = txt.split("\n$ ")
    last = blocks[-1].lstrip("$ ")
    m = re.match(r"(.*)\n# exit=(-?\d+) timed_out=(\w+)\n", last)
    if not m:
        return CmdResult([], 1, last, "")
    body = last[m.end():]
    out, _, err = body.partition("\n# --- stderr ---\n")
    return CmdResult(m.group(1).split(), int(m.group(2)), out, err, timed_out=m.group(3) == "True")


def _reparse_net(ph: dict, raw_dir: str, add) -> None:
    """Rebuild the step log of a network phase from its raw files (runs made before steps existed)."""
    from suite.bench import net as NET

    class _P:   # the bits of a Phase the net helpers use
        extra = {"steps": []}

        def add(self, metric, value, unit, tool, better="higher"):
            add(ph, metric, value, unit, tool, better)
    P = _P()
    P.extra = {"steps": []}
    host = (ph.get("extra", {}).get("settings") or {}).get("host") or ph["title"].rsplit(" ", 1)[-1]
    rt = ph.get("extra", {}).get("route") or {}
    NET._step(P, "route", "Route to server", "ok" if rt.get("iface") else "skipped",
              f"via {rt['iface']} (from the run plan; gateway not recorded by this run)" if rt.get("iface")
              else "not recorded by this run")
    ping_raw = os.path.join(raw_dir, "net_ping.txt")
    if os.path.exists(ping_raw):
        ph["results"] = [r for r in ph["results"] if r["tool"] != "ping"]   # re-derived below

        class _C:
            def exec(self, *a, **k):
                return _raw_result(ping_raw)
        NET._ping_step(_C(), P, host, 0)
    NET._step(P, "arp", "Link-layer neighbour (ARP)", "skipped", "not recorded by this run (added in 0.3.1-2)")
    first = True
    for fn in sorted(os.listdir(raw_dir), key=lambda f: (int(re.sub(r"\D", "", f) or 0), "download" in f)):
        m = re.match(r"net_iperf3_(upload|download)_(\d+)\.txt$", fn)
        if not m:
            continue
        r = _raw_result(os.path.join(raw_dir, fn))
        try:
            data = json.loads(r.stdout[r.stdout.index("{"):r.stdout.rindex("}") + 1])
        except ValueError:
            data = {}
        label, n = m.group(1), int(m.group(2))
        tag = "1 stream" if n == 1 else f"{n} streams"
        if first:
            first = False
            if NET._connect_step(P, host, data, data.get("error") or "", r):
                si = NET.server_info(data)
                NET._step(P, "server_info", "Server identity", "ok" if si.get("system") else "skipped",
                          f"{si.get('version')} on {si['system']}" if si.get("system") else
                          "not requested by this run (added in 0.3.1-2), so the server's OS is unknown",
                          os=NET.server_os(si.get("system")))
                ph["extra"]["server_os"] = NET.server_os(si.get("system"))
        end = data.get("end") or {}
        rx = (end.get("sum_received") or {}).get("bits_per_second")
        retr = (end.get("sum_sent") or {}).get("retransmits")
        NET._step(P, f"iperf3_{label}_{n}", f"iperf3 {label}, {tag}", "ok" if rx else "failed",
                  (f"{rx / 1e6:.0f} Mbit/s" + (f", {retr} retransmits" if retr is not None else "")) if rx
                  else (data.get("error") or r.describe_failure() or "no result"))
        if label == "upload" and rx:
            NET.tcp_rtt(P.add, end, tag)
    ph["extra"]["steps"] = P.extra["steps"]
    bad = [s["step"] for s in P.extra["steps"] if s["status"] == "failed"]
    ph["notes"] = [n for n in ph["notes"] if "ping" not in n and not n.startswith("failed step")]
    if bad:
        ph["notes"].append("failed step(s): " + ", ".join(bad) + " - see Network test steps")
        if ph.get("status") == "ok":
            ph["status"] = "partial"


def reanalyse(run_dir: str, args) -> int:
    run_dir = os.path.abspath(run_dir)
    path = os.path.join(run_dir, "report.json")
    try:
        with open(path) as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        error(f"cannot read {path}: {e}")
        return 1
    samples = _load_samples(os.path.join(run_dir, "samples.csv"))
    _reparse(data, os.path.join(run_dir, "raw"))
    phases = data.get("phases", [])
    specs = data.get("specs", {})
    mem = specs.get("memory", {})
    if mem.get("dimms"):
        mem.update(SPECS.theoretical_bandwidth(mem["dimms"]))
    plan = data.get("plan") or {}
    if not plan.get("cpu") and specs.get("cpu"):
        plan["cpu"] = {"cores": specs["cpu"].get("cores"), "threads": specs["cpu"].get("threads")}
    # settings that decide whether a result can be compared with the previous run (older versions
    # didn't record them; the plan has them)
    gp = plan.get("gpu") or {}

    def res_s(k: str) -> str:
        return "x".join(map(str, gp.get(k) or [])) or "default"
    for ph in phases:
        ex = ph.setdefault("extra", {})
        if "settings" in ex or not plan:
            continue
        if ph["name"] == "gpu_graphics" and gp:
            ex["settings"] = {"resolution": res_s("resolution"), "vkmark_size": res_s("vkmark_size")}
        elif ph["name"] == "gpu_sustained" and gp:
            ex["settings"] = {"resolution": res_s("resolution"), "secs": gp.get("sustained_secs")}
        elif ph["name"] == "mem" and plan.get("mem"):
            ex["settings"] = {"stream_elements": plan["mem"].get("stream_elements"),
                              "sysbench_secs": plan["mem"].get("sysbench_secs")}   # runs before 0.4.1
        elif ph["name"] == "cooldown":
            # the duration wasn't recorded by this run: leave it unknown rather than guess
            ex["settings"] = {"after": ",".join(sorted(data.get("meta", {}).get("components") or [])),
                              "secs": None}
        elif ph.get("component") == "disk" and plan.get("disk") and ex.get("target", {}).get("file_size"):
            dp, st = plan["disk"], ex["target"].get("stack") or {}
            secs = dp.get("seqwrite_secs") if ex.get("job") == "seqwrite" else dp.get("other_secs")
            ex["settings"] = {"file_size": ex["target"]["file_size"], "secs": secs, "fs": st.get("fs"),
                              "encrypted": st.get("encrypted")}
    prev = previous_run(os.path.dirname(run_dir), run_dir, bool(data.get("meta", {}).get("quick")), older_only=True,
                        components=data.get("meta", {}).get("components"))
    data["previous_run"] = (prev or {}).get("meta", {}).get("started")
    data["comparison"] = compare(prev, phases)
    data["crosschecks"] = CC.analyse(phases, samples, specs, plan)
    data["findings"], data["verdict"] = finalize_findings(phases, samples, data.get("thresholds", {}), specs,
                                                          data["crosschecks"])
    data["sensor_stats"] = throttle.sensor_stats(phases, samples, data.get("columns", []))
    ledger = data.get("ledger")
    if ledger is None:   # runs from older versions: infer which tools ran from their raw output files
        ledger = {}
        keys = sorted((t["tool"] for t in data.get("tools", [])), key=len, reverse=True)
        for fn in sorted(os.listdir(os.path.join(run_dir, "raw"))):
            stem = fn.rsplit(".", 1)[0].replace("ycruncher", "y-cruncher")
            key = next((k for k in keys if stem.endswith("_" + k) or f"_{k}_" in stem), None)
            if key:
                size = os.path.getsize(os.path.join(run_dir, "raw", fn))
                e = ledger.setdefault(key, {"attempts": 0, "ok": 0, "phases": [], "skipped": []})
                e["attempts"] += 1
                e["ok"] += size > 200
    data["coverage"] = build_coverage(data.get("tools", []), phases, ledger,
                                      data.get("meta", {}).get("components", []))
    data.setdefault("meta", {})["reanalysed"] = datetime.now().isoformat(timespec="seconds")
    write_json(path, data)
    atomic_write(os.path.join(run_dir, "report.md"), MD.render(data))
    atomic_write(os.path.join(run_dir, "report.html"), HTML.render(data, samples))
    info(f"re-analysed {run_dir}")
    print(bold("Verdict: ") + (data["verdict"] or ""))
    for f in data["findings"]:
        if f["severity"] in ("throttling", "warning"):
            print(f"  {f['severity'].upper():<11} {f['component']}: {f['title']}")
    return 0


def main(argv=None) -> int:
    # make sure Ctrl-C raises KeyboardInterrupt even if the parent shell set SIGINT to "ignore"
    signal.signal(signal.SIGINT, signal.default_int_handler)
    args = parse_args(argv)
    if args.reanalyse:
        return reanalyse(args.reanalyse, args)
    print(bold(f"hwbench {VERSION}") + dim(f"  ({'quick' if args.quick else 'full'} run, components: "
                                           f"{', '.join(sorted(args.components))})"))

    # ------------------------------------------------------------ 1. detection (read-only)
    hw = HW.detect()
    tools = T.build_registry()

    def redetect():
        T.detect(tools, hw, args.components, args.overrides, args.iperf)

    redetect()
    print_gpus(hw)
    T.print_table(tools)

    # ------------------------------------------------------------ 2. installs (nothing written yet)
    try:
        installed = installer.resolve(tools, redetect, args.yes, args.no_install, args.yes_aur)
    except installer.RequiredToolsMissing as e:
        error(str(e))
        error("aborting - nothing was written to disk.")
        return 1
    except KeyboardInterrupt:
        error("aborted - nothing was written to disk.")
        return 130
    if installed:
        info("installed: " + ", ".join(installed))
        T.print_table(tools)

    # consent needs the network and disk plans; both only read sysfs / ip / mounts (no disk writes)
    pre_plan = {}
    if "net" in args.components:
        pre_plan["net"] = PLAN.net_plan(args, args.quick, tools)
    if "disk" in args.components:
        pre_plan["disk"] = PLAN.disk_plan(args, args.quick, PLAN.mem_total())
    consent = setup_consent(args, tools, pre_plan)
    sudo = setup_sudo(args, tools, [v["label"] for v in consent.values() if v.get("granted") and v.get("needs_root")])

    # ------------------------------------------------------------ 3. run setup (first disk writes)
    started = datetime.now()
    stamp = started.strftime("%Y-%m-%d_%H%M%S")
    run_dir = os.path.join(args.results_dir, stamp)
    raw_dir = os.path.join(run_dir, "raw")
    os.makedirs(raw_dir, exist_ok=True)
    work_dir = cleanup.make_dir(prefix="hwbench-")

    info("collecting hardware specs...")
    specs = SPECS.collect(hw, tools, sudo)
    plan = PLAN.build(hw, specs, tools, args)
    apply_drive_consent(plan, consent, pre_plan, args)
    if consent:
        plan["consent"] = {v["label"]: ("yes" if v["granted"] else "no") + f" - {v['why']}" for v in consent.values()}
    models = {d.get("name"): d.get("model") for d in specs.get("storage", {}).get("disks", [])}
    targets = (plan.get("disk") or {}).get("targets", [])
    for t in targets:
        if t.get("disks"):
            t["model"] = models.get(t["disks"][0])
    if targets:
        info("drives to benchmark: " + ", ".join(
            f"{'/'.join(t.get('disks') or [])} -> {t['path']}" if t.get("path") else
            f"{'/'.join(t.get('disks') or [])} (skipped: {t.get('skip')})" for t in targets))
    disk_devs = [d for t in targets if t.get("path") for d in [t.get("dev"), *t.get("disks", [])] if d]
    sampler = Sampler(hw, os.path.join(run_dir, "samples.csv"), args.interval,
                      extra_disks=list(dict.fromkeys(disk_devs)))

    state = {"status": "running", "findings": [], "verdict": None, "finished": None, "crosschecks": []}
    prev = previous_run(args.results_dir, run_dir, args.quick, components=args.components)

    def build() -> dict:
        phases = [p.as_dict() for p in ctx.phases]
        samples = sampler.snapshot()
        return {
            "meta": {"tool": "hwbench", "version": VERSION, "hostname": specs["system"].get("hostname"),
                     "started": started.strftime("%Y-%m-%d %H:%M:%S"), "finished": state["finished"], "status": state["status"],
                     "quick": args.quick, "components": sorted(args.components), "sudo": sudo,
                     "argv": sys.argv[1:], "run_dir": run_dir},
            "verdict": state["verdict"],
            "findings": state["findings"],
            "specs": specs,
            "tools": [t.as_dict() for t in tools],
            "installed_this_run": installed,
            "thresholds": sampler.thresholds,
            "phases": phases,
            "sensor_stats": throttle.sensor_stats(phases, samples, sampler.columns),
            "columns": sampler.columns,
            "previous_run": (prev or {}).get("meta", {}).get("started"),
            "comparison": compare(prev, phases),
            "plan": plan,
            "crosschecks": state["crosschecks"],
            "coverage": build_coverage([t.as_dict() for t in tools], phases, ctx.ledger, sorted(args.components)),
            "ledger": ctx.ledger,
        }

    def write_reports() -> None:
        data = build()
        write_json(os.path.join(run_dir, "report.json"), data)
        atomic_write(os.path.join(run_dir, "report.md"), MD.render(data))

    writer = ReportWriter(write_reports)
    ctx = Context(args, tools, hw, sampler, work_dir, raw_dir, on_change=writer.poke)
    ctx.sudo = sudo
    ctx.plan = plan
    ctx.consent = consent

    info(f"results: {run_dir}")
    info(f"live reports (updated after every phase): {os.path.join(run_dir, 'report.md')}")
    sampler.start()
    writer.start()
    ctx.start_status()
    comps = args.components

    # ------------------------------------------------------------ 4. benchmarks
    try:
        time.sleep(min(2.0, args.interval * 2))
        idle_phase(ctx, "idle", "Idle baseline", ctx.dur(20, 60))
        if "cpu" in comps:
            single = guarded(cpu.run_single, ctx)
            guarded(cpu.run_multi, ctx, single)
            guarded(cpu.run_sustained, ctx)
        if "mem" in comps:
            guarded(mem.run_mem, ctx)
        if "disk" in comps:
            guarded(disk.run_disk, ctx, targets)
        if "gpu" in comps:
            if not hw.gpus:
                ctx.skipped_phase("gpu_graphics", "gpu", "GPU graphics", "no GPU detected")
            else:
                guarded(gpu.run_graphics, ctx)
                guarded(gpu.run_compute, ctx)
                guarded(gpu.run_sustained, ctx)
        if "net" in comps:
            guarded(netlocal.run_local, ctx)   # always: this PC + its default gateway
            if args.iperf:                     # only to a server the user named
                if T.avail(tools, "iperf3"):
                    guarded(net.run_net, ctx, args.iperf)
                else:
                    ctx.skipped_phase("net", "net", f"Network to {args.iperf}", "iperf3 not installed")
        idle_phase(ctx, "cooldown", "Cooldown", ctx.dur(20, 60))
        state["status"] = "complete"
    except KeyboardInterrupt:
        state["status"] = "interrupted"
        print()
        warn("interrupted - stopping and writing reports with what was collected...")
    except Exception as e:  # unexpected bug: still produce reports
        state["status"] = f"error: {e}"
        error(f"unexpected error: {e}")
        import traceback
        traceback.print_exc()

    # ------------------------------------------------------------ 5. finalise
    try:
        ctx.stop_status()
        sampler.stop()
        state["finished"] = datetime.now().isoformat(timespec="seconds")
        phases = [p.as_dict() for p in ctx.phases]
        samples = sampler.snapshot()
        state["crosschecks"] = CC.analyse(phases, samples, specs, plan)
        state["findings"], state["verdict"] = finalize_findings(phases, samples, sampler.thresholds, specs,
                                                                state["crosschecks"])
        if state["status"] != "complete":
            state["verdict"] += f" (incomplete run: {state['status']})"
        writer.stop()       # final synchronous MD/JSON write
        data = build()
        html_path = os.path.join(run_dir, "report.html")
        atomic_write(html_path, HTML.render(data, sampler.snapshot()))
    except KeyboardInterrupt:
        warn("interrupted again during report writing; some reports may be incomplete")
        html_path = None
    finally:
        cleanup.cleanup()
        SUDO_STOP.set()

    # ------------------------------------------------------------ 6. summary
    print()
    sev_color = {"throttling": red, "warning": yellow, "ok": green}
    v = state["verdict"] or "no verdict"
    sevs = {f["severity"] for f in state["findings"]}
    colour = red if "throttling" in sevs else yellow if "warning" in sevs else green
    print(bold("Verdict: ") + colour(v))
    for f in state["findings"]:
        if f["severity"] in ("throttling", "warning"):
            print(f"  {sev_color[f['severity']](f['severity'].upper()):<20} {f['component']}: {f['title']}")
    missing_opt = [t for t in tools if t.status == T.DECLINED]
    if missing_opt:
        pkgs = sorted({t.package for t in missing_opt if t.package})
        aur = sorted({t.key for t in missing_opt if not t.package})
        print(dim(f"\nSkipped optional tools: {', '.join(t.key for t in missing_opt)}"))
        if pkgs:
            print(dim(f"  install later with: sudo pacman -S {' '.join(pkgs)}"))
        if aur:
            print(dim(f"  AUR / manual: {', '.join(aur)}"))
    print()
    info(f"report (markdown): {os.path.join(run_dir, 'report.md')}")
    info(f"report (json):     {os.path.join(run_dir, 'report.json')}")
    if html_path:
        info(f"report (html):     {html_path}")
        if not args.no_open and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            try:
                subprocess.Popen(["xdg-open", html_path], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
            except OSError:
                pass
    return 0 if state["status"] == "complete" else (130 if state["status"] == "interrupted" else 1)


if __name__ == "__main__":
    sys.exit(main())
