"""Throttle detection: compares the 'fresh' start of each load phase with its heat-soaked end.

Every finding keeps the old keys (component, severity, title, detail, phase, t) and adds:
  rule          stable id of the rule that produced it, e.g. "cpu.sustained_clock_drop"
  confidence    confirmed     two independent signals agree, or a setting / value read directly
                probable      one strong signal with a well-known cause
                possible      one signal; the cause is a guess
                inconclusive  the signals contradict each other (both are listed)
  observation   what was measured (fact)
  explanation   what it most likely means (diagnosis)
  evidence      {name: value} behind the finding (values, thresholds, times)
  alternatives  other explanations considered, and why each was ruled out or left open

Severity: ok | info | warning | throttling
"""

from __future__ import annotations

import re
from statistics import median

from . import preflight

RULES_VERSION = 1    # bump when a rule's logic or thresholds change (recorded in meta.rules_version)
CONFIDENCE = ("confirmed", "probable", "possible", "inconclusive")
INACTIVE = ("skipped", "unsupported", "pending")


def _rows(samples: list[dict], ph: dict) -> list[dict]:
    """A phase's samples, without the boundary rows whose interval spans two phases ("mixed")."""
    return [r for r in samples if r.get("phase") == ph["name"] and not r.get("mixed")]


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


def auto_rule(component: str, title: str) -> str:
    """A rule id from the title's plain words (device names and numbers left out)."""
    words = [w.strip(".,:;()'\"") for w in title.lower().split()]
    words = [w for w in words if w.isalpha()][:5]
    return f"{component.lower()}.{'_'.join(words) or 'finding'}"


def _f(component, severity, title, detail, phase=None, t=None, *, rule=None, confidence=None,
       observation=None, explanation=None, evidence=None, alternatives=None) -> dict:
    f = {"component": component, "severity": severity, "title": title, "detail": detail,
         "phase": phase, "t": t, "rule": rule or auto_rule(component, title),
         "confidence": confidence or "probable"}
    assert f["confidence"] in CONFIDENCE, f["confidence"]
    if observation:
        f["observation"] = observation
    if explanation:
        f["explanation"] = explanation
    if evidence:
        f["evidence"] = {k: (round(v, 2) if isinstance(v, float) else v) for k, v in evidence.items()
                         if v is not None}
    if alternatives:
        f["alternatives"] = alternatives
    return f


