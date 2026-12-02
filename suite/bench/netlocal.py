"""Local network benchmark: needs no server, sends nothing past the default gateway.

What it does (each part is a logged step, see net._step):
  NIC inventory     ethtool: link speed / duplex / supported vs advertised vs link-partner modes,
                    driver + firmware, offloads, ring buffers, EEE; iw for Wi-Fi signal / bitrate
  TCP settings      congestion control, default qdisc, socket buffer limits (/proc/sys)
  queueing          tc -s qdisc on every adapter (kind, drops, overlimits, backlog)
  gateway           ping + ARP of the default router: LAN latency, jitter, loss
  loopback stack    iperf3 against a private server on 127.0.0.1 (TCP 1 / N streams, UDP flood),
                    with an ss -ti socket sample mid-transfer
  latency test      tc netem on lo at emulated RTTs, iperf3 through it   [consent + root]
  NIC self-test     ethtool -t offline, then waits for the link to return [consent + root]
  counters          ethtool -S, ip -s link, tc -s, nstat: before vs after, so the report shows
                    errors / drops / retransmits that happened during the test and since boot

Disruptive tests only run if the user agreed at the start (ctx.consent).
"""

from __future__ import annotations

import json
import os
import re
import socket
import threading
import time

from .. import cleanup, recovery
from .. import tools as T
from ..util import info, read, run, slurp, warn
from .common import num
from .net import _step   # shared step log format

SYSCTLS = ["net.ipv4.tcp_congestion_control", "net.ipv4.tcp_available_congestion_control",
           "net.core.default_qdisc", "net.core.rmem_max", "net.core.wmem_max", "net.ipv4.tcp_rmem",
           "net.ipv4.tcp_wmem", "net.ipv4.tcp_mtu_probing", "net.ipv4.tcp_ecn", "net.ipv4.tcp_fastopen",
           "net.core.netdev_max_backlog", "net.ipv4.tcp_window_scaling"]

# kernel counters worth reporting (nstat names); deltas during the test and totals since boot
NSTAT_KEYS = {
    "TcpRetransSegs": "TCP segments retransmitted",
    "TcpExtTCPLostRetransmit": "TCP retransmits that were lost again",
    "TcpExtTCPTimeouts": "TCP retransmission timeouts",
    "TcpInErrs": "TCP segments received with errors",
    "TcpExtListenDrops": "connections dropped at a full listen queue",
    "TcpExtTCPBacklogDrop": "TCP packets dropped from a full socket backlog",
    "IpInDiscards": "IP packets discarded on input (no buffer space)",
    "IpOutDiscards": "IP packets discarded on output",
    "IpExtInNoRoutes": "IP packets with no route",
    "UdpRcvbufErrors": "UDP packets dropped: receive buffer full",
    "UdpSndbufErrors": "UDP packets dropped: send buffer full",
    "UdpInErrors": "UDP packets received with errors",
}
ERR_RX = re.compile(r"(err|drop|crc|miss|fifo|frame|align|over|timeout|discard|bad|fail|abort|underrun)", re.I)


# ------------------------------------------------------------------ snapshots

def _sysctls() -> dict:
    out = {}
    for k in SYSCTLS:
        try:
            out[k] = " ".join(slurp("/proc/sys/" + k.replace(".", "/")).split())
        except OSError:
            pass
    return out


def _ip_stats(ctx, ifaces: list[str], tag: str) -> dict:
    r = ctx.exec(["ip", "-j", "-s", "-s", "link", "show"], timeout=10, raw_name=f"net_local_ip_link_{tag}",
                 tool="iproute2")
    try:
        links = json.loads(r.stdout)
    except ValueError:
        return {}
    out = {}
    for ln in links:
        if ln.get("ifname") in ifaces:
            st = ln.get("stats64") or {}
            out[ln["ifname"]] = {d: st.get(d, {}) for d in ("rx", "tx")}
    return out


def _tc_stats(ctx, ifaces: list[str], tag: str) -> dict:
    out = {}
    for i in ifaces:
        r = ctx.exec(["tc", "-j", "-s", "qdisc", "show", "dev", i], timeout=10,
                     raw_name=f"net_local_tc_{tag}", tool="iproute2")
        try:
            qs = json.loads(r.stdout)
        except ValueError:
            continue
        out[i] = [{k: q.get(k) for k in ("kind", "handle", "root", "parent", "drops", "overlimits",
                                         "requeues", "backlog", "qlen", "bytes", "packets")} for q in qs]
    return out


