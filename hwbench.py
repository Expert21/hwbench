#!/usr/bin/env python3
"""hwbench - log your hardware, benchmark it, record temperatures and flag throttling.

    python3 hwbench.py            # full run (~45-60 min)
    python3 hwbench.py --quick    # quick run (~10 min)
    python3 hwbench.py --help
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import signal
import statistics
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
from suite import lock as LOCK, recovery as RECOVERY  # noqa: E402
from suite import preflight as PRE  # noqa: E402
from suite.bench import disk as DISK  # noqa: E402
from suite.bench import cpu, disk, gpu, mem, net, netlocal  # noqa: E402
from suite.report import html as HTML, md as MD  # noqa: E402
from suite.report.json_out import (atomic_write, write_json, comparable_runs, pick_previous,  # noqa: E402
                                   previous_label, compare, SCHEMA_VERSION)  # noqa: E402
from suite.analysis import analyse_run  # noqa: E402
from suite.reanalyse import reanalyse  # noqa: E402
from suite.runner import Context, ReportWriter, guarded, build_coverage  # noqa: E402
from suite.sensors import Sampler  # noqa: E402
from suite.util import info, warn, error, bold, green, red, yellow, dim, is_tty, ask, run  # noqa: E402

COMPONENTS = ("cpu", "mem", "disk", "gpu", "net")


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        prog="hwbench", description="Hardware inventory, benchmarks, temperature logging and throttle detection.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Linux tool pools: required tools must be present (you'll be offered an install); optional and\n"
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
                   help="benchmark the drive holding this directory. Windows and Linux quick runs default to the "
                        "program directory. Linux full runs can use additional writable drives.")
    p.add_argument("--disk-size", default=None,
                   help="test file size (Windows: 256M quick / 1G full. Linux: 1G quick / up to 16G full)")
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
    p.add_argument("--repeat", type=int, default=1, metavar="N",
                   help="run the short tests (sysbench CPU, 7-Zip, y-cruncher, STREAM, fio reads, clpeak) N times "
                        "and report the median with its spread (1-5, default 1; within-run spread is always shown)")
    p.add_argument("--leftovers", action="store_true",
                   help="only list what earlier runs that didn't finish left behind (run folders, scratch files, "
                        "processes, a network delay on lo), then exit; writes nothing")
    p.add_argument("--version", action="version", version=f"hwbench {VERSION}")
    a = p.parse_args(argv)
    a.disk_path_given = a.disk_path is not None
    a.disk_size_given = a.disk_size is not None
    if a.disk_path is None:
        a.disk_path = HERE

    comps = set(COMPONENTS)
    if a.only:
        comps = {c.strip() for c in a.only.split(",") if c.strip()}
    skipped = {c.strip() for c in (a.skip or "").split(",") if c.strip()}
    comps -= skipped
    bad = (comps | skipped) - set(COMPONENTS)
    if bad:
        p.error(f"unknown component(s): {', '.join(sorted(bad))}")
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
    if not 1 <= a.repeat <= 5:
        p.error("--repeat must be between 1 and 5")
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
    from suite.bench.netlocal import nic_test_support
    offers, out = [], {}
    eth = T.avail(tools, "ethtool")
    label = "NIC self-test"
    if eth:
        info_ = {i: nic_test_support(eth, i) for i in np.get("interfaces", [])}
        sup = [i for i, (ok, _drv) in info_.items() if ok]
        if sup:
            offers.append(CONSENT.Offer("nic_selftest", label, "disruptive",
                                        DISRUPTIVE["nic_selftest"].format(ifaces=", ".join(sup)), needs_root=True))
        else:
            drivers = ", ".join(f"{i}: {drv or '?'}" for i, (_ok, drv) in info_.items())
            out |= CONSENT.not_offered("nic_selftest", label, "disruptive",
                                       "no adapter's driver supports the ethtool self-test" +
                                       (f" ({drivers})" if drivers else ""))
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
    """What the default tests write to one drive: the sequential write (one pass over the test file,
    or seqwrite_io_size if larger) plus the random-write amount."""
    size = DISK.parse_size(str(dp.get("file_size") or "1G"))
    try:
        st = os.statvfs(t["path"])
        size = min(size, int(st.f_bavail * st.f_frsize * 0.8))
    except OSError:
        pass
    seq = max(size, DISK.parse_size(str(dp.get("seqwrite_io_size") or size)))
    return seq + DISK.parse_size(str(dp.get("randwrite_io_size") or "0"))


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
    skipped = [v for v in out.values() if str(v.get("why", "")).startswith("not offered")]
    if skipped:   # say why a test you might expect wasn't asked about
        print(dim("  not asked about:"))
        for v in skipped:
            print(dim(f"    {v['label']}: {v['why'][len('not offered: '):]}"))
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


def setup_sudo(args, tools, extra: list[str] | None = None) -> tuple[bool, str]:
    """(sudo usable, why) - the why goes in the report, so a skipped root test says what happened."""
    root_tools = [t.key for t in tools if t.needs_root and t.available] + (extra or [])
    if not root_tools:
        return False, "not needed"
    if args.no_sudo:
        return False, "--no-sudo"
    if run(["sudo", "-n", "true"], timeout=5).ok:
        ok, why = True, "already authorised"
    elif not is_tty():
        ok, why = False, "no terminal to ask for the password"
    elif ask(f"{', '.join(root_tools)} need root (RAM sticks, drive health, CPU power, the "
             "network tests you agreed to). Use sudo?", "yn", "y") != "y":
        ok, why = False, "you answered no to sudo"
    else:
        ok = subprocess.call(["sudo", "-v"]) == 0
        why = "password entered" if ok else "the sudo password wasn't accepted (or was cancelled)"
    if ok:
        def keepalive():
            while not SUDO_STOP.wait(60):   # refresh sudo's timestamp until the run ends
                subprocess.call(["sudo", "-n", "-v"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        SUDO_STOP.clear()
        threading.Thread(target=keepalive, name="sudo-keepalive", daemon=True).start()
    return ok, why


def idle_phase(ctx, name: str, title: str, secs: float) -> None:
    with ctx.phase(name, "system", title) as ph:
        ph.extra["no_results_expected"] = True
        if name == "cooldown":   # how hot things start depends on which benchmarks ran before it
            ph.extra["settings"] = {"after": ",".join(sorted(ctx.args.components)), "secs": int(secs)}
        time.sleep(secs)   # one interruptible wait (Ctrl+C still lands here)

        def summarise():
            rows = [r for r in ctx.sampler.rows_of(name) if not r.get("mixed")]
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


def planned_phases(comps, targets: list[dict], hw, args) -> list[tuple[str, str, str]]:
    """(name, component, title) of the phases this run expects, in run order (for "pending" rows)."""
    out = [("idle", "system", "Idle baseline")]
    if "cpu" in comps:
        out += [("cpu_single", "cpu", "CPU single-thread"), ("cpu_multi", "cpu", "CPU multi-thread")]
    if "mem" in comps:
        out.append(("mem", "mem", "Memory bandwidth"))
    if "disk" in comps:
        for t in targets:
            if t.get("path"):
                lab = (t.get("disks") or [t.get("dev") or "disk"])[0]
                out += [(f"disk_{lab}_{job}", "disk", f"Storage {lab}: {job}")
                        for job in ("seqwrite", "seqread", "randread", "randwrite")]
    if "gpu" in comps and hw.gpus:
        out += [("gpu_graphics", "gpu", "GPU graphics"), ("gpu_compute", "gpu", "GPU compute")]
    if "net" in comps:
        out.append(("net_local", "net", "Local network (no server)"))
        if args.iperf:
            out.append(("net", "net", f"Network to {args.iperf}"))
    if "cpu" in comps:
        out.append(("cpu_sustained", "cpu", "CPU sustained load"))
    if "gpu" in comps and hw.gpus:
        out.append(("gpu_sustained", "gpu", "GPU sustained load"))
    out.append(("cooldown", "system", "Cooldown"))
    return out


REPORT_FIXED = 10 * 2 ** 20   # reports, raw tool output and specs, besides the logs that grow with time
SAMPLE_BYTES_S = 2_000       # samples.csv per second of run
GPU_MONITOR_BYTES_S = 35_000  # amdgpu_top --json: ~35 KB per 1 s sample (most of a 58 MB full run)


def report_space(args) -> tuple[int, int, str]:
    """(bytes the run folder will likely need, bytes free there, the existing dir checked)."""
    secs = (25 if args.quick else 90) * 60 * max(1, args.repeat) ** 0.5
    gpu_secs = (5 if args.quick else 20) * 60 if "gpu" in args.components else 0
    need = int(REPORT_FIXED + SAMPLE_BYTES_S * secs + GPU_MONITOR_BYTES_S * gpu_secs)
    d = os.path.abspath(args.results_dir)
    while not os.path.isdir(d) and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return need, shutil.disk_usage(d).free, d


def run_preflight(args, hw, tools, pre_plan: dict) -> dict | None:
    """Read-only check of how busy and how power-configured the PC is; warns, never blocks."""
    disks = list(_primary_disks(args)) if "disk" in args.components else []
    for t in (pre_plan.get("disk") or {}).get("targets", []):
        disks += [d for d in t.get("disks") or [] if d not in disks]
    info(f"pre-flight check ({PRE.SECS:.0f} s: background load, power settings)...")
    try:
        pre = PRE.collect(hw, SPECS.cpu_info(tools), disks)
    except (OSError, ValueError) as e:
        warn(f"pre-flight check failed: {e}")
        return None
    for line in PRE.summary_lines(pre):
        print(dim("  " + line))
    for f in PRE.findings(pre):
        (warn if f["severity"] == "warning" else info)(f"{f['title']}: {f['detail']}")
    return pre


SETTLE_MARGIN = 3.0   # °C above the idle baseline that counts as "cooled down"


def settle(ctx, before: str, title: str, cols: tuple[str, ...]) -> None:
    """Wait until the given temperatures are back within SETTLE_MARGIN of the idle baseline, so a
    sustained test doesn't start already heat-soaked by the phase before it. Capped; never fails."""
    idle_rows = [r for r in ctx.sampler.rows_of("idle") if not r.get("mixed")]
    base = {}
    for c in cols:
        v = [r[c] for r in idle_rows if isinstance(r.get(c), (int, float))]
        if v:
            base[c] = statistics.median(v)
    if not base:
        return   # no idle baseline (or no sensors): nothing to wait for
    cap = ctx.dur(60, 180)
    with ctx.phase(f"settle_{before}", "system", f"Cooling down before {title}") as ph:
        ph.extra["no_results_expected"] = True

        def now() -> dict:
            lt = ctx.sampler.latest or {}
            return {c: lt[c] for c in base if isinstance(lt.get(c), (int, float))}

        start, t0 = now(), time.monotonic()
        reached = False
        while time.monotonic() - t0 < cap:
            cur = now()
            if cur and all(cur[c] <= base[c] + SETTLE_MARGIN for c in cur):
                reached = True
                break
            time.sleep(1.0)
        waited, end = time.monotonic() - t0, now()
        ph.extra["settle"] = {"idle": base, "start": start, "end": end, "waited_s": round(waited, 1),
                              "reached": reached, "margin_c": SETTLE_MARGIN, "cap_s": cap}
        ph.add("wait time", waited, "s", "sensors", better="info")
        if not reached:
            over = ", ".join(f"{c} {end[c] - base[c]:+.0f} °C" for c in end)
            ph.note(f"still warm after {cap:.0f} s; {title} started above idle ({over})")


