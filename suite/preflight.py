"""Pre-flight audit: how busy and how configured the PC is just before the benchmarks start.

Read-only (nothing is written to disk) and never blocking: a busy or power-saving PC is warned about,
listed in the report, and the run goes on.
"""

from __future__ import annotations

import glob
import os
import re
import time

from .util import read, run

SECS = 5.0
BUSY_CPU = 10.0     # % of all CPUs
BUSY_DISK = 5.0     # MB/s read + write on a tested drive
BUSY_GPU = 10.0     # % (amdgpu gpu_busy_percent)
TOP_N = 5

POWER_SAVING_EPP = ("power", "balance_power")


def _cpu_times() -> tuple[int, int]:
    with open("/proc/stat") as f:
        v = [int(x) for x in f.readline().split()[1:]]
    idle = v[3] + (v[4] if len(v) > 4 else 0)
    return idle, sum(v[:8])


def _disk_sectors(disks: list[str]) -> dict[str, int]:
    out = {}
    try:
        with open("/proc/diskstats") as f:
            for line in f:
                p = line.split()
                if len(p) > 9 and p[2] in disks:
                    out[p[2]] = int(p[5]) + int(p[9])   # sectors read + written (512 bytes each)
    except OSError:
        pass
    return out


def _proc_ticks() -> dict[int, tuple[str, int]]:
    out = {}
    for d in glob.glob("/proc/[0-9]*/stat"):
        try:
            with open(d) as f:
                s = f.read()
        except OSError:
            continue
        # comm is in parentheses and may contain spaces; the fields after it are space-separated
        r = s.rfind(")")
        f_ = s[r + 2:].split()
        try:
            out[int(s[:s.find(" ")])] = (s[s.find("(") + 1:r], int(f_[11]) + int(f_[12]))
        except (ValueError, IndexError):
            continue
    return out


def _gpu_busy_path(hw) -> str | None:
    g = getattr(hw, "primary_gpu", None)
    p = f"/sys/bus/pci/devices/{g.pci}/gpu_busy_percent" if g and getattr(g, "pci", None) else None
    return p if p and os.path.exists(p) else None


def background_load(hw, disks: list[str], secs: float = SECS) -> dict:
    """CPU %, per-drive MB/s and GPU % over `secs`, plus the processes that used the most CPU."""
    gpu_path = _gpu_busy_path(hw)
    hz = os.sysconf("SC_CLK_TCK")
    i0, t0 = _cpu_times()
    d0 = _disk_sectors(disks)
    p0 = _proc_ticks()
    m0 = time.monotonic()
    gpu = []
    while time.monotonic() - m0 < secs:
        if gpu_path:
            v = read(gpu_path)
            if v and v.isdigit():
                gpu.append(int(v))
        time.sleep(0.5)
    dt = time.monotonic() - m0
    i1, t1 = _cpu_times()
    d1 = _disk_sectors(disks)
    p1 = _proc_ticks()
    cpu = 100 * (1 - (i1 - i0) / (t1 - t0)) if t1 > t0 else None
    disk = {d: round((d1[d] - d0[d]) * 512 / dt / 1e6, 1) for d in d1 if d in d0}
    ncpu = os.cpu_count() or 1
    by_name: dict[str, list[float]] = {}
    for pid, (comm, ticks) in p1.items():
        if pid in p0 and p0[pid][0] == comm and pid != os.getpid():
            # share of the whole CPU, like the total; processes with the same name are added up
            by_name.setdefault(comm, []).append(100 * (ticks - p0[pid][1]) / hz / dt / ncpu)
    top = [{"name": n, "count": len(v), "cpu_pct": round(sum(v), 1)} for n, v in by_name.items() if sum(v) >= 0.5]
    top.sort(key=lambda x: -x["cpu_pct"])
    return {"secs": round(dt, 1), "cpu_pct": None if cpu is None else round(cpu, 1), "disk_mbs": disk,
            "gpu_pct": round(sum(gpu) / len(gpu), 1) if gpu else None, "top": top[:TOP_N]}