def complete(f: dict) -> dict:
    """Give a finding made elsewhere (pre-flight, history, cross-checks) the structured fields."""
    f.setdefault("rule", auto_rule(f.get("component", "system"), f.get("title", "")))
    f.setdefault("confidence", "probable")
    return f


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
    tj_read = th.get("cpu_tjmax_source") == "sysfs"
    cpu = specs.get("cpu", {})

    # configuration caps (not thermal): read directly from sysfs. Runs with a pre-flight check (0.6.0+)
    # report these there already, so they're only added here for older runs
    if specs.get("preflight"):
        cpu = {k: v for k, v in cpu.items() if k not in ("frequency_caps", "boost_enabled", "epp")}
    if cpu.get("frequency_caps"):
        c = cpu["frequency_caps"][0]
        out.append(_f("CPU", "warning", "CPU frequency is capped by configuration",
                      f"{len(cpu['frequency_caps'])} core policies have scaling_max_freq below hardware max "
                      f"(e.g. {c['policy']}: {c['scaling_max_mhz']} MHz vs {c['hw_max_mhz']} MHz).",
                      rule="cpu.config_freq_cap", confidence="confirmed",
                      evidence={"policies": len(cpu["frequency_caps"]), "scaling_max_mhz": c["scaling_max_mhz"],
                                "hw_max_mhz": c["hw_max_mhz"]}))
    if cpu.get("boost_enabled") is False:
        out.append(_f("CPU", "warning", "CPU boost is disabled",
                      "Boost/turbo is off, so the CPU never exceeds base clock.",
                      rule="cpu.config_boost_off", confidence="confirmed", evidence={"boost_enabled": False}))
    if cpu.get("epp") in ("power", "balance_power"):
        out.append(_f("CPU", "info", f"Energy preference is '{cpu['epp']}'",
                      "The power-saving EPP hint lowers how aggressively the CPU boosts.",
                      rule="cpu.config_epp", confidence="confirmed", evidence={"epp": cpu["epp"]}))

    found_problem = False
    peak_temp = None
    clock_drop = None   # from cpu_sustained, to corroborate the throughput rule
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
                          "is the limiting factor for clocks.", ph["name"], hot[0]["t"],
                          rule="cpu.temp_at_limit", confidence="confirmed" if tj_read else "probable",
                          observation=f"{len(hot)} loaded samples at ≥{tj - 2:.0f} °C",
                          explanation="the cooler, not the power budget, sets the boost clock",
                          evidence={"secs_at_limit": len(hot), "threshold_c": tj - 2, "limit_c": tj,
                                    "limit_source": "sysfs" if tj_read else "assumed default"},
                          alternatives=None if tj_read else ["the limit is an assumed default (the sensor "
                                                             "reports none), so 'at the limit' may be off"]))

        if ph["name"] != "cpu_sustained":
            continue
        fresh, soaked = _split(loaded)
        fm, sm = _vals(fresh, "cpu_mhz_avg"), _vals(soaked, "cpu_mhz_avg")
        chunks = ph.get("extra", {}).get("chunks") or []
        full = [c for c in chunks if c["secs"] >= 8]
        tput = ((full[-1]["rate"] - full[0]["rate"]) / full[0]["rate"]) if len(full) >= 3 and full[0]["rate"] \
            else None
        if fm and sm:
            f_mhz, s_mhz = median(fm), median(sm)
            drop = 1 - s_mhz / f_mhz if f_mhz else 0
            clock_drop = drop
            s_temp = max(_vals(soaked, "cpu_temp") or [0])
            power = ph.get("extra", {}).get("pkg_watts") or _vals(soaked, "cpu_pkg_w")
            power_flat = bool(power) and len(power) > 4 and \
                (max(power[len(power) // 2:]) - min(power[len(power) // 2:])) / max(median(power), 1) < 0.06
            obs = f"all-core clock {f_mhz:.0f} MHz fresh → {s_mhz:.0f} MHz heat-soaked ({drop * 100:+.1f}%)"
            ev = obs + f", peak {s_temp:.0f} °C (limit {tj:.0f} °C)"
            evidence = {"fresh_mhz": f_mhz, "soaked_mhz": s_mhz, "drop_pct": 100 * drop, "drop_threshold_pct": 7,
                        "peak_c": s_temp, "limit_c": tj, "pkg_w_median": median(power) if power else None,
                        "pkg_w_flat": power_flat if power else None,
                        "throughput_change_pct": 100 * tput if tput is not None else None}
            t_drop = _first_t(soaked, lambda r: r["cpu_mhz_avg"] < f_mhz * 0.93)
            hot_soak = s_temp >= tj - 5
            # contradiction: clocks "dropped" but the work rate didn't (e.g. the average includes idle cores)
            held = tput is not None and tput > -0.02
            contra = ([f"stress-ng throughput held ({100 * tput:+.1f}%), which contradicts a real clock loss"]
                      if held else [])
            if drop > 0.07 and hot_soak:
                found_problem = True
                alts = (["power limit: package power was also flat, so the power budget may share the blame"]
                        if power_flat else []) + contra
                out.append(_f("CPU", "throttling", "CPU thermal throttling", ev + ".", ph["name"], t_drop,
                              rule="cpu.sustained_clock_drop", confidence="inconclusive" if held else "confirmed",
                              observation=obs, explanation=f"thermal limit (peak {s_temp:.0f} °C, within 5 °C of "
                                                           f"{tj:.0f} °C)", evidence=evidence, alternatives=alts))
            elif drop > 0.07 and power_flat:
                found_problem = True
                out.append(_f("CPU", "warning", "CPU power-limit throttling",
                              ev + f"; package power held flat around {median(power):.0f} W, which points to "
                              "the PPT/PL1 power limit rather than heat.", ph["name"], t_drop,
                              rule="cpu.sustained_clock_drop", confidence="inconclusive" if held else "probable",
                              observation=obs, explanation=f"package power limit (flat at {median(power):.0f} W)",
                              evidence=evidence,
                              alternatives=[f"thermal: ruled out, peak {s_temp:.0f} °C is more than 5 °C below "
                                            f"the {tj:.0f} °C limit"] + contra))
            elif drop > 0.07:
                found_problem = True
                out.append(_f("CPU", "warning", "CPU clocks dropped under sustained load",
                              ev + "; temperature was not at the limit, so this is likely a power/current "
                              "(PPT/TDC/EDC) limit.", ph["name"], t_drop,
                              rule="cpu.sustained_clock_drop", confidence="inconclusive" if held else "possible",
                              observation=obs, explanation="power or current (PPT/TDC/EDC) limit",
                              evidence=evidence,
                              alternatives=[f"thermal: ruled out, peak {s_temp:.0f} °C vs {tj:.0f} °C limit",
                                            "power limit: " + ("package power was not flat, so not a simple "
                                                               "power cap" if power else
                                                               "package power wasn't measured (needs RAPL or "
                                                               "turbostat), so this can't be confirmed")] + contra))
            else:
                out.append(_f("CPU", "ok", "CPU clocks held steady under sustained load", ev + ".",
                              ph["name"], rule="cpu.sustained_clock_drop", confidence="confirmed",
                              observation=obs, evidence=evidence))

        if tput is not None and tput < -0.05:
            found_problem = True
            first, last = full[0]["rate"], full[-1]["rate"]
            with_clock = clock_drop is not None and clock_drop > 0.05
            out.append(_f("CPU", "warning", "CPU throughput fell during sustained load",
                          f"stress-ng throughput {first:,.0f} → {last:,.0f} bogo-ops/s ({tput * 100:+.1f}%).",
                          ph["name"], full[-1]["t"], rule="cpu.throughput_fall",
                          confidence="confirmed" if with_clock else "possible",
                          observation=f"stress-ng {first:,.0f} → {last:,.0f} bogo-ops/s ({tput * 100:+.1f}%)",
                          explanation="lower clocks under heat or power limits" if with_clock else
                          "unclear: clocks didn't drop by much",
                          evidence={"first_ops": first, "last_ops": last, "change_pct": 100 * tput,
                                    "threshold_pct": -5,
                                    "clock_drop_pct": 100 * clock_drop if clock_drop is not None else None},
                          alternatives=None if with_clock else [
                              "background load taking CPU time (see the pre-flight check)",
                              "memory or cache contention rather than clock speed"]))

    if peak_temp is not None and not found_problem and not any(
            x["component"] == "CPU" and x["severity"] == "ok" for x in out):
        out.append(_f("CPU", "ok", "No CPU throttling detected", f"Peak {peak_temp:.0f} °C under load.",
                      rule="cpu.no_throttling", confidence="probable", evidence={"peak_c": peak_temp},
                      alternatives=None if any(p["name"] == "cpu_sustained" for p in phases) else
                      ["no sustained-load phase ran, so slow clock loss can't be ruled out"]))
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
                          "The GPU reduces clocks as it approaches this point.", ph["name"], t,
                          rule="gpu.temp_near_limit", confidence="probable",
                          observation=f"peak {tcol.split('_')[1]} {max(temps):.0f} °C, critical {crit:.0f} °C",
                          explanation="the GPU cuts clocks as it nears the critical temperature",
                          evidence={"peak_c": max(temps), "critical_c": crit, "margin_c": 5, "sensor": tcol}))

        # PCIe link under load
        maxg, maxw = th.get("gpu0_pcie_max_gts"), th.get("gpu0_pcie_max_width")
        g = _vals(busy, "gpu0_pcie_gts")
        w = _vals(busy, "gpu0_pcie_width")
        if g and maxg and max(g) < maxg:
            out.append(_f("GPU", "warning", "GPU PCIe link running below its maximum speed",
                          f"{max(g):g} GT/s under load vs {maxg:g} GT/s supported. Check the slot / BIOS PCIe setting.",
                          ph["name"], rule="gpu.pcie_speed", confidence="probable",
                          observation=f"{max(g):g} GT/s while busy (max {maxg:g})",
                          explanation="slot, riser or BIOS PCIe generation setting",
                          evidence={"gts_under_load": max(g), "gts_max": maxg, "busy_samples": len(busy)},
                          alternatives=["link power management: ruled out as far as possible, the speed was "
                                        "read while the GPU was ≥95% busy"]))
        if w and maxw and max(w) < maxw:
            out.append(_f("GPU", "warning", "GPU PCIe link running at reduced width",
                          f"x{int(max(w))} under load vs x{int(maxw)} supported. Check the card is fully seated "
                          "and which slot it is in.", ph["name"], rule="gpu.pcie_width", confidence="probable",
                          observation=f"x{int(max(w))} while busy (max x{int(maxw)})",
                          explanation="the card isn't fully seated, or the slot is wired with fewer lanes",
                          evidence={"width_under_load": max(w), "width_max": maxw},
                          alternatives=["a slot that shares lanes with an M.2 drive or another card"]))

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
            # need a few loaded samples both with and without the flag for a fair clock comparison
            measurable = tc.get("clear_mhz") and min(tc.get("flagged_n", 0), tc.get("clear_n", 0)) >= 5
            cost = (1 - tc["flagged_mhz"] / tc["clear_mhz"]) if measurable else None
            pk = (vm.get("peaks") or {}).get("junction_c") or (max(temps) if temps else None)
            jcrit = th.get("gpu0_junction_crit") or crit
            near = bool(pk and jcrit and pk >= jcrit - 5)
            # throttling = performance actually lost (or about to be): a measured clock cost > 5%, or
            # a temperature near critical. How often the flag is set only decides when the clock cost
            # can't be measured. RDNA3 sets TEMP_HOTSPOT at its ~90 °C soft target with no clock loss.
            severe = near or (cost is not None and cost > 0.05) or (cost is None and frac >= 0.2)
            ev = f"{vm.get('source')} during {ph['title']}: {share(hard)}"
            if pk:
                ev += f"; peak junction {pk:.0f} °C" + (f" (critical {jcrit:.0f} °C)" if jcrit else "")
            if cost is not None:
                ev += (f"; clock while flagged {tc['flagged_mhz']:.0f} MHz vs {tc['clear_mhz']:.0f} MHz "
                       f"unflagged at similar load ({-100 * cost:+.1f}%)")
            evidence = {"source": vm.get("source"), "flag_share_pct": 100 * frac, "peak_junction_c": pk,
                        "critical_c": jcrit, "near_critical": near,
                        "clock_flagged_mhz": tc.get("flagged_mhz") if measurable else None,
                        "clock_clear_mhz": tc.get("clear_mhz") if measurable else None,
                        "clock_cost_pct": 100 * cost if cost is not None else None, "cost_threshold_pct": 5}
            obs = f"{vm.get('source')} reported {', '.join(hard)}" + (
                f"; clock {-100 * cost:+.1f}% while flagged" if cost is not None else "")
            if severe:
                found = True
                # vendor flag + a measured clock cost (or the temperature) = two signals
                two = near or (cost is not None and cost > 0.05)
                out.append(_f("GPU", "throttling", "GPU reported thermal / hardware throttling", ev + ".",
                              ph["name"], rule="gpu.vendor_thermal_flag",
                              confidence="confirmed" if two else "possible", observation=obs,
                              explanation="thermal / hardware throttling reported by the GPU firmware",
                              evidence=evidence,
                              alternatives=None if two else [
                                  f"flag set in {100 * frac:.0f}% of samples, but its clock cost couldn't be "
                                  "measured (too few loaded samples with and without it)"]))
            else:
                lost = cost is not None and cost > 0.01
                hs_alts = [] if cost is not None else ["clock cost not measurable, so a small loss can't be "
                                                       "ruled out"]
                out.append(_f("GPU", "warning", "GPU reached its hotspot temperature target",
                              ev + ". " + ("The firmware trimmed clocks slightly to hold the hotspot down"
                                           if lost else "Clocks did not drop while the flag was set, so no "
                                           "performance was lost") +
                              ". This is far from the critical limit. If the hotspot runs much hotter than "
                              "the edge sensor in the sustained-load phase too, check case airflow / fan curve.",
                              ph["name"], rule="gpu.vendor_thermal_flag",
                              confidence="confirmed" if cost is not None else "possible", observation=obs,
                              explanation="the firmware's soft hotspot target, not throttling", evidence=evidence,
                              alternatives=hs_alts or None))
        if power:
            out.append(_f("GPU", "info", "GPU reported power / current limiting",
                          f"{vm.get('source')} during {ph['title']}: {share(power)}. PPT/TDC/EDC/power-cap "
                          "flags mean the card is using its full power budget - normal under heavy load, "
                          "not overheating.", ph["name"], rule="gpu.vendor_power_flag", confidence="confirmed",
                          observation=f"{vm.get('source')} reported {', '.join(power)}",
                          explanation="the card is using its full power budget",
                          evidence={"source": vm.get("source"), "flags": power}))
        if other:
            out.append(_f("GPU", "info", "GPU reported other limit reasons",
                          f"{vm.get('source')}: {share(other)}.", ph["name"], rule="gpu.vendor_other_flag",
                          confidence="confirmed", evidence={"source": vm.get("source"), "flags": other}))

        if ph["name"] != "gpu_sustained" or len(busy) < 8:
            continue
        fresh, soaked = _split(busy)
        fs, ss = _vals(fresh, "gpu0_sclk"), _vals(soaked, "gpu0_sclk")
        if fs and ss:
            f_clk, s_clk = median(fs), median(ss)
            drop = 1 - s_clk / f_clk if f_clk else 0
            s_temp = max(_vals(soaked, tcol) or [0])
            obs = f"core clock {f_clk:.0f} MHz fresh → {s_clk:.0f} MHz heat-soaked ({drop * 100:+.1f}%)"
            ev = obs + f", peak {tcol.split('_')[1]} {s_temp:.0f} °C"
            pw_ = _vals(soaked, "gpu0_power_w")
            at_cap = bool(cap and pw_ and median(pw_) >= cap * 0.97)
            evidence = {"fresh_mhz": f_clk, "soaked_mhz": s_clk, "drop_pct": 100 * drop, "drop_threshold_pct": 10,
                        "peak_c": s_temp, "critical_c": crit, "power_w_median": median(pw_) if pw_ else None,
                        "power_cap_w": cap}
            t = _first_t(soaked, lambda r: r["gpu0_sclk"] < f_clk * 0.9)
            if drop > 0.10 and crit and s_temp >= crit - 10:
                found = True
                out.append(_f("GPU", "throttling", "GPU thermal throttling", ev + ".", ph["name"], t,
                              rule="gpu.sustained_clock_drop", confidence="confirmed", observation=obs,
                              explanation=f"thermal limit (peak {s_temp:.0f} °C within 10 °C of {crit:.0f} °C)",
                              evidence=evidence,
                              alternatives=["power limit: the card was also at its power cap"] if at_cap else None))
            elif drop > 0.10:
                found = True
                out.append(_f("GPU", "warning", "GPU clocks dropped under sustained load",
                              ev + "; not at the temperature limit, so likely power or voltage limits.",
                              ph["name"], t, rule="gpu.sustained_clock_drop",
                              confidence="probable" if at_cap else "possible", observation=obs,
                              explanation="power limit (median power at the cap)" if at_cap else
                              "power or voltage limits", evidence=evidence,
                              alternatives=[("thermal: ruled out, " if crit else "thermal: unknown, no critical "
                                             "temperature reported; ") + f"peak {s_temp:.0f} °C"
                                            + (f" vs {crit:.0f} °C critical" if crit else "")]))
            else:
                out.append(_f("GPU", "ok", "GPU clocks held steady under sustained load", ev + ".", ph["name"],
                              rule="gpu.sustained_clock_drop", confidence="confirmed", observation=obs,
                              evidence=evidence))
        pw = _vals(soaked, "gpu0_power_w")
        if cap and pw and median(pw) >= cap * 0.97:
            out.append(_f("GPU", "info", "GPU is running at its power limit",
                          f"median {median(pw):.0f} W vs {cap:.0f} W cap. Clocks are set by the power budget; "
                          "this is normal behaviour, not a fault.", ph["name"], rule="gpu.at_power_cap",
                          confidence="confirmed", evidence={"power_w_median": median(pw), "power_cap_w": cap}))

    if peak is not None and not found and not any(x["component"] == "GPU" and x["severity"] == "ok" for x in out):
        out.append(_f("GPU", "ok", "No GPU throttling detected", f"Peak {tcol.split('_')[1]} {peak:.0f} °C.",
                      rule="gpu.no_throttling", confidence="probable", evidence={"peak_c": peak, "sensor": tcol}))
    return out


# ---------------------------------------------------------------- storage

def analyse_disk(phases, samples, th) -> list[dict]:
    out = []
    found = False
    peaks = {}
    for ph in phases:
        if ph.get("component") != "disk" or ph.get("status") in INACTIVE:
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
                              _first_t(rows, lambda r: r[f"{d}_temp"] >= tmax), rule="disk.temp_at_limit",
                              confidence="probable", observation=f"peak {max(temps):.0f} °C",
                              explanation="the drive's firmware throttles above its warning temperature",
                              evidence={"peak_c": max(temps), "warning_c": tmax}))
            elif tmax and max(temps) >= tmax - 5:
                out.append(_f("Storage", "warning", f"{d} ran close to its thermal limit",
                              f"peak {max(temps):.0f} °C vs {tmax:.0f} °C threshold. A heatsink/airflow would help.",
                              ph["name"], rule="disk.temp_near_limit", confidence="confirmed",
                              evidence={"peak_c": max(temps), "warning_c": tmax, "margin_c": 5}))
            if (ph.get("extra") or {}).get("job") == "seqwrite" or ph["name"] == "disk_seqwrite":
                active = [r for r in rows if (r.get(f"disk_{d}_wmbs") or 0) > 20]
                fresh, soaked = _split(active, fresh_secs=8)
                fw, sw = _vals(fresh, f"disk_{d}_wmbs"), _vals(soaked, f"disk_{d}_wmbs")
                if fw and sw and median(fw) > 0:
                    drop = 1 - median(sw) / median(fw)
                    if drop > 0.30:
                        found = True
                        hot = bool(tmax and max(temps) >= tmax - 5)
                        slc = any(((p.get("extra") or {}).get("slc") or {}).get("cache_bytes")
                                  and d in (((p.get("extra") or {}).get("target") or {}).get("disks") or [])
                                  for p in phases)
                        obs = f"{median(fw):.0f} MB/s → {median(sw):.0f} MB/s ({drop * 100:.0f}% drop)"
                        evidence = {"fresh_mbs": median(fw), "soaked_mbs": median(sw), "drop_pct": 100 * drop,
                                    "drop_threshold_pct": 30, "peak_c": max(temps), "warning_c": tmax,
                                    "slc_test_found_cache": slc or None}
                        out.append(_f("Storage", "throttling" if hot else "warning",
                                      f"{d} write speed fell during sustained writes",
                                      obs + ". " +
                                      ("The drive was hot, so this is thermal throttling." if hot else
                                       "Temperature was fine, so this is most likely the SLC write cache "
                                       "filling up (normal for TLC/QLC drives), not throttling."),
                                      ph["name"], rule="disk.write_drop",
                                      confidence="confirmed" if hot or slc else "probable",
                                      observation=obs,
                                      explanation="thermal throttling" if hot else "the SLC write cache filled up",
                                      evidence=evidence,
                                      alternatives=(["SLC cache: also possible, a cache running out looks the "
                                                     "same; run --slc-test to measure it"] if hot else
                                                    [f"thermal: ruled out, peak {max(temps):.0f} °C"
                                                     + (f" vs {tmax:.0f} °C" if tmax else "")]
                                                    + ([] if slc else ["not confirmed by an SLC cache test "
                                                                       "(--slc-test)"]))))
    for ph in phases:   # opt-in SLC cache test: a measurement, reported as info
        slc = (ph.get("extra") or {}).get("slc")
        disks = ((ph.get("extra") or {}).get("target") or {}).get("disks") or ["drive"]
        if not slc:
            continue
        if slc.get("cache_bytes"):
            out.append(_f("Storage", "info", f"{disks[0]} SLC write cache ≈ {slc['cache_bytes'] / 1e9:.0f} GB",
                          f"{slc['in_cache_mbs']:.0f} MB/s until about {slc['cache_bytes'] / 1e9:.0f} GB, then "
                          f"{slc['after_mbs']:.0f} MB/s. The test stopped ~10 s after the drop "
                          f"({slc['written_bytes'] / 1e9:.0f} GB written in total). Dynamic SLC caches shrink as "
                          "the drive fills, so expect a smaller cache when it's fuller.", ph["name"]))
        elif slc.get("written_bytes"):
            out.append(_f("Storage", "info", f"{disks[0]}: no SLC cache drop within "
                                             f"{slc['written_bytes'] / 1e9:.0f} GB",
                          f"Write speed held for the whole test (limit {slc['cap_bytes'] / 1e9:.0f} GB). Either the "
                          "cache is bigger than that or the drive writes at full speed without one.", ph["name"]))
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
                           "compare the drives head to head." if plain else ""),
                          rule="disk.storage_stack", confidence="confirmed",
                          evidence={"fs": st.get("fs"), "encrypted": st.get("encrypted"),
                                    "compress": st.get("compress")}))
    if peaks and not found:
        out.append(_f("Storage", "ok", "No storage throttling detected",
                      ", ".join(f"{d} peak {t:.0f} °C" for d, t in peaks.items()) + ".",
                      rule="disk.no_throttling", confidence="probable",
                      evidence={f"{d}_peak_c": t for d, t in peaks.items()}))
    return out


