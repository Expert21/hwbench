"""Markdown report."""

from __future__ import annotations

from ..util import human_bytes
from ..plan import summary_rows
from .. import memsweep as MS
from .. import preflight as PRE

ICON = {"throttling": "✖ THROTTLING", "warning": "⚠ warning", "info": "ℹ info", "ok": "✓ ok"}


def _fmt(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        if abs(v) >= 100:
            return f"{v:,.0f}"
        return f"{v:,.2f}".rstrip("0").rstrip(".")
    return str(v)


STEP_ICON = {"ok": "✓ ok", "failed": "✖ FAILED", "partial": "◐ partial", "skipped": "– skipped"}


def _delta(d: dict | None, better: str) -> str:
    if not d:
        return ""
    if d.get("changed"):
        return "≠ settings"
    if "delta_pts" in d:
        return f"{d['delta_pts']:+.1f} pts"
    pct = d["delta_pct"]
    if d.get("low_confidence"):   # too noisy to call better / worse
        return f"{pct:+.1f}%"
    if better == "info":
        return f"{pct:+.1f}%"
    good = pct > 0 if better == "higher" else pct < 0
    mark = "▲" if good else "▼"
    return f"{mark} {pct:+.1f}%" if abs(pct) >= 1 else f"{pct:+.1f}%"


CONFIDENCE_HELP = ("confirmed = two independent signals agree, or read directly; probable = one strong signal; "
                   "possible = one signal, cause guessed; inconclusive = the signals contradict each other")


def _ev_val(v) -> str:
    if isinstance(v, float):
        return f"{v:g}" if abs(v) >= 100 or v == int(v) else f"{v:.2f}".rstrip("0").rstrip(".")
    if isinstance(v, dict):
        return "{" + ", ".join(f"{k}: {_ev_val(x)}" for k, x in v.items()) + "}"
    if isinstance(v, list):
        return ", ".join(_ev_val(x) for x in v)
    return str(v)


def telemetry_line(tel: dict | None) -> str | None:
    """One line on how complete the sensor log was and what measuring cost."""
    if not tel or not tel.get("samples"):
        return None
    parts = [f"{tel['samples']} sensor samples every {tel.get('interval_s')} s"
             + (f", {tel['gaps']} late" if tel.get("gaps") else ", none late")]
    if tel.get("sampler_cpu_pct") is not None:
        parts.append(f"sampler {tel['sampler_cpu_pct']:.2f}% of one core")
    rw = tel.get("report_writes") or {}
    if rw.get("writes"):
        parts.append(f"{rw['writes']} live report writes, avg {rw['avg_ms']} ms")
    if tel.get("implausible"):
        parts.append(f"{sum(v['count'] for v in tel['implausible'].values())} impossible readings discarded")
    return "Telemetry: " + "; ".join(parts) + "."


def finding_details(f: dict) -> list[tuple[str, str]]:
    """(label, text) lines shown under a finding: what was measured, what it means, the evidence and
    the explanations that were considered. Old reports without these fields give []."""
    out = []
    if f.get("observation") and f.get("explanation"):
        out.append(("Measured", f["observation"]))
        out.append(("Likely cause", f["explanation"]))
    if f.get("evidence"):
        out.append(("Evidence", ", ".join(f"{k} {_ev_val(v)}" for k, v in f["evidence"].items())))
    if f.get("alternatives"):
        out.append(("Other explanations", "; ".join(f["alternatives"])))
    if f.get("rule"):
        out.append(("Rule", f["rule"]))
    return out


UNITS_LEGEND = ("Units: MB, GB = 10^6, 10^9 bytes; MiB, GiB = 2^20, 2^30 bytes; Mbit/s, Gbit/s = 10^6, 10^9 bits/s. "
                "± is the spread (coefficient of variation) of the per-second or per-repetition values; "
                "'usual' is the range over your last comparable runs.")


def spread_txt(r: dict) -> str:
    """' ±0.3%' for a result with a measured spread."""
    sp = r.get("spread") or {}
    return f" ±{sp['cv_pct']:.1f}%" if sp.get("cv_pct") is not None else ""


def usual_txt(h: dict | None) -> str:
    return f"usual {_fmt(h['min'])}–{_fmt(h['max'])} ({h['n']} runs)" if h else ""


def previous_text(data: dict) -> str | None:
    """The 'Compared with ...' line above the results table."""
    per = data.get("previous_runs") or {}
    if not per:
        return f"Compared with the previous run from {data['previous_run']}." if data.get("previous_run") else None
    titles = {p["name"]: p.get("title") or p["name"] for p in data.get("phases", [])}
    by_run: dict[str, list[str]] = {}
    for name, when in per.items():
        by_run.setdefault(when or "?", []).append(titles.get(name, name))
    return ("Each phase is compared with the newest earlier run that used the same settings: " +
            "; ".join(f"{when} ({', '.join(ts)})" for when, ts in sorted(by_run.items(), reverse=True)) + ".")


def phase_compare_notes(ph: dict, cmp: dict) -> list[str]:
    """Phase-level 'vs last run' lines: settings changed, started warmer / colder."""
    out = []
    for field in ("changed", "start"):
        v = next((d[field] for r in ph["results"]
                  if (d := cmp.get(f"{ph['name']}|{r['tool']}|{r['metric']}")) and d.get(field)), None)
        if v:
            out.append(v)
    return out


def friendly_col(col: str, gpu_names: dict) -> str:
    """'gpu1_edge' -> 'AMD Radeon 610M (integrated) edge'."""
    for role, info in (gpu_names or {}).items():
        if isinstance(info, dict) and col.startswith(role + "_"):
            return f"{info.get('display') or info.get('card')} — {col[len(role) + 1:].replace('_', ' ')}"
    return col


def hardware_rows(specs: dict) -> list[tuple[str, str]]:
    rows = []
    s, c, m, g, st = (specs.get(k, {}) for k in ("system", "cpu", "memory", "gpu", "storage"))
    rows.append(("System", f"{s.get('distro') or '?'}, kernel {s.get('kernel')}, {s.get('session') or ''}"))
    if s.get("board"):
        rows.append(("Motherboard", f"{s['board']} (BIOS {s.get('bios') or '?'})"))
    if c:
        topology = " / ".join(f"{c[key]} {key}" for key in ("cores", "threads") if c.get(key))
        line = str(c.get("model") or "Unknown")
        if topology:
            line += f" — {topology}"
        if c.get("max_mhz"):
            line += f", up to {c['max_mhz']:.0f} MHz"
        rows.append(("CPU", line))
        extra = ", ".join(f"{k.split('_')[1].upper()} {c[k]}" for k in ("cache_l2", "cache_l3") if c.get(k))
        gov = f"{c.get('scaling_driver')} / {c.get('governor')} / EPP {c.get('epp')} / boost " \
              f"{'on' if c.get('boost_enabled') else 'off' if c.get('boost_enabled') is False else '?'}"
        if extra or any(c.get(k) is not None for k in ("scaling_driver", "governor", "epp", "boost_enabled")):
            rows.append(("CPU cache & policy", f"{extra}; {gov}"))
    if m:
        line = f"{human_bytes(m.get('total_bytes'))} total, {human_bytes(m.get('swap_bytes'))} swap"
        dimms = m.get("dimms")
        if dimms:
            d0 = dimms[0]
            line += (f"; {len(dimms)}× {d0.get('Size')} {d0.get('Type')} @ "
                     f"{d0.get('Configured Memory Speed') or d0.get('Speed')} ({d0.get('Manufacturer')} "
                     f"{d0.get('Part Number')})")
        elif m.get("dimms_error"):
            line += f" (DIMM details: {m['dimms_error']})"
        rows.append(("Memory", line))
    gpus = g.get("gpus", [])
    for gpu in sorted(gpus, key=lambda x: not x.get("primary")):
        integrated = gpu.get("kind") == "integrated"
        if integrated:
            line = (f"{gpu.get('name')} — built into the CPU; uses "
                    f"{human_bytes(gpu.get('vram_total_bytes'))} reserved from system RAM (no VRAM of its own)")
        else:
            line = f"{gpu.get('name')} — {human_bytes(gpu.get('vram_total_bytes'))} VRAM"
        if gpu.get("max_sclk_mhz"):
            line += f", core up to {gpu['max_sclk_mhz']} MHz"
        if gpu.get("power_cap_w") and not integrated:
            line += f", power cap {gpu['power_cap_w']:.0f} W"
        p = gpu.get("pcie") or {}
        if p.get("max_gts") and not integrated:   # an iGPU's internal link isn't a real slot
            line += f", PCIe {p.get('max_gts'):g} GT/s x{p.get('max_width')}"
        if gpu.get("primary") and len(gpus) > 1:
            line += " — benchmarked"
        label = {"integrated": "Integrated graphics", "discrete": "Graphics card"}.get(gpu.get("kind"), "GPU")
        rows.append((label, line))
    kinds = {x.get("kind") for x in gpus}
    if {"integrated", "discrete"} <= kinds:
        igpu = next(x for x in gpus if x.get("kind") == "integrated")
        dgpu = next(x for x in gpus if x.get("kind") == "discrete")
        rows.append(("Why two GPUs?",
                     f"Your CPU has graphics built in ({igpu.get('name')}), separate from your graphics card "
                     f"({dgpu.get('name')}). You have one graphics card; the GPU benchmarks run on it, "
                     f"and charts and results labelled 'GPU' refer to it."))
    vk = (g.get("vulkan") or {}).get("devices") or []
    for d in vk:
        rows.append(("Vulkan device", f"{d.get('deviceName')} — {d.get('driverName')} {d.get('driverInfo', '')}, "
                                      f"API {d.get('apiVersion')}"))
    for d in st.get("disks", []):
        h = (st.get("health") or {}).get(d.get("name"), {})
        line = f"{d.get('model') or '?'} — {human_bytes(d.get('size'))}, {d.get('tran') or '?'}"
        if h.get("percentage_used") is not None:
            line += f", {h['percentage_used']}% worn, {h.get('power_on_hours')} h powered on"
        if h.get("passed") is not None:
            line += f", SMART {'PASSED' if h['passed'] else 'FAILED'}"
        rows.append((f"Disk {d.get('name')}", line))
    for n in specs.get("network") or []:
        kind = "Wi-Fi" if n.get("wireless") else "Ethernet"
        link = (f"link {n['speed_mbps']} Mbit/s" if n.get("speed_mbps") else n.get("state") or "?")
        rows.append((f"Network {n['name']}", f"{n.get('model') or kind} — {kind}, driver {n.get('driver')}, {link}"))
    return rows


def render(data: dict) -> str:
    meta = data["meta"]
    L = []
    L.append(f"# System benchmark — {meta.get('hostname')}")
    L.append("")
    L.append(f"**Started:** {meta.get('started')}  ")
    L.append(f"**Mode:** {'quick' if meta.get('quick') else 'full'}  ")
    L.append(f"**Status:** {meta.get('status')}" + (f" (finished {meta['finished']})" if meta.get("finished") else ""))
    tl = telemetry_line(meta.get("telemetry"))
    if tl:
        L.append("")
        L.append(f"*{tl}*")
    L.append("")
    if data.get("verdict"):
        L.append(f"> **{data['verdict']}**")
        L.append("")

    if data.get("findings"):
        L.append("## Throttling & findings")
        L.append("")
        L.append("| | Component | Finding | Confidence | Details |")
        L.append("|---|---|---|---|---|")
        for f in data["findings"]:
            more = "".join(f"<br>*{k}:* {v}" for k, v in finding_details(f))
            L.append(f"| {ICON.get(f['severity'], f['severity'])} | {f['component']} | {f['title']} | "
                     f"{f.get('confidence', '')} | {(f['detail'] + more).replace('|', '/')} |")
        L.append("")
        L.append(f"Confidence: {CONFIDENCE_HELP}." + (f" Diagnostic rules v{meta['rules_version']}."
                                                     if meta.get("rules_version") else ""))
        L.append("")

    L.append("## Hardware")
    L.append("")
    L.append("| Part | Details |")
    L.append("|---|---|")
    for k, v in hardware_rows(data.get("specs", {})):
        L.append(f"| {k} | {v.replace('|', '/')} |")
    pre = PRE.summary_lines((data.get("specs") or {}).get("preflight"))
    if pre:
        L.append("")
        L.append("## Before the run")
        L.append("")
        L.extend(f"- {line}" for line in pre)
    L.append("")

    L.append("## Benchmark results")
    L.append("")
    cmp = data.get("comparison", {})
    if previous_text(data):
        L.append(previous_text(data))
        L.append("")
    L.append(UNITS_LEGEND)
    L.append("")
    hist = data.get("history") or {}
    L.append("| Phase | Status | Tool | Metric | Result | vs last run |")
    L.append("|---|---|---|---|---|---|")
    for ph in data.get("phases", []):
        if not ph["results"]:
            L.append(f"| {ph['title']} | {ph['status']} | | | {'; '.join(ph['notes'])[:160]} | |")
            continue
        for i, r in enumerate(ph["results"]):
            d = cmp.get(f"{ph['name']}|{r['tool']}|{r['metric']}")
            low = " ⚠ low confidence" if r.get("confidence") == "low" else ""
            vs = " · ".join(x for x in (_delta(d, r["better"]),
                                        usual_txt(hist.get(f"{ph['name']}|{r['tool']}|{r['metric']}"))) if x)
            L.append(f"| {ph['title'] if i == 0 else ''} | {ph['status'] if i == 0 else ''} | {r['tool']} | "
                     f"{r['metric']}{low} | {_fmt(r['value'])} {r['unit']}{spread_txt(r)} | {vs} |")
        for n in ph["notes"]:
            L.append(f"| | | | note | {n.replace('|', '/')[:200]} | |")
        for why in phase_compare_notes(ph, cmp):
            L.append(f"| | | | vs last run | {why.replace('|', '/')} | |")
    L.append("")

    for ph in data.get("phases", []):
        steps = (ph.get("extra") or {}).get("steps")
        if not steps:
            continue
        L.append(f"## Network test steps ({ph['title']})")
        L.append("")
        L.append("Each part of the network test on its own, lowest layer first, with exactly what was sent and "
                 "what came back.")
        L.append("")
        L.append("| # | Step | Result | Evidence |")
        L.append("|---|---|---|---|")
        for i, s in enumerate(steps, 1):
            L.append(f"| {i} | {s['step']} | {STEP_ICON.get(s['status'], s['status'])} | "
                     f"{s['evidence'].replace('|', '/')} |")
        L.append("")

    sw = next(((p.get("extra") or {}).get("sysbench_sweep") for p in data.get("phases", [])
               if p["name"] == "mem" and ((p.get("extra") or {}).get("sysbench_sweep") or {}).get("analysis")), None)
    if sw:
        an = sw["analysis"]
        tkeys = sorted(an, key=int)
        lab = {t: "1 thread" if t == "1" else f"{t} threads" for t in tkeys}
        L.append("## Memory hierarchy (sysbench block-size sweep)")
        L.append("")
        L.append("sysbench re-reads (or re-writes) a buffer of a chosen size; working set = threads x buffer size. "
                 "While it fits on-chip, sysbench's 8-byte loop is the limit (L1/L2/L3 look the same); the drop "
                 "is where data no longer fits in the caches; the last rows are RAM speed. GB/s:")
        L.append("")
        L.append("| Working set | " + " | ".join(f"{lab[t]} {o}" for t in tkeys for o in ("read", "write")) + " |")
        L.append("|---|" + "---|" * (2 * len(tkeys)))
        xs = sorted({p[0] for t in tkeys for o in ("read", "write") for p in (an[t].get(o) or {}).get("points", [])})
        for x in xs:
            cells = []
            for t in tkeys:
                for o in ("read", "write"):
                    v = next((p[1] for p in (an[t].get(o) or {}).get("points", []) if p[0] == x), None)
                    cells.append("" if v is None else f"{v:,.1f}")
            L.append(f"| {MS.human(x)} | " + " | ".join(cells) + " |")
        L.append("")

    checks = data.get("crosschecks") or []
    if checks:
        L.append("## Cross-checks (same quantity, different tools)")
        L.append("")
        L.append("When several tools measure the same thing, they're compared here. ★ marks the most "
                 "trustworthy source; ✖ marks a value that's physically impossible for this hardware.")
        L.append("")
        for c in checks:
            icon = "⚠" if c.get("severity") == "warning" else "✓"
            L.append(f"### {icon} {c['quantity']}")
            L.append("")
            if c.get("ceiling"):
                L.append(f"Hardware ceiling: **{c['ceiling']['value']:g} {c['unit']}**. {c['ceiling']['why']}.")
                L.append("")
            L.append("| | Tool | Measurement | Value | vs ★ | Why / note |")
            L.append("|---|---|---|---|---|---|")
            for src in c.get("sources", []):
                mark = "★" if src.get("reference") else ("✖" if src.get("impossible") else "")
                vs = f"{src['vs_reference_pct']:+.1f}%" if "vs_reference_pct" in src else ""
                why = "; ".join(x for x in (src.get("trust"), src.get("note")) if x)
                L.append(f"| {mark} | {src['tool']} | {src['metric']} | {_fmt(src['value'])} {c['unit']} | {vs} | "
                         f"{why.replace('|', '/')} |")
            L.append("")
            L.append(f"**Verdict:** {c['verdict']}")
            L.append("")

    stats = data.get("sensor_stats", {})
    if stats:
        L.append("## Temperatures & clocks by phase (peak / average)")
        L.append("")
        cols = [("cpu_temp", "CPU °C"), ("cpu_mhz_avg", "CPU MHz"), ("cpu_pkg_w", "CPU W"),
                ("gpu0_junction", "GPU hotspot °C"), ("gpu0_edge", "GPU edge °C"), ("gpu0_sclk", "GPU MHz"),
                ("gpu0_power_w", "GPU W")]
        nv = sorted({c for s in stats.values() for c in s if c.endswith("_temp") and c.startswith("nvme")})
        cols += [(c, c.replace("_temp", " °C")) for c in nv]
        present = [(c, n) for c, n in cols if any(c in s for s in stats.values())]
        g0 = (data.get("thresholds", {}).get("gpu_names") or {}).get("gpu0")
        if isinstance(g0, dict) and any(c.startswith("gpu0") for c, _ in present):
            L.append(f"GPU columns are the {g0.get('display')}.")
            L.append("")
        L.append("| Phase | " + " | ".join(n for _, n in present) + " |")
        L.append("|---|" + "---|" * len(present))
        titles = {p["name"]: p["title"] for p in data.get("phases", [])}
        for ph, s in stats.items():
            cells = []
            for c, _ in present:
                v = s.get(c)
                cells.append(f"{v['max']:g} / {v['avg']:g}" if v else "—")
            L.append(f"| {titles.get(ph, ph)} | " + " | ".join(cells) + " |")
        L.append("")

    cov = data.get("coverage") or []
    if cov:
        L.append("## Coverage (did every tool run?)")
        L.append("")
        L.append("| Component | Tool | Pool | Outcome | Detail |")
        L.append("|---|---|---|---|---|")
        for r in sorted(cov, key=lambda r: (r["component"], r["tool"])):
            L.append(f"| {r['component']} | {r['tool']} | {r['pool']} | {r['status']} | "
                     f"{r['detail'].replace('|', '/')[:240]} |")
        L.append("")

    plan_rows = summary_rows(data.get("plan") or {})
    if plan_rows:
        L.append("## Run plan (options chosen from your hardware)")
        L.append("")
        L.append("| Component | Option | Value and why |")
        L.append("|---|---|---|")
        for comp, k, v in plan_rows:
            L.append(f"| {comp} | {k} | {v.replace('|', '/')} |")
        L.append("")

    L.append("## Tools")
    L.append("")
    L.append("| Pool | Tool | Status | Used for | Detail |")
    L.append("|---|---|---|---|---|")
    for t in data.get("tools", []):
        L.append(f"| {t['pool']} | {t['tool']} | {t['status']} | {t['purpose']} | "
                 f"{t.get('version') or t.get('note') or ''} |")
    if data.get("installed_this_run"):
        L.append("")
        L.append(f"Installed this run: {', '.join(data['installed_this_run'])}")
    L.append("")
    L.append("## Files")
    L.append("")
    L.append("- `samples.csv` — every sensor reading, once per second")
    L.append("- `raw/` — raw output of every tool")
    L.append("- `report.json` — everything in this report, machine-readable")
    L.append("- `report.html` — charts (written when the run finishes)")
    L.append("")
    return "\n".join(L)
