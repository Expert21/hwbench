"""Tool registry: required / optional / hardware-specific pools, detection and gating.

Detection is strictly read-only: it never creates files or directories.
"""

from __future__ import annotations

import glob
import os
import re
import shutil
from dataclasses import dataclass, field
from typing import Callable

from .hw import Hardware
from .util import run, bold, green, yellow, red, dim

REQUIRED, OPTIONAL, HARDWARE = "required", "optional", "hardware-specific"
REPO, AUR, MANUAL = "repo", "aur", "manual"

# statuses
FOUND = "found"
MISSING = "missing"
NO_HW = "no-hardware"       # hardware-specific tool whose hardware is absent
DECLINED = "skipped"        # user declined / install failed
NOT_NEEDED = "not-needed"   # component deselected (or e.g. no --iperf host)


@dataclass
class Tool:
    key: str
    binaries: list[str]
    package: str | None
    pool: str
    component: str           # specs | cpu | mem | disk | gpu | net
    purpose: str
    source: str = REPO
    aur_candidates: list[str] = field(default_factory=list)
    url: str | None = None
    needs_root: bool = False
    hardware: Callable[[Hardware], tuple[bool, str]] | None = None
    probe_files: list[str] = field(default_factory=list)   # libraries/ICDs: present if any file exists
    resolve: Callable[[str], str | None] | None = None      # wrapper script -> real binary

    # filled in by detection
    status: str = MISSING
    path: str | None = None
    version: str | None = None
    note: str = ""
    real_path: str | None = None
    risks: list = field(default_factory=list)   # why the executable could be swapped by someone else

    @property
    def available(self) -> bool:
        return self.status == FOUND and self.path is not None

    def as_dict(self) -> dict:
        return {
            "tool": self.key, "pool": self.pool, "component": self.component,
            "purpose": self.purpose, "package": self.package, "source": self.source,
            "status": self.status, "path": self.path, "version": self.version,
            "needs_root": self.needs_root, "note": self.note, "real_path": self.real_path,
            "risks": self.risks,
        }


def _gpu(vendor: str):
    def check(hw: Hardware) -> tuple[bool, str]:
        return (hw.has_gpu_vendor(vendor), f"no {vendor} GPU detected")
    return check


def _nvme(hw: Hardware) -> tuple[bool, str]:
    return (bool(hw.nvme), "no NVMe drives detected")


def _opencl_target(hw: Hardware) -> tuple[bool, str]:
    return (any(g.vendor in ("AMD", "Intel") for g in hw.gpus), "no AMD/Intel GPU (rusticl not needed)")


def _resolve_gravitymark(path: str) -> str | None:
    """The AUR `gravitymark` command is a wrapper that starts Browser.x64 - a web dashboard on
    localhost - and ignores CLI flags. Find the real GravityMark.x64 so runs are unattended."""
    if os.path.basename(path) == "GravityMark.x64":
        return path
    seen, todo = set(), [os.path.realpath(path)]
    while todo:
        p = todo.pop()
        if p in seen or len(seen) > 6:
            continue
        seen.add(p)
        d = os.path.dirname(p)
        for cand in (os.path.join(d, "bin", "GravityMark.x64"), os.path.join(d, "GravityMark.x64")):
            if os.access(cand, os.X_OK):
                return cand
        try:
            with open(p, "rb") as f:
                head = f.read(4096)
        except OSError:
            continue
        if head.startswith(b"#!"):
            todo += [m.decode() for m in re.findall(rb"(/[\w./-]+)", head[2:])
                     if os.path.isfile(m.decode())]
    for cand in glob.glob("/opt/*/bin/GravityMark.x64") + glob.glob("/opt/*/GravityMark.x64"):
        if os.access(cand, os.X_OK):
            return cand
    return None


def _wifi(hw) -> tuple[bool, str]:
    ifs = [os.path.basename(os.path.dirname(p)) for p in glob.glob("/sys/class/net/*/wireless")]
    return (True, ", ".join(ifs)) if ifs else (False, "no Wi-Fi interface")


