"""Reports from every earlier version (0.3.0 ... 0.7.0) still load, reanalyse and render."""

import contextlib
import io
import os
import unittest
from unittest import mock

from helpers import copy_run, fixture_runs, load_json

from suite import reanalyse as RE
from suite import throttle
from suite.report.json_out import validate_report

FAKE_STACK = {"fs": "ext4", "encrypted": False, "compress": None, "layers": ["ext4"]}


def reanalyse_quietly(run_dir: str) -> int:
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()), \
            mock.patch("suite.hw.storage_stack", return_value=FAKE_STACK):
        return RE.reanalyse(run_dir)


class OldReports(unittest.TestCase):
    def test_every_version(self):
        self.assertGreaterEqual(len(fixture_runs()), 6)
        for ver in fixture_runs():
            with self.subTest(version=ver):
                d = copy_run(ver)
                self.assertEqual(validate_report(load_json(os.path.join(d, "report.json"))), [])
                self.assertEqual(reanalyse_quietly(d), 0)
                data = load_json(os.path.join(d, "report.json"))
                self.assertEqual(validate_report(data), [])
                self.assertEqual(data["meta"]["rules_version"], throttle.RULES_VERSION)
                self.assertEqual(data["meta"]["schema_version"], 1)
                self.assertTrue(data["verdict"])
                for f in data["findings"]:
                    self.assertIn(f["confidence"], throttle.CONFIDENCE)
                    self.assertTrue(f["rule"])
                for name in ("report.md", "report.html"):
                    with open(os.path.join(d, name)) as fh:
                        self.assertGreater(len(fh.read()), 1000)

    def test_reanalyse_is_idempotent(self):
        d = copy_run("v0.4.0")
        reanalyse_quietly(d)
        first = load_json(os.path.join(d, "report.json"))
        reanalyse_quietly(d)
        second = load_json(os.path.join(d, "report.json"))
        for k in ("findings", "verdict", "comparison", "sensor_stats", "phases", "coverage"):
            self.assertEqual(first[k], second[k], k)

    def test_old_clpeak3_output_is_recovered(self):
        # 0.3.0 couldn't parse clpeak 3.x; reanalysis adds the results from the raw output
        d = copy_run("v0.3.0")
        reanalyse_quietly(d)
        ph = next(p for p in load_json(os.path.join(d, "report.json"))["phases"] if p["name"] == "gpu_compute")
        self.assertTrue(any(r["tool"] == "clpeak" for r in ph["results"]))
        self.assertEqual(ph["status"], "ok")

    def test_old_network_run_gets_step_log(self):
        d = copy_run("v0.3.1")
        reanalyse_quietly(d)
        ph = next(p for p in load_json(os.path.join(d, "report.json"))["phases"] if p["name"] == "net")
        steps = {s["key"]: s["status"] for s in ph["extra"]["steps"]}
        self.assertEqual(steps["icmp_echo"], "failed")       # the server drops ping ...
        self.assertEqual(steps["tcp_connect"], "ok")         # ... but TCP works

    def test_memory_rows_keep_live_order(self):
        d = copy_run("v0.4.0")
        reanalyse_quietly(d)
        ph = next(p for p in load_json(os.path.join(d, "report.json"))["phases"] if p["name"] == "mem")
        tools = [r["tool"] for r in ph["results"]]
        self.assertEqual(tools, sorted(tools, key=lambda t: t != "sysbench"))   # sweep rows, then STREAM

    def test_broken_report_refused(self):
        d = copy_run("v0.7.0")
        with open(os.path.join(d, "report.json"), "w") as f:
            f.write('{"meta": {}, "phases": [{"name": 1, "results": "x"}]}')
        self.assertEqual(reanalyse_quietly(d), 1)


if __name__ == "__main__":
    unittest.main()