def _nstat(ctx, tag: str) -> dict:
    # -a absolute since boot, -s don't touch nstat's history file, -z include zero counters
    r = ctx.exec(["nstat", "-asz", "--json"], timeout=10, raw_name=f"net_local_nstat_{tag}", tool="iproute2")
    try:
        return json.loads(r.stdout).get("kernel", {})
    except ValueError:
        return {}


def _ethtool_S(ctx, eth: str | None, ifaces: list[str], tag: str) -> dict:
    out = {}
    if not eth:
        return out
    for i in ifaces:
        r = ctx.exec([eth, "-S", i], timeout=10, raw_name=f"net_local_ethtool_S_{tag}")
        if not r.ok:
            continue
        d = {}
        for line in r.stdout.splitlines():
            m = re.match(r"\s+([\w\[\]\.\-]+):\s+(-?\d+)\s*$", line)
            if m:
                d[m.group(1)] = int(m.group(2))
        out[i] = d
    return out


def snapshot(ctx, ifaces: list[str], tag: str) -> dict:
    eth = T.avail(ctx.tools, "ethtool")
    return {"t": time.monotonic(), "ip": _ip_stats(ctx, ifaces, tag), "tc": _tc_stats(ctx, ifaces, tag),
            "nstat": _nstat(ctx, tag), "ethtool": _ethtool_S(ctx, eth, ifaces, tag)}


def diff(a: dict, b: dict) -> dict:
    """Counter changes between two snapshots, plus the 'since boot' totals of the error counters."""
    out: dict = {"secs": round(b.get("t", 0) - a.get("t", 0), 1), "nstat": {}, "nstat_total": {},
                 "ip": {}, "ethtool": {}, "ethtool_total": {}, "tc": {}}
    for k in NSTAT_KEYS:
        if k in b.get("nstat", {}):
            out["nstat_total"][k] = b["nstat"][k]
            out["nstat"][k] = b["nstat"][k] - a.get("nstat", {}).get(k, 0)
    for i, d in b.get("ip", {}).items():
        o = {}
        for dirn in ("rx", "tx"):
            for k, v in d.get(dirn, {}).items():
                if isinstance(v, int):
                    o[f"{dirn}_{k}"] = {"delta": v - a.get("ip", {}).get(i, {}).get(dirn, {}).get(k, 0), "total": v}
        out["ip"][i] = o
    for i, d in b.get("ethtool", {}).items():
        before = a.get("ethtool", {}).get(i, {})
        out["ethtool"][i] = {k: v - before.get(k, 0) for k, v in d.items() if ERR_RX.search(k) and v - before.get(k, 0)}
        out["ethtool_total"][i] = {k: v for k, v in d.items() if ERR_RX.search(k) and v}
    for i, qs in b.get("tc", {}).items():
        before = {(q.get("handle"), q.get("parent")): q for q in a.get("tc", {}).get(i, [])}
        rows = []
        for q in qs:
            p = before.get((q.get("handle"), q.get("parent")), {})
            rows.append({"kind": q.get("kind"), "root": q.get("root", False),
                         **{k: (q.get(k) or 0) - (p.get(k) or 0) for k in ("drops", "overlimits", "requeues")},
                         "drops_total": q.get("drops") or 0, "backlog": q.get("backlog")})
        out["tc"][i] = rows
    return out


# ------------------------------------------------------------------ NIC inventory

def _modes(block: str) -> list[int]:
    return sorted({int(x) for x in re.findall(r"\b(\d+)base", block)})


def parse_ethtool(text: str) -> dict:
    """`ethtool IFACE` -> link facts. Multi-line fields (link mode lists) are joined."""
    fields, key = {}, None
    for line in text.splitlines():
        m = re.match(r"\s+([A-Za-z][\w \-/()]*?):\s*(.*)$", line)
        if m and not line.startswith("\t\t") and not re.match(r"\s{20,}", line):
            key = m.group(1).strip()
            fields[key] = m.group(2).strip()
        elif key and line.strip():
            fields[key] += " " + line.strip()
    sp = num(r"(\d+)\s*Mb/s", fields.get("Speed", ""))
    return {
        "speed_mbps": int(sp) if sp else None,
        "duplex": fields.get("Duplex"),
        "autoneg": fields.get("Auto-negotiation"),
        "link": fields.get("Link detected"),
        "supported_max": max(_modes(fields.get("Supported link modes", "")) or [0]) or None,
        "advertised_max": max(_modes(fields.get("Advertised link modes", "")) or [0]) or None,
        "partner_max": max(_modes(fields.get("Link partner advertised link modes", "")) or [0]) or None,
        "port": fields.get("Port"),
    }


