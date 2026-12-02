"""Diagnostic rules against synthetic telemetry: normal, degraded, ambiguous, contradictory, missing sensors."""

import unittest

import helpers  # noqa: F401  (import path)

from suite import throttle as TH

TJ = {"cpu_tjmax": 95.0, "cpu_tjmax_source": "sysfs"}


def rows(phase, n, **cols):
    """n samples, 1 s apart; each column is a constant, a list, or a function of the index."""
    out = []
    for i in range(n):
        r = {"t": float(i), "phase": phase}
        for k, v in cols.items():
            r[k] = v(i) if callable(v) else v[i] if isinstance(v, list) else v
        out.append(r)
    return out


def phase(name, component="cpu", **extra):
    return {"name": name, "component": component, "title": name, "status": "ok", "results": [], "notes": [],
            "extra": extra}


def by_rule(findings, rule):
    return [f for f in findings if f["rule"] == rule]


def step(a, b, at):
    return lambda i: a if i < at else b


class CpuSustained(unittest.TestCase):
    def run_cpu(self, samples, th=TJ, **extra):
        return TH.analyse_cpu([phase("cpu_sustained", **extra)], samples, th, {})

    def test_normal(self):
        f = self.run_cpu(rows("cpu_sustained", 60, cpu_load=100, cpu_temp=70, cpu_mhz_avg=5000))
        (c,) = by_rule(f, "cpu.sustained_clock_drop")
        self.assertEqual((c["severity"], c["confidence"]), ("ok", "confirmed"))

    def test_boost_decay_is_not_throttling(self):
        # the first ~2 s boost above the all-core clock: normal behaviour, never a finding
        f = self.run_cpu(rows("cpu_sustained", 60, cpu_load=100, cpu_temp=72, cpu_mhz_avg=step(5600, 5000, 2)))
        self.assertEqual(by_rule(f, "cpu.sustained_clock_drop")[0]["severity"], "ok")
        self.assertFalse([x for x in f if x["severity"] in ("throttling", "warning")])

    def test_thermal_confirmed(self):
        f = self.run_cpu(rows("cpu_sustained", 60, cpu_load=100, cpu_temp=step(80, 94, 20),
                              cpu_mhz_avg=step(5000, 4400, 20)))
        (c,) = by_rule(f, "cpu.sustained_clock_drop")
        self.assertEqual((c["severity"], c["confidence"]), ("throttling", "confirmed"))
        self.assertIn("thermal", c["explanation"])
        self.assertEqual(c["evidence"]["drop_threshold_pct"], 7)

    def test_power_limit_probable(self):
        f = self.run_cpu(rows("cpu_sustained", 60, cpu_load=100, cpu_temp=70, cpu_mhz_avg=step(5000, 4400, 20),
                              cpu_pkg_w=88.0))
        (c,) = by_rule(f, "cpu.sustained_clock_drop")
        self.assertEqual((c["severity"], c["confidence"]), ("warning", "probable"))
        self.assertTrue(any(a.startswith("thermal: ruled out") for a in c["alternatives"]))

    def test_cause_unknown_is_only_possible(self):
        f = self.run_cpu(rows("cpu_sustained", 60, cpu_load=100, cpu_temp=70, cpu_mhz_avg=step(5000, 4400, 20)))
        (c,) = by_rule(f, "cpu.sustained_clock_drop")
        self.assertEqual((c["severity"], c["confidence"]), ("warning", "possible"))
        self.assertTrue(any("wasn't measured" in a for a in c["alternatives"]))

    def test_contradiction_is_inconclusive(self):
        # clocks "drop" and it's hot, but stress-ng's work rate held: the two signals disagree
        chunks = [{"t": 10.0 * i, "rate": 1000.0, "secs": 10} for i in range(6)]
        f = self.run_cpu(rows("cpu_sustained", 60, cpu_load=100, cpu_temp=step(80, 94, 20),
                              cpu_mhz_avg=step(5000, 4400, 20)), chunks=chunks)
        (c,) = by_rule(f, "cpu.sustained_clock_drop")
        self.assertEqual(c["confidence"], "inconclusive")
        self.assertTrue(any("contradicts" in a for a in c["alternatives"]))

    def test_throughput_fall_corroborated_by_clock(self):
        chunks = [{"t": 10.0 * i, "rate": r, "secs": 10} for i, r in enumerate([1000, 980, 950, 900, 880, 880])]
        f = self.run_cpu(rows("cpu_sustained", 60, cpu_load=100, cpu_temp=step(80, 94, 20),
                              cpu_mhz_avg=step(5000, 4400, 20)), chunks=chunks)
        (t,) = by_rule(f, "cpu.throughput_fall")
        self.assertEqual(t["confidence"], "confirmed")

    def test_throughput_fall_alone_is_possible(self):
        chunks = [{"t": 10.0 * i, "rate": r, "secs": 10} for i, r in enumerate([1000, 980, 950, 900, 880, 880])]
        f = self.run_cpu(rows("cpu_sustained", 60, cpu_load=100, cpu_temp=70, cpu_mhz_avg=5000), chunks=chunks)
        (t,) = by_rule(f, "cpu.throughput_fall")
        self.assertEqual(t["confidence"], "possible")

    def test_missing_sensors(self):
        f = self.run_cpu(rows("cpu_sustained", 60, cpu_load=100))       # no temperature, no clocks
        self.assertEqual(by_rule(f, "cpu.sustained_clock_drop"), [])
        self.assertFalse([x for x in f if x["severity"] in ("throttling", "warning")])

    def test_assumed_limit_lowers_confidence(self):
        f = self.run_cpu(rows("cpu_sustained", 60, cpu_load=100, cpu_temp=94, cpu_mhz_avg=5000),
                         th={"cpu_tjmax": 95.0, "cpu_tjmax_source": "default"})
        (c,) = by_rule(f, "cpu.temp_at_limit")
        self.assertEqual(c["confidence"], "probable")

    def test_mixed_boundary_rows_ignored(self):
        s = rows("cpu_sustained", 60, cpu_load=100, cpu_temp=70, cpu_mhz_avg=5000)
        s[0].update(mixed=1, cpu_mhz_avg=9000)   # a row whose interval spans the previous phase
        f = self.run_cpu(s)
        self.assertEqual(by_rule(f, "cpu.sustained_clock_drop")[0]["evidence"]["fresh_mhz"], 5000)


