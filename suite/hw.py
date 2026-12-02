"""Read-only hardware discovery from sysfs (no external tools, no writes)."""

from __future__ import annotations

import glob
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .util import read, read_int, slurp

VENDORS = {"0x1002": "AMD", "0x10de": "NVIDIA", "0x8086": "Intel"}


@dataclass
class Gpu:
    card: str                 # "card1"
    vendor: str               # "AMD" / "NVIDIA" / "Intel" / raw id
    vendor_id: str            # "0x1002"
    device_id: str            # "0x747e"
    pci: str                  # "0000:03:00.0"
    device_path: str          # resolved /sys/devices/... path
    driver: str | None
    vram_total: int | None    # bytes
    hwmon: str | None         # /sys/class/hwmon/hwmonN
    primary: bool = False
    revision: str | None = None
    kind: str = "unknown"     # "integrated" | "discrete" | "unknown"
    kind_reason: str = ""
    name: str | None = None   # short marketing name, e.g. "AMD Radeon RX 7800 XT"
    role: str = ""            # column prefix used in samples: "gpu0" (primary), "gpu1", ...

    @property
    def kind_label(self) -> str:
        return {"integrated": "integrated graphics (built into the CPU)",
                "discrete": "dedicated graphics card"}.get(self.kind, "graphics device")

    @property
    def short_kind(self) -> str:
        return {"integrated": "integrated", "discrete": "graphics card"}.get(self.kind, "GPU")

    @property
    def display(self) -> str:
        return f"{self.name or self.vendor + ' GPU ' + self.device_id} ({self.short_kind})"

    @property
    def vram_is_shared(self) -> bool:
        return self.kind == "integrated"

    @property
    def dri_prime(self) -> str:
        return "pci-" + self.pci.replace(":", "_").replace(".", "_")

    @property
    def vk_select(self) -> str:
        return f"{self.vendor_id[2:]}:{self.device_id[2:]}"


@dataclass
class NvmeDrive:
    ctrl: str                 # "nvme0"
    namespaces: list[str]     # ["nvme0n1"]
    model: str | None
    firmware: str | None
    serial_present: bool
    hwmon: str | None


@dataclass
class Hardware:
    cpu_vendor: str
    gpus: list[Gpu] = field(default_factory=list)
    nvme: list[NvmeDrive] = field(default_factory=list)

    @property
    def primary_gpu(self) -> Gpu | None:
        return next((g for g in self.gpus if g.primary), None)

    def has_gpu_vendor(self, vendor: str) -> bool:
        return any(g.vendor == vendor for g in self.gpus)


def _hwmon_for_device(dev_path: str) -> str | None:
    hw = glob.glob(os.path.join(dev_path, "hwmon", "hwmon*")) or \
        glob.glob(os.path.join(dev_path, "hwmon[0-9]*"))
    return hw[0] if hw else None


AMDGPU_IDS = ("/usr/share/libdrm/amdgpu.ids", "/usr/local/share/libdrm/amdgpu.ids")


def _amdgpu_marketing_name(device_id: str, revision: str | None) -> str | None:
    """libdrm's table maps (device id, revision) -> exact model, e.g. 747E/C8 -> RX 7800 XT."""
    dev = device_id.lower().removeprefix("0x")
    rev = (revision or "").lower().removeprefix("0x")
    for path in AMDGPU_IDS:
        try:
            for line in slurp(path).splitlines():
                parts = [x.strip() for x in line.split(",", 2)]
                if len(parts) == 3 and parts[0].lower() == dev and parts[1].lower() == rev:
                    return parts[2]
        except OSError:
            continue
    return None


# Desktop Ryzen iGPUs share a PCI id with mobile parts, so pci.ids / amdgpu.ids call them
# "Radeon 610M". AMD markets the desktop version simply as "AMD Radeon Graphics".
DESKTOP_IGPU_NAMES = {
    ("0x1002", "0x164e"): "AMD Radeon Graphics",   # Raphael (Ryzen 7000)
    ("0x1002", "0x13c0"): "AMD Radeon Graphics",   # Granite Ridge (Ryzen 9000)
}


def lspci_short_name(pci: str) -> str | None:
    """'Advanced Micro Devices ... Granite Ridge [Radeon 610M]' -> 'Radeon 610M'."""
    from .util import run
    import shutil
    if not shutil.which("lspci"):
        return None
    r = run(["lspci", "-mm", "-s", pci], timeout=5)
    parts = re.findall(r'"([^"]*)"', r.stdout) if r.ok else []
    if len(parts) < 3:
        return None
    vendor, device = parts[1], parts[2]
    m = re.findall(r"\[([^\]]+)\]", device)
    short = m[-1] if m else device
    brand = {"Advanced Micro Devices, Inc. [AMD/ATI]": "AMD", "NVIDIA Corporation": "NVIDIA",
             "Intel Corporation": "Intel"}.get(vendor, vendor.split()[0])
    return short if short.lower().startswith(brand.lower()) else f"{brand} {short}"


