"""Unit conversions and the statistics behind spreads and the 'usual range'."""

import unittest

import helpers  # noqa: F401

from suite import stats
from suite.bench import disk, mem
from suite.util import human_bytes


class Units(unittest.TestCase):
    def test_mib_per_s_to_gb_per_s(self):
        self.assertEqual(mem.mibs_to_gbs(1000), 1.049)       # 1000 MiB/s = 1.048576 GB/s

    def test_sizes_are_binary(self):
        self.assertEqual(disk.parse_size("16G"), 16 * 2 ** 30)
        self.assertEqual(disk.parse_size("1.5M"), int(1.5 * 2 ** 20))

    def test_human_bytes(self):
        self.assertEqual(human_bytes(None), "?")
        self.assertEqual(human_bytes(512), "512 B")
        self.assertEqual(human_bytes(1536), "1.5 KiB")
        self.assertEqual(human_bytes(3 * 2 ** 30), "3.0 GiB")

    def test_fio_mb_is_decimal(self):
        f = disk.parse_fio('{"jobs": [{"read": {"bw_bytes": 2000000000, "iops": 1}, "job_runtime": 1000}]}', "read")
        self.assertEqual(f["mbs"], 2000.0)


class Spread(unittest.TestCase):
    def test_spread(self):
        sp = stats.spread([10, 10, 10, 10])
        self.assertEqual((sp["n"], sp["median"], sp["sd"], sp["cv_pct"]), (4, 10.0, 0.0, 0.0))
        self.assertIsNone(stats.spread([1]))
        self.assertIsNone(stats.spread(["x", None]))

    def test_even_count_median(self):
        self.assertEqual(stats.spread([1, 2, 3, 4])["median"], 2.5)

    def test_unstable(self):
        self.assertTrue(stats.unstable(stats.spread([100, 80, 120, 90, 110])))
        self.assertFalse(stats.unstable(stats.spread([100, 101, 99, 100])))
        self.assertFalse(stats.unstable(None))


class UsualRange(unittest.TestCase):
    H = {"n": 5, "min": 100.0, "max": 110.0}

    def test_inside(self):
        self.assertIsNone(stats.outside_usual(105, self.H))

    def test_just_outside_is_within_margin(self):
        self.assertIsNone(stats.outside_usual(111, self.H))          # +0.9% < 2% margin

    def test_outside(self):
        self.assertEqual(stats.outside_usual(90, self.H), -10.0)
        self.assertEqual(stats.outside_usual(121, self.H), 10.0)

    def test_noisy_result_needs_more(self):
        self.assertIsNone(stats.outside_usual(94, self.H, own_cv=3.0))   # margin 9% for a 3% CV result

    def test_too_few_runs(self):
        self.assertIsNone(stats.outside_usual(50, {"n": 2, "min": 100, "max": 110}))


if __name__ == "__main__":
    unittest.main()
