"""Background sensor sampler. Reads sysfs/procfs only; writes samples.csv every interval."""

from __future__ import annotations

import csv
import glob
import os
import re
import threading
import time
from datetime import datetime

from .hw import Hardware, pcie_link
from .util import read, read_int


def _label_map(hwmon: str, kind: str) -> dict[str, str]:
    """{'Tctl': '/sys/.../temp1_input', ...}"""
    out = {}
    for f in sorted(glob.glob(os.path.join(hwmon, f"{kind}*_input"))):
        idx = re.search(rf"{kind}(\d+)_input", f).group(1)
        lab = read(os.path.join(hwmon, f"{kind}{idx}_label")) or f"{kind}{idx}"
        out[lab] = f
    return out


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


class Sampler:
    """Discovers sensors once, then samples them on a thread.

    Column naming:
      cpu_temp, cpu_ccd_max, cpu_mhz_avg, cpu_mhz_max, cpu_load, cpu_pkg_w
      gpu{i}_{edge,junction,mem}, gpu{i}_sclk, gpu{i}_mclk, gpu{i}_power_w, gpu{i}_busy, gpu{i}_fan,
      gpu{i}_vram_mb, gpu0_pcie_gts, gpu0_pcie_width     (gpu0 = primary)
      {nvmeXnY}_temp, dimm{i}_temp
      disk_{dev}_rmbs / _wmbs / _busy
      psi_cpu, psi_mem, psi_io, swap_in_ps, swap_out_ps
    """

    def __init__(self, hw: Hardware, csv_path: str, interval: float = 1.0,
                 extra_disks: list[str] | None = None):
        self.hw = hw
        self.csv_path = csv_path
        self.interval = interval
        self.phase = "setup"
        self.t0 = time.monotonic()
        self.rows: list[dict] = []
        self.latest: dict = {}
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self.thresholds: dict = {}
        self.columns: list[str] = ["t", "time", "phase"]
        self._readers: list[tuple[str, callable]] = []
        self._prev_stat = None
        self._prev_disk: dict = {}
        self._prev_vm = None
        self._prev_energy = None
        self._extra_disks = extra_disks or []
        self._discover()

    # ------------------------------------------------------------ discovery
    def _add(self, col: str, fn) -> None:
        self.columns.append(col)
        self._readers.append((col, fn))

    def _discover(self) -> None:
        hwmons = {}
        for h in glob.glob("/sys/class/hwmon/hwmon*"):
            hwmons.setdefault(read(os.path.join(h, "name"), "?"), []).append(h)

        # ---- CPU temps
        cpu_hw = None
        for name in ("k10temp", "zenpower", "coretemp"):
            if name in hwmons:
                cpu_hw = hwmons[name][0]
                break
        if cpu_hw:
            labels = _label_map(cpu_hw, "temp")
            main = next((labels[k] for k in ("Tctl", "Tdie", "Package id 0") if k in labels),
                        next(iter(labels.values()), None))
            ccds = [v for k, v in labels.items() if k.startswith(("Tccd", "Core"))]
            if main:
                self._add("cpu_temp", lambda p=main: self._temp(p))
            if ccds:
                self._add("cpu_ccd_max", lambda ps=ccds: max(
                    (x for x in (self._temp(p) for p in ps) if x is not None), default=None))
            crit = read_int(os.path.join(cpu_hw, "temp1_crit"))
            self.thresholds["cpu_tjmax"] = crit / 1000 if crit else (
                95.0 if self.hw.cpu_vendor == "AMD" else 100.0)
            self.thresholds["cpu_tjmax_source"] = "sysfs" if crit else "default"

        # ---- CPU clocks
        cpus = sorted(glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq"))
        f = "cpuinfo_avg_freq" if cpus and os.path.exists(os.path.join(cpus[0], "cpuinfo_avg_freq")) \
            else "scaling_cur_freq"
        self.thresholds["cpu_freq_source"] = f
        freq_files = [os.path.join(c, f) for c in cpus]
        if freq_files:
            self._add("cpu_mhz_avg", lambda: self._freq_cache[0])
            self._add("cpu_mhz_max", lambda: self._freq_cache[1])
        self._freq_files = freq_files
        self._freq_cache = (None, None)
        self._add("cpu_load", self._cpu_load)

        # ---- CPU package power via RAPL (often root-only)
        rapl = [p for p in glob.glob("/sys/class/powercap/*/energy_uj")
                if (read(os.path.join(os.path.dirname(p), "name")) or "").startswith("package")]
        if rapl and read(rapl[0]) is not None:
            self._rapl = rapl[0]
            self._add("cpu_pkg_w", self._pkg_power)
        self.thresholds["cpu_power_source"] = "rapl" if rapl and read(rapl[0]) is not None else None

        # ---- GPUs (primary first)
        ordered = sorted(self.hw.gpus, key=lambda g: not g.primary)
        self.gpu_index = {}
        for i, g in enumerate(ordered):
            self.gpu_index[g.card] = i
            dev = os.path.join("/sys/class/drm", g.card, "device")
            if g.hwmon:
                for lab, path in _label_map(g.hwmon, "temp").items():
                    col = f"gpu{i}_{_slug(lab)}"
                    self._add(col, lambda p=path: self._temp(p))
                    idx = re.search(r"temp(\d+)_input", path).group(1)
                    for kind in ("crit", "emergency", "max"):
                        v = read_int(os.path.join(g.hwmon, f"temp{idx}_{kind}"))
                        if v and v < 200_000:
                            self.thresholds[f"{col}_{kind}"] = v / 1000
                for lab, path in _label_map(g.hwmon, "freq").items():
                    self._add(f"gpu{i}_{_slug(lab)}", lambda p=path: self._mhz_hz(p))
                pw = os.path.join(g.hwmon, "power1_average")
                if not os.path.exists(pw):
                    pw = os.path.join(g.hwmon, "power1_input")
                if os.path.exists(pw):
                    self._add(f"gpu{i}_power_w", lambda p=pw: self._watts(p))
                cap = read_int(os.path.join(g.hwmon, "power1_cap"))
                if cap:
                    self.thresholds[f"gpu{i}_power_cap_w"] = cap / 1e6
                fan = os.path.join(g.hwmon, "fan1_input")
                if os.path.exists(fan):
                    self._add(f"gpu{i}_fan", lambda p=fan: read_int(p))
            busy = os.path.join(dev, "gpu_busy_percent")
            if os.path.exists(busy):
                self._add(f"gpu{i}_busy", lambda p=busy: read_int(p))
            vram = os.path.join(dev, "mem_info_vram_used")
            if os.path.exists(vram) and (g.vram_total or 0) > 1 << 30:
                self._add(f"gpu{i}_vram_mb", lambda p=vram: (read_int(p) or 0) // (1 << 20))
            if g.primary:
                link = pcie_link(g.device_path, g.vendor_id)
                lp = link["path"]
                self.thresholds["gpu0_pcie_max_gts"] = link["max_gts"]
                self.thresholds["gpu0_pcie_max_width"] = link["max_width"]
                self._add("gpu0_pcie_gts", lambda p=lp: pcie_link(p)["cur_gts"])
                self._add("gpu0_pcie_width", lambda p=lp: read_int(os.path.join(p, "current_link_width")))
        # which physical GPU each gpuN_* column belongs to (gpu0 = the one being benchmarked)
        self.thresholds["gpu_names"] = {
            f"gpu{self.gpu_index[g.card]}": {"card": g.card, "name": g.name, "kind": g.kind,
                                             "display": g.display, "primary": g.primary}
            for g in ordered}

        # ---- NVMe temps
        for n in self.hw.nvme:
            if n.hwmon:
                labels = _label_map(n.hwmon, "temp")
                comp = labels.get("Composite") or next(iter(labels.values()), None)
                name = n.namespaces[0] if n.namespaces else n.ctrl
                if comp:
                    self._add(f"{name}_temp", lambda p=comp: self._temp(p))
                    idx = re.search(r"temp(\d+)_input", comp).group(1)
                    for kind in ("max", "crit"):
                        v = read_int(os.path.join(n.hwmon, f"temp{idx}_{kind}"))
                        if v and 0 < v < 200_000:
                            self.thresholds[f"{name}_temp_{kind}"] = v / 1000

        # ---- DIMM temps
        for i, h in enumerate(sorted(hwmons.get("spd5118", []) + hwmons.get("jc42", []))):
            p = os.path.join(h, "temp1_input")
            if os.path.exists(p):
                self._add(f"dimm{i}_temp", lambda p=p: self._temp(p))

        # ---- disk throughput (all NVMe namespaces + target devices)
        disks = [ns for n in self.hw.nvme for ns in n.namespaces]
        for d in self._extra_disks:
            if d and d not in disks:
                disks.append(d)
        self._disks = disks
        for d in disks:
            self._add(f"disk_{d}_rmbs", lambda d=d: self._disk_cache.get(d, (None,) * 3)[0])
            self._add(f"disk_{d}_wmbs", lambda d=d: self._disk_cache.get(d, (None,) * 3)[1])
            self._add(f"disk_{d}_busy", lambda d=d: self._disk_cache.get(d, (None,) * 3)[2])
        self._disk_cache: dict = {}

        # ---- pressure + swap
        for res in ("cpu", "memory", "io"):
            p = f"/proc/pressure/{res}"
            if os.path.exists(p):
                self._add(f"psi_{res[:3]}", lambda p=p: self._psi(p))
        self._add("swap_in_ps", lambda: self._vm_cache[0])
        self._add("swap_out_ps", lambda: self._vm_cache[1])
        self._vm_cache = (None, None)

    # ------------------------------------------------------------ readers
    @staticmethod
    def _temp(p):
        v = read_int(p)
        return round(v / 1000, 1) if v is not None else None

    @staticmethod
    def _mhz_hz(p):
        v = read_int(p)
        return round(v / 1e6) if v is not None else None

    @staticmethod
    def _watts(p):
        v = read_int(p)
        return round(v / 1e6, 1) if v is not None else None

    def _cpu_load(self):
        try:
            vals = [int(x) for x in open("/proc/stat").readline().split()[1:]]
        except (OSError, ValueError):
            return None
        idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
        total = sum(vals[:8])
        prev, self._prev_stat = self._prev_stat, (idle, total)
        if not prev or total == prev[1]:
            return None
        return round(100 * (1 - (idle - prev[0]) / (total - prev[1])), 1)

    def _pkg_power(self):
        e = read_int(self._rapl)
        now = time.monotonic()
        prev, self._prev_energy = self._prev_energy, (e, now)
        if e is None or not prev or prev[0] is None or e < prev[0]:
            return None
        return round((e - prev[0]) / 1e6 / (now - prev[1]), 1)

    @staticmethod
    def _psi(p):
        try:
            line = open(p).readline()
            return float(re.search(r"avg10=([\d.]+)", line).group(1))
        except (OSError, AttributeError, ValueError):
            return None

    def _refresh_bulk(self, now: float) -> None:
        # CPU frequencies
        mhz = [v / 1000 for v in (read_int(f) for f in self._freq_files) if v]
        self._freq_cache = (round(sum(mhz) / len(mhz)) if mhz else None,
                            round(max(mhz)) if mhz else None)
        # disks
        try:
            stats = {}
            for line in open("/proc/diskstats"):
                p = line.split()
                if p[2] in self._disks:
                    # sectors read (5), sectors written (9), io ticks ms (12)
                    stats[p[2]] = (int(p[5]), int(p[9]), int(p[12]))
            for d, cur in stats.items():
                prev = self._prev_disk.get(d)
                self._prev_disk[d] = (cur, now)
                if prev:
                    (pr, pw, pt), pt0 = prev
                    dt = now - pt0
                    if dt > 0:
                        self._disk_cache[d] = (
                            round((cur[0] - pr) * 512 / 1e6 / dt, 1),
                            round((cur[1] - pw) * 512 / 1e6 / dt, 1),
                            round(min(100.0, (cur[2] - pt) / (dt * 10)), 1))
        except (OSError, ValueError, IndexError):
            pass
        # swap
        try:
            vm = {}
            for line in open("/proc/vmstat"):
                k, v = line.split()
                if k in ("pswpin", "pswpout"):
                    vm[k] = int(v)
            prev, self._prev_vm = self._prev_vm, (vm, now)
            if prev:
                dt = now - prev[1]
                self._vm_cache = (round((vm["pswpin"] - prev[0]["pswpin"]) / dt),
                                  round((vm["pswpout"] - prev[0]["pswpout"]) / dt))
        except (OSError, ValueError, KeyError):
            pass

    # ------------------------------------------------------------ sampling loop
    def sample_once(self) -> dict:
        now = time.monotonic()
        self._refresh_bulk(now)
        row = {"t": round(now - self.t0, 2), "time": datetime.now().isoformat(timespec="seconds"),
               "phase": self.phase}
        for col, fn in self._readers:
            try:
                row[col] = fn()
            except Exception:  # a flaky sensor must never kill the sampler
                row[col] = None
        return row

    def _loop(self) -> None:
        with open(self.csv_path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=self.columns)
            w.writeheader()
            self.sample_once()  # prime the delta counters
            while not self._stop.is_set():
                start = time.monotonic()
                row = self.sample_once()
                with self._lock:
                    self.rows.append(row)
                    self.latest = row
                w.writerow(row)
                f.flush()
                self._stop.wait(max(0.0, self.interval - (time.monotonic() - start)))

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="sampler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)

    def set_phase(self, name: str) -> None:
        self.phase = name

    def now(self) -> float:
        return round(time.monotonic() - self.t0, 2)

    def snapshot(self) -> list[dict]:
        with self._lock:
            return list(self.rows)