_RUN_DIR_MADE = False   # set right before the first disk write


def main(argv=None) -> int:
    # make sure Ctrl-C raises KeyboardInterrupt even if the parent shell set SIGINT to "ignore"
    signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        return _main(argv)
    except KeyboardInterrupt:
        if _RUN_DIR_MADE:   # the run's own handlers write the reports; this is a second Ctrl+C
            raise
        error("aborted - nothing was written to disk.")
        return 130
    finally:
        LOCK.release()


def _main(argv=None) -> int:
    global _RUN_DIR_MADE
    _RUN_DIR_MADE = False
    args = parse_args(argv)
    if args.reanalyse:
        return reanalyse(args.reanalyse, args)
    windows = sys.platform == "win32"
    if windows:
        from suite import windows as WIN
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(errors="backslashreplace")
    elif not sys.platform.startswith("linux"):
        error(f"unsupported operating system: {sys.platform}. hwbench supports Linux and Windows.")
        return 1
    cleanup.install_signal_handlers()
    try:
        ok, holder = LOCK.acquire()
    except OSError as e:
        error(f"could not acquire the run lock: {e}")
        return 1
    if not ok:
        error(f"another hwbench run is in progress (pid {holder or '?'}); one run at a time "
              "- two would measure each other. Nothing was written.")
        return 1
    leftovers = RECOVERY.scan(args.results_dir, RECOVERY.roots([args.disk_path]))
    if args.leftovers:
        RECOVERY.print_scan(leftovers)
        return 0 if RECOVERY.empty(leftovers) else 1
    if not RECOVERY.empty(leftovers):
        RECOVERY.print_scan(leftovers)
        info("these get cleaned up once the run starts")
    print(bold(f"hwbench {VERSION}") + dim(f"  ({'Windows' if windows else 'Linux'}, {'quick' if args.quick else 'full'} run, components: "
                                           f"{', '.join(sorted(args.components))})"))

    if windows:
        info("collecting hardware specs...")
        hw = WIN.detect()
        tools = WIN.registry(args.components)
        specs = WIN.collect(hw)
        try:
            plan = WIN.build_plan(args, specs)
        except (ValueError, OverflowError) as e:
            error(f"invalid Windows run plan: {e}")
            return 1
        installed, consent = [], {}
        sudo, sudo_why = False, "Windows workloads run with the caller's permissions"
        remove_netem = False
        info(WIN.THERMALS)
        for requested, reason in (
            (args.allow_drive, "extra drive testing"),
            (args.slc_test, "SLC cache testing"),
            (args.allow_disruptive, "disruptive network testing"),
            (args.tool_path, "external tool overrides"),
        ):
            if requested:
                warn(f"{reason} is unavailable on Windows")
    else:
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
        remove_netem = bool(leftovers["netem"]) and is_tty() and ask(
            f"A run that was killed left a network delay on lo ({leftovers['netem']}): every program talking to "
            "this PC over localhost is slowed by it. Remove it (needs sudo)?", "yn", "y") == "y"
        root_extra = [v["label"] for v in consent.values() if v.get("granted") and v.get("needs_root")]
        root_extra += ["removing the leftover delay on lo"] if remove_netem else []
        root_extra += ["stopping a leftover root monitor"] if any(p["owner"] == "root" for p in leftovers["procs"]) else []
        sudo, sudo_why = setup_sudo(args, tools, root_extra)
        lost = [v["label"] for v in consent.values() if v.get("granted") and v.get("needs_root")]
        if not sudo and lost:   # say it now, not 3 minutes later in the step log
            warn(f"without sudo ({sudo_why}), these tests you agreed to will be skipped: {', '.join(lost)}")
        pre = run_preflight(args, hw, tools, pre_plan)
    need, free, where = report_space(args)
    if free < need:
        error(f"not enough space for the reports in {where}: needs ~{need >> 20} MB, {free >> 20} MB free. "
              "Free some space or pass --results-dir. Nothing was written.")
        return 1
    if free < 3 * need:
        warn(f"little space for the reports in {where}: needs ~{need >> 20} MB, {free >> 20} MB free")

    # ------------------------------------------------------------ 3. run setup (first disk writes)
    started = datetime.now()
    stamp = started.strftime("%Y-%m-%d_%H%M%S")
    run_dir = os.path.join(args.results_dir, stamp)
    raw_dir = os.path.join(run_dir, "raw")
    _RUN_DIR_MADE = True
    os.environ[RECOVERY.ENV] = stamp   # every tool started from here on carries it (see suite/recovery.py)
    recovered = RECOVERY.fix(leftovers, sudo, remove_netem) if not RECOVERY.empty(leftovers) else []
    os.makedirs(raw_dir, exist_ok=True)
    cleanup.set_console_log(os.path.join(run_dir, "console.log"))
    work_dir = cleanup.make_dir(prefix="hwbench-")

    if not windows:
        info("collecting hardware specs...")
        specs = SPECS.collect(hw, tools, sudo)
        specs["preflight"] = pre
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
            f"{'/'.join(t['disks'])} -> {t['path']}" if t.get('disks') and t.get('path') else
            t['path'] if t.get('path') else
            f"{'/'.join(t.get('disks') or [])} (skipped: {t.get('skip')})" for t in targets))
    disk_devs = [d for t in targets if t.get("path") for d in [t.get("dev"), *t.get("disks", [])] if d]
    sampler_class = WIN.WindowsSampler if windows else Sampler
    sampler = sampler_class(hw, os.path.join(run_dir, "samples.csv"), args.interval,
                      extra_disks=list(dict.fromkeys(disk_devs)))

    state = {"status": "running", "findings": [], "verdict": None, "finished": None, "crosschecks": [],
             "history": {}}
    prev_runs = comparable_runs(args.results_dir, run_dir, args.quick)

    planned = WIN.planned_phases(args) if windows else planned_phases(args.components, targets, hw, args)
    idle_secs = (3 if args.quick else 10) if windows else (20 if args.quick else 60)

    def build() -> dict:
        phases = [p.as_dict() for p in ctx.phases]
        if state["status"] == "running":   # live reports also show what is still to come
            seen = {p["name"] for p in phases}
            phases += [{"name": n, "component": c, "title": t, "status": "pending", "t_start": None, "t_end": None,
                        "results": [], "notes": [], "extra": {}, "failed_tools": []}
                       for n, c, t in planned
                       if not any(n == x or n.startswith(x + "_") for x in seen)]   # disk_X skipped -> its jobs too
        samples = sampler.snapshot()
        picked = pick_previous(prev_runs, phases, args.components)
        prev_when, prev_per_phase = previous_label(picked)
        return {
            "meta": {"tool": "hwbench", "version": VERSION, "hostname": specs["system"].get("hostname"),
                     "os": "windows" if windows else "linux",
                     "started": started.strftime("%Y-%m-%d %H:%M:%S"), "finished": state["finished"], "status": state["status"],
                     "quick": args.quick, "components": sorted(args.components), "sudo": sudo, "sudo_why": sudo_why,
                     "argv": sys.argv[1:], "run_dir": run_dir, "recovered": recovered, "schema_version": SCHEMA_VERSION,
                     "rules_version": throttle.RULES_VERSION,
                     "telemetry": {**sampler.telemetry(), "report_writes": writer.stats()}},
            "verdict": state["verdict"],
            "findings": state["findings"],
            "specs": specs,
            "tools": [t.as_dict() for t in tools],
            "installed_this_run": installed,
            "thresholds": sampler.thresholds,
            "phases": phases,
            "sensor_stats": throttle.sensor_stats(phases, samples, sampler.columns),
            "columns": sampler.columns,
            "previous_run": prev_when,
            "previous_runs": prev_per_phase,
            "comparison": compare(picked, phases),
            "history": state["history"],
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
    ctx.sudo, ctx.sudo_why = sudo, sudo_why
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
        idle_phase(ctx, "idle", "Idle baseline", idle_secs)
        if windows:
            for name, component, title in planned[1:-1]:
                if component in WIN.UNSUPPORTED:
                    ctx.skipped_phase(name, component, title, WIN.UNSUPPORTED[component], kind="unsupported")
                elif component == "cpu":
                    guarded(WIN.run_cpu, ctx, name, title)
                elif component == "mem":
                    guarded(WIN.run_mem, ctx)
                elif component == "disk":
                    guarded(WIN.run_disk, ctx)
        else:
            # short "fresh" tests first, while everything is cool; the sustained heat-soak tests last,
            # each after a settle gate, so no short test inherits heat from a long one
            if "cpu" in comps:
                single = guarded(cpu.run_single, ctx)
                guarded(cpu.run_multi, ctx, single)
            if "mem" in comps:
                guarded(mem.run_mem, ctx)
            if "disk" in comps:
                guarded(disk.run_disk, ctx, targets)
            gpu_ok = "gpu" in comps and bool(hw.gpus)
            if "gpu" in comps and not hw.gpus:
                ctx.skipped_phase("gpu_graphics", "gpu", "GPU graphics", "no GPU detected", kind="unsupported")
            if gpu_ok:
                guarded(gpu.run_graphics, ctx)
                guarded(gpu.run_compute, ctx)
            if "net" in comps:
                guarded(netlocal.run_local, ctx)   # always: this PC + its default gateway
                if args.iperf:                     # only to a server the user named
                    if T.avail(tools, "iperf3"):
                        guarded(net.run_net, ctx, args.iperf)
                    else:
                        ctx.skipped_phase("net", "net", f"Network to {args.iperf}", "iperf3 not installed",
                                          kind="unsupported")
            if "cpu" in comps:
                settle(ctx, "cpu_sustained", "CPU sustained load", ("cpu_temp",))
                guarded(cpu.run_sustained, ctx)
            if gpu_ok:
                settle(ctx, "gpu_sustained", "GPU sustained load", ("gpu0_edge", "cpu_temp"))
                guarded(gpu.run_sustained, ctx)
        idle_phase(ctx, "cooldown", "Cooldown", idle_secs)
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
        writer.stop()       # last live write; the analysed reports below replace it
        samples = sampler.snapshot()
        data = build()
        try:
            analyse_run(data, samples, args.results_dir, run_dir, older_only=False)
        except Exception as e:   # a bug in the analysis must not cost the measurements: write them anyway
            import traceback
            traceback.print_exc()
            error(f"analysis failed ({type(e).__name__}: {e}); reports contain the raw results only - "
                  f"fix and run: python3 hwbench.py --reanalyse {run_dir}")
            data["verdict"] = f"Analysis failed ({type(e).__name__}); re-run with --reanalyse"
        state["findings"], state["verdict"] = data.get("findings") or [], data["verdict"]
        write_json(os.path.join(run_dir, "report.json"), data)
        atomic_write(os.path.join(run_dir, "report.md"), MD.render(data))
        html_path = os.path.join(run_dir, "report.html")
        atomic_write(html_path, HTML.render(data, samples))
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
        if not args.no_open and windows:
            try:
                os.startfile(html_path)
            except OSError:
                pass
        elif not args.no_open and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            try:
                # without the run tag: the browser outlives the run and isn't a leftover (suite/recovery.py)
                env = {k: v for k, v in os.environ.items() if k != RECOVERY.ENV}
                subprocess.Popen(["xdg-open", html_path], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True, env=env)
            except OSError:
                pass
    return 0 if state["status"] == "complete" else (130 if state["status"] == "interrupted" else 1)


if __name__ == "__main__":
    sys.exit(main())
