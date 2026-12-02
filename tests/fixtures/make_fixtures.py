#!/usr/bin/env python3
"""Build tests/fixtures/ from real runs in results/ (run by hand, not by the tests).

    python3 tests/fixtures/make_fixtures.py [RESULTS_DIR]

Every file is trimmed (large monitor logs keep only a few lines) and scrubbed, so the fixtures carry no
identifying information:

    hostname                   -> testhost
    home directory / username  -> /home/user, user
    private IPv4 (192.168 / 10 / 172.16-31) -> 192.0.2.N   (documentation range, RFC 5737)
    IPv6 addresses             -> 2001:db8::N              (documentation range, RFC 3849)
    MAC addresses              -> 02:00:00:00:00:NN        (locally administered)
    "Serial Number: X"         -> Serial Number: SERIAL

tests/test_security.py checks that none of the original values ended up in tests/fixtures/
(it reads them from tests/fixtures/.scrubbed, which this script writes and .gitignore excludes).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))

# (run dir, version it was made with, raw files to keep (None = all), why it's here)
RUNS = [
    ("2026-11-29_204843", "0.3.0", None, "quick run, all components but net; clpeak 3.x before it was parsed"),
    ("2026-11-29_225805", "0.3.1", None, "network to an iperf3 server, before the step log existed"),
    ("2026-11-29_234108", "0.4.0", None, "full run incl. local network"),
    ("2026-11-30_233606", "0.5.0", None, "quick disk run with the filefrag extent check"),
    ("2026-12-01_075131", "0.6.0", None, "gpu run, FurMark fullscreen"),
    ("2026-12-01_141432", "0.7.0", None, "quick cpu run: mixed boundary rows, telemetry, structured findings"),
]
MONITOR_LINES = 6          # amdgpu_top / nvidia-smi logs: ~35 KB per line
FILEFRAG_LINES = 40        # head of filefrag -v plus its summary line

# single raw outputs for the parser tests: name -> (run, raw file)
PARSER_RAW = {
    "sysbench_cpu_intervals.txt": ("2026-11-30_233114", "cpu_single_sysbench.txt"),
    "sysbench_cpu_plain.txt": ("2026-11-29_234108", "cpu_single_sysbench.txt"),
    "7zip.txt": ("2026-11-29_234108", "cpu_multi_7zip.txt"),
    "ycruncher_multi.txt": ("2026-11-29_234108", "cpu_multi_ycruncher.txt"),
    "turbostat.txt": ("2026-11-29_234108", "cpu_sustained_turbostat.txt"),
    "stream_old.txt": ("2026-11-29_234108", "mem_stream.txt"),
    "stream_new.txt": ("2026-11-30_233423", "mem_stream.txt"),
    "fio_seqread.txt": ("2026-11-30_233606", "disk_nvme0n1_seqread_fio.txt"),
    "fio_randwrite.txt": ("2026-11-30_233606", "disk_nvme0n1_randwrite_fio.txt"),
    "filefrag.txt": ("2026-11-30_233606", "disk_nvme0n1_seqwrite_filefrag.txt"),
    "glmark2.txt": ("2026-12-01_075131", "gpu_graphics_glmark2.txt"),
    "vkmark.txt": ("2026-12-01_075131", "gpu_graphics_vkmark.txt"),
    "gravitymark.txt": ("2026-12-01_075131", "gpu_graphics_gravitymark_vulkan.txt"),
    "furmark_fullscreen.txt": ("2026-12-01_075131", "gpu_sustained_furmark.txt"),
    "furmark_tiled.txt": ("2026-11-29_234108", "gpu_sustained_furmark.txt"),
    "clpeak3.txt": ("2026-12-01_075131", "gpu_compute_clpeak.txt"),
    "ping.txt": ("2026-11-29_225805", "net_ping.txt"),
    "iperf3_upload.txt": ("2026-11-29_225805", "net_iperf3_upload_1.txt"),
    "ethtool.txt": ("2026-11-29_234108", "net_local_ethtool.txt"),
}


class Scrubber:
    def __init__(self):
        self.host = socket.gethostname()
        self.user = os.path.basename(os.path.expanduser("~"))
        self.home = os.path.expanduser("~")
        self.ips: dict[str, str] = {}
        self.macs: dict[str, str] = {}
        self.seen: set[str] = {self.host, self.home}

    def _ip(self, m):
        ip = m.group(0)
        self.seen.add(ip)
        return self.ips.setdefault(ip, f"192.0.2.{len(self.ips) + 1}")

    def _ip6(self, m):
        ip = m.group(0)
        if ip.startswith("2001:db8:") or ip in ("::", "::1"):
            return ip
        self.seen.add(ip)
        return self.ips.setdefault(ip, f"2001:db8::{len(self.ips) + 1:x}")

    def _mac(self, m):
        mac = m.group(0).lower()
        if mac.startswith("02:00:00:00:00:") or mac in ("00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff"):
            return m.group(0)
        self.seen.add(mac)
        return self.macs.setdefault(mac, f"02:00:00:00:00:{len(self.macs) + 1:02x}")

    def text(self, s: str) -> str:
        s = s.replace(self.home, "/home/user")
        s = re.sub(re.escape(self.host), "testhost", s, flags=re.I)
        s = re.sub(rf"\b{re.escape(self.user)}\b", "user", s)
        s = re.sub(r"\b(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b", self._ip, s)
        s = re.sub(r"\b(?:fe80|fd[0-9a-f]{2}|2[0-9a-f]{3}):(?:[0-9a-f]{0,4}:){1,6}[0-9a-f]{1,4}\b", self._ip6, s,
                   flags=re.I)
        s = re.sub(r"\b(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\b", self._mac, s, flags=re.I)
        s = re.sub(r"(?i)(serial(?: number)?\s*[:=]\s*)\S+", r"\1SERIAL", s)
        return s


def _read(p: str) -> str:
    with open(p, errors="replace") as f:
        return f.read()


def _write(p: str, s: str) -> None:
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(s)


AMDGPU_KEEP_SENSORS = ("GFX_SCLK", "Average Power", "Input Power", "GFX Power", "Edge Temperature",
                       "Junction Temperature")


def _slim_amdgpu(line: str) -> str:
    """One amdgpu_top --json sample reduced to the fields suite/bench/gpu.py reads."""
    try:
        d = json.loads(line)
    except ValueError:
        return line
    devs = []
    for dev in d.get("devices", []):
        info = dev.get("Info") or {}
        devs.append({"Info": {k: info[k] for k in ("PCI", "DevicePath", "Peak Memory Bandwidth", "DeviceName")
                              if k in info},
                     "Sensors": {k: v for k, v in (dev.get("Sensors") or {}).items() if k in AMDGPU_KEEP_SENSORS},
                     "gpu_metrics": {"Throttle Status": (dev.get("gpu_metrics") or {}).get("Throttle Status") or []}})
    return json.dumps({"devices": devs}, separators=(",", ":"))


def _trim(name: str, text: str) -> str:
    if "amdgpu_top" in name:
        lines = text.splitlines()
        head = [x for x in lines if not x.startswith("{")][:2]   # the "$ cmd" / exit lines
        samples = [_slim_amdgpu(x) for x in lines if x.startswith("{")][:MONITOR_LINES * 5]
        return "\n".join(head + samples) + "\n"
    if "nvidia-smi" in name or "intel_gpu_top" in name:
        lines = text.splitlines(keepends=True)
        return "".join(lines[:MONITOR_LINES + 2])
    if "filefrag" in name:
        lines = text.rstrip("\n").splitlines(keepends=True)   # keep the tail: the last extent + summary
        return "".join(lines[:FILEFRAG_LINES] + lines[-2:] if len(lines) > FILEFRAG_LINES else lines) + "\n"
    return text


def main(results: str) -> None:
    sc = Scrubber()
    out_runs = os.path.join(HERE, "runs")
    shutil.rmtree(out_runs, ignore_errors=True)
    for run, ver, keep, _why in RUNS:
        src = os.path.join(results, run)
        dst = os.path.join(out_runs, f"v{ver}")
        data = json.loads(sc.text(_read(os.path.join(src, "report.json"))))
        data.setdefault("meta", {})["run_dir"] = f"/home/user/results/{run}"
        _write(os.path.join(dst, "report.json"), json.dumps(data, indent=1))
        _write(os.path.join(dst, "samples.csv"), sc.text(_read(os.path.join(src, "samples.csv"))))
        for fn in sorted(os.listdir(os.path.join(src, "raw"))):
            if keep is None or fn in keep:
                _write(os.path.join(dst, "raw", fn), sc.text(_trim(fn, _read(os.path.join(src, "raw", fn)))))
    for name, (run, fn) in PARSER_RAW.items():
        _write(os.path.join(HERE, "raw", name), sc.text(_trim(fn, _read(os.path.join(results, run, "raw", fn)))))
    # the originals, so a test can prove none of them is left (gitignored, never committed)
    _write(os.path.join(HERE, ".scrubbed"), "\n".join(sorted(sc.seen)) + "\n")
    print(f"fixtures written; scrubbed {len(sc.ips)} IPs, {len(sc.macs)} MACs, hostname and home directory")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "results"))
