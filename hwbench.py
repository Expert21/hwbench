#!/usr/bin/env python3
"""hwbench - log your hardware, benchmark it, record temperatures and flag throttling.

    python3 hwbench.py            # full run (~20-30 min)
    python3 hwbench.py --quick    # quick run (~8-10 min)
    python3 hwbench.py --help
"""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime

sys.dont_write_bytecode = True   # "nothing written to disk" includes __pycache__
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from suite import VERSION, cleanup, hw as HW, installer, specs as SPECS, throttle  # noqa: E402
from suite import tools as T  # noqa: E402
from suite.bench import cpu, disk, gpu, mem, net  # noqa: E402
from suite.report import html as HTML, md as MD  # noqa: E402
from suite.report.json_out import atomic_write, write_json, previous_run, compare  # noqa: E402
from suite.runner import Context, ReportWriter, guarded  # noqa: E402
from suite.sensors import Sampler  # noqa: E402
from suite.util import info, warn, error, bold, green, red, yellow, dim, is_tty, ask, run  # noqa: E402

COMPONENTS = ("cpu", "mem", "disk", "gpu", "net")


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        prog="hwbench", description="Hardware inventory, benchmarks, temperature logging and throttle detection.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Tool pools: required tools must be present (you'll be offered an install); optional and\n"
               "hardware-specific tools are used when available. Results go to results/<timestamp>/.")
    p.add_argument("--quick", action="store_true", help="shorter tests (~8-10 min instead of ~20-30)")
    p.add_argument("--only", metavar="LIST", help=f"comma list of components to run ({','.join(COMPONENTS)})")
    p.add_argument("--skip", metavar="LIST", help="comma list of components to skip")
    p.add_argument("--iperf", metavar="HOST", help="run iperf3 network test against an iperf3 server")
    p.add_argument("--disk-path", default=HERE, help="directory on the drive to benchmark (default: this folder)")
    p.add_argument("--disk-size", default=None, help="fio test file size (default 1G quick / 2G full)")
    p.add_argument("--tool-path", action="append", default=[], metavar="NAME=PATH",
                   help="use a manually downloaded tool binary, e.g. furmark=/opt/FurMark2/furmark")
    p.add_argument("--results-dir", default=os.path.join(HERE, "results"), help="where run folders are created")
    p.add_argument("--interval", type=float, default=1.0, help="sensor sampling interval in seconds")
    p.add_argument("--yes", "-y", action="store_true", help="install missing tools without asking")
    p.add_argument("--no-install", action="store_true", help="never install; missing required tools = error")
    p.add_argument("--no-sudo", action="store_true", help="don't ask for sudo for root-only extras")
    p.add_argument("--no-open", action="store_true", help="don't open the HTML report at the end")
    p.add_argument("--version", action="version", version=f"hwbench {VERSION}")
    a = p.parse_args(argv)

    comps = set(COMPONENTS)
    if a.only:
        comps = {c.strip() for c in a.only.split(",") if c.strip()}
    if a.skip:
        comps -= {c.strip() for c in a.skip.split(",")}
    bad = comps - set(COMPONENTS)
    if bad:
        p.error(f"unknown component(s): {', '.join(sorted(bad))}")
    if not a.iperf:
        comps.discard("net")
    elif "net" not in comps and not a.skip:
        comps.add("net")
    a.components = comps

    a.overrides = {}
    for tp in a.tool_path:
        if "=" not in tp:
            p.error(f"--tool-path expects NAME=PATH, got {tp!r}")
        k, v = tp.split("=", 1)
        a.overrides[k.strip()] = os.path.abspath(os.path.expanduser(v.strip()))
    if a.disk_size is None:
        a.disk_size = "1G" if a.quick else "2G"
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


def setup_sudo(args, tools) -> bool:
    root_tools = [t.key for t in tools if t.needs_root and t.available]
    if not root_tools or args.no_sudo:
        return False
    if run(["sudo", "-n", "true"], timeout=5).ok:
        ok = True
    elif is_tty() and ask(f"{', '.join(root_tools)} need root for extra detail (RAM sticks, drive health, "
                          "CPU power). Use sudo?", "yn", "y") == "y":
        ok = subprocess.call(["sudo", "-v"]) == 0
    else:
        ok = False
    if ok:
        def keepalive():
            while True:
                time.sleep(60)
                subprocess.call(["sudo", "-n", "-v"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        threading.Thread(target=keepalive, daemon=True).start()
    return ok


def idle_phase(ctx, name: str, title: str, secs: float) -> None:
    with ctx.phase(name, "system", title) as ph:
        ph.extra["no_results_expected"] = True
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


def main(argv=None) -> int:
    # make sure Ctrl-C raises KeyboardInterrupt even if the parent shell set SIGINT to "ignore"
    signal.signal(signal.SIGINT, signal.default_int_handler)
    args = parse_args(argv)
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
        installed = installer.resolve(tools, redetect, args.yes, args.no_install)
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

    sudo = setup_sudo(args, tools)

    # ------------------------------------------------------------ 3. run setup (first disk writes)
    started = datetime.now()
    stamp = started.strftime("%Y-%m-%d_%H%M%S")
    run_dir = os.path.join(args.results_dir, stamp)
    raw_dir = os.path.join(run_dir, "raw")
    os.makedirs(raw_dir, exist_ok=True)
    work_dir = cleanup.make_dir(prefix="hwbench-")

    target = HW.block_device_for_path(args.disk_path) if "disk" in args.components else {"dev": None, "disks": []}
    sampler = Sampler(hw, os.path.join(run_dir, "samples.csv"), args.interval,
                      extra_disks=[d for d in [target.get("dev"), *target.get("disks", [])] if d])

    info("collecting hardware specs...")
    specs = SPECS.collect(hw, tools, sudo)

    state = {"status": "running", "findings": [], "verdict": None, "finished": None}
    prev = previous_run(args.results_dir, run_dir, args.quick)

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
        }

    def write_reports() -> None:
        data = build()
        write_json(os.path.join(run_dir, "report.json"), data)
        atomic_write(os.path.join(run_dir, "report.md"), MD.render(data))

    writer = ReportWriter(write_reports)
    ctx = Context(args, tools, hw, sampler, work_dir, raw_dir, on_change=writer.poke)
    ctx.sudo = sudo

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
            guarded(disk.run_disk, ctx, target)
        if "gpu" in comps:
            if not hw.gpus:
                ctx.skipped_phase("gpu_graphics", "gpu", "GPU graphics", "no GPU detected")
            else:
                guarded(gpu.run_graphics, ctx)
                guarded(gpu.run_compute, ctx)
                guarded(gpu.run_sustained, ctx)
        if "net" in comps:
            if T.avail(tools, "iperf3"):
                guarded(net.run_net, ctx, args.iperf)
            else:
                ctx.skipped_phase("net", "net", "Network throughput", "iperf3 not installed")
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
        state["findings"], state["verdict"] = throttle.analyse(phases, sampler.snapshot(),
                                                               sampler.thresholds, specs)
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

    # ------------------------------------------------------------ 6. summary
    print()
    sev_color = {"throttling": red, "warning": yellow, "ok": green}
    v = state["verdict"] or "no verdict"
    print(bold("Verdict: ") + (red(v) if v.startswith("Throttling") else yellow(v) if "warning" in v else green(v)))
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
