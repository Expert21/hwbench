"""Golden-file tests for the Markdown report, and safety / structure checks for the HTML report.

To accept an intended change in report output:  UPDATE_GOLDEN=1 python3 -m unittest discover -s tests
"""

import copy
import os
import unittest
from unittest import mock

from helpers import GOLDEN, copy_run, load_json

from suite import reanalyse as RE
from suite.report import html as HTML, md as MD


def analysed(version: str) -> tuple[dict, list]:
    d = copy_run(version)
    data = load_json(os.path.join(d, "report.json"))
    samples = RE.load_samples(os.path.join(d, "samples.csv"))
    with mock.patch("suite.hw.storage_stack", return_value={"fs": "ext4", "layers": ["ext4"]}):
        RE.reanalyse_data(data, samples, d)
    return data, samples


class Golden(unittest.TestCase):
    maxDiff = None

    def check(self, version: str):
        data, _ = analysed(version)
        text = MD.render(data)
        path = os.path.join(GOLDEN, f"report-{version}.md")
        if os.environ.get("UPDATE_GOLDEN") or not os.path.exists(path):
            os.makedirs(GOLDEN, exist_ok=True)
            with open(path, "w") as f:
                f.write(text)
            if not os.environ.get("UPDATE_GOLDEN"):
                self.skipTest(f"golden file created: {path}")
        with open(path) as f:
            self.assertEqual(text, f.read())

    def test_full_run_0_4_0(self):
        self.check("v0.4.0")

    def test_cpu_run_0_7_0(self):
        self.check("v0.7.0")


class Html(unittest.TestCase):
    def setUp(self):
        self.data, self.samples = analysed("v0.6.0")

    def test_sections(self):
        out = HTML.render(self.data, self.samples)
        for s in ("Throttling &amp; findings", "Sensors over time", "Hardware", "Confidence:"):
            self.assertIn(s, out)
        self.assertNotRegex(out, r"__[A-Z]+__")     # every placeholder filled

    def test_hostile_names_are_escaped(self):
        data = copy.deepcopy(self.data)
        evil = '<script>alert(1)</script>"><img src=x onerror=alert(2)>'
        data["meta"]["hostname"] = evil + " __RESULTS__"
        for g in data["specs"].get("gpu", {}).get("gpus", []):
            g["name"] = evil
        data["findings"].append({"component": "GPU", "severity": "warning", "title": evil, "detail": evil,
                                 "phase": None, "t": None, "rule": "x.y", "confidence": "possible",
                                 "evidence": {"name": evil}, "alternatives": [evil]})
        out = HTML.render(data, self.samples)
        self.assertNotIn("<script>alert", out)
        self.assertNotIn("<img src=x", out)
        self.assertIn("__RESULTS__", out)           # report text is never treated as a placeholder

    def test_pending_and_unsupported_render(self):
        data = copy.deepcopy(self.data)
        data["phases"].append({"name": "net", "component": "net", "title": "Network", "status": "unsupported",
                               "t_start": 0, "t_end": 0, "results": [], "notes": ["iperf3 not installed"],
                               "extra": {}})
        data["phases"].append({"name": "cooldown", "component": "system", "title": "Cooldown", "status": "pending",
                               "t_start": None, "t_end": None, "results": [], "notes": [], "extra": {}})
        self.assertIn("unsupported", MD.render(data))
        self.assertIn("pending", HTML.render(data, self.samples))


class StartTemperatures(unittest.TestCase):
    def ph(self, model, temp, cpu=40.0):
        return {"name": "disk_nvme0n1_seqread", "component": "disk", "results": [],
                "extra": {"settings": {"model": model}, "target": {"disks": ["nvme0n1"]},
                          "start_temps": {"cpu_temp": cpu, "nvme0n1_temp": temp}}}

    def test_same_drive_warmer(self):
        from suite.report.json_out import _start_note
        self.assertEqual(_start_note(self.ph("990 PRO", 35), self.ph("990 PRO", 50)),
                         "started nvme0n1 15 °C warmer than last run")

    def test_kernel_name_swapped_to_another_drive(self):
        from suite.report.json_out import _start_note
        self.assertIsNone(_start_note(self.ph("NV2", 35), self.ph("990 PRO", 50)))


class FindingDetails(unittest.TestCase):
    def test_old_findings_have_no_details(self):
        self.assertEqual(MD.finding_details({"component": "CPU", "severity": "ok", "title": "x", "detail": "y"}), [])

    def test_structured(self):
        d = dict(MD.finding_details({"observation": "a", "explanation": "b", "evidence": {"x": 1.234567},
                                     "alternatives": ["c"], "rule": "cpu.x"}))
        self.assertEqual(d, {"Measured": "a", "Likely cause": "b", "Evidence": "x 1.23",
                             "Other explanations": "c", "Rule": "cpu.x"})


if __name__ == "__main__":
    unittest.main()