def _kv(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip()
    return out


def nic_test_support(eth: str, iface: str) -> tuple[bool, str | None]:
    """(does the driver implement `ethtool -t`, driver name) from `ethtool -i`."""
    out = run([eth, "-i", iface], timeout=10).stdout
    drv = re.search(r"^driver:\s*(\S+)", out, re.M)
    return "supports-test: yes" in out, drv.group(1) if drv else None


def nic_inventory(ctx, ph, nic: dict) -> dict:
    eth, iw = T.avail(ctx.tools, "ethtool"), T.avail(ctx.tools, "iw")
    name = nic["name"]
    info: dict = {**nic}
    try:
        info["mtu"] = int(slurp(f"/sys/class/net/{name}/mtu"))
    except (OSError, ValueError):
        pass
    r = run(["lspci", "-s", nic.get("pci", "")], timeout=5) if nic.get("pci") else None
    if r and r.ok and r.stdout.strip():
        info["model"] = r.stdout.strip().split(": ", 1)[-1]
    if eth:
        r = ctx.exec([eth, name], timeout=10, raw_name="net_local_ethtool")
        info.update(parse_ethtool(r.stdout))
        r = ctx.exec([eth, "-i", name], timeout=10, raw_name="net_local_ethtool")
        kv = _kv(r.stdout)
        info.update({"driver": kv.get("driver") or info.get("driver"), "firmware": kv.get("firmware-version"),
                     "supports_test": kv.get("supports-test") == "yes"})
        r = ctx.exec([eth, "-k", name], timeout=10, raw_name="net_local_ethtool")
        kv = _kv(r.stdout)
        info["offloads"] = {k: kv.get(k, "").split()[0] if kv.get(k) else None for k in (
            "rx-checksumming", "tx-checksumming", "tcp-segmentation-offload", "generic-segmentation-offload",
            "generic-receive-offload", "large-receive-offload")}
        r = ctx.exec([eth, "-g", name], timeout=10, raw_name="net_local_ethtool")
        if r.ok:
            pre, cur = r.stdout.split("Current hardware settings:", 1) if "Current hardware settings:" in r.stdout \
                else (r.stdout, "")
            info["ring"] = {"rx_max": num(r"RX:\s*(\d+)", pre), "rx": num(r"RX:\s*(\d+)", cur),
                            "tx_max": num(r"TX:\s*(\d+)", pre), "tx": num(r"TX:\s*(\d+)", cur)}
        r = ctx.exec([eth, "--show-eee", name], timeout=10, raw_name="net_local_ethtool")
        if r.ok:
            m = re.search(r"EEE status:\s*(.+)", r.stdout)
            info["eee"] = m.group(1).strip() if m else None
    else:
        try:
            info["speed_mbps"] = int(slurp(f"/sys/class/net/{name}/speed")) or None
        except (OSError, ValueError):
            pass
    if nic.get("wireless") and iw:
        r = ctx.exec([iw, "dev", name, "link"], timeout=10, raw_name="net_local_iw")
        if "Not connected" in r.stdout:
            info["wifi"] = {"connected": False}
        else:
            info["wifi"] = {"connected": True, "signal_dbm": num(r"signal:\s*(-?\d+)", r.stdout),
                            "tx_mbps": num(r"tx bitrate:\s*([\d.]+)", r.stdout),
                            "rx_mbps": num(r"rx bitrate:\s*([\d.]+)", r.stdout),
                            "freq_mhz": num(r"freq:\s*([\d.]+)", r.stdout)}
    # step: one line of evidence per adapter
    if nic.get("wireless"):
        w = info.get("wifi") or {}
        ev = ("not connected" if w and not w.get("connected") else
              f"signal {w.get('signal_dbm'):.0f} dBm, tx {w.get('tx_mbps'):g} Mbit/s, {w.get('freq_mhz'):.0f} MHz"
              if w.get("signal_dbm") is not None else f"state {nic['state']} (iw not available)")
    else:
        if eth:
            ev = (f"{info.get('model') or info.get('driver')}: link {info.get('speed_mbps') or '?'} Mbit/s "
                  f"{(info.get('duplex') or '').lower()}, adapter supports up to {info.get('supported_max') or '?'} "
                  "Mbit/s" + (f", other end advertises up to {info['partner_max']} Mbit/s" if info.get("partner_max")
                            else "") + f", driver {info.get('driver')}, firmware {info.get('firmware') or '?'}")
        else:
            ev = (f"{info.get('model') or info.get('driver')}: link {info.get('speed_mbps') or '?'} Mbit/s (sysfs); "
                  "install ethtool for supported / link-partner speeds, duplex and error counters")
    st = "ok" if nic["state"] == "up" else "skipped"
    _step(ph, f"nic_{name}", f"Adapter {name}{' (Wi-Fi)' if nic.get('wireless') else ''}", st,
          ev if nic["state"] == "up" else f"{nic['state']}: {ev}")
    return info


# ------------------------------------------------------------------ gateway

def gateway_steps(ctx, ph, gw: str, dev: str, count: int) -> None:
    ping = "ping"
    ctx.doing(f"pinging the gateway {gw} ({count} pings)")
    r = ctx.exec([ping, "-c", str(count), "-i", "0.2", "-q", "-I", dev, gw], timeout=count + 30,
                 raw_name="net_local_gateway_ping")
    sent, got = num(r"(\d+) packets transmitted", r.output), num(r"(\d+) received", r.output)
    errs = num(r"\+(\d+) errors", r.output) or 0
    loss = num(r"([\d.]+)% packet loss", r.output)
    if sent is None:
        _step(ph, "gw_ping", f"Gateway {gw}: ICMP echo", "failed", f"ping didn't run: {r.output.strip()[:160]}")
    elif not got:
        _step(ph, "gw_ping", f"Gateway {gw}: ICMP echo", "failed",
              f"{sent:.0f} echo requests sent via {dev}, 0 replies" +
              (f", {errs:.0f} ICMP errors returned" if errs else ", none answered or rejected (silently dropped)"))
    else:
        avg = num(r"= [\d.]+/([\d.]+)/", r.output)
        mx = num(r"= [\d.]+/[\d.]+/([\d.]+)/", r.output)
        jit = num(r"= [\d.]+/[\d.]+/[\d.]+/([\d.]+)", r.output)
        mn = num(r"= ([\d.]+)/", r.output)
        _step(ph, "gw_ping", f"Gateway {gw}: ICMP echo", "ok" if not loss else "partial",
              f"{sent:.0f} sent via {dev}, {got:.0f} replies ({loss:g}% loss), min {mn:g} / avg {avg:g} / "
              f"max {mx:g} ms, jitter {jit:g} ms")
        ph.add("gateway latency avg", avg, "ms", "ping", better="lower")
        ph.add("gateway latency max", mx, "ms", "ping", better="lower")
        ph.add("gateway jitter (mdev)", jit, "ms", "ping", better="lower")
        ph.add("gateway packet loss", loss or 0.0, "%", "ping", better="lower")
    n = run(["ip", "neigh", "show", gw, "dev", dev], timeout=5).stdout.strip()
    mac = re.search(r"lladdr\s+(\S+)", n)
    state = n.split()[-1] if n else ""
    if mac and state not in ("FAILED", "INCOMPLETE"):
        _step(ph, "gw_arp", f"Gateway {gw}: ARP", "ok", f"router answered ARP: MAC {mac.group(1)} ({state})")
    else:
        _step(ph, "gw_arp", f"Gateway {gw}: ARP", "failed",
              f"no ARP entry for the router ({state or 'none'}): it isn't answering on {dev}")


# ------------------------------------------------------------------ loopback iperf3

def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_listen(port: int, secs: float = 5) -> bool:
    end = time.monotonic() + secs
    while time.monotonic() < end:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.1)
    return False


