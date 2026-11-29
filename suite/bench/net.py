"""Network throughput with iperf3 (optional; only with --iperf HOST)."""

from __future__ import annotations

import json

from .. import tools as T


def run_net(ctx, host: str) -> None:
    ip = T.avail(ctx.tools, "iperf3")
    secs = int(ctx.dur(5, 10))
    with ctx.phase("net", "net", f"Network throughput to {host}") as ph:
        for label, extra in (("upload", []), ("download", ["-R"])):
            r = ctx.exec([ip, "-c", host, "-t", str(secs), "-J", *extra], timeout=secs + 30,
                         raw_name="net_iperf3")
            try:
                end = json.loads(r.stdout)["end"]
                rx = end.get("sum_received", {}).get("bits_per_second")
                ph.add(f"{label} throughput", rx / 1e6, "Mbit/s", "iperf3")
                retr = end.get("sum_sent", {}).get("retransmits")
                if retr is not None:
                    ph.add(f"{label} retransmits", retr, "packets", "iperf3", better="lower")
            except (ValueError, KeyError, TypeError):
                try:
                    msg = json.loads(r.stdout).get("error")
                except ValueError:
                    msg = None
                ph.fail("iperf3", msg or r.describe_failure())