# ---------------------------------------------------------------- network

def analyse_net(phases) -> list[dict]:
    out = []
    ph = next((p for p in phases if p["name"] == "net" and p.get("status") not in INACTIVE), None)
    if not ph:
        return out
    rt = (ph.get("extra") or {}).get("route") or {}
    res = {r["metric"]: r["value"] for r in ph.get("results", [])}
    link, tcp_max = rt.get("link_mbps"), rt.get("tcp_max_mbps")
    out += _net_step_findings(ph)
    if rt.get("local"):
        out.append(_f("Network", "warning", "Network test ran against this machine",
                      "The iperf3 server is this PC, so traffic never left it. Point --iperf at another machine.",
                      "net"))
        return out
    if link and not rt.get("wireless") and link < 1000:
        out.append(_f("Network", "warning", f"Wired link negotiated at only {link} Mbit/s",
                      f"{rt.get('iface')} is running at {link} Mbit/s. On a gigabit port this usually means a "
                      "damaged or Cat5 (not Cat5e) cable, or a 100 Mbit/s switch port. Try another cable/port.",
                      "net"))
    best = {d: max([v for k, v in res.items() if k.startswith(d + " (") and "retransmits" not in k] or [0])
            for d in ("upload", "download")}
    if tcp_max and not rt.get("wireless"):
        for d, v in best.items():
            if not v:
                continue
            pct = 100 * v / tcp_max
            sev = "ok" if pct >= 85 else "warning"
            msg = (f"best {d} {v:.0f} Mbit/s = {pct:.0f}% of the {tcp_max} Mbit/s TCP maximum of a {link} Mbit/s link")
            if sev == "ok":
                out.append(_f("Network", "ok", f"Network {d} reaches link speed", msg + ".", "net"))
            else:
                out.append(_f("Network", "warning", f"Network {d} below link speed",
                              msg + ". The bottleneck is elsewhere: the server's own link or CPU, a switch, "
                              "or (if only 1 stream is slow) TCP window / latency.", "net"))
    for d in ("upload", "download"):
        retr = max([v for k, v in res.items() if k.startswith(f"{d} retransmits")] or [0])
        if retr > 1000:
            out.append(_f("Network", "warning", f"Many TCP retransmits on {d}",
                          f"{retr:.0f} packets resent. Usually a congested or faulty link (cable, switch, "
                          "Wi-Fi interference).", "net"))
    loss = res.get("packet loss")
    if loss and not (ph.get("extra") or {}).get("steps"):   # step findings cover it otherwise
        out.append(_f("Network", "warning", "Packet loss to the server", f"ping lost {loss:g}% of packets.", "net"))
    idle = res.get("latency idle (TCP RTT min)") or res.get("latency avg")
    load = max([v for k, v in res.items() if k.startswith("latency under load")] or [0])
    if idle and load and load > idle + 30:
        out.append(_f("Network", "warning", "Latency rises sharply under load (bufferbloat)",
                      f"{idle:.1f} ms idle → {load:.1f} ms while the link is full. Something on the path "
                      "(often the router) buffers too much; SQM / fq_codel on the router fixes it.", "net"))
    return out


