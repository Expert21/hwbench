"""Sampler integrity on a fake /proc tree: counter resets, RAPL wrap, impossible values, unavailable vs
zero, phase-boundary rows and sampling gaps."""

import os
import tempfile
import time
import unittest

import helpers  # noqa: F401

from suite import sensors as S


class FakeHw:
    gpus, nvme, cpu_vendor, primary_gpu = [], [], "AMD", None


class TestSampler(S.Sampler):
    """A Sampler whose sensors are set by the test instead of discovered from /sys."""

    def __init__(self, proc: str, readers=()):
        self.PROC = proc
        self._test_readers = readers
        super().__init__(FakeHw(), os.devnull)

    def _discover(self):
        self._freq_files, self._freq_cache = [], (None, None)
        self._disks, self._disk_cache = ["sda"], {}
        self._vm_cache = (None, None)
        for col, kind, fn in self._test_readers:
            self._add(col, fn, kind)
        self._add("disk_sda_rmbs", lambda: self._disk_cache.get("sda", (None,) * 3)[0], "mbs")
        self._add("swap_out_ps", lambda: self._vm_cache[1], "rate")
        self._add("cpu_load", self._cpu_load, "pct")


def write(proc, name, text):
    with open(os.path.join(proc, name), "w") as f:
        f.write(text)


def diskstats(read_sectors):
    return f"   8       0 sda 100 0 {read_sectors} 0 50 0 4000 0 0 900 0 0 0 0 0 0 0\n"


def vmstat(out):
    return f"pswpin 10\npswpout {out}\n"


def stat(idle, total_busy):
    return f"cpu  {total_busy} 0 0 {idle} 0 0 0 0 0 0\n"


class Integrity(unittest.TestCase):
    def setUp(self):
        self.proc = tempfile.mkdtemp()
        write(self.proc, "diskstats", diskstats(1000))
        write(self.proc, "vmstat", vmstat(100))
        write(self.proc, "stat", stat(1000, 1000))

    def test_counters_normal(self):
        s = TestSampler(self.proc)
        s.sample_once()
        time.sleep(0.05)
        write(self.proc, "diskstats", diskstats(1000 + 2048))
        write(self.proc, "stat", stat(1050, 1150))
        r = s.sample_once()
        self.assertGreater(r["disk_sda_rmbs"], 0)
        self.assertAlmostEqual(r["cpu_load"], 75.0)
        self.assertEqual(s.counter_resets, 0)

    def test_counter_reset_is_unknown_not_negative(self):
        s = TestSampler(self.proc)
        s.sample_once()
        time.sleep(0.05)
        write(self.proc, "diskstats", diskstats(10))       # went backwards: reset / wrap
        write(self.proc, "vmstat", vmstat(5))
        write(self.proc, "stat", stat(10, 10))
        r = s.sample_once()
        self.assertIsNone(r["disk_sda_rmbs"])
        self.assertIsNone(r["swap_out_ps"])
        self.assertIsNone(r["cpu_load"])
        self.assertEqual(s.counter_resets, 3)

    def test_implausible_values_blanked_and_counted(self):
        s = TestSampler(self.proc, [("cpu_temp", "temp", lambda: 400.0), ("gpu0_sclk", "mhz", lambda: -5),
                                    ("gpu0_fan", None, lambda: 99999)])
        r = s.sample_once()
        self.assertIsNone(r["cpu_temp"])
        self.assertIsNone(r["gpu0_sclk"])
        self.assertEqual(r["gpu0_fan"], 99999)         # no plausibility range for this kind
        self.assertEqual(s.implausible["cpu_temp"], {"count": 1, "first": 400.0, "first_t": r["t"]})

    def test_unavailable_stays_none(self):
        missing = os.path.join(self.proc, "nope")
        s = TestSampler(self.proc, [("gpu0_vram_mb", None, lambda: S.read_int(missing)),
                                    ("broken", "temp", lambda: 1 / 0)])
        r = s.sample_once()
        self.assertIsNone(r["gpu0_vram_mb"])
        self.assertIsNone(r["broken"])                 # a reader that raises never kills the sampler

    def test_rapl_wrap(self):
        p = os.path.join(self.proc, "energy_uj")
        s = TestSampler(self.proc)
        s._rapl, s._rapl_range = p, 1_000_000
        write(self.proc, "energy_uj", "990000")
        s._pkg_power()
        time.sleep(0.1)
        write(self.proc, "energy_uj", "10000")         # wrapped: 20000 uJ used
        w = s._pkg_power()
        self.assertGreater(w, 0)
        self.assertLess(w, 1.0)

    def test_phase_boundary_rows(self):
        s = TestSampler(self.proc)
        s.set_phase("a")
        first = s.sample_once()
        second = s.sample_once()
        s.set_phase("b")
        boundary = s.sample_once()
        after = s.sample_once()
        self.assertEqual((first["mixed"], second["mixed"], boundary["mixed"], after["mixed"]), (0, 0, 1, 0))
        self.assertEqual(boundary["phase"], "b")

    def test_gap_counting(self):
        s = TestSampler(self.proc)
        s.sample_once()
        s._prev_t -= 5                                  # pretend the previous sample was 5 s ago
        r = s.sample_once()
        self.assertGreaterEqual(r["dt"], 5)
        self.assertEqual(s.gaps, 1)

    def test_rows_of(self):
        s = TestSampler(self.proc)
        s.rows = [{"phase": p} for p in ("idle", "idle", "-", "cpu", "cpu", "-")]
        self.assertEqual(len(s.rows_of("cpu")), 2)
        self.assertEqual(len(s.rows_of("idle")), 2)
        self.assertEqual(s.rows_of("mem"), [])

    def test_telemetry_summary(self):
        s = TestSampler(self.proc)
        s.rows = [{"dt": 1.0}, {"dt": 1.0}, {"dt": 3.0}]
        t = s.telemetry()
        self.assertEqual((t["samples"], t["median_interval_s"]), (3, 1.0))

    def test_csv_write_failure_keeps_sampling(self):
        s = TestSampler(self.proc)
        s.csv_path = os.path.join(self.proc, "samples.csv")
        s.interval = 0.05

        class FullDisk:
            def __init__(self, *a, **k):
                pass

            def writeheader(self):
                pass

            def writerow(self, row):
                raise OSError(28, "No space left on device")
        orig = S.csv.DictWriter
        S.csv.DictWriter = FullDisk
        try:
            s.start()
            time.sleep(0.3)
            s.stop()
        finally:
            S.csv.DictWriter = orig
        self.assertGreater(len(s.rows), 2)                  # kept sampling
        self.assertIn("No space", s.telemetry()["csv_error"])

    def test_counter_delta(self):
        self.assertEqual(S.counter_delta(10, 4), 6)
        self.assertIsNone(S.counter_delta(4, 10))

    def test_plausible(self):
        self.assertTrue(S.plausible("temp", 95))
        self.assertFalse(S.plausible("pct", 101))
        self.assertTrue(S.plausible(None, -1))
        self.assertTrue(S.plausible("temp", None))


if __name__ == "__main__":
    unittest.main()