def power_settings(cpu_specs: dict) -> dict:
    """Power-related settings: the CPU fields specs.py already read, plus the platform power profile."""
    out = {k: cpu_specs.get(k) for k in ("scaling_driver", "governor", "epp", "boost_enabled", "frequency_caps")}
    prof = read("/sys/firmware/acpi/platform_profile")
    if not prof:
        r = run(["powerprofilesctl", "get"], timeout=5)
        prof = r.stdout.strip() if r.ok else None
    out["power_profile"] = prof or None
    return out


def mitigations() -> dict:
    """Counts of CPU vulnerability states, and the mitigations= boot option (only that option is kept:
    the rest of the kernel command line can hold disk IDs)."""
    counts = {"mitigated": 0, "vulnerable": 0, "not_affected": 0, "other": 0}
    for p in glob.glob("/sys/devices/system/cpu/vulnerabilities/*"):
        v = (read(p) or "").lower()
        k = ("not_affected" if v.startswith("not affected") else "vulnerable" if v.startswith("vulnerable")
             else "mitigated" if v.startswith("mitigation") else "other")
        counts[k] += 1
    m = re.search(r"(?:^|\s)mitigations=(\S+)", read("/proc/cmdline") or "")
    return {"counts": counts, "boot_option": m.group(1) if m else None}


def memory_state() -> dict:
    vals = {}
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                k, v = line.split(":", 1)
                if k in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree"):
                    vals[k] = int(v.split()[0]) * 1024
    except (OSError, ValueError):
        pass
    return {"available_bytes": vals.get("MemAvailable"), "total_bytes": vals.get("MemTotal"),
            "swap_used_bytes": (vals["SwapTotal"] - vals["SwapFree"]) if "SwapTotal" in vals else None}


def collect(hw, cpu_specs: dict, disks: list[str], secs: float = SECS) -> dict:
    return {"load": background_load(hw, disks, secs), "power": power_settings(cpu_specs),
            "mitigations": mitigations(), "memory": memory_state()}


def _proc(p: dict) -> str:
    return p["name"] + (f" ×{p['count']}" if p.get("count", 1) > 1 else "")


def busy_reasons(pre: dict) -> list[str]:
    ld = pre.get("load") or {}
    out = []
    if (ld.get("cpu_pct") or 0) > BUSY_CPU:
        out.append(f"CPU {ld['cpu_pct']:.0f}% busy")
    for d, mbs in (ld.get("disk_mbs") or {}).items():
        if mbs > BUSY_DISK:
            out.append(f"{d} {mbs:.0f} MB/s of other I/O")
    if (ld.get("gpu_pct") or 0) > BUSY_GPU:
        out.append(f"GPU {ld['gpu_pct']:.0f}% busy")
    return out