def _ss_sample(ctx, port: int) -> dict:
    r = ctx.exec(["ss", "-tinH", "state", "established", f"( dport = :{port} )"], timeout=10,
                 raw_name="net_local_ss", tool="iproute2")
    rtts = [float(x) for x in re.findall(r"\brtt:([\d.]+)/", r.stdout)]
    cwnd = [int(x) for x in re.findall(r"\bcwnd:(\d+)", r.stdout)]
    rate = [_bps(x) for x in re.findall(r"delivery_rate (\S+)", r.stdout)]
    retr = [int(x) for x in re.findall(r"\bretrans:\d+/(\d+)", r.stdout)]
    return {"sockets": len(rtts), "rtt_ms": max(rtts) if rtts else None, "cwnd": max(cwnd) if cwnd else None,
            "delivery_rate": rate[0] if rate else None, "retrans": sum(retr) if retr else 0}


def _bps(s: str) -> str:
    """ss rate '65536000000bps' / '12.3Gbps' -> '65.5 Gbit/s'."""
    m = re.match(r"([\d.]+)([KMG]?)bps", s)
    if not m:
        return s
    v = float(m.group(1)) * {"": 1, "K": 1e3, "M": 1e6, "G": 1e9}[m.group(2)]
    return f"{v / 1e9:.1f} Gbit/s" if v >= 1e9 else f"{v / 1e6:.0f} Mbit/s"


