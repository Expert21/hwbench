"""'vs last run' picks, per phase, the newest earlier run that used the same settings."""

import unittest

import helpers  # noqa: F401  (import path)

from suite.report import json_out as J
from suite.report import md as MD


def _run(started, comps, phases, quick=True):
    return {"meta": {"started": started, "quick": quick, "components": comps, "status": "complete"},
            "phases": [{"name": n, "title": n.upper(), "extra": {"settings": s} if s is not None else {},
                        "results": [{"tool": "t", "metric": "m", "unit": "x", "value": v}]}
                       for n, s, v in phases]}


CUR = [{"name": "mem", "title": "Memory", "extra": {"settings": {"repeat": 1}},
        "results": [{"tool": "t", "metric": "m", "unit": "x", "value": 110}]},
       {"name": "idle", "title": "Idle", "extra": {}, "results": [{"tool": "t", "metric": "m", "unit": "x", "value": 40}]}]


class PickPrevious(unittest.TestCase):
    def test_skips_a_newer_run_with_other_settings(self):
        runs = [_run("2026-01-03", ["mem"], [("mem", {"repeat": 2}, 200), ("idle", None, 41)]),
                _run("2026-01-02", ["mem"], [("mem", {"repeat": 1}, 100), ("idle", None, 42)])]
        picked = J.pick_previous(runs, CUR, ["mem"])
        self.assertEqual(picked["mem"]["meta"]["started"], "2026-01-02")
        self.assertEqual(picked["idle"]["meta"]["started"], "2026-01-03")
        cmp = J.compare(picked, CUR)
        self.assertEqual(cmp["mem|t|m"]["delta_pct"], 10.0)
        self.assertEqual(cmp["mem|t|m"]["prev_started"], "2026-01-02")
        self.assertNotIn("changed", cmp["mem|t|m"])

    def test_falls_back_to_settings_changed(self):
        runs = [_run("2026-01-03", ["mem"], [("mem", {"repeat": 2}, 200)])]
        cmp = J.compare(J.pick_previous(runs, CUR, ["mem"]), CUR)
        self.assertIn("settings changed (repeat 2 -> 1)", cmp["mem|t|m"]["changed"])

    def test_a_setting_of_one_tool_does_not_block_the_others(self):
        # 2026-12-01_234623: the sysbench sweep changed in 0.4.1, STREAM's array size didn't
        old = {"name": "mem", "title": "M", "extra": {"settings": {"stream_elements": 8, "sysbench_secs": 20}},
               "results": [{"tool": "STREAM-style", "metric": "Triad", "unit": "GB/s", "value": 40},
                           {"tool": "sysbench", "metric": "RAM read", "unit": "GB/s", "value": 50}]}
        cur = [{"name": "mem", "title": "M", "extra": {"settings": {"stream_elements": 8, "sysbench_sweep": "x2"}},
                "results": [{"tool": "STREAM-style", "metric": "Triad", "unit": "GB/s", "value": 48},
                            {"tool": "sysbench", "metric": "RAM read", "unit": "GB/s", "value": 60}]}]
        cmp = J.compare({"mem": {"meta": {"started": "2026-01-01"}, "phases": [old]}}, cur)
        self.assertEqual(cmp["mem|STREAM-style|Triad"]["delta_pct"], 20.0)
        self.assertIn("sysbench_secs 20 -> None", cmp["mem|sysbench|RAM read"]["changed"])
        self.assertNotIn("stream_elements", cmp["mem|sysbench|RAM read"]["changed"])
        old["extra"]["settings"]["stream_elements"] = 4                     # STREAM's own setting: not compared
        cmp = J.compare({"mem": {"meta": {"started": "2026-01-01"}, "phases": [old]}}, cur)
        self.assertIn("stream_elements 4 -> 8", cmp["mem|STREAM-style|Triad"]["changed"])

    def test_same_components_first_for_phases_without_settings(self):
        runs = [_run("2026-01-03", ["cpu"], [("idle", None, 30)]),
                _run("2026-01-02", ["mem"], [("idle", None, 41)])]
        self.assertEqual(J.pick_previous(runs, CUR, ["mem"])["idle"]["meta"]["started"], "2026-01-02")

    def test_phase_without_results_is_not_a_candidate(self):
        empty = _run("2026-01-03", ["mem"], [("mem", {"repeat": 1}, 1)])
        empty["phases"][0]["results"] = []
        runs = [empty, _run("2026-01-02", ["mem"], [("mem", {"repeat": 1}, 100)])]
        self.assertEqual(J.pick_previous(runs, CUR, ["mem"])["mem"]["meta"]["started"], "2026-01-02")

    def test_single_run_still_accepted(self):
        prev = _run("2026-01-02", ["mem"], [("mem", {"repeat": 1}, 100)])
        self.assertEqual(J.compare(prev, CUR)["mem|t|m"]["delta_pct"], 10.0)


class Header(unittest.TestCase):
    def test_one_run(self):
        runs = [_run("2026-01-02", ["mem"], [("mem", {"repeat": 1}, 100), ("idle", None, 42)])]
        when, per = J.previous_label(J.pick_previous(runs, CUR, ["mem"]))
        self.assertEqual((when, per), ("2026-01-02", {}))
        self.assertEqual(MD.previous_text({"previous_run": when, "previous_runs": per}),
                         "Compared with the previous run from 2026-01-02.")

    def test_per_phase(self):
        runs = [_run("2026-01-03", ["mem"], [("mem", {"repeat": 2}, 200), ("idle", None, 41)]),
                _run("2026-01-02", ["mem"], [("mem", {"repeat": 1}, 100)])]
        when, per = J.previous_label(J.pick_previous(runs, CUR, ["mem"]))
        self.assertEqual(when, "2026-01-03")
        text = MD.previous_text({"previous_run": when, "previous_runs": per, "phases": CUR})
        self.assertIn("2026-01-03 (Idle); 2026-01-02 (Memory)", text)

    def test_none(self):
        self.assertIsNone(MD.previous_text({}))


if __name__ == "__main__":
    unittest.main()