def findings(pre: dict | None) -> list[dict]:
    """Findings in throttle.py's shape (component, severity, title, detail, phase, t)."""
    if not pre:
        return []

    def f(sev, title, detail, rule, **evidence):
        # pre-flight findings are direct reads of settings / counters: confirmed observations
        return {"component": "System", "severity": sev, "title": title, "detail": detail, "phase": None,
                "t": None, "rule": f"preflight.{rule}", "confidence": "confirmed",
                "evidence": {k: v for k, v in evidence.items() if v is not None}}
    out = []
    busy = busy_reasons(pre)
    if busy:
        top = ", ".join(f"{_proc(p)} {p['cpu_pct']:.0f}%" for p in (pre["load"].get("top") or [])[:3])
        out.append(f("warning", "PC was busy when the run started",
                     f"{'; '.join(busy)} over {pre['load'].get('secs', SECS):.0f} s"
                     + (f" (top: {top})" if top else "") + ". Results may be lower than normal; close those "
                     "programs for cleaner numbers.", "busy", cpu_pct=pre["load"].get("cpu_pct"),
                     disk_mbs=pre["load"].get("disk_mbs") or None, gpu_pct=pre["load"].get("gpu_pct"),
                     cpu_threshold_pct=BUSY_CPU, disk_threshold_mbs=BUSY_DISK, gpu_threshold_pct=BUSY_GPU))
    pw = pre.get("power") or {}
    if pw.get("epp") in POWER_SAVING_EPP:
        out.append(f("warning", "CPU is set to save power",
                     f"energy performance preference is '{pw['epp']}'; clocks ramp up more slowly and may "
                     "stay lower. Use the 'performance' or 'balanced' power profile for benchmarking.", "epp", epp=pw["epp"]))
    if pw.get("governor") == "powersave" and "epp" not in (pw.get("scaling_driver") or ""):
        out.append(f("warning", "CPU governor is 'powersave'",
                     f"with the {pw.get('scaling_driver') or 'current'} driver this keeps clocks low.", "governor",
                     governor="powersave", driver=pw.get("scaling_driver")))
    if pw.get("boost_enabled") is False:
        out.append(f("warning", "CPU boost is off", "the CPU can't go above its base clock in this run.",
                     "boost_off", boost_enabled=False))
    if pw.get("frequency_caps"):
        c = pw["frequency_caps"][0]
        out.append(f("warning", "CPU frequency is capped",
                     f"{len(pw['frequency_caps'])} core group(s) limited, e.g. {c['policy']} to "
                     f"{c['scaling_max_mhz']} MHz of {c['hw_max_mhz']} MHz.", "freq_cap",
                     scaling_max_mhz=c["scaling_max_mhz"], hw_max_mhz=c["hw_max_mhz"]))
    if (pw.get("power_profile") or "") in ("power-saver", "low-power", "quiet"):
        out.append(f("warning", f"Power profile is '{pw['power_profile']}'",
                     "the system is set to save power; results will be lower.", "power_profile",
                     profile=pw["power_profile"]))
    mem = pre.get("memory") or {}
    if (mem.get("swap_used_bytes") or 0) > 256 * 2 ** 20:
        out.append(f("info", "Swap was in use before the run",
                     f"{mem['swap_used_bytes'] / 2 ** 30:.1f} GiB swapped out; memory-heavy tests may push "
                     "more out.", "swap", swap_used_bytes=mem["swap_used_bytes"]))
    mit = pre.get("mitigations") or {}
    if mit.get("boot_option") == "off":
        out.append(f("info", "CPU security mitigations are off (mitigations=off)",
                     "results will be higher than on a default kernel; keep in mind when comparing.",
                     "mitigations_off", boot_option="off"))
    return out


def summary_lines(pre: dict | None) -> list[str]:
    """Short human lines for the reports' "Before the run" block."""
    if not pre:
        return []
    ld, pw, mit, mem = (pre.get(k) or {} for k in ("load", "power", "mitigations", "memory"))
    lines = []
    parts = [f"CPU {ld['cpu_pct']:.0f}%" if ld.get("cpu_pct") is not None else None,
             f"GPU {ld['gpu_pct']:.0f}%" if ld.get("gpu_pct") is not None else None]
    parts += [f"{d} {v:.1f} MB/s" for d, v in (ld.get("disk_mbs") or {}).items()]
    lines.append(f"Background load over {ld.get('secs', SECS):.0f} s: " + ", ".join(p for p in parts if p))
    if ld.get("top"):
        lines.append("Busiest processes: " + ", ".join(f"{_proc(p)} {p['cpu_pct']:.1f}%" for p in ld["top"]))
    lines.append("Power: " + ", ".join(f"{k} {v}" for k, v in (
        ("driver", pw.get("scaling_driver")), ("governor", pw.get("governor")), ("EPP", pw.get("epp")),
        ("profile", pw.get("power_profile")),
        ("boost", None if pw.get("boost_enabled") is None else ("on" if pw["boost_enabled"] else "off"))) if v))
    c = mit.get("counts") or {}
    lines.append(f"CPU vulnerabilities: {c.get('mitigated', 0)} mitigated, {c.get('vulnerable', 0)} vulnerable, "
                 f"{c.get('not_affected', 0)} not affected"
                 + (f" (mitigations={mit['boot_option']})" if mit.get("boot_option") else ""))
    if mem.get("available_bytes"):
        lines.append(f"Memory: {mem['available_bytes'] / 2 ** 30:.1f} GiB available"
                     + (f", {mem['swap_used_bytes'] / 2 ** 30:.1f} GiB swap used"
                        if mem.get("swap_used_bytes") else ""))
    return lines