def _client(ctx, ip, port, secs, streams=1, udp=False, raw="net_local_iperf3"):
    cmd = [ip, "-c", "127.0.0.1", "-p", str(port), "-t", str(secs), "-O", "1", "-P", str(streams), "-J"]
    if udp:
        cmd += ["-u", "-b", "0", "-l", "1400"]
    r = ctx.exec(cmd, timeout=secs + 40, raw_name=raw)
    try:
        data = json.loads(r.stdout[r.stdout.index("{"):r.stdout.rindex("}") + 1])
    except ValueError:
        data = {}
    return r, data


def loopback_tests(ctx, ph, plan: dict) -> None:
    ip = T.avail(ctx.tools, "iperf3")
    if not ip:
        _step(ph, "lo_iperf", "Loopback stack throughput (iperf3)", "skipped", "iperf3 not installed")
        ctx.skip_tool("iperf3", "not installed")
        return
    port = _free_port()
    srv = ctx.background([ip, "-s", "-B", "127.0.0.1", "-p", str(port)], "net_local_iperf3_server")
    ph.extra["_lo_server"] = port
    if not srv or not _wait_listen(port):
        _step(ph, "lo_iperf", "Loopback stack throughput (iperf3)", "failed",
              f"private iperf3 server on 127.0.0.1:{port} didn't start")
        return
    try:
        secs = int(plan.get("loopback_secs") or 10)
        for n in plan.get("loopback_streams") or [1]:
            tag = "1 stream" if n == 1 else f"{n} streams"
            ctx.doing(f"loopback TCP, {tag} ({secs} s)")
            sample: dict = {}
            t = threading.Timer(secs / 2, lambda: sample.update(_ss_sample(ctx, port)))
            t.start()
            r, data = _client(ctx, ip, port, secs, n, raw=f"net_local_iperf3_tcp_{n}")
            t.cancel()
            bps = ((data.get("end") or {}).get("sum_received") or {}).get("bits_per_second")
            if not bps:
                _step(ph, f"lo_tcp_{n}", f"Loopback TCP, {tag}", "failed", data.get("error") or r.describe_failure())
                continue
            ss_ev = (f"; ss mid-transfer: {sample['sockets']} socket(s), rtt {sample['rtt_ms']:g} ms, "
                     f"cwnd {sample['cwnd']}, delivery rate {sample['delivery_rate']}, {sample['retrans']} retrans"
                     if sample.get("sockets") else "")
            _step(ph, f"lo_tcp_{n}", f"Loopback TCP, {tag}", "ok", f"{bps / 1e9:.1f} Gbit/s over {secs} s" + ss_ev)
            ph.add(f"loopback TCP ({tag})", bps / 1e9, "Gbit/s", "iperf3", better="higher")
            if sample.get("sockets"):
                ph.extra.setdefault("ss", {})[tag] = sample
        if plan.get("loopback_udp"):
            ctx.doing(f"loopback UDP flood ({secs} s)")
            r, data = _client(ctx, ip, port, secs, 1, udp=True, raw="net_local_iperf3_udp")
            s = (data.get("end") or {}).get("sum") or {}
            if s.get("bits_per_second"):
                lost, tot = s.get("lost_packets", 0), s.get("packets", 0)
                _step(ph, "lo_udp", "Loopback UDP flood", "ok",
                      f"{s['bits_per_second'] / 1e9:.1f} Gbit/s received, {lost} of {tot} datagrams lost "
                      f"({s.get('lost_percent', 0):.1f}%) - loss here is the receiver's socket buffer overflowing, "
                      "which is what this flood is meant to show")
                ph.add("loopback UDP received", s["bits_per_second"] / 1e9, "Gbit/s", "iperf3")
                ph.add("loopback UDP loss", s.get("lost_percent", 0), "%", "iperf3", better="info")
                ph.extra["udp_lost_packets"] = lost
            else:
                _step(ph, "lo_udp", "Loopback UDP flood", "failed", data.get("error") or r.describe_failure())
    finally:
        cleanup.stop_proc(srv)