def build_registry() -> list[Tool]:
    return [
        # ---------------------------------------------------------- required
        Tool("lscpu", ["lscpu"], "util-linux", REQUIRED, "specs", "CPU inventory"),
        Tool("lspci", ["lspci"], "pciutils", REQUIRED, "specs", "PCI / GPU inventory"),
        Tool("sysbench", ["sysbench"], "sysbench", REQUIRED, "cpu",
             "CPU single/multi-thread score + RAM bandwidth"),
        Tool("stress-ng", ["stress-ng"], "stress-ng", REQUIRED, "cpu",
             "sustained CPU load for the thermal throttle test"),
        Tool("fio", ["fio"], "fio", REQUIRED, "disk", "storage throughput & IOPS"),
        Tool("vkmark", ["vkmark"], "vkmark", REQUIRED, "gpu",
             "Vulkan GPU benchmark (works on AMD / NVIDIA / Intel)"),
        Tool("iproute2", ["ss"], "iproute2", REQUIRED, "net",
             "ip / ss / nstat / tc: routes, sockets, kernel network counters, queueing disciplines"),

        # ---------------------------------------------------------- optional
        Tool("7zip", ["7z", "7zz"], "7zip", OPTIONAL, "cpu", "second CPU score (7-Zip MIPS)"),
        Tool("y-cruncher", ["y-cruncher"], None, OPTIONAL, "cpu",
             "pi computation benchmark (CPU + memory)", source=AUR,
             aur_candidates=["y-cruncher"], url="http://www.numberworld.org/y-cruncher/"),
        Tool("gcc", ["gcc"], "gcc", OPTIONAL, "mem",
             "compiles the bundled STREAM-style memory bandwidth test"),
        Tool("glmark2", ["glmark2-wayland", "glmark2", "glmark2-es2-wayland"], "glmark2",
             OPTIONAL, "gpu", "OpenGL GPU score"),
        Tool("clinfo", ["clinfo"], "clinfo", OPTIONAL, "gpu", "detects an OpenCL runtime for clpeak"),
        Tool("clpeak", ["clpeak"], "clpeak", OPTIONAL, "gpu", "GPU compute GFLOPS / bandwidth"),
        Tool("opencl-mesa", [], "opencl-mesa", OPTIONAL, "gpu",
             "OpenCL runtime (Mesa rusticl) so clpeak can run on AMD / Intel GPUs",
             probe_files=["/etc/OpenCL/vendors/rusticl.icd", "/usr/lib/libRusticlOpenCL.so",
                          "/usr/lib/libRusticlOpenCL.so.1"], hardware=_opencl_target),
        Tool("furmark", ["furmark", "FurMark"], None, OPTIONAL, "gpu",
             "FurMark 2 GPU stress (best sustained heat load)", source=AUR,
             aur_candidates=["furmark", "furmark2", "furmark-bin"], url="https://geeks3d.com/furmark/"),
        Tool("gravitymark", ["GravityMark.x64", "GravityMark", "gravitymark"], None, OPTIONAL, "gpu",
             "cross-platform GPU score", source=AUR, resolve=_resolve_gravitymark,
             aur_candidates=["gravitymark", "gravitymark-bin"], url="https://gravitymark.tellusim.com/"),
        Tool("filefrag", ["filefrag"], "e2fsprogs", OPTIONAL, "disk",
             "checks how the fio test file landed on disk (e.g. compressed extents on btrfs)"),
        Tool("iperf3", ["iperf3"], "iperf3", OPTIONAL, "net",
             "TCP/UDP throughput: loopback stack test always, a real server with --iperf HOST"),
        Tool("ethtool", ["ethtool"], "ethtool", OPTIONAL, "net",
             "NIC link modes, driver/firmware, error counters, offloads, ring buffers, self-test"),
        Tool("turbostat", ["turbostat"], "turbostat", OPTIONAL, "cpu",
             "CPU package power / busy MHz (needs root)", needs_root=True),
        Tool("smartctl", ["smartctl"], "smartmontools", OPTIONAL, "specs",
             "drive health / wear (needs root)", needs_root=True),
        Tool("dmidecode", ["dmidecode"], "dmidecode", OPTIONAL, "specs",
             "RAM stick speed / part numbers (needs root)", needs_root=True),
        Tool("vulkaninfo", ["vulkaninfo"], "vulkan-tools", OPTIONAL, "specs", "Vulkan driver info"),
        Tool("eglinfo", ["eglinfo"], "mesa-utils", OPTIONAL, "specs", "OpenGL/EGL driver info (Wayland)"),

        # ---------------------------------------------------------- hardware-specific
        Tool("nvidia-smi", ["nvidia-smi"], "nvidia-utils", HARDWARE, "gpu",
             "NVIDIA clocks / power / throttle reasons", hardware=_gpu("NVIDIA")),
        Tool("amdgpu_top", ["amdgpu_top"], "amdgpu_top", HARDWARE, "gpu",
             "AMD GPU metrics incl. throttle status", hardware=_gpu("AMD")),
        Tool("intel_gpu_top", ["intel_gpu_top"], "intel-gpu-tools", HARDWARE, "gpu",
             "Intel GPU engine / frequency metrics", hardware=_gpu("Intel")),
        Tool("nvme-cli", ["nvme"], "nvme-cli", HARDWARE, "disk",
             "NVMe SMART log & temperature thresholds", hardware=_nvme),
        Tool("iw", ["iw"], "iw", HARDWARE, "net", "Wi-Fi signal, bitrate and frequency", hardware=_wifi),
    ]


