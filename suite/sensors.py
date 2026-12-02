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


META_COLS = ("t", "time", "phase", "dt", "mixed")

# plausible range per value kind: a reading outside it is a sensor glitch (or a counter that wrapped),
# recorded as unavailable (None) and counted, never used as a measurement
PLAUSIBLE = {"temp": (-20.0, 150.0), "mhz": (0.0, 10_000.0), "w": (0.0, 2_000.0), "pct": (0.0, 100.0),
             "mbs": (0.0, 100_000.0), "rate": (0.0, 1e9)}


def plausible(kind: str | None, v) -> bool:
    if kind is None or not isinstance(v, (int, float)):
        return True
    lo, hi = PLAUSIBLE[kind]
    return lo <= v <= hi


def counter_delta(cur: int, prev: int) -> int | None:
    """Increase of a cumulative kernel counter; None if it went backwards (reset or wrap): that
    interval's rate is unknown, not negative and not zero."""
    d = cur - prev
    return d if d >= 0 else None


class Sampler:
    """Discovers sensors once, then samples them on a thread.

    Column naming:
      cpu_temp, cpu_ccd_max, cpu_mhz_avg, cpu_mhz_max, cpu_load, cpu_pkg_w
      gpu{i}_{edge,junction,mem}, gpu{i}_sclk, gpu{i}_mclk, gpu{i}_power_w, gpu{i}_busy, gpu{i}_fan,
      gpu{i}_vram_mb, gpu0_pcie_gts, gpu0_pcie_width     (gpu0 = primary)
      {nvmeXnY}_temp, dimm{i}_temp
      disk_{dev}_rmbs / _wmbs / _busy
      psi_cpu, psi_mem, psi_io, swap_in_ps, swap_out_ps
      dt     seconds since the previous sample (gaps show up here)
      mixed  1 when the phase changed during this sample's interval: its rate columns (load, MB/s,
             W) cover two phases, so the analysis leaves the row out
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
        self.columns: list[str] = ["t", "time", "phase", "dt", "mixed"]
        self._readers: list[tuple[str, callable]] = []
        self._kinds: dict[str, str | None] = {}
        self.sensor_ids: dict[str, dict] = {}   # column -> which physical device it reads
        self._phase_seq = 0
        self._prev_t: float | None = None
        self._prev_seq = 0
        # integrity / overhead counters, see telemetry()
        self.implausible: dict[str, dict] = {}
        self.counter_resets = 0
        self.gaps = 0
        self.max_gap = 0.0
        self._cpu_s = 0.0
        self._busy_s = 0.0
        self._n = 0
        self._started: float | None = None
        self.csv_error: str | None = None
        self._prev_stat = None
        self._prev_disk: dict = {}
        self._prev_vm = None
        self._prev_energy = None
        self._extra_disks = extra_disks or []
        self._discover()

    # ------------------------------------------------------------ discovery
    def _add(self, col: str, fn, kind: str | None = None) -> None:
        self.columns.append(col)
        self._readers.append((col, fn))
        self._kinds[col] = kind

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
                self._add("cpu_temp", lambda p=main: self._temp(p), "temp")
            if ccds:
                self._add("cpu_ccd_max", lambda ps=ccds: max(
                    (x for x in (self._temp(p) for p in ps) if x is not None), default=None), "temp")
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
            self._add("cpu_mhz_avg", lambda: self._freq_cache[0], "mhz")
            self._add("cpu_mhz_max", lambda: self._freq_cache[1], "mhz")
        self._freq_files = freq_files
        self._freq_cache = (None, None)
        self._add("cpu_load", self._cpu_load, "pct")

        # ---- CPU package power via RAPL (often root-only)
        rapl = [p for p in glob.glob("/sys/class/powercap/*/energy_uj")
                if (read(os.path.join(os.path.dirname(p), "name")) or "").startswith("package")]
        if rapl and read(rapl[0]) is not None:
            self._rapl = rapl[0]
            self._rapl_range = read_int(os.path.join(os.path.dirname(rapl[0]), "max_energy_range_uj"))
            self._add("cpu_pkg_w", self._pkg_power, "w")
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
                    self._add(col, lambda p=path: self._temp(p), "temp")
                    idx = re.search(r"temp(\d+)_input", path).group(1)
                    for kind in ("crit", "emergency", "max"):
                        v = read_int(os.path.join(g.hwmon, f"temp{idx}_{kind}"))
                        if v and v < 200_000:
                            self.thresholds[f"{col}_{kind}"] = v / 1000
                for lab, path in _label_map(g.hwmon, "freq").items():
                    self._add(f"gpu{i}_{_slug(lab)}", lambda p=path: self._mhz_hz(p), "mhz")
                pw = os.path.join(g.hwmon, "power1_average")
                if not os.path.exists(pw):
                    pw = os.path.join(g.hwmon, "power1_input")
                if os.path.exists(pw):
                    self._add(f"gpu{i}_power_w", lambda p=pw: self._watts(p), "w")
                cap = read_int(os.path.join(g.hwmon, "power1_cap"))
                if cap:
                    self.thresholds[f"gpu{i}_power_cap_w"] = cap / 1e6
                fan = os.path.join(g.hwmon, "fan1_input")
                if os.path.exists(fan):
                    self._add(f"gpu{i}_fan", lambda p=fan: read_int(p))
            busy = os.path.join(dev, "gpu_busy_percent")
            if os.path.exists(busy):
                self._add(f"gpu{i}_busy", lambda p=busy: read_int(p), "pct")
            vram = os.path.join(dev, "mem_info_vram_used")
            if os.path.exists(vram) and (g.vram_total or 0) > 1 << 30:
                # unreadable -> None (unknown), never 0 MB
                self._add(f"gpu{i}_vram_mb", lambda p=vram: (lambda v: None if v is None else v // (1 << 20))(
                    read_int(p)))
            if g.primary:
                link = pcie_link(g.device_path, g.vendor_id)
                lp = link["path"]
                self.thresholds["gpu0_pcie_max_gts"] = link["max_gts"]
                self.thresholds["gpu0_pcie_max_width"] = link["max_width"]
                self._add("gpu0_pcie_gts", lambda p=lp: pcie_link(p)["cur_gts"])
                self._add("gpu0_pcie_width", lambda p=lp: read_int(os.path.join(p, "current_link_width")))
        for g in ordered:   # gpuN_* columns -> the physical card (by PCI address, stable across boots)
            self.sensor_ids[f"gpu{self.gpu_index[g.card]}_*"] = {"kind": "gpu", "name": g.name, "pci": g.pci}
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
                    self._add(f"{name}_temp", lambda p=comp: self._temp(p), "temp")
                    model = " ".join((read(f"/sys/class/nvme/{n.ctrl}/model") or "").split()) or None
                    self.sensor_ids[f"{name}_temp"] = {"kind": "nvme", "model": model, "dev": name}
                    idx = re.search(r"temp(\d+)_input", comp).group(1)
                    for kind in ("max", "crit"):
                        v = read_int(os.path.join(n.hwmon, f"temp{idx}_{kind}"))
                        if v and 0 < v < 200_000:
                            self.thresholds[f"{name}_temp_{kind}"] = v / 1000

        # ---- DIMM temps
        for i, h in enumerate(sorted(hwmons.get("spd5118", []) + hwmons.get("jc42", []))):
            p = os.path.join(h, "temp1_input")
            if os.path.exists(p):
                self._add(f"dimm{i}_temp", lambda p=p: self._temp(p), "temp")

        # ---- disk throughput (all NVMe namespaces + target devices)
        disks = [ns for n in self.hw.nvme for ns in n.namespaces]
        for d in self._extra_disks:
            if d and d not in disks:
                disks.append(d)
        self._disks = disks
        for d in disks:
            self._add(f"disk_{d}_rmbs", lambda d=d: self._disk_cache.get(d, (None,) * 3)[0], "mbs")
            self._add(f"disk_{d}_wmbs", lambda d=d: self._disk_cache.get(d, (None,) * 3)[1], "mbs")
            self._add(f"disk_{d}_busy", lambda d=d: self._disk_cache.get(d, (None,) * 3)[2], "pct")
        self._disk_cache: dict = {}

        # ---- pressure + swap
        for res in ("cpu", "memory", "io"):
            p = f"/proc/pressure/{res}"
            if os.path.exists(p):
                self._add(f"psi_{res[:3]}", lambda p=p: self._psi(p), "pct")
        self._add("swap_in_ps", lambda: self._vm_cache[0], "rate")
        self._add("swap_out_ps", lambda: self._vm_cache[1], "rate")
        self._vm_cache = (None, None)
        self.thresholds["sensor_ids"] = self.sensor_ids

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

    PROC = "/proc"   # tests point this at a fake tree

    def _cpu_load(self):
        try:
            with open(f"{self.PROC}/stat") as f:
                vals = [int(x) for x in f.readline().split()[1:]]
        except (OSError, ValueError):
            return None
        idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
        total = sum(vals[:8])
        prev, self._prev_stat = self._prev_stat, (idle, total)
        if not prev:
            return None
        di, dt_ = counter_delta(idle, prev[0]), counter_delta(total, prev[1])
        if di is None or dt_ is None:
            self.counter_resets += 1
            return None
        if dt_ == 0:
            return None
        return round(100 * (1 - di / dt_), 1)

    def _pkg_power(self):
        e = read_int(self._rapl)
        now = time.monotonic()
        prev, self._prev_energy = self._prev_energy, (e, now)
        if e is None or not prev or prev[0] is None or now <= prev[1]:
            return None
        d = e - prev[0]
        if d < 0:   # the energy counter wrapped at max_energy_range_uj
            if not getattr(self, "_rapl_range", None):
                self.counter_resets += 1
                return None
            d += self._rapl_range
        return round(d / 1e6 / (now - prev[1]), 1)

    @staticmethod
    def _psi(p):
        try:
            with open(p) as f:
                line = f.readline()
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
            with open(f"{self.PROC}/diskstats") as f:
                lines = f.read().splitlines()
            for line in lines:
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
                    ds = [counter_delta(c, p_) for c, p_ in zip(cur, (pr, pw, pt))]
                    if None in ds:
                        self.counter_resets += 1
                        self._disk_cache[d] = (None,) * 3
                    elif dt > 0:
                        self._disk_cache[d] = (
                            round(ds[0] * 512 / 1e6 / dt, 1),
                            round(ds[1] * 512 / 1e6 / dt, 1),
                            round(min(100.0, ds[2] / (dt * 10)), 1))
        except (OSError, ValueError, IndexError):
            pass
        # swap
        try:
            vm = {}
            with open(f"{self.PROC}/vmstat") as f:
                lines = f.read().splitlines()
            for line in lines:
                k, v = line.split()
                if k in ("pswpin", "pswpout"):
                    vm[k] = int(v)
            prev, self._prev_vm = self._prev_vm, (vm, now)
            if prev and now > prev[1]:
                dt = now - prev[1]
                di, do = (counter_delta(vm[k], prev[0][k]) for k in ("pswpin", "pswpout"))
                if di is None or do is None:
                    self.counter_resets += 1
                    self._vm_cache = (None, None)
                else:
                    self._vm_cache = (round(di / dt), round(do / dt))
        except (OSError, ValueError, KeyError):
            pass

    # ------------------------------------------------------------ sampling loop
    def sample_once(self) -> dict:
        now = time.monotonic()
        self._refresh_bulk(now)
        seq = self._phase_seq
        row = {"t": round(now - self.t0, 2), "time": datetime.now().isoformat(timespec="seconds"),
               "phase": self.phase,
               "dt": round(now - self._prev_t, 2) if self._prev_t is not None else None,
               "mixed": 1 if self._prev_t is not None and seq != self._prev_seq else 0}
        if row["dt"] is not None and row["dt"] > 2 * self.interval:
            self.gaps += 1
        self.max_gap = max(self.max_gap, row["dt"] or 0.0)
        self._prev_t, self._prev_seq = now, seq
        for col, fn in self._readers:
            try:
                v = fn()
            except Exception:  # a flaky sensor must never kill the sampler
                v = None
            if not plausible(self._kinds.get(col), v):
                e = self.implausible.setdefault(col, {"count": 0, "first": v, "first_t": row["t"]})
                e["count"] += 1
                v = None
            row[col] = v
        return row

    def _loop(self) -> None:
        with open(self.csv_path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=self.columns)
            w.writeheader()
            self.sample_once()  # prime the delta counters
            self._prev_t = None  # ... and don't count the priming read as a sample interval
            self.gaps, self.max_gap = 0, 0.0
            self._started = time.monotonic()
            while not self._stop.is_set():
                start = time.monotonic()
                c0 = time.thread_time()
                row = self.sample_once()
                with self._lock:
                    self.rows.append(row)
                    self.latest = row
                if not self.csv_error:
                    try:
                        w.writerow(row)
                        f.flush()
                    except OSError as e:   # e.g. disk full: keep sampling in memory, the reports still get it
                        self.csv_error = str(e)
                self._cpu_s += time.thread_time() - c0
                self._busy_s += time.monotonic() - start
                self._n += 1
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
        self._phase_seq += 1

    def now(self) -> float:
        return round(time.monotonic() - self.t0, 2)

    def snapshot(self) -> list[dict]:
        with self._lock:
            return list(self.rows)

    def rows_of(self, phase: str) -> list[dict]:
        """The rows of one phase only (cheaper than a full snapshot near the end of a long run).
        Phases are contiguous, so the scan stops at the first earlier row of another phase."""
        out = []
        with self._lock:
            for r in reversed(self.rows):
                if r.get("phase") == phase:
                    out.append(r)
                elif out:
                    break
        return out[::-1]

    def telemetry(self) -> dict:
        """Sampling integrity and the sampler's own cost, for the report (meta.telemetry)."""
        with self._lock:
            dts = sorted(r["dt"] for r in self.rows if isinstance(r.get("dt"), (int, float)))
            n = len(self.rows)
        run_s = (time.monotonic() - self._started) if self._started else 0.0
        return {"interval_s": self.interval, "samples": n,
                "median_interval_s": dts[len(dts) // 2] if dts else None,
                "max_interval_s": round(self.max_gap, 2) if dts else None,
                "gaps": self.gaps, "counter_resets": self.counter_resets,
                "implausible": self.implausible,
                "sampler_cpu_pct": round(100 * self._cpu_s / run_s, 2) if run_s > 0 else None,
                "sampler_ms_per_sample": round(1000 * self._busy_s / self._n, 2) if self._n else None,
                "csv_error": self.csv_error}
