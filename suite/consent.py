"""Consent for tests that touch more than this run's own scratch space.

Every such test is an Offer with a risk class. All questions are asked once, at the start, before
anything is written to disk; each defaults to "no". Without a terminal everything is declined unless a
flag agreed in advance. Results use one shape everywhere:

    {key: {"granted": bool, "why": str, "label": str, "risk": str}}

Risk classes and their flags:
    disruptive   can briefly disrupt connectivity (NIC self-test, latency on lo)
                 --allow-disruptive / --no-disruptive
    extra_drive  writes test files to a drive other than the --disk-path one
                 --allow-drive DEV|MOUNT (repeatable) / --no-extra-drives
    high_wear    deliberately writes a lot to an SSD (SLC cache exhaustion)
                 --slc-test / --no-slc-test
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from .util import ask, bold, dim, is_tty, run

GB = 1000 ** 3
SLC_CAP_BYTES = 200 * GB      # upper bound for the SLC test per drive (user's choice, 2026-12-01)
SLC_CAP_FREE_FRACTION = 0.25  # ... and never more than this share of the drive's free space

HEADINGS = {
    "disruptive": "Tests that can disrupt connectivity",
    "extra_drive": "Writing test files to other drives",
    "high_wear": "Tests that add SSD wear",
}


@dataclass
class Offer:
    key: str
    label: str        # short human name, used in prompts, the sudo question and reports
    risk: str         # disruptive | extra_drive | high_wear
    text: str         # what it does and what it costs
    needs_root: bool = False
    match: tuple = ()  # extra_drive: names / paths that --allow-drive may use for it


def _flag_decision(o: Offer, args) -> tuple[bool, str] | None:
    """A decision made by a command-line flag, or None if the user has to be asked."""
    if o.risk == "disruptive":
        if getattr(args, "no_disruptive", False):
            return False, "declined with --no-disruptive"
        if getattr(args, "allow_disruptive", False):
            return True, "agreed with --allow-disruptive"
    elif o.risk == "extra_drive":
        allowed = {os.path.realpath(a) if a.startswith("/") else a for a in getattr(args, "allow_drive", None) or []}
        if allowed & set(o.match):
            return True, "agreed with --allow-drive"
        if getattr(args, "no_extra_drives", False):
            return False, "declined with --no-extra-drives"
    elif o.risk == "high_wear":
        if getattr(args, "no_slc_test", False):
            return False, "declined with --no-slc-test"
        if getattr(args, "slc_test", False):
            return True, "agreed with --slc-test"
    return None


NO_TTY_HINT = {"disruptive": "--allow-disruptive", "extra_drive": "--allow-drive DEV|MOUNT",
               "high_wear": "--slc-test"}


def decide(offers: list[Offer], args) -> dict:
    """Ask (or apply flags) for each offer. Grouped by risk class, one question per offer."""
    out: dict = {}
    pending = []
    for o in offers:
        d = _flag_decision(o, args)
        if d is not None:
            out[o.key] = {"granted": d[0], "why": d[1], "label": o.label, "risk": o.risk, "needs_root": o.needs_root}
        elif not is_tty():
            out[o.key] = {"granted": False, "label": o.label, "risk": o.risk, "needs_root": o.needs_root,
                          "why": f"no terminal to ask (agree in advance with {NO_TTY_HINT[o.risk]})"}
        else:
            pending.append(o)
    shown = set()
    for o in pending:
        if o.risk not in shown:
            shown.add(o.risk)
            print(bold(f"\n{HEADINGS[o.risk]}") + dim("  (each is off unless you say yes)"))
        yes = ask(o.text + " Run it?" if o.risk != "extra_drive" else o.text + " Allow?", "yn", "n") == "y"
        out[o.key] = {"granted": yes, "label": o.label, "risk": o.risk, "needs_root": o.needs_root,
                      "why": "you agreed at the start of the run" if yes else "you declined at the start of the run"}
    return out


def not_offered(key: str, label: str, risk: str, why: str) -> dict:
    return {key: {"granted": False, "why": f"not offered: {why}", "label": label, "risk": risk}}


# ------------------------------------------------------------------ drives

def drive_info(disk: str) -> dict:
    """Model, removable / USB flags for a whole disk (sysfs + lsblk, no root)."""
    def rd(p):
        try:
            with open(p) as f:
                return f.read().strip()
        except OSError:
            return ""
    model = rd(f"/sys/block/{disk}/device/model") or rd(f"/sys/block/{disk}/device/name")
    tran = run(["lsblk", "-dno", "TRAN", f"/dev/{disk}"], timeout=5).stdout.strip()
    return {"model": " ".join(model.split()) or None, "transport": tran or None,
            "removable": rd(f"/sys/block/{disk}/removable") == "1" or tran == "usb"}


def drive_key(disk: str) -> str:
    return f"drive:{disk}"


def slc_key(disk: str) -> str:
    return f"slc:{disk}"


def slc_cap(free_bytes: int) -> int:
    return int(min(SLC_CAP_BYTES, free_bytes * SLC_CAP_FREE_FRACTION))


def drive_offer(t: dict, write_bytes: int) -> Offer:
    disk = (t.get("disks") or ["?"])[0]
    di = t.get("info") or {}
    tran = {"nvme": "NVMe", "sata": "SATA", "ata": "ATA", "sas": "SAS", "mmc": "SD/eMMC"}.get(
        di.get("transport") or "", (di.get("transport") or "").upper())
    kind = "removable / USB drive" if di.get("removable") else f"{tran} drive".strip()
    name = f"{disk}" + (f" ({di['model']})" if di.get("model") else "")
    return Offer(
        key=drive_key(disk), label=f"test files on {name}", risk="extra_drive",
        text=(f"{name}, {kind}, mounted at {t['path']}: write a temporary test file there and benchmark it "
              f"(~{write_bytes / GB:.0f} GB written, deleted afterwards)."),
        match=(disk, os.path.realpath(t["path"])))


def slc_offer(t: dict, cap: int) -> Offer:
    disk = (t.get("disks") or ["?"])[0]
    di = t.get("info") or {}
    name = f"{disk}" + (f" ({di['model']})" if di.get("model") else "")
    return Offer(
        key=slc_key(disk), label=f"SLC cache test on {disk}", risk="high_wear",
        text=(f"SLC cache test on {name}: keep writing until the drive's fast write cache runs out, then stop "
              f"about 10 s later. Reports the cache size. Writes up to {cap / GB:.0f} GB (min of 200 GB and "
              "25% of free space); typically a fraction of a percent of the drive's rated write endurance."))
