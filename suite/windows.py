"""Windows inventory, telemetry and first-pass native benchmarks."""

from __future__ import annotations

import ctypes
import hashlib
import os
import platform
import shutil
import ssl
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from ctypes import wintypes
from pathlib import Path

from . import cleanup, stats, tools
from .bench.common import run_repeated
from .bench.disk import parse_size
from .hw import Hardware
from .sensors import Sampler

MIB = 1 << 20
BACKEND = "hwbench-native-v1"
CPU_TOOL, MEM_TOOL, DISK_TOOL = "native-sha256", "native-copy", "native-file"
THERMALS = "Windows temperature, clock and power telemetry is unavailable in this backend."
UNSUPPORTED = {
    "gpu": "Windows GPU benchmarks are unavailable in this backend.",
    "net": "Windows network benchmarks are unavailable in this backend.",
}


class MemoryStatus(ctypes.Structure):
    _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD)] + [
        (field, ctypes.c_uint64)
        for field in ("total_phys", "avail_phys", "total_page", "avail_page",
                      "total_virtual", "avail_virtual", "avail_extended")
    ]


def memory_status() -> tuple[int | None, int | None]:
    read = ctypes.WinDLL("kernel32").GlobalMemoryStatusEx
    read.argtypes = [ctypes.POINTER(MemoryStatus)]
    read.restype = wintypes.BOOL
    status = MemoryStatus()
    status.length = ctypes.sizeof(status)
    return (status.total_phys, status.avail_phys) if read(ctypes.byref(status)) else (None, None)


def detect() -> Hardware:
    identifier = os.environ.get("PROCESSOR_IDENTIFIER", "unknown")
    return Hardware(cpu_vendor=identifier.split(",")[-1].strip())


def _cpu_model() -> str:
    import winreg

    model = os.environ.get("PROCESSOR_IDENTIFIER") or platform.machine()
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as cpu:
            model = winreg.QueryValueEx(cpu, "ProcessorNameString")[0].strip() or model
    except OSError:
        pass
    return model


def collect(hw: Hardware) -> dict:
    total, available = memory_status()
    return {
        "system": {"hostname": platform.node(), "kernel": platform.version(),
                   "distro": f"Windows {platform.release()}", "python": platform.python_version(),
                   "session": "native"},
        "cpu": {"model": _cpu_model(),
                "vendor": hw.cpu_vendor, "threads": os.cpu_count()},
        "memory": {"total_bytes": total, "available_bytes": available},
        "storage": {"disks": []},
        "gpu": {},
        "network": [],
        "preflight": None,
    }


class WindowsSampler(Sampler):
    def _discover(self) -> None:
        self._times = ctypes.WinDLL("kernel32").GetSystemTimes
        self._times.argtypes = [ctypes.POINTER(wintypes.FILETIME)] * 3
        self._times.restype = wintypes.BOOL
        self._add("cpu_load", self._cpu_load, "pct")
        self.sensor_ids["cpu_load"] = {"source": "GetSystemTimes"}
        self.thresholds["sensor_ids"] = self.sensor_ids

    def _refresh_bulk(self, now: float) -> None:
        pass

    def _cpu_load(self) -> float | None:
        counters = [wintypes.FILETIME() for _ in range(3)]
        if not self._times(*(ctypes.byref(counter) for counter in counters)):
            return None
        idle, kernel, user = [(c.dwHighDateTime << 32) | c.dwLowDateTime for c in counters]
        prev, self._prev_stat = self._prev_stat, (idle, kernel + user)
        if prev:
            idle_delta, total = idle - prev[0], kernel + user - prev[1]
            if 0 <= idle_delta <= total and total:
                return 100 * (total - idle_delta) / total
        return None


def registry(components: set[str]) -> list[tools.Tool]:
    return [
        tools.Tool(key, [], None, tools.REQUIRED, component, purpose, source="builtin",
                   status=tools.FOUND if component in components else tools.NOT_NEEDED,
                   version=BACKEND)
        for key, component, purpose in (
            (CPU_TOOL, "cpu", "SHA-256 throughput"),
            (MEM_TOOL, "mem", "Buffer copy throughput"),
            (DISK_TOOL, "disk", "Buffered sequential write and flush"),
        )
    ]


