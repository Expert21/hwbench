"""Network: a step-by-step path test, latency, and throughput (optional; only with --iperf HOST).

Every step is logged on its own with the exact evidence (what was sent, what came back), so a
partial failure says *which* part failed, e.g. "ICMP echo: 30 requests, 0 replies, no ICMP errors"
while ARP, the TCP connection and all iperf3 transfers worked.

Steps, lowest layer first:
  route       which interface / gateway the kernel uses to reach the server
  icmp_echo   ping: echo requests sent / replies / ICMP errors returned
  arp         link-layer neighbour entry (only when the server is on the local subnet)
  tcp_connect iperf3's control connection to the server port
  server_info the server's own iperf3 version / OS (iperf3 --get-server-output)
  iperf3 ...  one step per transfer (direction x stream count)
"""

from __future__ import annotations

import json
import re
import shutil
import time

from .. import tools as T
from ..util import run
from .common import num

IPERF_PORT = 5201


def _step(ph, key: str, name: str, status: str, evidence: str, **data) -> dict:
    s = {"key": key, "step": name, "status": status, "evidence": evidence, **data}
    ph.extra.setdefault("steps", []).append(s)
    return s


def _route_step(ph, host: str) -> dict:
    r = run(["ip", "route", "get", host], timeout=5)
    line = (r.stdout or "").strip().splitlines()[0] if r.ok and r.stdout.strip() else ""
    dev = re.search(r"\bdev\s+(\S+)", line)
    via = re.search(r"\bvia\s+(\S+)", line)
    src = re.search(r"\bsrc\s+(\S+)", line)
    if not dev:
        return _step(ph, "route", "Route to server", "failed",
                     f"`ip route get {host}` found no route ({(r.stderr or r.stdout or '').strip()[:120]})")
    ev = (f"{src.group(1) if src else '?'} → {host} via {dev.group(1)}, " +
          (f"through gateway {via.group(1)}" if via else "on the local subnet (no router in between)"))
    return _step(ph, "route", "Route to server", "ok", ev, on_link=not via, iface=dev.group(1))


def parse_ping(text: str) -> dict:
    """`ping -q` summary -> {sent, received, errors, loss_pct, avg_ms, max_ms, mdev_ms}; missing values are None."""
    t = text or ""
    return {"sent": num(r"(\d+) packets transmitted", t), "received": num(r"(\d+) received", t),
            "errors": num(r"\+(\d+) errors", t) or 0, "loss_pct": num(r"([\d.]+)% packet loss", t),
            "avg_ms": num(r"= [\d.]+/([\d.]+)/", t), "max_ms": num(r"= [\d.]+/[\d.]+/([\d.]+)/", t),
            "mdev_ms": num(r"= [\d.]+/[\d.]+/[\d.]+/([\d.]+)", t)}


def parse_iperf3_json(text: str) -> dict:
    """iperf3 -J output (possibly with text around it) -> the JSON object, or {} if there is none."""
    t = text or ""
    try:
        return json.loads(t[t.index("{"):t.rindex("}") + 1])
    except ValueError:
        return {}


def _ping_step(ctx, ph, host: str, count: int, ping: str | None = None) -> None:
    ping = ping or shutil.which("ping")
    if not ping:
        _step(ph, "icmp_echo", "ICMP echo (ping)", "skipped", "ping is not installed")
        return
    r = ctx.exec([ping, "-c", str(count), "-i", "0.2", "-q", host], timeout=count + 30, raw_name="net_ping")
    pg = parse_ping(r.output)
    sent, got, errs, loss = pg["sent"], pg["received"], pg["errors"], pg["loss_pct"]
    if sent is None:
        _step(ph, "icmp_echo", "ICMP echo (ping)", "failed",
              f"ping didn't run: {r.describe_failure() or r.output.strip()[:160]}")
        return
    base = f"{sent:.0f} echo requests sent, {got or 0:.0f} replies"
    if not got:
        how = (f", {errs:.0f} ICMP errors came back (e.g. 'Destination Host Unreachable')" if errs else
               ", no ICMP errors came back either: the requests were silently dropped")
        _step(ph, "icmp_echo", "ICMP echo (ping)", "failed", base + how,
              sent=sent, received=0, errors=errs)
        return
    m, mx, jit = pg["avg_ms"], pg["max_ms"], pg["mdev_ms"]
    status = "ok" if not loss else "partial"
    _step(ph, "icmp_echo", "ICMP echo (ping)", status,
          base + f" ({loss:g}% loss), avg {m:g} ms, max {mx:g} ms", sent=sent, received=got, errors=errs)
    ph.add("latency avg", m, "ms", "ping", better="lower")
    ph.add("latency max", mx, "ms", "ping", better="lower")
    ph.add("jitter (mdev)", jit, "ms", "ping", better="lower")
    ph.add("packet loss", loss or 0.0, "%", "ping", better="lower")


