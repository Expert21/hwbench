"""Leftovers of runs that died without cleaning up (SIGKILL, OOM, power loss, a crashed terminal).

scan() is read-only and safe to call before any prompt: it only lists what it finds. fix() acts on a
scan after the prompts, together with the run's first disk writes. Both rely on the run lock
(suite/lock.py): while we hold it no other hwbench is running, so anything below is from a dead run.

What a dead run can leave behind, and how each is recognised as ours (never by name alone):
  run folders     report.json with meta.status "running"
  scratch dirs    hwbench-* / .hwbench-fio-* holding a .hwbench-owner file (cleanup.make_dir writes it)
  processes       own-user processes with HWBENCH_RUN in their environment, unless that run finished (its
                  report says so: a run that finishes stops its own tools, so anything still carrying its tag
                  was started by the user from it, e.g. the browser showing the report); root monitors (sudo
                  strips the environment) by their exact `sudo -n <monitor>` command line
  netem on lo     the qdisc handle hwbench uses (NETEM_HANDLE)
"""

from __future__ import annotations

import glob
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time

from .cleanup import OWNER
from .util import info, slurp, warn, run

ENV = "HWBENCH_RUN"
NETEM_HANDLE = "8b7e:"
ROOT_MONITORS = ("turbostat",)   # started as `sudo -n <path> ...` by bench/common.start_root_monitor
NETEM_DEL = ["sudo", "-n", "tc", "qdisc", "del", "dev", "lo", "handle", NETEM_HANDLE, "root"]


def _size(path: str) -> int:
    total = 0
    for dp, _dn, fns in os.walk(path):
        for fn in fns:
            try:
                total += os.lstat(os.path.join(dp, fn)).st_size
            except OSError:
                pass
    return total


def _status(results_dir: str, tag: str) -> str | None:
    """meta.status of the run a process tag names, or None if there's no readable report for it."""
    if not tag or os.sep in tag or tag.startswith("."):
        return None
    p = os.path.join(results_dir, tag, "report.json")
    try:
        if os.path.getsize(p) > 50 * 2 ** 20:
            return None
        meta = (json.loads(slurp(p)) or {}).get("meta") or {}
    except (OSError, ValueError, AttributeError):
        return None
    return meta.get("status") if isinstance(meta, dict) else None


def _finished(status: str | None) -> bool:
    """A run that got to its end (complete, interrupted, or "error: ..."): its cleanup ran."""
    return isinstance(status, str) and (status in ("complete", "interrupted") or status.startswith("error"))


def _runs(results_dir: str) -> list[dict]:
    out = []
    for p in sorted(glob.glob(os.path.join(results_dir, "*", "report.json"))):
        try:
            if os.path.getsize(p) > 50 * 2 ** 20:
                continue
            meta = (json.loads(slurp(p)) or {}).get("meta") or {}
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(meta, dict) and meta.get("status") == "running":
            out.append({"dir": os.path.dirname(p), "started": meta.get("started")})
    return out


