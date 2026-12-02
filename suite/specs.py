"""Hardware inventory. Every source is best effort; failures are recorded, never fatal."""

from __future__ import annotations

import glob
import json
import os
import platform
import re

from . import tools as T
from .hw import Hardware, pcie_link
from .util import read, read_int, run, slurp


def _sudo_ok() -> bool:
    return run(["sudo", "-n", "true"], timeout=5).ok


def cpu_info(tools: list[T.Tool]) -> dict:
    out: dict = {}
    lscpu = T.avail(tools, "lscpu")
    if lscpu:
        r = run([lscpu, "-J"], timeout=10)
        if r.ok:
            try:
                fields = {}
                for e in json.loads(r.stdout).get("lscpu", []):
                    fields[e["field"].rstrip(":")] = e.get("data")
                    for c in e.get("children", []) or []:
                        fields[c["field"].rstrip(":")] = c.get("data")
                out["model"] = fields.get("Model name")
                out["vendor"] = fields.get("Vendor ID")
                out["architecture"] = fields.get("Architecture")
                threads = int(fields.get("CPU(s)", 0) or 0)
                tpc = int(fields.get("Thread(s) per core", 1) or 1)
                cps = int(fields.get("Core(s) per socket", 0) or 0)
                sockets = int(fields.get("Socket(s)", 1) or 1)
                out["cores"] = cps * sockets if cps else threads // max(tpc, 1)
                out["threads"] = threads
                out["sockets"] = sockets
                out["max_mhz"] = float(fields["CPU max MHz"]) if fields.get("CPU max MHz") else None
                out["min_mhz"] = float(fields["CPU min MHz"]) if fields.get("CPU min MHz") else None
                for k in ("L1d", "L1i", "L2", "L3"):
                    v = fields.get(f"{k} cache") or fields.get(k)
                    if v:
                        out[f"cache_{k.lower()}"] = v
                flags = (fields.get("Flags") or "").split()
                out["isa_highlights"] = [f for f in ("avx2", "avx512f", "avx512_bf16", "avx_vnni",
                                                     "sha_ni", "aes") if f in flags]
                out["virtualization"] = fields.get("Virtualization")
            except (ValueError, KeyError, TypeError) as e:
                out["lscpu_error"] = str(e)
        else:
            out["lscpu_error"] = r.describe_failure()

    pol = "/sys/devices/system/cpu/cpufreq/policy0"
    out["scaling_driver"] = read(f"{pol}/scaling_driver")
    out["governor"] = read(f"{pol}/scaling_governor")
    out["epp"] = read(f"{pol}/energy_performance_preference")
    boost = read("/sys/devices/system/cpu/cpufreq/boost")
    if boost is None:
        nt = read("/sys/devices/system/cpu/intel_pstate/no_turbo")
        boost = None if nt is None else str(1 - int(nt))
    out["boost_enabled"] = None if boost is None else boost == "1"
    # caps: any core whose scaling_max is below its hardware max
    caps = []
    for p in sorted(glob.glob("/sys/devices/system/cpu/cpufreq/policy*")):
        smax, hmax = read_int(f"{p}/scaling_max_freq"), read_int(f"{p}/cpuinfo_max_freq")
        if smax and hmax and smax < hmax * 0.98:
            caps.append({"policy": os.path.basename(p), "scaling_max_mhz": smax // 1000,
                         "hw_max_mhz": hmax // 1000})
    out["frequency_caps"] = caps
    out["hw_max_mhz"] = (read_int(f"{pol}/cpuinfo_max_freq") or 0) // 1000 or None
    if read(f"{pol}/amd_pstate_max_freq"):
        out["amd_pstate_max_mhz"] = read_int(f"{pol}/amd_pstate_max_freq", 0) // 1000
    return out


def memory_info(tools: list[T.Tool], sudo: bool) -> dict:
    mem = {}
    try:
        for line in slurp("/proc/meminfo").splitlines():
            k, v = line.split(":", 1)
            if k in ("MemTotal", "MemAvailable", "SwapTotal"):
                mem[k] = int(v.split()[0]) * 1024
    except OSError:
        pass
    out = {"total_bytes": mem.get("MemTotal"), "available_bytes": mem.get("MemAvailable"),
           "swap_bytes": mem.get("SwapTotal")}
    dmi = T.avail(tools, "dmidecode")
    if dmi and sudo:
        r = run(["sudo", "-n", dmi, "-t", "memory"], timeout=15)
        if r.ok:
            sticks = []
            for block in r.stdout.split("\n\n"):
                if "Memory Device" not in block:
                    continue
                d = {}
                for line in block.splitlines():
                    if ":" in line:
                        k, v = line.strip().split(":", 1)
                        d[k.strip()] = v.strip()
                if d.get("Size", "").startswith("No Module"):
                    continue
                sticks.append({k: d.get(k) for k in (
                    "Locator", "Bank Locator", "Size", "Type", "Speed", "Configured Memory Speed",
                    "Manufacturer", "Part Number", "Rank")})
            out["dimms"] = sticks
            out.update(theoretical_bandwidth(sticks))
        else:
            out["dimms_error"] = r.describe_failure()
    elif dmi:
        out["dimms_error"] = "needs root (dmidecode) - sudo not available"
    return out


def _mts(v: str | None) -> float | None:
    m = re.match(r"\s*([\d.]+)\s*(MT/s|MHz)", v or "")
    return float(m.group(1)) if m else None


_CHAN = [
    re.compile(r"CHANNEL[\s_-]*([A-Z0-9]+)", re.I),        # "P0 CHANNEL A", "ChannelA-DIMM0", "Channel1"
    re.compile(r"DIMM[\s_-]*([A-Z])[\s_-]*\d", re.I),      # "DIMMA2", "DIMM_B1", "CPU1_DIMM_C1"
    re.compile(r"(?:^|[\s_-])([A-Z])\d(?:$|[\s_-])", re.I),  # "A1", "CPU0_B2"
]
_SOCKET = re.compile(r"(?:CPU|SOCKET|\bP)[\s_-]*(\d+)", re.I)   # "CPU1_DIMM_A1", "P0 CHANNEL A"
# Intel desktops: "Controller0-ChannelA-DIMM0" and "Controller1-ChannelA-DIMM0" are two different channels
_CONTROLLER = re.compile(r"(?:CONTROLLER|\bMC|\bIMC)[\s_-]*(\d+)", re.I)


def memory_channels(sticks: list[dict]) -> int | None:
    """Populated memory channels, from the DIMM slot names (Locator / Bank Locator). Two sticks on one
    channel count once. None if any slot name can't be read - then the caller has to assume."""
    seen = set()
    for d in sticks:
        names = " ".join(x for x in (d.get("Bank Locator"), d.get("Locator")) if x)
        chan = next((m.group(1).upper() for rx in _CHAN for m in [rx.search(names)] if m), None)
        if not chan:
            return None
        sock, ctl = _SOCKET.search(names), _CONTROLLER.search(names)
        seen.add((sock.group(1) if sock else "0", ctl.group(1) if ctl else "0", chan))
    return len(seen) or None


def theoretical_bandwidth(sticks: list[dict]) -> dict:
    """Peak DRAM bandwidth = transfer rate x 8 bytes x memory channels.

    Channels come from the DIMM slot names; if those can't be read, a dual-channel desktop is assumed
    and the result says so. DDR5 splits each DIMM into two 32-bit sub-channels, which doesn't change
    the total."""
    rates = [_mts(d.get("Configured Memory Speed")) or _mts(d.get("Speed")) for d in sticks]
    rates = [r for r in rates if r]
    rated = [_mts(d.get("Speed")) for d in sticks if _mts(d.get("Speed"))]
    if not rates:
        return {}
    parsed = memory_channels(sticks)
    channels = parsed or min(len(sticks), 2)
    rate = min(rates)
    out = {"configured_mts": rate, "channels": channels,
           "channels_source": "DIMM slot names" if parsed else "assumed (dual-channel desktop; slot names unreadable)",
           "theoretical_gbs": round(rate * 8 * channels / 1000, 1)}
    if rated and max(rated) > rate * 1.02:
        out["rated_mts"] = max(rated)
    # dmidecode's "Speed" is the JEDEC default; an EXPO/XMP kit's real rating is usually only in its
    # part number ("6000 Series", F5-6000J..., CMK..B6000C36, PVV532G600C30, KF560C36)
    pn = [(_rated_from_part(d.get("Part Number") or "", d.get("Type") or ""), d.get("Part Number"))
          for d in sticks]
    pn = [(v, p) for v, p in pn if v]
    if pn and max(pn)[0] > max(out.get("rated_mts", 0), rate * 1.02):
        out["rated_mts"], out["rated_source"] = max(pn)[0], f"part number '{max(pn)[1]}'"
    return out


def _rated_from_part(part: str, kind: str) -> float | None:
    lo, hi = (4000, 9600) if "DDR5" in kind.upper() else (2133, 5333) if "DDR4" in kind.upper() else (2133, 9600)
    for rx, mul in ((r"(?<!\d)(\d{4})(?!\d)", 1), (r"G(\d{3})C\d{2}", 10), (r"KF[45](\d{2})C", 100),
                    (r"(?<!\d)(\d{2})C\d{2}", 100)):
        for m in re.finditer(rx, part.upper()):
            v = int(m.group(1)) * mul
            if lo <= v <= hi:
                return float(v)
    return None


def vulkan_features(path: str, device_id: str | None) -> dict:
    """Ray tracing / mesh shader support of one GPU, from the full vulkaninfo dump."""
    r = run([path], timeout=30)
    if not r.ok or not device_id:
        return {}
    want = device_id.lower()
    blocks = re.split(r"^GPU(\d+):\s*$", r.stdout, flags=re.M)
    for i in range(1, len(blocks) - 1, 2):
        idx, body = blocks[i], blocks[i + 1]
        m = re.search(r"deviceID\s*=\s*(0x[0-9a-fA-F]+)", body)
        if m and m.group(1).lower() == want:
            exts = set(re.findall(r"^\s*(VK_\w+)\s*:\s*extension revision", body, re.M))
            return {"index": int(idx),
                    "mesh_shader": "VK_EXT_mesh_shader" in exts,
                    "ray_query": "VK_KHR_ray_query" in exts,
                    "ray_tracing_pipeline": "VK_KHR_ray_tracing_pipeline" in exts,
                    "extension_count": len(exts)}
    return {}


def _vulkan_summary(path: str) -> dict:
    r = run([path, "--summary"], timeout=20)
    if not r.ok:
        return {"error": r.describe_failure()}
    devs, cur = [], None
    for line in r.stdout.splitlines():
        m = re.match(r"\s*(deviceName|driverName|driverInfo|apiVersion|deviceType)\s*=\s*(.+)", line)
        if m:
            if m.group(1) == "apiVersion" and cur and "apiVersion" in cur:
                cur = None
            if cur is None:
                cur = {}
                devs.append(cur)
            cur[m.group(1)] = m.group(2).strip()
    return {"devices": devs}


def gpu_info(hw: Hardware, tools: list[T.Tool]) -> dict:
    names = {}
    lspci = T.avail(tools, "lspci")
    if lspci:
        r = run([lspci, "-mm", "-D"], timeout=10)
        for line in r.stdout.splitlines() if r.ok else []:
            parts = re.findall(r'"([^"]*)"', line)
            addr = line.split()[0] if line else ""
            if len(parts) >= 3:
                names[addr] = f"{parts[1]} {parts[2]}"
    gpus = []
    for g in hw.gpus:
        d = os.path.join("/sys/class/drm", g.card, "device")
        entry = {
            "card": g.card, "pci": g.pci, "vendor": g.vendor, "primary": g.primary,
            "role": g.role, "kind": g.kind, "kind_reason": g.kind_reason,
            "name": g.name or names.get(g.pci, f"{g.vendor} {g.device_id}"),
            "lspci_name": names.get(g.pci),
            "driver": g.driver,
            "vram_total_bytes": g.vram_total,
            "vram_used_bytes": read_int(os.path.join(d, "mem_info_vram_used")),
            "pcie": pcie_link(g.device_path, g.vendor_id),
        }
        if g.hwmon:
            cap = read_int(os.path.join(g.hwmon, "power1_cap"))
            capmax = read_int(os.path.join(g.hwmon, "power1_cap_max"))
            entry["power_cap_w"] = cap / 1e6 if cap else None
            entry["power_cap_max_w"] = capmax / 1e6 if capmax else None
        for clk in ("sclk", "mclk"):
            txt = read(os.path.join(d, f"pp_dpm_{clk}"))
            if txt:
                mhz = [int(x) for x in re.findall(r"(\d+)\s*Mhz", txt, re.I)]
                if mhz:
                    entry[f"max_{clk}_mhz"] = max(mhz)
        entry["perf_level"] = read(os.path.join(d, "power_dpm_force_performance_level"))
        gpus.append(entry)

    out = {"gpus": gpus}
    vk = T.avail(tools, "vulkaninfo")
    if vk:
        out["vulkan"] = _vulkan_summary(vk)
        g = hw.primary_gpu
        if g:
            out["vulkan"]["primary_features"] = vulkan_features(vk, g.device_id)
    egl = T.avail(tools, "eglinfo")
    if egl:
        r = run([egl, "-B"], timeout=20)
        if r.ok:
            keep = [l.strip() for l in r.stdout.splitlines()
                    if re.search(r"(renderer|version string|platform)", l, re.I)]
            out["egl"] = keep[:16]
    cl = T.avail(tools, "clinfo")
    if cl:
        r = run([cl, "-l"], timeout=20)
        out["opencl"] = r.stdout.strip().splitlines() if r.ok else [r.describe_failure()]
    nv = T.avail(tools, "nvidia-smi")
    if nv:
        r = run([nv, "--query-gpu=name,driver_version,memory.total,power.limit,pcie.link.gen.max,"
                     "pcie.link.width.max", "--format=csv,noheader"], timeout=15)
        out["nvidia_smi"] = r.stdout.strip().splitlines() if r.ok else r.describe_failure()
    return out


def storage_info(hw: Hardware, tools: list[T.Tool], sudo: bool) -> dict:
    out: dict = {}
    r = run(["lsblk", "-J", "-d", "-b", "-o", "NAME,MODEL,SIZE,ROTA,TRAN,TYPE"], timeout=10)
    if r.ok:
        try:
            out["disks"] = [d for d in json.loads(r.stdout).get("blockdevices", [])
                            if d.get("type") == "disk" and not str(d.get("name", "")).startswith(("zram", "loop"))]
        except ValueError:
            pass
    out["nvme"] = [{"ctrl": n.ctrl, "namespaces": n.namespaces, "model": n.model,
                    "firmware": n.firmware} for n in hw.nvme]
    smart = T.avail(tools, "smartctl")
    nvme_cli = T.avail(tools, "nvme-cli")
    health = {}
    if sudo:
        for d in out.get("disks", []):
            dev = f"/dev/{d['name']}"
            if smart:
                r = run(["sudo", "-n", smart, "-j", "-a", dev], timeout=30)
                try:
                    j = json.loads(r.stdout)
                    nv = j.get("nvme_smart_health_information_log", {})
                    health[d["name"]] = {
                        "passed": j.get("smart_status", {}).get("passed"),
                        "temperature_c": j.get("temperature", {}).get("current"),
                        "power_on_hours": j.get("power_on_time", {}).get("hours"),
                        "percentage_used": nv.get("percentage_used"),
                        "data_written_tb": round(nv["data_units_written"] * 512000 / 1e12, 2)
                        if "data_units_written" in nv else None,
                        "media_errors": nv.get("media_errors"),
                        "warning_temp_c": j.get("nvme_warning_composite_temperature_threshold")
                        if "nvme_warning_composite_temperature_threshold" in j else None,
                        "warning_temp_time_min": nv.get("warning_temp_time"),
                        "critical_temp_time_min": nv.get("critical_comp_time"),
                    }
                except ValueError:
                    health[d["name"]] = {"error": r.describe_failure()}
            elif nvme_cli and d["name"].startswith("nvme"):
                r = run(["sudo", "-n", nvme_cli, "smart-log", dev, "-o", "json"], timeout=30)
                try:
                    health[d["name"]] = json.loads(r.stdout)
                except ValueError:
                    health[d["name"]] = {"error": r.describe_failure()}
    elif smart or nvme_cli:
        out["health_error"] = "drive health needs root - sudo not available"
    if health:
        out["health"] = health
    return out


def system_info() -> dict:
    osr = {}
    try:
        for line in slurp("/etc/os-release").splitlines():
            if "=" in line:
                k, v = line.rstrip().split("=", 1)
                osr[k] = v.strip('"')
    except OSError:
        pass
    dmi = "/sys/class/dmi/id"
    try:
        up = float(slurp("/proc/uptime").split()[0])
    except (OSError, ValueError):
        up = None
    u = os.uname()
    return {
        "hostname": u.nodename,
        "kernel": u.release,
        "distro": osr.get("PRETTY_NAME"),
        "python": platform.python_version(),
        "board": " ".join(x for x in (read(f"{dmi}/board_vendor"), read(f"{dmi}/board_name")) if x) or None,
        "bios": " ".join(x for x in (read(f"{dmi}/bios_vendor"), read(f"{dmi}/bios_version"),
                                     read(f"{dmi}/bios_date")) if x) or None,
        "uptime_s": up,
        "session": os.environ.get("XDG_SESSION_TYPE"),
    }


def collect(hw: Hardware, tools: list[T.Tool], sudo: bool) -> dict:
    return {
        "system": system_info(),
        "cpu": cpu_info(tools),
        "memory": memory_info(tools, sudo),
        "gpu": gpu_info(hw, tools),
        "storage": storage_info(hw, tools, sudo),
        "network": network_info(),
    }


def network_info() -> list[dict]:
    """Physical network adapters: model, driver, state, negotiated speed (sysfs + lspci, read-only)."""
    from .plan import physical_nics
    out = []
    for n in physical_nics():
        r = run(["lspci", "-s", n["pci"]], timeout=5)
        model = r.stdout.strip().split(": ", 1)[-1] if r.ok and r.stdout.strip() else None
        try:
            sp = int(slurp(f"/sys/class/net/{n['name']}/speed"))
        except (OSError, ValueError):
            sp = None
        out.append({**n, "model": model, "speed_mbps": sp if sp and sp > 0 else None})
    return out