def _find_binary(tool: Tool, overrides: dict[str, str]) -> str | None:
    ov = overrides.get(tool.key)
    if ov:
        ok = os.path.isfile(ov) and os.access(ov, os.X_OK)
        return (tool.resolve(ov) if tool.resolve else ov) if ok else None
    if tool.probe_files:
        return next((f for f in tool.probe_files if os.path.exists(f)), None)
    p = _search(tool)
    return tool.resolve(p) if (p and tool.resolve) else p


def _search(tool: Tool) -> str | None:
    for b in tool.binaries:
        p = shutil.which(b)
        if p:
            return p
    if tool.source in (AUR, MANUAL):
        # AUR / hand-installed apps often land in /opt
        for b in tool.binaries:
            for p in glob.glob(f"/opt/*/{b}") + glob.glob(f"/opt/*/*/{b}"):
                if os.access(p, os.X_OK):
                    return p
    return None


def path_env_risks(path_env: str | None = None) -> list[str]:
    """PATH entries that make "which binary runs" depend on the current directory."""
    entries = (os.environ.get("PATH", "") if path_env is None else path_env).split(os.pathsep)
    out = []
    for e in entries:
        if e == "":
            out.append("PATH has an empty entry (means the current directory)")
        elif not os.path.isabs(e):
            out.append(f"PATH entry '{e}' is relative (depends on the current directory)")
    return out


def exec_risks(path: str) -> list[str]:
    """Why an executable (or the directory holding it) could be replaced by someone other than you or
    root: another owner, or write permission for others / a group you don't own."""
    out = []
    real = os.path.realpath(path)
    me, groups = os.getuid(), {os.getgid()}
    for p in (real, os.path.dirname(real)):
        try:
            st = os.stat(p)
        except OSError:
            continue
        if st.st_uid not in (0, me):
            out.append(f"{p} is owned by another user (uid {st.st_uid})")
        if st.st_mode & 0o002 and not (os.path.isdir(p) and st.st_mode & 0o1000 and p != real):
            out.append(f"{p} is writable by everyone")
        elif st.st_mode & 0o020 and st.st_gid not in groups | {0}:
            out.append(f"{p} is writable by group {st.st_gid}")
    return out


def _pkg_version(path: str) -> str | None:
    r = run(["pacman", "-Qo", path], timeout=5)
    if r.ok and " is owned by " in r.stdout:
        return r.stdout.strip().split(" is owned by ", 1)[1]
    return None


def detect(tools: list[Tool], hw: Hardware, components: set[str],
           overrides: dict[str, str], iperf_host: str | None) -> None:
    """Set .status/.path/.version on each tool. Read-only."""
    for t in tools:
        t.path, t.version, t.note, t.real_path, t.risks = None, None, "", None, []
        if t.hardware is not None:
            present, why = t.hardware(hw)
            if not present:
                t.status, t.note = NO_HW, why
                continue
        # sysbench is filed under cpu but also runs the memory sweep
        uses = {t.component} | ({"mem"} if t.key == "sysbench" else set())
        if t.component != "specs" and not uses & components:
            t.status, t.note = NOT_NEEDED, f"{t.component} benchmarks not selected"
            continue
        path = _find_binary(t, overrides)
        if path:
            t.status, t.path = FOUND, path
            t.real_path = os.path.realpath(path)
            t.risks = exec_risks(path)
            t.version = _pkg_version(path) or ("--tool-path" if t.key in overrides else None)
        else:
            t.status = MISSING
            if t.key in overrides:
                t.note = f"--tool-path {overrides[t.key]} is not an executable file"


def get(tools: list[Tool], key: str) -> Tool | None:
    return next((t for t in tools if t.key == key), None)


def avail(tools: list[Tool], key: str) -> str | None:
    t = get(tools, key)
    return t.path if t and t.available else None


def print_table(tools: list[Tool]) -> None:
    colors = {FOUND: green, MISSING: red, DECLINED: yellow, NO_HW: dim, NOT_NEEDED: dim}
    print()
    print(bold(f"{'POOL':<18} {'TOOL':<14} {'STATUS':<12} {'COMPONENT':<9} DETAIL"))
    for pool in (REQUIRED, OPTIONAL, HARDWARE):
        for t in (x for x in tools if x.pool == pool):
            st = colors.get(t.status, str)(f"{t.status:<12}")
            detail = t.version or t.path or t.note or (
                f"pkg: {t.package}" if t.package else f"AUR/manual: {t.url}")
            if t.status == MISSING:
                detail = f"pkg: {t.package}" if t.package else f"AUR/manual ({t.url})"
            print(f"{pool:<18} {t.key:<14} {st} {t.component:<9} {dim(detail)}")
    for r in path_env_risks():
        print(yellow(f"warning: {r}"))
    for t in tools:
        for r in t.risks if t.status == FOUND else []:
            print(yellow(f"warning: {t.key} ({t.path}): {r}; check it before trusting its results"))
    print()