def _arp_step(ph, host: str, route: dict) -> None:
    if route.get("status") != "ok":
        return
    if route.get("iface") == "lo":
        _step(ph, "arp", "Link-layer neighbour (ARP)", "skipped",
              "server is this machine (loopback): there is no link layer to check")
        return
    if not route.get("on_link"):
        _step(ph, "arp", "Link-layer neighbour (ARP)", "skipped",
              "server is behind a router, so only the gateway's MAC address is visible from here")
        return
    r = run(["ip", "neigh", "show", host], timeout=5)
    line = r.stdout.strip()
    mac = re.search(r"lladdr\s+(\S+)", line)
    state = line.split()[-1] if line else ""
    if mac and state not in ("FAILED", "INCOMPLETE"):
        _step(ph, "arp", "Link-layer neighbour (ARP)", "ok",
              f"{host} answered ARP: MAC {mac.group(1)} ({state}), so the machine is powered on and on "
              "this network", mac=mac.group(1))
    else:
        _step(ph, "arp", "Link-layer neighbour (ARP)", "failed",
              f"no ARP reply from {host} ({state or 'no neighbour entry'}): nothing on this subnet "
              "answers to that address - the machine is off, asleep, or has a different IP")


def _iperf(ctx, ip: str, host: str, secs: int, streams: int, reverse: bool, raw: str):
    cmd = [ip, "-c", host, "-p", str(IPERF_PORT), "-t", str(secs), "-O", "2", "-P", str(streams), "-J",
           "--get-server-output"] + (["-R"] if reverse else [])
    for attempt in range(3):
        r = ctx.exec(cmd, timeout=secs + 40, raw_name=raw)
        data = parse_iperf3_json(r.stdout)
        err = data.get("error") or ""
        if "busy" in err.lower() and attempt < 2:   # server still finishing the previous test
            time.sleep(3)
            continue
        return r, data, err
    return r, data, err


def _connect_step(ph, host: str, data: dict, err: str, r) -> bool:
    """iperf3's control connection = a plain TCP connect to the server port."""
    conn = ((data.get("start") or {}).get("connected") or [{}])[0]
    if conn.get("remote_host"):
        _step(ph, "tcp_connect", f"TCP connection to port {IPERF_PORT} (iperf3)", "ok",
              f"{conn.get('local_host')}:{conn.get('local_port')} → {conn.get('remote_host')}:"
              f"{conn.get('remote_port')} connected")
        return True
    e = (err or r.describe_failure() or "").strip()
    low = e.lower()
    if "refused" in low:
        why = ("connection refused: the machine answered but nothing listens on that port - start "
               "`iperf3 -s` on it")
    elif "timed out" in low or "no route" in low or "unreachable" in low:
        why = ("no answer to the connection attempt: a firewall on the server (or between) is dropping "
               f"TCP port {IPERF_PORT}, or the machine is off")
    else:
        why = "the connection failed"
    _step(ph, "tcp_connect", f"TCP connection to port {IPERF_PORT} (iperf3)", "failed", f"{why} (iperf3: {e[:160]})")
    return False


def server_info(data: dict) -> dict:
    """The server's iperf3 version / OS. Only sent to the client when the server runs with -J;
    plain and -V servers send text without it (-V prints the OS only on the server's own console)."""
    so = data.get("server_output_json") or {}
    st = so.get("start") or {}
    if st.get("system_info"):
        return {"version": st.get("version"), "system": st.get("system_info"), "mode": "json"}
    txt = data.get("server_output_text") or ""
    ver = re.search(r"^(iperf \d[\w.]*)", txt, re.M)
    sysl = re.search(r"^((?:Linux|Darwin|FreeBSD|OpenBSD|CYGWIN\S*|MSYS\S*|MINGW\S*|Windows)\b.*)$", txt, re.M)
    return {"version": ver.group(1) if ver else None, "system": sysl.group(1).strip() if sysl else None,
            "mode": "text" if txt else None}


def server_os(system: str | None) -> str | None:
    s = (system or "").lower()
    if not s:
        return None
    if "windows" in s or "cygwin" in s or "msys" in s or "mingw" in s:
        return "Windows"
    if "darwin" in s:
        return "macOS"
    if "linux" in s:
        return "Linux"
    if "bsd" in s:
        return "BSD"
    return None