def _net_step_findings(ph) -> list[dict]:
    """One finding per failed network step: the exact evidence, what still worked, and what that
    combination means. The evidence is fact; the meaning is labelled as the likely cause."""
    ex = ph.get("extra") or {}
    steps = ex.get("steps") or []
    by = {s["key"]: s for s in steps}
    ok = lambda k: by.get(k, {}).get("status") == "ok"  # noqa: E731
    worked = [s["step"] for s in steps if s["status"] == "ok"]
    xfers = [s for s in steps if s["key"].startswith("iperf3_")]
    xok = sum(s["status"] == "ok" for s in xfers)
    os_ = ex.get("server_os")
    out = []
    for s in steps:
        if s["status"] not in ("failed", "partial"):
            continue
        meaning = ""
        if s["key"] == "icmp_echo" and s["status"] == "failed":
            up = ok("arp") or ok("tcp_connect")
            if up and not s.get("errors"):
                meaning = ("The server is up (" + " and ".join(
                    x for x, k in (("it answered ARP", "arp"), ("accepted the TCP connection", "tcp_connect"))
                    if ok(k)) + ") but silently drops ICMP echo requests. That is what a host firewall rule "
                    "does. ")
                if os_ == "Windows":
                    meaning += ("The server reports Windows: Windows Defender Firewall blocks inbound echo "
                                "requests unless the rule 'File and Printer Sharing (Echo Request - ICMPv4-In)' "
                                "is enabled for the active network profile. ")
                meaning += "Only ping is affected; TCP traffic and the throughput results are not."
            elif s.get("errors"):
                meaning = "ICMP errors came back, so something on the path rejected the requests."
            else:
                meaning = "Nothing else answered either, so the server may be off or the address wrong."
        elif s["key"] == "icmp_echo":
            meaning = "Some echo requests went unanswered: packet loss on the path or a rate-limited host."
        elif s["key"] == "arp":
            meaning = "Without an ARP reply no IP traffic can reach the server on this subnet."
        elif s["key"] == "tcp_connect":
            meaning = "No throughput could be measured because iperf3 couldn't connect."
        elif s["key"] == "gw_ping" and s["status"] == "failed":
            meaning = ("The router " + ("answered ARP, so it is up, but drops ICMP echo (some routers do this by "
                       "default)" if ok("gw_arp") else "didn't answer ARP either: it isn't reachable on this "
                       "link") + ".")
        elif s["key"] == "gw_ping":
            meaning = "Packets to your own router were lost: Wi-Fi interference, a bad cable/port or an overloaded router."
        elif s["key"] == "gw_arp":
            meaning = "Your router isn't answering on the local network link."
        elif s["key"].startswith("counters_"):
            meaning = ("Frames arrived corrupted or the adapter couldn't keep up while the test ran. CRC/frame errors "
                       "point at the cable or port; missed/fifo errors at the adapter or driver being overwhelmed.")
        elif s["key"].startswith("selftest_"):
            meaning = "The network card's own diagnostics reported a fault, or the link didn't come back afterwards."
        elif s["key"].startswith(("lo_", "netem")):
            meaning = "A loopback test on this PC failed; it didn't involve the network itself."
        elif s["key"].startswith("iperf3_"):
            meaning = (f"{xok} of {len(xfers)} transfers completed, so the connection works; this one failed "
                       "on its own (often the server was still busy or dropped mid-test).")
        title = f"Network step failed: {s['step']}" if s["status"] == "failed" else f"Network step partly failed: {s['step']}"
        detail = f"Evidence: {s['evidence']}."
        if worked:
            detail += f" Steps that worked: {', '.join(worked)}."
        if meaning:
            detail += f" Likely meaning: {meaning}"
        out.append(_f("Network", "warning", title, detail, "net", rule=f"net.step_{s['key'].split('_')[0]}",
                      confidence="probable" if worked else "possible", observation=s["evidence"],
                      explanation=meaning or None, evidence={"step": s["key"], "worked": worked or None}))
    return out