class Gpu(unittest.TestCase):
    TH = {"gpu0_edge_crit": 100.0, "gpu0_power_cap_w": 250.0}

    def test_thermal_confirmed(self):
        s = rows("gpu_sustained", 60, gpu0_busy=99, gpu0_edge=step(70, 93, 20), gpu0_sclk=step(2500, 2100, 20))
        (c,) = by_rule(TH.analyse_gpu([phase("gpu_sustained", "gpu")], s, self.TH), "gpu.sustained_clock_drop")
        self.assertEqual((c["severity"], c["confidence"]), ("throttling", "confirmed"))

    def test_power_cap_probable(self):
        s = rows("gpu_sustained", 60, gpu0_busy=99, gpu0_edge=70, gpu0_sclk=step(2500, 2100, 20),
                 gpu0_power_w=249.0)
        f = TH.analyse_gpu([phase("gpu_sustained", "gpu")], s, self.TH)
        (c,) = by_rule(f, "gpu.sustained_clock_drop")
        self.assertEqual((c["severity"], c["confidence"]), ("warning", "probable"))
        self.assertEqual(by_rule(f, "gpu.at_power_cap")[0]["severity"], "info")

    def test_steady(self):
        s = rows("gpu_sustained", 60, gpu0_busy=99, gpu0_edge=70, gpu0_sclk=2500)
        (c,) = by_rule(TH.analyse_gpu([phase("gpu_sustained", "gpu")], s, self.TH), "gpu.sustained_clock_drop")
        self.assertEqual(c["severity"], "ok")

    def vendor(self, cost_clock, frac, junction):
        vm = {"source": "amdgpu_top", "reasons": ["TEMP_HOTSPOT"], "counts": {"TEMP_HOTSPOT": int(frac * 100)},
              "samples": 100, "peaks": {"junction_c": junction}}
        if cost_clock is not None:
            vm["thermal_clock"] = {"flagged_mhz": cost_clock, "clear_mhz": 2500, "flagged_n": 20, "clear_n": 20}
        s = rows("gpu_compute", 30, gpu0_busy=99, gpu0_edge=70, gpu0_junction=junction)
        th = {"gpu0_junction_crit": 110.0, "gpu0_edge_crit": 100.0}
        return by_rule(TH.analyse_gpu([phase("gpu_compute", "gpu", vendor_monitor=vm)], s, th),
                       "gpu.vendor_thermal_flag")[0]

    def test_hotspot_target_no_loss(self):       # RDNA3 sets TEMP_HOTSPOT at ~90 °C with no clock cost
        f = self.vendor(2520, 0.12, 90)
        self.assertEqual((f["severity"], f["confidence"]), ("warning", "confirmed"))

    def test_flag_with_clock_cost_confirmed(self):
        f = self.vendor(2200, 0.5, 95)
        self.assertEqual((f["severity"], f["confidence"]), ("throttling", "confirmed"))

    def test_frequent_flag_cost_unknown_is_possible(self):
        f = self.vendor(None, 0.5, 95)
        self.assertEqual((f["severity"], f["confidence"]), ("throttling", "possible"))