# ------------------------------------------------------------------ latency emulation (tc netem)

def netem_tests(ctx, ph, plan: dict) -> None:
    c = (ctx.consent or {}).get("netem") or {}
    title = "Latency emulation (tc netem on lo)"
    if not c.get("granted"):
        _step(ph, "netem", title, "skipped", c.get("why") or "not consented")
        return
    if not ctx.sudo:
        _step(ph, "netem", title, "skipped", "consented, but needs root and sudo isn't available"
              + (f" ({ctx.sudo_why})" if getattr(ctx, "sudo_why", None) else ""))
        return
    ip = T.avail(ctx.tools, "iperf3")
    cur = run(["tc", "qdisc", "show", "dev", "lo"], timeout=5).stdout
    if "noqueue" not in cur and cur.strip():
        _step(ph, "netem", title, "skipped", f"lo already has a custom qdisc ({cur.strip()[:80]}); not touching it")
        return
    port = _free_port()
    srv = ctx.background([ip, "-s", "-B", "127.0.0.1", "-p", str(port)], "net_local_iperf3_server")
    if not srv or not _wait_listen(port):
        _step(ph, "netem", title, "failed", "private iperf3 server didn't start")
        return
    secs = int(plan.get("netem_secs") or 15)
    try:
        for rtt in plan.get("netem_rtts") or [20]:
            delay = rtt / 2   # every loopback packet passes lo once each way: data + ACK = 2 x delay
            # a fixed handle marks the qdisc as ours, so a run killed mid-test can be cleaned up next time
            add = ctx.exec(["sudo", "-n", "tc", "qdisc", "add", "dev", "lo", "root", "handle", recovery.NETEM_HANDLE,
                            "netem", "delay",
                            f"{delay:g}ms", "limit", "100000"], timeout=15, raw_name="net_local_netem",
                           tool="iproute2")
            if not add.ok:
                _step(ph, f"netem_{rtt}", f"{title}, {rtt} ms RTT", "failed",
                      f"could not add netem: {(add.stderr or add.stdout).strip()[:160]}")
                break
            undo = cleanup.register_undo("tc netem on lo", lambda: run(
                ["sudo", "-n", "tc", "qdisc", "del", "dev", "lo", "root"], timeout=15))
            # a system change: always on the console, not just the status line
            info(f"Latency emulation: {rtt} ms round-trip delay added to lo for ~{secs} s (removed afterwards)")
            ctx.doing(f"latency emulation, TCP at {rtt} ms RTT ({secs} s)")
            try:
                pr = run(["ping", "-c", "3", "-i", "0.2", "-q", "127.0.0.1"], timeout=15)
                real = num(r"= [\d.]+/([\d.]+)/", pr.output)
                r, data = _client(ctx, ip, port, secs, 1, raw=f"net_local_iperf3_netem_{rtt}")
            finally:
                undone, why = cleanup.undo_now(undo)
                if undone:
                    info("Latency emulation: delay removed from lo")
                if not undone:
                    ph.note(f"could not remove the netem delay from lo right away ({why}); "
                            "retried at the end of the test")
            bps = ((data.get("end") or {}).get("sum_received") or {}).get("bits_per_second")
            if not bps:
                _step(ph, f"netem_{rtt}", f"{title}, {rtt} ms RTT", "failed", data.get("error") or r.describe_failure())
                continue
            _step(ph, f"netem_{rtt}", f"TCP at {rtt} ms emulated RTT", "ok",
                  f"{bps / 1e6:.0f} Mbit/s, 1 stream, {secs} s (measured ping RTT {real or '?'} ms); "
                  "lo delay removed afterwards")
            ph.add(f"TCP at {rtt} ms RTT (1 stream)", bps / 1e6, "Mbit/s", "iperf3")
            ph.extra.setdefault("netem", {})[str(rtt)] = {"mbps": bps / 1e6, "measured_rtt_ms": real}
    finally:
        cleanup.stop_proc(srv)
        left = run(["tc", "qdisc", "show", "dev", "lo"], timeout=5).stdout
        if "netem" in left:   # belt and braces: never leave a delay on lo
            run(["sudo", "-n", "tc", "qdisc", "del", "dev", "lo", "root"], timeout=15)
            if "netem" in run(["tc", "qdisc", "show", "dev", "lo"], timeout=5).stdout:
                msg = ("the latency emulation is STILL on lo (could not remove it). Remove it with: "
                       "sudo tc qdisc del dev lo root")
                warn(msg)
                ph.note(msg)
                _step(ph, "netem_cleanup", "Remove latency emulation from lo", "failed", msg)