def analyse_net_local(phases) -> list[dict]:
    ph = next((p for p in phases if p["name"] == "net_local" and p.get("status") not in INACTIVE), None)
    if not ph:
        return []
    ex = ph.get("extra") or {}
    out = _net_step_findings(ph)
    rt = ex.get("route") or {}
    dev = rt.get("dev")
    for n in ex.get("nics") or []:
        if n.get("state") != "up" or n.get("wireless"):
            continue
        sp, sup, partner = n.get("speed_mbps"), n.get("supported_max"), n.get("partner_max")
        name = n["name"]
        if sp and sp < 1000:
            out.append(_f("Network", "warning", f"{name} linked at only {sp} Mbit/s",
                          "On gigabit-capable hardware this usually means a damaged or Cat5 cable, or a 100 Mbit/s "
                          "switch port. Try another cable/port.", "net_local"))
        elif sp and sup and sup > sp:
            if partner and partner <= sp:
                out.append(_f("Network", "info", f"{name} runs at {sp} Mbit/s; the adapter supports {sup} Mbit/s",
                              f"The other end (router/switch port) advertises at most {partner} Mbit/s, so {sp} Mbit/s "
                              "is the best both ends support. A faster switch/router port would be needed for more.",
                              "net_local"))
            else:
                out.append(_f("Network", "warning", f"{name} links at {sp} Mbit/s although faster is possible",
                              f"Adapter supports {sup} Mbit/s" + (f" and the other end advertises {partner} Mbit/s"
                              if partner else "") + ". Check the cable (Cat5e or better) and auto-negotiation.",
                              "net_local"))
        if (n.get("duplex") or "").lower().startswith("half"):
            out.append(_f("Network", "warning", f"{name} is running half duplex",
                          "Half duplex causes collisions and slow, erratic throughput. Usually an auto-negotiation "
                          "mismatch: set both ends to auto.", "net_local"))
        if (n.get("eee") or "").startswith("enabled") and name == dev:
            out.append(_f("Network", "info", f"Energy-Efficient Ethernet is active on {name}",
                          "EEE saves power by idling the link; on some adapters it adds small latency spikes. "
                          "Only worth disabling (ethtool --set-eee) if you see jitter.", "net_local"))
    for n in ex.get("nics") or []:
        w = n.get("wifi") or {}
        if n.get("wireless") and w.get("connected") and w.get("signal_dbm") is not None:
            used = n["name"] == dev
            sig = w["signal_dbm"]
            if used and sig < -70:
                out.append(_f("Network", "warning", f"Weak Wi-Fi signal on {n['name']}",
                              f"{sig:.0f} dBm (good is above -60). Expect lower, unstable speeds.", "net_local"))
    if rt.get("other_routes"):
        o = rt["other_routes"]
        out.append(_f("Network", "info", f"Traffic uses {dev}; {len(o)} backup route(s) exist",
                      f"Default route via {dev} wins on metric. Also configured: " +
                      ", ".join(f"{x['dev']} (metric {x['metric']})" for x in o) +
                      ". Those connections are up but only carry traffic if the main one fails.", "net_local"))
    root = next((q for q in (ex.get("counters", {}).get("tc", {}).get(dev) or []) if q.get("root")), None)
    if root and root.get("kind") in ("pfifo_fast", "pfifo", "bfifo"):
        out.append(_f("Network", "info", f"{dev} uses a plain FIFO queue ({root['kind']})",
                      "fq_codel, fq or cake keep latency low when the link is busy (net.core.default_qdisc).",
                      "net_local"))
    res = {r["metric"]: r["value"] for r in ph.get("results", [])}
    if "gateway latency avg" in res:
        avg, mx, loss = res["gateway latency avg"], res.get("gateway latency max", 0), res.get("gateway packet loss", 0)
        wired = not rt.get("wireless")
        if wired and (avg > 2 or mx > 20):
            out.append(_f("Network", "warning", "High latency to your router on a wired link",
                          f"avg {avg:.2f} ms, max {mx:.1f} ms (wired LAN is normally well under 1 ms). The router "
                          "may be busy, or something on the LAN is congesting it.", "net_local"))
        elif not loss:
            out.append(_f("Network", "ok", "LAN to router is healthy",
                          f"avg {avg:.2f} ms, max {mx:.2f} ms, jitter {res.get('gateway jitter (mdev)', 0):.2f} ms, "
                          "0% loss.", "net_local"))
    lo = max([v for k, v in res.items() if k.startswith("loopback TCP")] or [0])
    tcp_max = rt.get("tcp_max_mbps")
    if lo and tcp_max:
        out.append(_f("Network", "ok" if lo * 1000 > 5 * tcp_max else "warning",
                      "Kernel network stack is not a bottleneck" if lo * 1000 > 5 * tcp_max else
                      "Kernel network stack is slow",
                      f"loopback TCP {lo:.1f} Gbit/s vs {tcp_max} Mbit/s usable on the link "
                      f"({lo * 1000 / tcp_max:.0f}x headroom).", "net_local"))
    sc = ex.get("sysctl") or {}
    if not ex.get("netem") and tcp_max:   # no measurement: say what the settings imply, as an estimate
        short = [(r, lim) for r in (20, 50, 100) if (lim := window_limit_mbps(sc, r)) and lim["mbps"] < tcp_max]
        if short:
            r, lim = short[0]
            out.append(_f("Network", "info", f"Estimate: TCP buffers may cap one connection below your link "
                                             f"beyond ~{r} ms",
                          f"{lim['why']}, vs {tcp_max} Mbit/s usable on your link. Not measured this run (the "
                          "latency emulation test didn't run - see Network test steps); nearby servers (<10 ms) are "
                          "unaffected.", "net_local", rule="net.tcp_window_estimate", confidence="possible",
                          explanation="inferred from sysctl buffer sizes, not measured",
                          evidence={"rtt_ms": r, "limit_mbps": lim["mbps"], "link_tcp_max_mbps": tcp_max}))
    for rtt, v in sorted((ex.get("netem") or {}).items(), key=lambda kv: float(kv[0])):
        lim = window_limit_mbps(sc, float(rtt))
        need = tcp_max or 0
        if need and v["mbps"] < need * 0.9:
            out.append(_f("Network", "warning", f"TCP can't fill your link over a {rtt} ms connection",
                          f"one TCP stream reached {v['mbps']:.0f} Mbit/s at {rtt} ms round-trip, below the "
                          f"{need} Mbit/s your link can carry. " + (lim["why"] + ". " if lim else "") +
                          "Raise the socket buffer maximums (net.core.wmem_max/rmem_max and the third value of "
                          "net.ipv4.tcp_wmem/tcp_rmem, e.g. 33554432) for faster long-distance transfers.",
                          "net_local"))
        elif need:
            out.append(_f("Network", "ok", f"TCP fills your link at {rtt} ms round-trip",
                          f"{v['mbps']:.0f} Mbit/s from one stream vs {need} Mbit/s usable on the link.", "net_local"))
    return out


