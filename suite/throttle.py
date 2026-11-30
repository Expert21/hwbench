"""Throttle detection: compares the 'fresh' start of each load phase with its heat-soaked end.

Severity: ok | info | warning | throttling
"""

from __future__ import annotations

from statistics import median


def _rows(samples: list[dict], ph: dict) -> list[dict]:
    return [r for r in samples if r.get("phase") == ph["name"]]


def _vals(rows, col) -> list[float]:
    return [r[col] for r in rows if isinstance(r.get(col), (int, float))]


def _split(rows: list[dict], fresh_secs: float = 15.0) -> tuple[list[dict], list[dict]]:
    """fresh = first ~15 s (skipping 2 s of ramp-up); soaked = last half."""
    if len(rows) < 6:
        return [], []
    t0 = rows[0]["t"]
    dur = rows[-1]["t"] - t0
    win = min(fresh_secs, max(4.0, dur * 0.25))
    fresh = [r for r in rows if t0 + 2 <= r["t"] <= t0 + 2 + win]
    soaked = rows[len(rows) // 2:]
    return fresh, soaked


def _f(component, severity, title, detail, phase=None, t=None) -> dict:
    return {"component": component, "severity": severity, "title": title, "detail": detail,
            "phase": phase, "t": t}


def _first_t(rows, pred) -> float | None:
    for r in rows:
        try:
            if pred(r):
                return r["t"]
        except TypeError:
            continue
    return None


# ---------------------------------------------------------------- CPU

def analyse_cpu(phases, samples, th, specs) -> list[dict]:
    out = []
    tj = th.get("cpu_tjmax", 95.0)
    cpu = specs.get("cpu", {})

    # configuration caps (not thermal)
    if cpu.get("frequency_caps"):
        c = cpu["frequency_caps"][0]
        out.append(_f("CPU", "warning", "CPU frequency is capped by configuration",
                      f"{len(cpu['frequency_caps'])} core policies have scaling_max_freq below hardware max "
                      f"(e.g. {c['policy']}: {c['scaling_max_mhz']} MHz vs {c['hw_max_mhz']} MHz)."))
    if cpu.get("boost_enabled") is False:
        out.append(_f("CPU", "warning", "CPU boost is disabled",
                      "Boost/turbo is off, so the CPU never exceeds base clock."))
    if cpu.get("epp") in ("power", "balance_power"):
        out.append(_f("CPU", "info", f"Energy preference is '{cpu['epp']}'",
                      "The power-saving EPP hint lowers how aggressively the CPU boosts."))

    found_problem = False
    peak_temp = None
    for ph in phases:
        if ph["name"] not in ("cpu_multi", "cpu_sustained"):
            continue
        rows = _rows(samples, ph)
        loaded = [r for r in rows if (r.get("cpu_load") or 0) >= 85]
        temps = _vals(loaded, "cpu_temp")
        if temps:
            peak_temp = max(peak_temp or 0, max(temps))
        hot = [r for r in loaded if (r.get("cpu_temp") or 0) >= tj - 2]
        if len(hot) * 1.0 >= 10:
            out.append(_f("CPU", "warning", f"CPU sat at its temperature limit ({tj:.0f} °C)",
                          f"{len(hot)} s at ≥{tj - 2:.0f} °C during {ph['title']}. Modern Ryzen/Intel CPUs "
                          "boost until they hit this limit, so this alone is expected; it means the cooler "
                          "is the limiting factor for clocks.", ph["name"], hot[0]["t"]))

        if ph["name"] != "cpu_sustained":
            continue
        fresh, soaked = _split(loaded)
        fm, sm = _vals(fresh, "cpu_mhz_avg"), _vals(soaked, "cpu_mhz_avg")
        if fm and sm:
            f_mhz, s_mhz = median(fm), median(sm)
            drop = 1 - s_mhz / f_mhz if f_mhz else 0
            s_temp = max(_vals(soaked, "cpu_temp") or [0])
            power = ph.get("extra", {}).get("pkg_watts") or _vals(soaked, "cpu_pkg_w")
            power_flat = bool(power) and len(power) > 4 and \
                (max(power[len(power) // 2:]) - min(power[len(power) // 2:])) / max(median(power), 1) < 0.06
            ev = (f"all-core clock {f_mhz:.0f} MHz fresh → {s_mhz:.0f} MHz heat-soaked "
                  f"({drop * 100:+.1f}% drop), peak {s_temp:.0f} °C (limit {tj:.0f} °C)")
            t_drop = _first_t(soaked, lambda r: r["cpu_mhz_avg"] < f_mhz * 0.93)
            if drop > 0.07 and s_temp >= tj - 5:
                found_problem = True
                out.append(_f("CPU", "throttling", "CPU thermal throttling", ev + ".", ph["name"], t_drop))
            elif drop > 0.07 and power_flat:
                found_problem = True
                out.append(_f("CPU", "warning", "CPU power-limit throttling",
                              ev + f"; package power held flat around {median(power):.0f} W, which points to "
                              "the PPT/PL1 power limit rather than heat.", ph["name"], t_drop))
            elif drop > 0.07:
                found_problem = True
                out.append(_f("CPU", "warning", "CPU clocks dropped under sustained load",
                              ev + "; temperature was not at the limit, so this is likely a power/current "
                              "(PPT/TDC/EDC) limit.", ph["name"], t_drop))
            else:
                out.append(_f("CPU", "ok", "CPU clocks held steady under sustained load", ev + ".",
                              ph["name"]))

        chunks = ph.get("extra", {}).get("chunks") or []
        full = [c for c in chunks if c["secs"] >= 8]
        if len(full) >= 3:
            first, last = full[0]["rate"], full[-1]["rate"]
            change = (last - first) / first if first else 0
            if change < -0.05:
                found_problem = True
                out.append(_f("CPU", "warning", "CPU throughput fell during sustained load",
                              f"stress-ng throughput {first:,.0f} → {last:,.0f} bogo-ops/s ({change * 100:+.1f}%).",
                              ph["name"], full[-1]["t"]))

    if peak_temp is not None and not found_problem and not any(
            x["component"] == "CPU" and x["severity"] == "ok" for x in out):
        out.append(_f("CPU", "ok", "No CPU throttling detected", f"Peak {peak_temp:.0f} °C under load."))
    return out


# ---------------------------------------------------------------- GPU

HARD_KEYS = ("thermal", "thm", "hot", "prochot", "brake", "hw slowdown", "vr_", "fit")
POWER_KEYS = ("ppt", "tdc", "edc", "power", "pwr", "current")


def classify_reasons(reasons: list[str]) -> tuple[list[str], list[str], list[str]]:
    """Split vendor throttle reasons into (thermal/hardware, power/current, other).

    *_CPU / *_SOC reasons come from an APU's shared SMU (the CPU, not the graphics card) and are
    dropped - monitor_findings already keeps only the benchmarked GPU's own reasons."""
    hard, power, other = [], [], []
    for r in reasons:
        lr = r.lower()
        if lr.endswith(("_cpu", "_soc")):
            continue
        if any(k in lr for k in HARD_KEYS):
            hard.append(r)
        elif any(k in lr for k in POWER_KEYS):
            power.append(r)
        else:
            other.append(r)
    return hard, power, other


def analyse_gpu(phases, samples, th) -> list[dict]:
    out = []
    tcol = "gpu0_junction" if any(r.get("gpu0_junction") is not None for r in samples) else "gpu0_edge"
    crit = th.get(f"{tcol}_crit")
    cap = th.get("gpu0_power_cap_w")
    found = False
    peak = None
    for ph in phases:
        if ph["name"] not in ("gpu_graphics", "gpu_sustained", "gpu_compute"):
            continue
        rows = _rows(samples, ph)
        busy = [r for r in rows if (r.get("gpu0_busy") or 0) >= 95]
        temps = _vals(busy or rows, tcol)
        if temps:
            peak = max(peak or 0, max(temps))
        if crit and temps and max(temps) >= crit - 5:
            found = True
            t = _first_t(busy or rows, lambda r: r[tcol] >= crit - 5)
            out.append(_f("GPU", "throttling" if max(temps) >= crit - 2 else "warning",
                          f"GPU {tcol.split('_')[1]} temperature near its limit",
                          f"peak {max(temps):.0f} °C vs critical {crit:.0f} °C during {ph['title']}. "
                          "The GPU reduces clocks as it approaches this point.", ph["name"], t))

        # PCIe link under load
        maxg, maxw = th.get("gpu0_pcie_max_gts"), th.get("gpu0_pcie_max_width")
        g = _vals(busy, "gpu0_pcie_gts")
        w = _vals(busy, "gpu0_pcie_width")
        if g and maxg and max(g) < maxg:
            out.append(_f("GPU", "warning", "GPU PCIe link running below its maximum speed",
                          f"{max(g):g} GT/s under load vs {maxg:g} GT/s supported. Check the slot / BIOS PCIe setting.",
                          ph["name"]))
        if w and maxw and max(w) < maxw:
            out.append(_f("GPU", "warning", "GPU PCIe link running at reduced width",
                          f"x{int(max(w))} under load vs x{int(maxw)} supported. Check the card is fully seated "
                          "and which slot it is in.", ph["name"]))

        # vendor-reported reasons (only those reported for the benchmarked GPU)
        vm = ph.get("extra", {}).get("vendor_monitor") or {}
        hard, power, other = classify_reasons(vm.get("reasons", []))
        counts, n = vm.get("counts") or {}, vm.get("samples") or 0

        def share(rs):
            if not n or not counts:
                return ", ".join(rs)
            return ", ".join(f"{r} {100 * counts.get(r, 0) / n:.0f}% of samples" for r in rs)
        if hard:
            # A thermal flag is "throttling" when it is frequent, costs real clock speed, or the chip
            # is near its critical temperature. Brief flags far from the limit with ~no clock cost
            # (e.g. the SMU's soft hotspot target on short compute bursts) are a warning, not a fault.
            frac = max(counts.get(r, 0) for r in hard) / n if n and counts else 1.0
            tc = vm.get("thermal_clock") or {}
            cost = (1 - tc["flagged_mhz"] / tc["clear_mhz"]) if tc.get("clear_mhz") else None
            pk = (vm.get("peaks") or {}).get("junction_c") or (max(temps) if temps else None)
            jcrit = th.get("gpu0_junction_crit") or crit
            near = bool(pk and jcrit and pk >= jcrit - 5)
            severe = frac >= 0.2 or near or cost is None or cost > 0.05
            ev = f"{vm.get('source')} during {ph['title']}: {share(hard)}"
            if pk:
                ev += f"; peak junction {pk:.0f} °C" + (f" (critical {jcrit:.0f} °C)" if jcrit else "")
            if cost is not None:
                ev += (f"; clock while flagged {tc['flagged_mhz']:.0f} MHz vs {tc['clear_mhz']:.0f} MHz "
                       f"unflagged at similar load ({-100 * cost:+.1f}%)")
            if severe:
                found = True
                out.append(_f("GPU", "throttling", "GPU reported thermal / hardware throttling", ev + ".",
                              ph["name"]))
            else:
                out.append(_f("GPU", "warning", "GPU briefly hit its hotspot temperature target",
                              ev + ". The firmware trimmed clocks slightly to hold the hotspot down. "
                              "This is far from the critical limit and costs little performance; if it "
                              "shows up in the sustained-load phase too, check case airflow / fan curve.",
                              ph["name"]))
        if power:
            out.append(_f("GPU", "info", "GPU reported power / current limiting",
                          f"{vm.get('source')} during {ph['title']}: {share(power)}. PPT/TDC/EDC/power-cap "
                          "flags mean the card is using its full power budget - normal under heavy load, "
                          "not overheating.", ph["name"]))
        if other:
            out.append(_f("GPU", "info", "GPU reported other limit reasons",
                          f"{vm.get('source')}: {share(other)}.", ph["name"]))

        if ph["name"] != "gpu_sustained" or len(busy) < 8:
            continue
        fresh, soaked = _split(busy)
        fs, ss = _vals(fresh, "gpu0_sclk"), _vals(soaked, "gpu0_sclk")
        if fs and ss:
            f_clk, s_clk = median(fs), median(ss)
            drop = 1 - s_clk / f_clk if f_clk else 0
            s_temp = max(_vals(soaked, tcol) or [0])
            ev = (f"core clock {f_clk:.0f} MHz fresh → {s_clk:.0f} MHz heat-soaked ({drop * 100:+.1f}%), "
                  f"peak {tcol.split('_')[1]} {s_temp:.0f} °C")
            t = _first_t(soaked, lambda r: r["gpu0_sclk"] < f_clk * 0.9)
            if drop > 0.10 and crit and s_temp >= crit - 10:
                found = True
                out.append(_f("GPU", "throttling", "GPU thermal throttling", ev + ".", ph["name"], t))
            elif drop > 0.10:
                found = True
                out.append(_f("GPU", "warning", "GPU clocks dropped under sustained load",
                              ev + "; not at the temperature limit, so likely power or voltage limits.",
                              ph["name"], t))
            else:
                out.append(_f("GPU", "ok", "GPU clocks held steady under sustained load", ev + ".", ph["name"]))
        pw = _vals(soaked, "gpu0_power_w")
        if cap and pw and median(pw) >= cap * 0.97:
            out.append(_f("GPU", "info", "GPU is running at its power limit",
                          f"median {median(pw):.0f} W vs {cap:.0f} W cap. Clocks are set by the power budget; "
                          "this is normal behaviour, not a fault.", ph["name"]))

    if peak is not None and not found and not any(x["component"] == "GPU" and x["severity"] == "ok" for x in out):
        out.append(_f("GPU", "ok", "No GPU throttling detected", f"Peak {tcol.split('_')[1]} {peak:.0f} °C."))
    return out


# ---------------------------------------------------------------- storage

def analyse_disk(phases, samples, th) -> list[dict]:
    out = []
    found = False
    peaks = {}
    for ph in phases:
        if ph.get("component") != "disk" or ph.get("status") == "skipped":
            continue
        rows = _rows(samples, ph)
        disks = (ph.get("extra", {}).get("target") or {}).get("disks") or []
        for d in disks:
            temps = _vals(rows, f"{d}_temp")
            if not temps:
                continue
            peaks[d] = max(peaks.get(d, 0), max(temps))
            tmax = th.get(f"{d}_temp_max")
            if tmax and max(temps) >= tmax:
                found = True
                out.append(_f("Storage", "throttling", f"{d} reached its thermal throttle point",
                              f"peak {max(temps):.0f} °C vs warning threshold {tmax:.0f} °C during "
                              f"{ph['title']}. The drive slows itself down above this.", ph["name"],
                              _first_t(rows, lambda r: r[f"{d}_temp"] >= tmax)))
            elif tmax and max(temps) >= tmax - 5:
                out.append(_f("Storage", "warning", f"{d} ran close to its thermal limit",
                              f"peak {max(temps):.0f} °C vs {tmax:.0f} °C threshold. A heatsink/airflow would help.",
                              ph["name"]))
            if (ph.get("extra") or {}).get("job") == "seqwrite" or ph["name"] == "disk_seqwrite":
                active = [r for r in rows if (r.get(f"disk_{d}_wmbs") or 0) > 20]
                fresh, soaked = _split(active, fresh_secs=8)
                fw, sw = _vals(fresh, f"disk_{d}_wmbs"), _vals(soaked, f"disk_{d}_wmbs")
                if fw and sw and median(fw) > 0:
                    drop = 1 - median(sw) / median(fw)
                    if drop > 0.30:
                        found = True
                        hot = tmax and max(temps) >= tmax - 5
                        out.append(_f("Storage", "throttling" if hot else "warning",
                                      f"{d} write speed fell during sustained writes",
                                      f"{median(fw):.0f} MB/s → {median(sw):.0f} MB/s ({drop * 100:.0f}% drop). " +
                                      ("The drive was hot, so this is thermal throttling." if hot else
                                       "Temperature was fine, so this is most likely the SLC write cache "
                                       "filling up (normal for TLC/QLC drives), not throttling."),
                                      ph["name"]))
    # what sits between fio and the drive: encryption / CoW / compression cost speed (mostly writes)
    stacks = {}
    for ph in phases:
        t = (ph.get("extra") or {}).get("target") or {}
        st = t.get("stack") or {}
        for d in t.get("disks") or []:
            if st and d not in stacks:
                stacks[d] = st
    heavy = {d: st for d, st in stacks.items()
             if st.get("encrypted") or st.get("compress") or st.get("fs") in ("btrfs", "zfs", "bcachefs")}
    if heavy:
        plain = [d for d in stacks if d not in heavy]
        for d, st in heavy.items():
            out.append(_f("Storage", "info", f"{d} was tested through {' + '.join(st.get('layers') or [])}",
                          "These numbers include the encryption / copy-on-write / checksum / compression "
                          "work, which mostly lowers write speed and random-write IOPS. They show what you "
                          "really get from this mount, not the drive's raw spec." +
                          (f" {', '.join(plain)} was tested on plain {stacks[plain[0]].get('fs')}, so don't "
                           "compare the drives head to head." if plain else "")))
    if peaks and not found:
        out.append(_f("Storage", "ok", "No storage throttling detected",
                      ", ".join(f"{d} peak {t:.0f} °C" for d, t in peaks.items()) + "."))
    return out


# ---------------------------------------------------------------- general

def analyse_general(phases, samples) -> list[dict]:
    out = []
    for ph in phases:
        rows = _rows(samples, ph)
        sw = _vals(rows, "swap_out_ps")
        if sw and max(sw) > 100:
            out.append(_f("System", "warning", f"System was swapping during {ph['title']}",
                          f"up to {max(sw):.0f} pages/s swapped out; results for this phase may be lower than normal.",
                          ph["name"]))
    idle = next((p for p in phases if p["name"] == "idle"), None)
    return out + _idle_check(idle, samples)


def _idle_check(idle, samples) -> list[dict]:
    out = []
    if idle:
        rows = _rows(samples, idle)
        load = _vals(rows, "cpu_load")
        if load and median(load) > 15:
            out.append(_f("System", "warning", "System was busy before the benchmark started",
                          f"median CPU load {median(load):.0f}% during the idle baseline. Close other apps "
                          "for cleaner numbers.", "idle"))
    return out


def analyse_config(specs: dict) -> list[dict]:
    """Settings that cost performance but aren't throttling (e.g. RAM below its rated speed)."""
    out = []
    m = specs.get("memory", {})
    if m.get("rated_mts") and m.get("configured_mts") and m["rated_mts"] > m["configured_mts"] * 1.02:
        out.append(_f("Memory", "warning", "RAM is running below its rated speed",
                      f"configured {m['configured_mts']:.0f} MT/s vs {m['rated_mts']:.0f} MT/s rated"
                      f"{' (from the ' + m['rated_source'] + ')' if m.get('rated_source') else ''}. Enable "
                      "EXPO / XMP in the BIOS to run it at the rated speed."))
    return out


def analyse(phases: list[dict], samples: list[dict], th: dict, specs: dict) -> tuple[list[dict], str]:
    findings = analyse_config(specs)
    comps = {p["component"] for p in phases}
    if "cpu" in comps:
        findings += analyse_cpu(phases, samples, th, specs)
    if "gpu" in comps:
        findings += analyse_gpu(phases, samples, th)
    if "disk" in comps:
        findings += analyse_disk(phases, samples, th)
    findings += analyse_general(phases, samples)

    # the same finding from two phases (e.g. graphics + sustained) is shown once
    seen, unique = set(), []
    for f in findings:
        k = (f["component"], f["severity"], f["title"], f["detail"])
        if k not in seen:
            seen.add(k)
            unique.append(f)
    findings = unique

    order = {"throttling": 0, "warning": 1, "info": 2, "ok": 3}
    findings.sort(key=lambda f: order.get(f["severity"], 9))
    thr = sorted({f["component"] for f in findings if f["severity"] == "throttling"})
    warns = [f for f in findings if f["severity"] == "warning"]
    if thr:
        verdict = f"Throttling detected: {', '.join(thr)}"
    elif warns:
        verdict = f"No hard throttling detected; {len(warns)} warning{'s' if len(warns) != 1 else ''} to review"
    else:
        verdict = "No throttling detected"
    return findings, verdict


def sensor_stats(phases: list[dict], samples: list[dict], columns: list[str]) -> dict:
    out = {}
    numeric = [c for c in columns if c not in ("t", "time", "phase")]
    for ph in phases:
        rows = _rows(samples, ph)
        if not rows:
            continue
        stats = {}
        for c in numeric:
            v = _vals(rows, c)
            if v:
                stats[c] = {"min": round(min(v), 1), "avg": round(sum(v) / len(v), 1), "max": round(max(v), 1)}
        out[ph["name"]] = stats
    return out