def classify_gpu(g: Gpu, dev: str) -> tuple[str, str]:
    """Integrated (part of the CPU/APU, uses system RAM) vs discrete (its own card + VRAM)."""
    vram = g.vram_total or 0
    if g.vendor == "NVIDIA":
        return "discrete", "NVIDIA GPUs are always separate chips"
    if g.vendor == "AMD":
        has_vram_chips = os.path.exists(os.path.join(dev, "mem_info_vram_vendor"))
        if has_vram_chips:
            return "discrete", "has its own VRAM chips"
        if os.path.exists(os.path.join(dev, "board_info")):
            return "discrete", "reports a graphics-card board type"
        if vram <= 4 << 30:
            return "integrated", "no dedicated VRAM chips; its memory is reserved from system RAM"
        return "discrete", "large dedicated VRAM"
    if g.vendor == "Intel":
        # Intel iGPUs live at 00:02.0; Arc cards sit behind a PCIe bridge with local memory
        if g.pci.endswith("00:02.0"):
            return "integrated", "Intel's built-in graphics always sits at PCI 00:02.0"
        return "discrete", "Intel Arc card on a PCIe slot"
    return "unknown", "unrecognised vendor"


def detect_gpus() -> list[Gpu]:
    gpus: list[Gpu] = []
    for card in sorted(glob.glob("/sys/class/drm/card[0-9]*")):
        name = os.path.basename(card)
        if not re.fullmatch(r"card\d+", name):
            continue
        dev = os.path.join(card, "device")
        vendor_id = read(os.path.join(dev, "vendor"))
        if not vendor_id:
            continue
        cls = read(os.path.join(dev, "class"), "")
        if not cls.startswith("0x03"):  # display controller
            continue
        real = os.path.realpath(dev)
        drv = os.path.realpath(os.path.join(dev, "driver"))
        gpus.append(Gpu(
            card=name,
            vendor=VENDORS.get(vendor_id, vendor_id),
            vendor_id=vendor_id,
            device_id=read(os.path.join(dev, "device"), "0x0000"),
            pci=os.path.basename(real),
            device_path=real,
            driver=os.path.basename(drv) if os.path.exists(drv) else None,
            vram_total=read_int(os.path.join(dev, "mem_info_vram_total")),
            hwmon=_hwmon_for_device(dev),
            revision=read(os.path.join(dev, "revision")),
        ))
        g = gpus[-1]
        g.kind, g.kind_reason = classify_gpu(g, dev)
        g.name = DESKTOP_IGPU_NAMES.get((g.vendor_id, g.device_id.lower())) or \
            (_amdgpu_marketing_name(g.device_id, g.revision) if g.vendor == "AMD" else None) \
            or lspci_short_name(g.pci)
    if gpus:
        # Primary (the one we benchmark) = a dedicated card if there is one, then most VRAM.
        best = max(gpus, key=lambda g: (g.kind == "discrete", g.vram_total or 0))
        best.primary = True
        for i, g in enumerate(sorted(gpus, key=lambda g: not g.primary)):
            g.role = f"gpu{i}"
    return gpus


def detect_nvme() -> list[NvmeDrive]:
    drives = []
    for ctrl in sorted(glob.glob("/sys/class/nvme/nvme[0-9]*")):
        name = os.path.basename(ctrl)
        ns = sorted(os.path.basename(p) for p in glob.glob(os.path.join(ctrl, f"{name}n[0-9]*"))
                    if re.fullmatch(rf"{name}n\d+", os.path.basename(p)))
        if not ns:  # namespaces may be named by subsystem (nvme0c0n1 -> nvme0n1)
            ns = sorted(os.path.basename(p) for p in glob.glob(f"/sys/block/{name}n*"))
        hw = _hwmon_for_device(os.path.join(ctrl, "device")) or _hwmon_for_device(ctrl)
        drives.append(NvmeDrive(
            ctrl=name, namespaces=ns,
            model=read(os.path.join(ctrl, "model")),
            firmware=read(os.path.join(ctrl, "firmware_rev")),
            serial_present=bool(read(os.path.join(ctrl, "serial"))),
            hwmon=hw,
        ))
    return drives