def window_limit_mbps(sc: dict, rtt_ms: float) -> dict | None:
    """Rough TCP window ceiling: throughput <= buffer / RTT. The send side is capped by tcp_wmem max;
    the receive side advertises about half of tcp_rmem max as window (the rest is overhead)."""
    def last(k):
        try:
            return int(str(sc.get(k, "")).split()[-1])
        except (ValueError, IndexError):
            return None
    w, r = last("net.ipv4.tcp_wmem"), last("net.ipv4.tcp_rmem")
    if not w and not r:
        return None
    cands = [(w, "tcp_wmem max"), ((r or 0) // 2, "half of tcp_rmem max")]
    buf, name = min((c for c in cands if c[0]), key=lambda c: c[0])
    mbps = buf * 8 / (rtt_ms / 1000) / 1e6
    return {"mbps": round(mbps), "buf": buf,
            "why": f"{name} = {buf / 2**20:.1f} MiB allows at most ~{mbps:.0f} Mbit/s at {rtt_ms:g} ms"}


# ---------------------------------------------------------------- general

def analyse_general(phases, samples) -> list[dict]:
    out = []
    for ph in phases:
        rows = _rows(samples, ph)
        sw = _vals(rows, "swap_out_ps")
        if sw and max(sw) > 100:
            out.append(_f("System", "warning", f"System was swapping during {ph['title']}",
                          f"up to {max(sw):.0f} pages/s swapped out; results for this phase may be lower than normal.",
                          ph["name"], rule="system.swapping", confidence="confirmed",
                          evidence={"swap_out_pages_per_s_max": max(sw), "threshold": 100}))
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
                          "for cleaner numbers.", "idle", rule="system.busy_idle", confidence="confirmed",
                          evidence={"idle_cpu_load_median_pct": median(load), "threshold_pct": 15}))
    return out