# ------------------------------------------------------------------ NIC self-test (ethtool -t)

def selftest(ctx, ph, nics: list[dict]) -> None:
    c = (ctx.consent or {}).get("nic_selftest") or {}
    eth = T.avail(ctx.tools, "ethtool")
    cands = [n for n in nics if n.get("supports_test") and n.get("state") == "up"]
    title = "NIC hardware self-test (ethtool -t)"
    if not cands:
        why = ("ethtool not installed" if not eth else "no adapter's driver supports the ethtool self-test (" +
               ", ".join(f"{n['name']}: {n.get('driver')}" for n in nics if n.get("state") == "up") + ")")
        _step(ph, "selftest", title, "skipped", why)
        return
    if not c.get("granted"):
        _step(ph, "selftest", title, "skipped", c.get("why") or "not consented")
        return
    if not ctx.sudo:
        _step(ph, "selftest", title, "skipped", "consented, but needs root and sudo isn't available"
              + (f" ({ctx.sudo_why})" if getattr(ctx, "sudo_why", None) else ""))
        return
    for n in cands:
        name = n["name"]
        info(f"NIC self-test: {name} goes offline for the test")
        ctx.doing(f"NIC self-test on {name} (link down)")
        t0 = time.monotonic()
        r = ctx.exec(["sudo", "-n", eth, "-t", name, "offline"], timeout=180, raw_name="net_local_selftest")
        res = re.search(r"test result is (\w+)", r.output)
        fails = [ln.strip() for ln in r.output.splitlines()
                 if re.search(r"\s([1-9]\d*)\s*$", ln) and "result" not in ln.lower()]
        # wait for the link to come back
        back = None
        while time.monotonic() - t0 < 60:
            try:
                if (read(f"/sys/class/net/{name}/operstate") or "") == "up":
                    back = time.monotonic() - t0
                    break
            except OSError:
                pass
            time.sleep(0.5)
        ev = (f"result {res.group(1) if res else 'unknown'}" + (f"; non-zero tests: {'; '.join(fails)}" if fails else "")
              + (f"; link back up after {back:.0f} s" if back is not None else "; link did NOT come back within 60 s"))
        ok = res and res.group(1).upper() == "PASS" and back is not None
        _step(ph, f"selftest_{name}", f"{title}: {name}", "ok" if ok else "failed", ev)
        ph.extra.setdefault("selftest", {})[name] = {"result": res.group(1) if res else None,
                                                     "failed_tests": fails, "link_back_s": back}


# ------------------------------------------------------------------ phase

