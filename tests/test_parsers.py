"""Every tool-output parser against real (scrubbed) output, plus empty / truncated / garbage input."""

import unittest

from helpers import raw, raw_blocks

from suite import specs
from suite.bench import common, cpu, disk, gpu, mem, net, netlocal

GARBAGE = ["", "\x00\x01 not output", "Segmentation fault (core dumped)\n", "{", "Copy:", "[ 1s ] eps:"]


class CpuParsers(unittest.TestCase):
    def test_sysbench_with_intervals(self):
        p = cpu.parse_sysbench_cpu(raw("sysbench_cpu_intervals.txt"))
        self.assertAlmostEqual(p["eps"], 2455.32)
        self.assertEqual(len(p["per_sec"]), 8)          # 10 s run, second 1 (warm-up) left out ... and the last
        self.assertTrue(all(2000 < x < 3000 for x in p["per_sec"]))

    def test_sysbench_without_intervals(self):          # runs before 0.6.0
        p = cpu.parse_sysbench_cpu(raw("sysbench_cpu_plain.txt"))
        self.assertAlmostEqual(p["eps"], 2453.85)
        self.assertEqual(p["per_sec"], [])

    def test_7zip(self):
        self.assertEqual(cpu.parse_7zip(raw("7zip.txt")), 119430.0)

    def test_ycruncher(self):
        self.assertEqual(cpu.parse_ycruncher(raw("ycruncher_multi.txt")),
                         {"secs": 21.265, "eff": 92.21, "size": "1b"})

    def test_stress_ng_yaml(self):
        y = "metrics:\n    - stressor: cpu\n      bogo-ops: 1234\n      bogo-ops-per-second-real-time: 5678.9\n"
        self.assertEqual(cpu.parse_stress_ng_yaml(y), 5678.9)

    def test_turbostat(self):
        rows = common.parse_turbostat_text(raw("turbostat.txt"))
        self.assertEqual(len(rows), 299)
        self.assertEqual(rows[0], {"Busy%": 99.92, "Bzy_MHz": 5008.0, "PkgWatt": 87.99})

    def test_garbage(self):
        for g in GARBAGE:
            with self.subTest(g=g):
                self.assertEqual(cpu.parse_sysbench_cpu(g), {"eps": None, "per_sec": []})
                self.assertIsNone(cpu.parse_7zip(g))
                self.assertIsNone(cpu.parse_ycruncher(g)["secs"])
                self.assertIsNone(cpu.parse_stress_ng_yaml(g))
                self.assertEqual(common.parse_turbostat_text(g), [])
        self.assertIsNone(cpu.parse_sysbench_cpu(None)["eps"])

    def test_truncated(self):
        t = raw("ycruncher_multi.txt")
        self.assertIsNone(cpu.parse_ycruncher(t[: t.find("Total Computation Time")])["secs"])
        s = raw("sysbench_cpu_intervals.txt")
        self.assertIsNone(cpu.parse_sysbench_cpu(s[: s.find("events per second")])["eps"])


class MemParsers(unittest.TestCase):
    def test_stream_old_format(self):            # before 0.6.0: best only
        self.assertEqual(mem.parse_stream_line("Copy", raw("stream_old.txt")), (34333.5,))
        self.assertEqual(mem.parse_stream_line("Triad", raw("stream_old.txt")), (38625.4,))

    def test_stream_new_format(self):            # best avg worst sd
        v = mem.parse_stream_line("Copy", raw("stream_new.txt"))
        self.assertEqual(v, (34492.9, 34222.2, 33729.4, 301.1))
        sp = mem.stream_spread(v, 10)
        self.assertEqual((sp["max"], sp["mean"], sp["min"]), (34.493, 34.222, 33.729))   # GB/s
        self.assertAlmostEqual(sp["cv_pct"], 0.88, places=2)

    def test_stream_spread_needs_four_values(self):
        self.assertIsNone(mem.stream_spread((34333.5,), 10))

    def test_sysbench_memory(self):
        self.assertEqual(mem.parse_sysbench_mem("102400.00 MiB transferred (51200.25 MiB/sec)"), 51200.25)
        self.assertIsNone(mem.parse_sysbench_mem("FATAL: out of memory"))

    def test_garbage(self):
        for g in GARBAGE:
            self.assertIsNone(mem.parse_stream_line("Copy", g))
            self.assertIsNone(mem.parse_sysbench_mem(g))