def analyse_settle(phases) -> list[dict]:
    """A sustained test that started before the PC had cooled back to idle (settle gate hit its cap)."""
    out = []
    for ph in phases:
        st = (ph.get("extra") or {}).get("settle")
        if st and not st.get("reached"):
            over = ", ".join(f"{c} +{st['end'][c] - st['idle'][c]:.0f} °C" for c in st.get("end", {}) if c in st["idle"])
            out.append(_f("System", "info", f"{ph['title'].replace('Cooling down before ', '')} started warm",
                          f"after waiting {st['waited_s']:.0f} s the PC was still above its idle temperature "
                          f"({over}); its early numbers may be slightly lower than from cold.", ph["name"],
                          rule="system.settle_cap", confidence="confirmed",
                          evidence={"waited_s": st["waited_s"], "cap_s": st.get("cap_s"),
                                    "margin_c": st.get("margin_c")}))
    return out


def analyse_config(specs: dict) -> list[dict]:
    """Settings that cost performance but aren't throttling (e.g. RAM below its rated speed)."""
    out = []
    m = specs.get("memory", {})
    if m.get("rated_mts") and m.get("configured_mts") and m["rated_mts"] > m["configured_mts"] * 1.02:
        out.append(_f("Memory", "warning", "RAM is running below its rated speed",
                      f"configured {m['configured_mts']:.0f} MT/s vs {m['rated_mts']:.0f} MT/s rated"
                      f"{' (from the ' + m['rated_source'] + ')' if m.get('rated_source') else ''}. Enable "
                      "EXPO / XMP in the BIOS to run it at the rated speed.", rule="mem.below_rated_speed",
                      confidence="confirmed" if m.get("rated_source") else "probable",
                      evidence={"configured_mts": m["configured_mts"], "rated_mts": m["rated_mts"],
                                "rated_source": m.get("rated_source")}))
    return out