def build_plan(args, specs: dict) -> dict:
    components = args.components
    plan = {"mode": "quick" if args.quick else "full",
            "method": {"backend": BACKEND, "telemetry": "CPU utilization only. " + THERMALS}}
    if "cpu" in components:
        plan["cpu"] = {"workload": "SHA-256", "workers": os.cpu_count() or 1,
                       "short_secs": 2 if args.quick else 5, "sustained_secs": 60 if args.quick else 300}
    if "mem" in components:
        available = specs["memory"]["available_bytes"]
        limit = (64 if args.quick else 256) * MIB
        size = min(limit, available // 16) if available else 0
        plan["mem"] = {"workload": "single-threaded buffer copy", "buffer_bytes": size // MIB * MIB}
    if "disk" in components:
        size = parse_size(args.disk_size) if args.disk_size_given else (256 if args.quick else 1024) * MIB
        if size <= 0:
            raise ValueError("--disk-size must be positive")
        plan["disk"] = {"file_size_bytes": size, "workload": "buffered sequential write including final flush",
                        "targets": [{"path": os.path.abspath(args.disk_path), "disks": [],
                                     "why": "one explicitly selected directory or the program directory"}]}
    for component, reason in UNSUPPORTED.items():
        if component in components:
            plan[component] = {"coverage": reason}
    return plan


def planned_phases(args) -> list[tuple[str, str, str]]:
    phases = [
        ("cpu_single", "cpu", "CPU single-thread"),
        ("cpu_multi", "cpu", "CPU multi-thread"),
        ("mem", "mem", "Memory bandwidth"),
        ("disk_seqwrite", "disk", "Storage sequential write and flush"),
        ("gpu_graphics", "gpu", "GPU graphics"),
        ("net_local", "net", "Local network (no server)"),
    ]
    if args.iperf:
        phases.append(("net", "net", f"Network to {args.iperf}"))
    phases.append(("cpu_sustained", "cpu", "CPU sustained load"))
    return [("idle", "system", "Idle baseline"),
            *(phase for phase in phases if phase[1] in args.components),
            ("cooldown", "system", "Cooldown")]


def _hash_for(seconds: float, workers: int) -> float:
    payload = os.urandom(MIB)
    stop = threading.Event()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        start = time.perf_counter()
        deadline = start + seconds

        def hash_blocks() -> int:
            count = 0
            while not stop.is_set() and time.perf_counter() < deadline:
                hashlib.sha256(payload).digest()
                count += 1
            return count

        try:
            pending = jobs = [pool.submit(hash_blocks) for _ in range(workers)]
            while pending:
                _, pending = wait(pending, timeout=0.1)
            blocks = sum(job.result() for job in jobs)
        finally:
            stop.set()
    return blocks * MIB / (time.perf_counter() - start) / 1e6


def run_cpu(ctx, name: str, title: str) -> None:
    plan = ctx.plan["cpu"]
    sustained = name == "cpu_sustained"
    workers = 1 if name == "cpu_single" else plan["workers"]
    seconds = plan["sustained_secs" if sustained else "short_secs"]
    count = 1 if sustained else ctx.args.repeat
    with ctx.phase(name, "cpu", title) as ph:
        ph.extra["settings"] = {"backend": BACKEND, "python": platform.python_version(),
                                "crypto": ssl.OPENSSL_VERSION, "workers": workers, "secs": seconds,
                                "block_bytes": MIB, "repeat": count}
        rate, runs = run_repeated(count, lambda _: _hash_for(seconds, workers))
        ph.add("SHA-256 throughput", rate, "MB/s", CPU_TOOL, spread=stats.spread(runs))


def run_mem(ctx) -> None:
    size = ctx.plan["mem"]["buffer_bytes"]
    if size < 16 * MIB:
        ctx.skipped_phase("mem", "mem", "Memory bandwidth", "could not reserve two buffers of at least 16 MiB")
        return
    with ctx.phase("mem", "mem", "Memory bandwidth") as ph:
        ph.extra["settings"] = {"backend": BACKEND, "python": platform.python_version(),
                                "buffer_bytes": size, "copies": 32, "repeat": ctx.args.repeat}
        try:
            source = os.urandom(size)
            target = bytearray(source)
            view = memoryview(target)

            def copy(_) -> float:
                start = time.perf_counter()
                for _ in range(32):
                    view[:] = source
                return size * 32 / (time.perf_counter() - start) / 1e9

            rate, runs = run_repeated(ctx.args.repeat, copy)
        except MemoryError:
            ph.fail(MEM_TOOL, "could not allocate memory copy buffers")
            return
        ph.add("Buffer copy throughput", rate, "GB/s", MEM_TOOL, spread=stats.spread(runs))


def run_disk(ctx) -> None:
    plan = ctx.plan["disk"]
    target = plan["targets"][0]["path"]
    size = plan["file_size_bytes"]
    title = "Storage sequential write and flush"
    with ctx.phase("disk_seqwrite", "disk", title) as ph:
        ph.extra["job"] = "seqwrite"
        ph.extra["settings"] = {"backend": BACKEND, "file_bytes": size,
                                "directory": os.path.normcase(os.path.realpath(target)),
                                "block_bytes": MIB, "io": "buffered with final fsync"}
        try:
            if size > shutil.disk_usage(target).free // 4:
                ph.status = "skipped"
                ph.note("test file would use more than a quarter of available space")
                return
            scratch = cleanup.make_dir(prefix=".hwbench-fio-", parent=target)
            data = memoryview(os.urandom(8 * MIB))
            with open(Path(scratch) / "sequential.bin", "xb") as file:
                start = time.perf_counter()
                for offset in range(0, size, MIB):
                    block_start = offset % len(data)
                    file.write(data[block_start:block_start + min(MIB, size - offset)])
                file.flush()
                os.fsync(file.fileno())
                elapsed = time.perf_counter() - start
            ph.add("Buffered sequential write and flush", size / elapsed / 1e6, "MB/s", DISK_TOOL)
        except OSError as e:
            ph.fail(DISK_TOOL, str(e))