class DiskParsers(unittest.TestCase):
    def test_fio_read(self):
        f = disk.parse_fio(raw("fio_seqread.txt"), "read")
        self.assertAlmostEqual(f["mbs"], 4954.74, places=2)
        self.assertAlmostEqual(f["run_s"], 10.003)
        self.assertGreater(f["p99_us"], f["lat_us"])

    def test_fio_write_side(self):
        f = disk.parse_fio(raw("fio_randwrite.txt"), "randwrite")
        self.assertAlmostEqual(f["iops"], 136178.7, places=1)

    def test_fio_truncated(self):
        t = raw("fio_seqread.txt")
        self.assertIsNone(disk.parse_fio(t[: len(t) // 2], "read"))
        for g in GARBAGE:
            self.assertIsNone(disk.parse_fio(g, "read"))

    def test_filefrag(self):
        self.assertEqual(disk.parse_filefrag(raw("filefrag.txt")), {"extents": 806, "flags": {}})

    def test_filefrag_compressed(self):
        t = ("x: 2 extents found\n"
             "   0:        0..      31:    1000..   1031:     32:             encoded\n"
             "   1:       32..      63:    2000..   2031:     32:       1032: last,encoded,eof\n")
        self.assertEqual(disk.parse_filefrag(t), {"extents": 2, "flags": {"encoded": 2}})

    def test_filefrag_garbage(self):
        for g in GARBAGE:
            self.assertIsNone(disk.parse_filefrag(g))

    def test_parse_size_is_binary(self):
        self.assertEqual(disk.parse_size("1G"), 1 << 30)
        self.assertEqual(disk.parse_size("512MiB"), 512 << 20)
        self.assertEqual(disk.parse_size("4096"), 4096)


class GpuParsers(unittest.TestCase):
    def test_glmark2(self):
        self.assertEqual(gpu.parse_glmark2(raw("glmark2.txt")), {"score": 17185.0, "size": "2560x1440"})

    def test_vkmark(self):
        self.assertEqual(gpu.parse_vkmark(raw("vkmark.txt")), 41810.0)

    def test_gravitymark(self):
        self.assertEqual(gpu.parse_gravitymark(raw("gravitymark.txt")),
                         {"score": 41800.0, "fps": 250.3, "size": "2560x1440"})

    def test_furmark(self):
        f = gpu.parse_furmark(raw("furmark_fullscreen.txt"), "AMD Radeon RX 7800 XT")
        self.assertEqual((f["fps_min"], f["fps_avg"], f["fps_max"]), (162.0, 166.0, 171.0))
        self.assertEqual(f["max_temp"], 59.0)

    def test_furmark_render_size(self):          # the window size that halved FPS between two runs
        self.assertEqual(gpu.render_size(raw("furmark_fullscreen.txt"), gpu.FURMARK_SIZE), "2560x1440")
        self.assertEqual(gpu.render_size(raw("furmark_tiled.txt"), gpu.FURMARK_SIZE), "1261x1390")

    def test_clpeak3(self):
        c = gpu.clpeak3_parse(raw("clpeak3.txt"))
        vk = next(v for k, v in c.items() if k.startswith("Vulkan"))
        self.assertAlmostEqual(vk["fp32"], 39000, delta=100)          # TFLOPS normalised to GFLOPS
        self.assertAlmostEqual(vk["bw"], 559, delta=2)
        self.assertEqual(len(c), 2)

    def test_clpeak1(self):
        t = ("Platform: AMD\n  Device: gfx1101\n    Single-precision compute (GFLOPS)\n      float   : 30000.5\n"
             "      float2  : 31000.0\n    Global memory bandwidth (GBPS)\n      float   : 550.2\n")
        self.assertEqual(gpu._clpeak_parse(t), {"gfx1101": {"fp32": 31000.0, "bw": 550.2}})

    def test_median_merge(self):
        m = gpu.median_merge([{"d": {"fp32": 1.0}}, {"d": {"fp32": 3.0}}, {"d": {"fp32": 2.0}}])
        self.assertEqual(m, {"d": {"fp32": 2.0}})

    def test_garbage(self):
        for g in GARBAGE:
            self.assertIsNone(gpu.parse_vkmark(g))
            self.assertIsNone(gpu.parse_glmark2(g)["score"])
            self.assertIsNone(gpu.parse_gravitymark(g)["score"])
            self.assertNotIn("fps_avg", gpu.parse_furmark(g))
            self.assertEqual(gpu.clpeak3_parse(g), {})

    def test_monitor_flags_per_device(self):
        import json, os, tempfile
        d = tempfile.mkdtemp()
        line = lambda pci, reasons, clk: json.dumps({"devices": [{"Info": {"PCI": pci}, "Sensors": {
            "GFX_SCLK": {"value": clk}, "Average Power": {"value": 200}},
            "gpu_metrics": {"Throttle Status": reasons}}]})
        lines = ([line("0000:03:00.0", ["TEMP_HOTSPOT"], 2400)] * 6 + [line("0000:03:00.0", [], 2500)] * 6
                 + [line("0000:13:00.0", ["PPT_CPU"], 2000)] * 3)
        with open(os.path.join(d, "x_amdgpu_top.txt"), "w") as f:
            f.write("$ amdgpu_top --json\n# exit=0 timed_out=False\n" + "\n".join(lines) + "\n")
        m = gpu.monitor_findings(d, "x", "0000:03:00.0")
        self.assertEqual(m["reasons"], ["TEMP_HOTSPOT"])               # the iGPU's PPT_CPU is not ours
        self.assertEqual(m["counts"], {"TEMP_HOTSPOT": 6})
        self.assertEqual(m["other_devices"], {"PPT_CPU": 3})
        self.assertEqual(m["thermal_clock"]["flagged_n"], 6)
        self.assertAlmostEqual(m["thermal_clock"]["flagged_mhz"], 2400)


class NetParsers(unittest.TestCase):
    def test_ping_no_replies(self):       # the Windows server that drops ICMP
        p = net.parse_ping(raw("ping.txt"))
        self.assertEqual((p["sent"], p["received"], p["loss_pct"]), (30.0, 0.0, 100.0))
        self.assertIsNone(p["avg_ms"])

    def test_ping_replies(self):
        t = ("10 packets transmitted, 10 received, 0% packet loss, time 1803ms\n"
             "rtt min/avg/max/mdev = 0.310/0.402/0.520/0.051 ms\n")
        p = net.parse_ping(t)
        self.assertEqual((p["avg_ms"], p["max_ms"], p["mdev_ms"], p["loss_pct"]), (0.402, 0.52, 0.051, 0.0))

    def test_iperf3_json(self):
        j = net.parse_iperf3_json(raw("iperf3_upload.txt"))
        self.assertAlmostEqual(j["end"]["sum_received"]["bits_per_second"] / 1e6, 926.68, places=2)

    def test_iperf3_garbage(self):
        for g in GARBAGE:
            self.assertEqual(net.parse_iperf3_json(g), {})

    def test_ethtool(self):
        e = netlocal.parse_ethtool(raw_blocks(raw("ethtool.txt"))[0])
        self.assertEqual((e["speed_mbps"], e["duplex"], e["supported_max"], e["partner_max"]),
                         (1000, "Full", 2500, 1000))
        self.assertEqual(e["link"], "yes")

    def test_ethtool_garbage(self):
        for g in GARBAGE:
            self.assertIsInstance(netlocal.parse_ethtool(g), dict)

    def test_raw_result_roundtrip(self):
        import os, tempfile
        p = os.path.join(tempfile.mkdtemp(), "x.txt")
        with open(p, "w") as f:
            f.write("$ ping -c 3 host\n# exit=1 timed_out=False\nout line\n# --- stderr ---\nerr line\n")
        r = net.raw_result(p)
        self.assertEqual((r.returncode, r.stdout.strip(), r.stderr.strip()), (1, "out line", "err line"))


class RatedSpeedFromPartNumber(unittest.TestCase):
    def test_known_kits(self):
        for part in ("F5-6000J3038F16G", "KF560C36BBE-16", "CMK32GX5M2B6000C36"):
            self.assertEqual(specs._rated_from_part(part, "DDR5"), 6000.0, part)

    def test_no_rating(self):
        self.assertIsNone(specs._rated_from_part("xyz", "DDR4"))
        self.assertIsNone(specs._rated_from_part("", "DDR5"))


if __name__ == "__main__":
    unittest.main()