def tcp_rtt(add, end: dict, tag: str) -> None:
    """Linux reports the kernel's TCP round-trip estimate for the sending side (uploads only)."""
    snd = [s.get("sender") or {} for s in end.get("streams") or []]
    mins = [s["min_rtt"] for s in snd if s.get("min_rtt")]
    means = [s["mean_rtt"] for s in snd if s.get("mean_rtt")]
    if not mins:
        return
    if tag == "1 stream":
        add("latency idle (TCP RTT min)", min(mins) / 1000, "ms", "iperf3", better="lower")
    add(f"latency under load (TCP RTT avg, {tag})", sum(means) / len(means) / 1000, "ms", "iperf3",
        better="lower")


def run_net(ctx, host: str) -> None:
    ip = T.avail(ctx.tools, "iperf3")
    plan = ctx.plan.get("net", {}).get("remote", {})
    secs = int(plan.get("secs") or ctx.dur(10, 30))
    streams = plan.get("streams") or [1]
    with ctx.phase("net", "net", f"Network to {host} (iperf3 server)") as ph:
        ph.extra["settings"] = {"host": host, "iface": plan.get("iface"), "link_mbps": plan.get("link_mbps"),
                                "secs": secs, "streams": ",".join(map(str, streams))}
        ph.extra["route"] = {k: plan.get(k) for k in ("iface", "link_mbps", "tcp_max_mbps", "wireless", "local")}
        ph.extra["steps"] = []
        if plan.get("local"):
            ph.note(f"{host} is this machine: the test never leaves it, so it measures the loopback, "
                    "not the network")
        from .netlocal import snapshot, diff
        iface = plan.get("iface")
        before = snapshot(ctx, [iface], "remote_before") if iface and iface != "lo" else None
        payload = {"up": 0, "down": 0, "mss": None}
        route = _route_step(ph, host)
        _ping_step(ctx, ph, host, int(plan.get("ping_count") or 10))
        _arp_step(ph, host, route)   # after ping, which refreshes the neighbour entry

        connected = None
        for n in streams:
            tag = "1 stream" if n == 1 else f"{n} streams"
            for label, rev in (("upload", False), ("download", True)):
                name = f"iperf3 {label}, {tag}"
                if connected is False:
                    _step(ph, f"iperf3_{label}_{n}", name, "skipped", "not attempted: the TCP connection failed")
                    continue
                r, data, err = _iperf(ctx, ip, host, secs, n, rev, f"net_iperf3_{label}_{n}")
                if connected is None:
                    connected = _connect_step(ph, host, data, err, r)
                    si = server_info(data)
                    if connected:
                        if si.get("system"):
                            os_ = server_os(si["system"])
                            _step(ph, "server_info", "Server identity", "ok",
                                  f"{si.get('version') or 'iperf3'} on {si['system'][:120]}", os=os_)
                            ph.extra["server_os"] = os_
                        else:
                            _step(ph, "server_info", "Server identity", "skipped",
                                  "the server didn't report its OS: a plain `iperf3 -s` doesn't send it - "
                                  "start the server with `iperf3 -s -J` to have it logged"
                                  if si.get("mode") == "text" else
                                  "the server sent no output of its own (iperf3 older than 3.1?), so its OS "
                                  "is unknown")
                    if not connected:
                        ph.fail("iperf3", f"could not connect to {host}:{IPERF_PORT}")
                        _step(ph, f"iperf3_{label}_{n}", name, "skipped", "not attempted: the TCP connection failed")
                        continue
                end = data.get("end") or {}
                rx = (end.get("sum_received") or {}).get("bits_per_second")
                if not rx:
                    msg = err or r.describe_failure() or "no result"
                    _step(ph, f"iperf3_{label}_{n}", name, "failed", msg[:200])
                    ph.fail("iperf3", f"{label} ({tag}): {msg}")
                    continue
                # payload bytes incl. the omitted ramp-up seconds (the NIC counted those too)
                moved = sum((iv.get("sum") or {}).get("bytes", 0) for iv in data.get("intervals") or [])
                payload["down" if rev else "up"] += moved
                payload["mss"] = payload["mss"] or (data.get("start") or {}).get("tcp_mss_default")
                retr = (end.get("sum_sent") or {}).get("retransmits")
                if retr is not None and not rev:
                    payload["iperf_retrans"] = payload.get("iperf_retrans", 0) + retr
                _step(ph, f"iperf3_{label}_{n}", name, "ok",
                      f"{rx / 1e6:.0f} Mbit/s over {secs} s" + (f", {retr} retransmits" if retr is not None else ""))
                ph.add(f"{label} ({tag})", rx / 1e6, "Mbit/s", "iperf3")
                if retr is not None:
                    ph.add(f"{label} retransmits ({tag})", retr, "packets", "iperf3", better="lower")
                if not rev:
                    tcp_rtt(ph.add, end, tag)
        if before:
            ph.extra["counters"] = diff(before, snapshot(ctx, [iface], "remote_after"))
            ph.extra["payload"] = payload
        if any(s["status"] == "failed" for s in ph.extra["steps"]):
            bad = [s["step"] for s in ph.extra["steps"] if s["status"] == "failed"]
            ph.note("failed step(s): " + ", ".join(bad) + " - see Network test steps")
            ph._failures += len(bad)   # phase shows "partial"; these are steps, not tool failures