class Disk(unittest.TestCase):
    def run_disk(self, temp, slc=False):
        ph = phase("disk_nvme0n1_seqwrite", "disk", target={"disks": ["nvme0n1"]}, job="seqwrite")
        s = rows(ph["name"], 60, disk_nvme0n1_wmbs=step(3500, 1500, 20), nvme0n1_temp=temp)
        phases = [ph]
        if slc:
            phases.append(phase("disk_nvme0n1_slc", "disk", target={"disks": ["nvme0n1"]},
                                slc={"cache_bytes": 50e9, "in_cache_mbs": 3500, "after_mbs": 1500,
                                     "written_bytes": 60e9}))
        return by_rule(TH.analyse_disk(phases, s, {"nvme0n1_temp_max": 80.0}), "disk.write_drop")[0]

    def test_slc_cache_probable(self):
        f = self.run_disk(50)
        self.assertEqual((f["severity"], f["confidence"]), ("warning", "probable"))
        self.assertIn("SLC", f["explanation"])

    def test_slc_test_confirms(self):
        self.assertEqual(self.run_disk(50, slc=True)["confidence"], "confirmed")

    def test_hot_drive(self):
        f = self.run_disk(79)
        self.assertEqual((f["severity"], f["confidence"]), ("throttling", "confirmed"))
        self.assertTrue(any("SLC" in a for a in f["alternatives"]))


class Telemetry(unittest.TestCase):
    def test_gaps_and_overhead(self):
        f = TH.analyse_telemetry({"samples": 100, "gaps": 5, "interval_s": 1.0, "max_interval_s": 4.0,
                                  "sampler_cpu_pct": 3.0, "implausible": {"cpu_temp": {"count": 2, "first": 400}}})
        self.assertEqual({x["rule"] for x in f}, {"telemetry.gaps", "telemetry.overhead", "telemetry.implausible"})

    def test_csv_write_failure(self):
        f = TH.analyse_telemetry({"samples": 10, "csv_error": "No space left on device"})
        self.assertEqual([x["rule"] for x in f], ["telemetry.csv_error"])

    def test_clean(self):
        self.assertEqual(TH.analyse_telemetry({"samples": 100, "gaps": 1, "sampler_cpu_pct": 0.2}), [])
        self.assertEqual(TH.analyse_telemetry(None), [])


class FindingShape(unittest.TestCase):
    def test_every_finding_is_structured(self):
        s = rows("cpu_sustained", 60, cpu_load=100, cpu_temp=step(80, 94, 20), cpu_mhz_avg=step(5000, 4400, 20))
        specs = {"cpu": {"boost_enabled": False}, "memory": {"rated_mts": 6000, "configured_mts": 4800},
                 "preflight": {"load": {"cpu_pct": 50, "secs": 5, "top": []}, "power": {"epp": "power"}}}
        findings, verdict = TH.analyse([phase("cpu_sustained")], s, TJ, specs, {"samples": 10, "gaps": 5})
        self.assertTrue(verdict.startswith("Throttling detected"))
        for f in findings:
            with self.subTest(f=f["title"]):
                self.assertIn(f["confidence"], TH.CONFIDENCE)
                self.assertRegex(f["rule"], r"^[a-z_]+\.[a-z_]+$")
                for k in ("component", "severity", "title", "detail", "phase", "t"):
                    self.assertIn(k, f)

    def test_pending_and_unsupported_phases_ignored(self):
        p = [dict(phase("cpu_sustained"), status="pending"), dict(phase("net", "net"), status="unsupported")]
        findings, _ = TH.analyse(p, [], TJ, {})
        self.assertEqual(findings, [])

    def test_rules_version(self):
        self.assertIsInstance(TH.RULES_VERSION, int)


if __name__ == "__main__":
    unittest.main()