def _scratch(roots: list[str]) -> list[dict]:
    out, seen = [], set()
    for root in dict.fromkeys(r for r in roots if r):
        for d in glob.glob(os.path.join(glob.escape(root), "hwbench-*")) + \
                glob.glob(os.path.join(glob.escape(root), ".hwbench-fio-*")):
            try:
                entry = os.lstat(d)
            except OSError:
                continue
            if not stat.S_ISDIR(entry.st_mode) or (
                    getattr(entry, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                continue
            d = os.path.realpath(d)
            if d in seen:
                continue
            seen.add(d)
            try:
                owner = slurp(os.path.join(d, OWNER)).strip()
            except OSError:
                continue   # no marker: not provably ours, never touched
            out.append({"path": d, "run": owner, "bytes": _size(d)})
    return out


def _procs(proc: str, me: int) -> list[dict]:
    out = []
    uid = os.getuid()
    skip = {me, os.getppid()}
    for d in glob.glob(os.path.join(proc, "[0-9]*")):
        pid = int(os.path.basename(d))
        if pid in skip:
            continue
        try:
            cmd = [c for c in slurp(os.path.join(d, "cmdline")).split("\0") if c]
            st = os.stat(d)
        except OSError:
            continue
        if not cmd:
            continue
        try:
            with open(os.path.join(d, "environ"), "rb") as f:
                env = f.read().split(b"\0")
        except OSError:
            env = None   # someone else's process (root): environment not readable
        tag = next((e.split(b"=", 1)[1].decode(errors="replace") for e in env or [] if e.startswith(ENV.encode() + b"=")),
                   None)
        if tag is not None and st.st_uid == uid:
            out.append({"pid": pid, "owner": "you", "run": tag, "cmd": " ".join(cmd)[:160]})
        elif st.st_uid == 0 and cmd[:2] == ["sudo", "-n"] and len(cmd) > 2 \
                and os.path.basename(cmd[2]) in ROOT_MONITORS:
            out.append({"pid": pid, "owner": "root", "run": None, "cmd": " ".join(cmd)[:160]})
    return out


def parse_netem(tc_show: str) -> str | None:
    """Our netem qdisc's line in `tc qdisc show dev lo` output, or None. A netem someone else added
    (another handle) is never ours to remove."""
    for line in (tc_show or "").splitlines():
        if line.split()[:3] == ["qdisc", "netem", NETEM_HANDLE]:
            return line.strip()
    return None


def _netem() -> str | None:
    return parse_netem(run(["tc", "qdisc", "show", "dev", "lo"], timeout=5).stdout)


def roots(disk_paths: list[str] | None = None) -> list[str]:
    """Where scratch dirs can be: the temp dir, every path a disk test may write to."""
    from . import hw as HW
    out = [tempfile.gettempdir(), *(disk_paths or [])]
    try:
        if sys.platform != "win32":
            out += [m["path"] for m in HW.writable_mounts_per_disk().values() if m.get("path")]
    except Exception:   # discovery problems must never stop a run
        pass
    return [os.path.realpath(p) for p in out]


def scan(results_dir: str, scratch_roots: list[str], proc: str = "/proc", netem: bool = True) -> dict:
    """Read-only list of what dead runs left behind."""
    if sys.platform == "win32":
        return {"runs": _runs(results_dir), "scratch": _scratch(scratch_roots), "procs": [], "netem": None}
    procs = [p for p in _procs(proc, os.getpid())
             if p["owner"] != "you" or not _finished(_status(results_dir, p["run"]))]
    return {"runs": _runs(results_dir), "scratch": _scratch(scratch_roots),
            "procs": procs, "netem": _netem() if netem else None}


def empty(s: dict) -> bool:
    return not any(s.get(k) for k in ("runs", "scratch", "procs", "netem"))


def describe(s: dict) -> list[str]:
    out = []
    for r in s.get("runs", []):
        out.append(f"run {os.path.basename(r['dir'])} never finished (report still says 'running')")
    for d in s.get("scratch", []):
        out.append(f"scratch dir {d['path']} ({d['bytes'] / 2 ** 20:.0f} MiB, from run {d['run'] or '?'})")
    for p in s.get("procs", []):
        out.append(f"process {p['pid']} ({p['owner']}): {p['cmd']}")
    if s.get("netem"):
        out.append(f"network delay still on lo: {s['netem']}")
    return out


def print_scan(s: dict) -> None:
    lines = describe(s)
    if not lines:
        info("no leftovers from earlier runs")
        return
    warn("leftovers from an earlier run that didn't finish:")
    for line in lines:
        print(f"    - {line}")


def _mark_killed(run_dir: str) -> bool:
    from .report.json_out import load_report, write_json
    from .reanalyse import reanalyse
    path = os.path.join(run_dir, "report.json")
    data, _errs = load_report(path)
    if data is None:
        return False
    data["meta"]["status"] = "killed"
    phases = []
    for ph in data.get("phases", []):
        if ph.get("status") == "pending":   # never started: drop, like any interrupted run
            continue
        if ph.get("status") == "running":
            ph["status"] = "interrupted"
            ph.setdefault("notes", []).append("the run was killed during this phase")
        phases.append(ph)
    data["phases"] = phases
    write_json(path, data)
    return reanalyse(run_dir) == 0


def _alive(pid: int) -> bool:
    try:   # a zombie has exited; it only waits for its parent to collect it
        return slurp(f"/proc/{pid}/stat").rsplit(")", 1)[1].split()[0] != "Z"
    except (OSError, IndexError):
        return False


def _wait_gone(pids: list[int], secs: float = 5.0) -> None:
    """Wait for SIGTERMed processes to exit; SIGKILL the ones that don't."""
    deadline = time.monotonic() + secs
    while pids and time.monotonic() < deadline:
        pids = [p for p in pids if _alive(p)]
        if pids:
            time.sleep(0.1)
    for p in pids:
        try:
            os.kill(p, signal.SIGKILL)
        except OSError:
            pass


def fix(s: dict, sudo: bool, remove_netem: bool) -> list[str]:
    """Clean up a scan's leftovers. Returns what was done (for the console and the run's notes)."""
    done = []
    ours = [p["pid"] for p in s.get("procs", []) if p["owner"] == "you"]
    for p in s.get("procs", []):
        try:
            if p["owner"] == "you":
                os.kill(p["pid"], signal.SIGTERM)
                done.append(f"stopped leftover process {p['pid']} ({p['cmd'][:60]})")
            elif sudo:
                subprocess.call(["sudo", "-n", "kill", "-TERM", str(p["pid"])],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                done.append(f"stopped leftover root monitor {p['pid']} ({p['cmd'][:60]})")
            else:
                warn(f"leftover root process {p['pid']} still running: stop it with  sudo kill {p['pid']}")
        except OSError:
            pass
    _wait_gone(ours)   # a leftover fio may still hold its test file open
    for d in s.get("scratch", []):
        shutil.rmtree(d["path"], ignore_errors=True)
        if not os.path.exists(d["path"]):
            done.append(f"removed leftover scratch dir {d['path']} ({d['bytes'] / 2 ** 20:.0f} MiB)")
    if s.get("netem"):
        if remove_netem and sudo:
            r = run(NETEM_DEL, timeout=15)
            if r.ok:
                done.append("removed the leftover network delay from lo")
            else:
                warn(f"could not remove the delay on lo: {(r.stderr or r.stdout).strip()[:120]}")
        else:
            warn("a network delay from a killed run is still on lo; remove it with:  sudo " + " ".join(NETEM_DEL[2:]))
    for r in s.get("runs", []):
        if _mark_killed(r["dir"]):
            done.append(f"marked run {os.path.basename(r['dir'])} as killed and re-analysed it")
    for line in done:
        info(line)
    return done