# ------------------------------------------------------------------ reanalysis of stored runs

def raw_result(path: str):
    """Last command recorded in a raw/<name>.txt file -> CmdResult."""
    from ..util import CmdResult
    with open(path, errors="replace") as f:
        txt = f.read()
    last = txt.split("\n$ ")[-1].lstrip("$ ")
    m = re.match(r"(.*)\n# exit=(-?\d+) timed_out=(\w+)\n", last)
    if not m:
        return CmdResult([], 1, last, "")
    out, _, err = last[m.end():].partition("\n# --- stderr ---\n")
    return CmdResult(m.group(1).split(), int(m.group(2)), out, err, timed_out=m.group(3) == "True")


def reparse(ph: dict, raw_dir: str, specs: dict, add) -> None:
    """Rebuild the step log of a network phase from its raw files (runs made before steps existed)."""
    import os
    if ph["name"] != "net" or (ph.get("extra") or {}).get("steps"):
        return

    class _P:   # the bits of a Phase the net helpers use
        def __init__(self):
            self.extra = {"steps": []}

        def add(self, metric, value, unit, tool, better="higher"):
            add(ph, metric, value, unit, tool, better)
    P = _P()
    ph.setdefault("extra", {})
    host = (ph["extra"].get("settings") or {}).get("host") or ph["title"].rsplit(" ", 1)[-1]
    rt = ph["extra"].get("route") or {}
    _step(P, "route", "Route to server", "ok" if rt.get("iface") else "skipped",
          f"via {rt['iface']} (from the run plan; gateway not recorded by this run)" if rt.get("iface")
          else "not recorded by this run")
    ping_raw = os.path.join(raw_dir, "net_ping.txt")
    if os.path.exists(ping_raw):
        ph["results"] = [r for r in ph["results"] if r["tool"] != "ping"]   # re-derived below

        class _C:
            def exec(self, *a, **k):
                return raw_result(ping_raw)
        _ping_step(_C(), P, host, 0, ping="ping")   # replays the stored output
    _step(P, "arp", "Link-layer neighbour (ARP)", "skipped", "not recorded by this run (added in 0.3.1-2)")
    first = True
    for fn in sorted(os.listdir(raw_dir), key=lambda f: (int(re.sub(r"\D", "", f) or 0), "download" in f)):
        m = re.match(r"net_iperf3_(upload|download)_(\d+)\.txt$", fn)
        if not m:
            continue
        r = raw_result(os.path.join(raw_dir, fn))
        data = parse_iperf3_json(r.stdout)
        label, n = m.group(1), int(m.group(2))
        tag = "1 stream" if n == 1 else f"{n} streams"
        if first:
            first = False
            if _connect_step(P, host, data, data.get("error") or "", r):
                si = server_info(data)
                _step(P, "server_info", "Server identity", "ok" if si.get("system") else "skipped",
                      f"{si.get('version')} on {si['system']}" if si.get("system") else
                      "not requested by this run (added in 0.3.1-2), so the server's OS is unknown",
                      os=server_os(si.get("system")))
                ph["extra"]["server_os"] = server_os(si.get("system"))
        end = data.get("end") or {}
        rx = (end.get("sum_received") or {}).get("bits_per_second")
        retr = (end.get("sum_sent") or {}).get("retransmits")
        _step(P, f"iperf3_{label}_{n}", f"iperf3 {label}, {tag}", "ok" if rx else "failed",
              (f"{rx / 1e6:.0f} Mbit/s" + (f", {retr} retransmits" if retr is not None else "")) if rx
              else (data.get("error") or r.describe_failure() or "no result"))
        if label == "upload" and rx:
            tcp_rtt(P.add, end, tag)
    ph["extra"]["steps"] = P.extra["steps"]
    bad = [s_["step"] for s_ in P.extra["steps"] if s_["status"] == "failed"]
    ph["notes"] = [n for n in ph["notes"] if "ping" not in n and not n.startswith("failed step")]
    if bad:
        ph["notes"].append("failed step(s): " + ", ".join(bad) + " - see Network test steps")
        if ph.get("status") == "ok":
            ph["status"] = "partial"