def run_local(ctx) -> None:
    plan = ctx.plan.get("net", {})
    from ..plan import physical_nics
    with ctx.phase("net_local", "net", "Local network (no server)") as ph:
        ph.extra["steps"] = []
        ph.extra["settings"] = {k: plan.get(k) for k in ("gateway", "default_iface", "loopback_secs",
                                                          "gateway_pings")}
        ph.extra["settings"]["loopback_streams"] = ",".join(map(str, plan.get("loopback_streams") or []))
        nics = physical_nics()
        ifaces = [n["name"] for n in nics]
        ph.extra["sysctl"] = sysctl = _sysctls()
        ph.extra["route"] = {"dev": plan.get("default_iface"), "gateway": plan.get("gateway"),
                             "link_mbps": plan.get("link_mbps"), "tcp_max_mbps": plan.get("tcp_max_mbps"),
                             "wireless": plan.get("wireless"), "other_routes": plan.get("other_routes")}
        before = snapshot(ctx, ifaces + ["lo"], "before")

        inv = [nic_inventory(ctx, ph, n) for n in nics]
        ph.extra["nics"] = inv
        for n in inv:
            if n.get("speed_mbps") and n.get("state") == "up":
                ph.add(f"{n['name']} link speed", n["speed_mbps"], "Mbit/s", "ethtool" if T.avail(ctx.tools, "ethtool")
                       else "sysfs", better="info")

        _step(ph, "tcp_cfg", "TCP / queueing settings", "ok",
              f"congestion control {sysctl.get('net.ipv4.tcp_congestion_control')}, default qdisc "
              f"{sysctl.get('net.core.default_qdisc')}, tcp_rmem max {_last(sysctl.get('net.ipv4.tcp_rmem'))} B, "
              f"tcp_wmem max {_last(sysctl.get('net.ipv4.tcp_wmem'))} B")
        qd = before.get("tc", {})
        for i in ifaces:
            root = next((q for q in qd.get(i, []) if q.get("root")), None)
            if root:
                _step(ph, f"qdisc_{i}", f"Queueing discipline on {i} (tc)", "ok",
                      f"{root['kind']}: {root.get('drops') or 0} drops, {root.get('overlimits') or 0} overlimits, "
                      f"{root.get('requeues') or 0} requeues since it was set up")

        if plan.get("gateway") and plan.get("default_iface"):
            gateway_steps(ctx, ph, plan["gateway"], plan["default_iface"], int(plan.get("gateway_pings") or 10))
        else:
            _step(ph, "gw_ping", "Gateway", "skipped", "no default route")

        loopback_tests(ctx, ph, plan)
        netem_tests(ctx, ph, plan)
        selftest(ctx, ph, inv)   # last: it may drop the link

        after = snapshot(ctx, ifaces + ["lo"], "after")
        ph.extra["counters"] = d = diff(before, after)
        _counter_steps(ph, d, ifaces)
        bad = [s["step"] for s in ph.extra["steps"] if s["status"] == "failed"]
        if bad:
            ph.note("failed step(s): " + ", ".join(bad) + " - see Network test steps")
            ph._failures += len(bad)


def _last(v: str | None):
    return v.split()[-1] if v else "?"


# Real faults: frames that arrived corrupted or that the NIC/driver couldn't take. "dropped" is NOT in
# here: Linux counts packets it deliberately discards (unknown protocols, unsubscribed multicast,
# no listener) as rx_dropped, which is routine.
ERR_KEYS = ("errors", "crc", "frame", "fifo", "missed", "over_errors", "length", "carrier_errors",
            "aborted", "align", "underrun", "timeout")


def _is_err(k: str) -> bool:
    return any(w in k for w in ERR_KEYS) and "drop" not in k


def _counter_steps(ph, d: dict, ifaces: list[str]) -> None:
    for i in ifaces:
        ip = d["ip"].get(i, {})
        err_d = {k: v["delta"] for k, v in ip.items() if _is_err(k) and v["delta"]}
        err_t = {k: v["total"] for k, v in ip.items() if _is_err(k) and v["total"]}
        eth_d = {k: v for k, v in d["ethtool"].get(i, {}).items() if _is_err(k)}
        eth_t = {k: v for k, v in d["ethtool_total"].get(i, {}).items() if _is_err(k)}
        drops = {k: v for k, v in ip.items() if "dropped" in k}
        flaps = ip.get("tx_carrier_changes", {})
        ev = ("errors during this test: " + (", ".join(f"{k} +{v}" for k, v in {**err_d, **eth_d}.items()) or "none")
              + "; errors since boot: " + (", ".join(f"{k} {v}" for k, v in {**err_t, **eth_t}.items()) or "none"))
        if drops:
            ev += "; kernel drops (routine - unknown protocols / unsubscribed multicast, not faults): " + \
                ", ".join(f"{k} +{v['delta']} ({v['total']} since boot)" for k, v in drops.items())
        if flaps:
            ev += f"; link changes: +{flaps['delta']} ({flaps['total']} since boot)"
        _step(ph, f"counters_{i}", f"Error / drop counters on {i} (ip -s, ethtool -S)",
              "failed" if (err_d or eth_d) else "ok", ev)
    ns = {k: v for k, v in d["nstat"].items() if v}
    _step(ph, "nstat", "Kernel network counters (nstat)", "ok",
          f"over {d['secs']:g} s: " + (", ".join(f"{k} +{v}" for k, v in ns.items()) or "no errors, drops or "
                                       "retransmits") + " (includes the loopback tests)")