def cpu_vendor() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("vendor_id"):
                v = line.split(":", 1)[1].strip()
                return {"AuthenticAMD": "AMD", "GenuineIntel": "Intel"}.get(v, v)
    except OSError:
        pass
    return "unknown"


def detect() -> Hardware:
    return Hardware(cpu_vendor=cpu_vendor(), gpus=detect_gpus(), nvme=detect_nvme())


def block_device_for_path(path: str) -> dict:
    """Map a filesystem path to its block device and the physical disk(s) under it.

    Returns {"dev": "dm-0", "disks": ["nvme1n1"]} (best effort).
    """
    try:
        st = os.stat(path)
    except OSError:
        return {"dev": None, "disks": []}
    major, minor = os.major(st.st_dev), os.minor(st.st_dev)
    sys_path = os.path.realpath(f"/sys/dev/block/{major}:{minor}")
    if not os.path.exists(sys_path) or major == 0:
        # btrfs & friends use anonymous device numbers -> ask findmnt for the source
        from .util import run
        r = run(["findmnt", "-no", "SOURCE", "--target", path], timeout=5)
        src = re.sub(r"\[.*\]$", "", r.stdout.strip()) if r.ok else ""
        if not src.startswith("/dev/"):
            return {"dev": None, "disks": []}
        sys_path = os.path.realpath(os.path.join("/sys/class/block", os.path.basename(os.path.realpath(src))))
        if not os.path.exists(sys_path):
            return {"dev": None, "disks": []}
    dev = os.path.basename(sys_path)

    def whole_disk(p: str) -> str:
        # partition dirs have a "partition" file; their parent is the disk
        if os.path.exists(os.path.join(p, "partition")):
            return os.path.basename(os.path.dirname(p))
        return os.path.basename(p)

    disks: list[str] = []
    stack = [sys_path]
    seen = set()
    while stack:
        p = stack.pop()
        if p in seen:
            continue
        seen.add(p)
        slaves = glob.glob(os.path.join(p, "slaves", "*"))
        if slaves:
            stack.extend(os.path.realpath(s) for s in slaves)
        else:
            d = whole_disk(p)
            if d not in disks:
                disks.append(d)
    return {"dev": dev, "disks": disks}


def pcie_link(device_path: str, vendor_id: str | None = None) -> dict:
    """Current/max PCIe link for a device.

    AMD dGPUs sit behind an on-package switch whose upstream port carries the real slot
    link, so walk up while the parent belongs to the same vendor.
    """
    p = device_path
    if vendor_id:
        while True:
            parent = os.path.dirname(p)
            if read(os.path.join(parent, "vendor")) == vendor_id and \
                    os.path.exists(os.path.join(parent, "current_link_speed")):
                p = parent
            else:
                break

    def gts(s: str | None) -> float | None:
        m = re.match(r"([\d.]+)\s*GT/s", s or "")
        return float(m.group(1)) if m else None

    return {
        "port": os.path.basename(p),
        "cur_speed": read(os.path.join(p, "current_link_speed")),
        "max_speed": read(os.path.join(p, "max_link_speed")),
        "cur_width": read_int(os.path.join(p, "current_link_width")),
        "max_width": read_int(os.path.join(p, "max_link_width")),
        "cur_gts": gts(read(os.path.join(p, "current_link_speed"))),
        "max_gts": gts(read(os.path.join(p, "max_link_speed"))),
        "path": p,
    }


# ---------------------------------------------------------------- displays

def native_resolution(gpu: Gpu | None) -> tuple[int, int] | None:
    """Preferred mode of the largest monitor connected to this GPU (first line of `modes`)."""
    if not gpu:
        return None
    best = None
    for conn in glob.glob(f"/sys/class/drm/{gpu.card}-*"):
        if read(os.path.join(conn, "status")) != "connected":
            continue
        first = (read(os.path.join(conn, "modes")) or "").splitlines()[:1]
        m = re.match(r"(\d+)x(\d+)", first[0]) if first else None
        if m:
            wh = (int(m.group(1)), int(m.group(2)))
            if best is None or wh[0] * wh[1] > best[0] * best[1]:
                best = wh
    return best


# ---------------------------------------------------------------- disks

SKIP_FS = {"vfat", "msdos", "exfat", "ntfs", "ntfs3", "fuseblk", "iso9660", "squashfs", "overlay",
           "tmpfs", "devtmpfs", "ramfs", "proc", "sysfs", "nfs", "nfs4", "cifs", "smb3", "fuse.sshfs"}