TELEMETRY_GAP_PCT = 2.0      # % of samples arriving late (> 2x the interval) before it's reported
SAMPLER_CPU_PCT = 2.0        # % of one core the sampler may use before it's reported as interference


def analyse_telemetry(tel: dict | None) -> list[dict]:
    """Was the sensor log complete and trustworthy, and did collecting it disturb the benchmarks?"""
    if not tel or not tel.get("samples"):
        return []
    out = []
    n, gaps = tel["samples"], tel.get("gaps") or 0
    if gaps and 100 * gaps / n > TELEMETRY_GAP_PCT:
        out.append(_f("System", "info", "Some sensor samples arrived late",
                      f"{gaps} of {n} samples came more than twice the {tel.get('interval_s')} s interval apart "
                      f"(longest gap {tel.get('max_interval_s')} s). Charts and per-phase statistics have holes "
                      "there; the benchmark results themselves are unaffected.", rule="telemetry.gaps",
                      confidence="confirmed", evidence={"gaps": gaps, "samples": n,
                                                        "max_interval_s": tel.get("max_interval_s")}))
    bad = tel.get("implausible") or {}
    if bad:
        out.append(_f("System", "info", "Impossible sensor readings were discarded",
                      "; ".join(f"{c}: {v['count']}× (e.g. {v['first']})" for c, v in list(bad.items())[:5]) +
                      ". They are left blank in samples.csv and never used as measurements.",
                      rule="telemetry.implausible", confidence="confirmed",
                      evidence={c: v["count"] for c, v in bad.items()}))
    if tel.get("csv_error"):
        out.append(_f("System", "warning", "samples.csv stopped being written",
                      f"writing the sensor log failed ({tel['csv_error']}). Sampling went on in memory, so this "
                      "run's findings, statistics and charts are complete, but samples.csv is cut short and "
                      "--reanalyse of this run will see fewer samples.", rule="telemetry.csv_error", confidence="confirmed",
                      evidence={"error": tel["csv_error"]}))
    cpu = tel.get("sampler_cpu_pct")
    if cpu is not None and cpu > SAMPLER_CPU_PCT:
        out.append(_f("System", "warning", "Sensor sampling used noticeable CPU time",
                      f"the sampler used {cpu:.1f}% of one core ({tel.get('sampler_ms_per_sample')} ms per sample). "
                      "Single-thread results may be slightly lower; try --interval 2.",
                      rule="telemetry.overhead", confidence="confirmed",
                      evidence={"sampler_cpu_pct": cpu, "threshold_pct": SAMPLER_CPU_PCT}))
    return out


def analyse(phases: list[dict], samples: list[dict], th: dict, specs: dict,
            telemetry: dict | None = None) -> tuple[list[dict], str]:
    phases = [p for p in phases if p.get("status") != "pending"]
    findings = analyse_config(specs)
    comps = {p["component"] for p in phases}
    if "cpu" in comps:
        findings += analyse_cpu(phases, samples, th, specs)
    if "gpu" in comps:
        findings += analyse_gpu(phases, samples, th)
    if "disk" in comps:
        findings += analyse_disk(phases, samples, th)
    if "net" in comps:
        findings += analyse_net_local(phases)
        findings += analyse_net(phases)
    findings += analyse_general(phases, samples)
    findings += [complete(f) for f in preflight.findings(specs.get("preflight"))]
    findings += analyse_settle(phases)
    findings += analyse_telemetry(telemetry)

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
    numeric = [c for c in columns if c not in ("t", "time", "phase", "dt", "mixed")]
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