def writable_mounts_per_disk(prefer: list[str] | None = None) -> dict[str, dict]:
    """{physical disk: {"path", "dev", "disks", "fs", "free"}} - one writable mount per disk.

    Mounts we can't write to as this user, read-only mounts and boot/EFI partitions are skipped.
    For each disk the mount with the most free space wins, unless it's in `prefer`."""
    out: dict[str, dict] = {}
    rejected: dict[str, str] = {}
    try:
        lines = slurp("/proc/mounts").splitlines()
    except OSError:
        return {}
    seen_paths = set()
    for line in lines:
        parts = line.split()
        if len(parts) < 4 or not parts[0].startswith("/dev/"):
            continue
        src, mnt, fs, opts = parts[0], parts[1].replace("\\040", " "), parts[2], parts[3].split(",")
        if mnt in seen_paths or mnt.startswith(("/boot", "/efi", "/proc", "/sys", "/run", "/snap")):
            continue
        seen_paths.add(mnt)
        info = block_device_for_path(mnt)
        for d in info.get("disks", []):
            if fs in SKIP_FS:
                rejected.setdefault(d, f"{mnt} is {fs}")
                continue
            if "ro" in opts:
                rejected.setdefault(d, f"{mnt} is mounted read-only")
                continue
            # pick a writable directory on this mount: the mount itself, else $HOME if it lives there
            cand = None
            for p in (mnt, os.path.expanduser("~") if os.path.expanduser("~").startswith(mnt.rstrip("/") + "/")
                      or mnt == "/" else None):
                if p and os.access(p, os.W_OK | os.X_OK) and \
                        block_device_for_path(p).get("disks") == info.get("disks"):
                    cand = p
                    break
            if not cand:
                rejected.setdefault(d, f"no writable directory for this user on {mnt}")
                continue
            try:
                st = os.statvfs(cand)
                free = st.f_bavail * st.f_frsize
            except OSError:
                continue
            cur = out.get(d)
            preferred = prefer and os.path.realpath(cand) in {os.path.realpath(x) for x in prefer}
            if cur is None or preferred or (free > cur["free"] and not cur.get("preferred")):
                out[d] = {"path": cand, "dev": info.get("dev"), "disks": info.get("disks"), "fs": fs,
                          "free": free, "preferred": bool(preferred)}
    # a preferred directory (e.g. --disk-path / the script folder) wins for the disk it lives on
    for p in prefer or []:
        if not (p and os.path.isdir(p) and os.access(p, os.W_OK | os.X_OK)):
            continue
        info = block_device_for_path(p)
        for d in info.get("disks", []):
            try:
                st = os.statvfs(p)
            except OSError:
                continue
            fs = out.get(d, {}).get("fs")
            out[d] = {"path": os.path.abspath(p), "dev": info.get("dev"), "disks": info.get("disks"),
                      "fs": fs, "free": st.f_bavail * st.f_frsize, "preferred": True}
    for d, why in rejected.items():
        if d not in out:
            out[d] = {"path": None, "reason": why, "disks": [d]}
    return out


def storage_stack(path: str) -> dict:
    """What sits between a benchmark file and the drive: filesystem, encryption, compression.

    {"fs": "btrfs", "encrypted": True, "compress": "zstd:3", "layers": ["LUKS encryption", "btrfs"]}"""
    from .util import run
    out: dict = {"fs": None, "encrypted": False, "compress": None, "layers": []}
    r = run(["findmnt", "-no", "FSTYPE,OPTIONS,SOURCE", "--target", path], timeout=5)
    parts = r.stdout.split() if r.ok else []
    if parts:
        out["fs"] = parts[0]
        opts = parts[1].split(",") if len(parts) > 1 else []
        comp = next((o.split("=", 1)[1] for o in opts if o.startswith(("compress=", "compress-force="))), None)
        out["compress"] = comp
    dev = block_device_for_path(path).get("dev")
    seen, stack = set(), [dev] if dev else []
    while stack:
        d = stack.pop()
        if d in seen:
            continue
        seen.add(d)
        try:
            with open(f"/sys/class/block/{d}/dm/uuid") as f:
                uuid = f.read().strip()
        except OSError:
            uuid = ""
        if uuid.startswith("CRYPT-"):
            out["encrypted"] = True
        elif uuid.startswith("LVM-"):
            out["layers"].append("LVM")
        stack += [os.path.basename(s) for s in glob.glob(f"/sys/class/block/{d}/slaves/*")]
    if out["encrypted"]:
        out["layers"].insert(0, "LUKS/dm-crypt encryption")
    if out["fs"]:
        out["layers"].append(out["fs"] + (f" (compress={out['compress']})" if out["compress"] else ""))
    return out
