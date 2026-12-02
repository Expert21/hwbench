"""Security checks: no shell interpolation, executable resolution, untrusted reports, scrubbed fixtures."""

import os
import re
import stat
import tempfile
import unittest

from helpers import FIXTURES, ROOT

from suite import tools as T
from suite.report.json_out import load_report, validate_report


def sources():
    for base in ("suite", "hwbench.py"):
        p = os.path.join(ROOT, base)
        if p.endswith(".py"):
            yield p
            continue
        for dp, _, fs in os.walk(p):
            yield from (os.path.join(dp, f) for f in fs if f.endswith(".py"))


class NoShell(unittest.TestCase):
    def test_no_shell_interpolation(self):
        bad = re.compile(r"shell\s*=\s*True|os\.system\(|os\.popen\(|subprocess\.getoutput|commands\.")
        for p in sources():
            with open(p) as f:
                for n, line in enumerate(f, 1):
                    self.assertIsNone(bad.search(line), f"{p}:{n}: {line.strip()}")


class ExecutableResolution(unittest.TestCase):
    def test_path_entries(self):
        self.assertEqual(T.path_env_risks("/usr/bin:/bin"), [])
        r = T.path_env_risks("/usr/bin::bin")
        self.assertEqual(len(r), 2)

    def test_world_writable_dir(self):
        d = tempfile.mkdtemp()
        os.chmod(d, 0o777)                       # writable by everyone, no sticky bit
        exe = os.path.join(d, "fio")
        with open(exe, "w") as f:
            f.write("#!/bin/sh\n")
        os.chmod(exe, 0o755)
        self.assertTrue(any("writable by everyone" in r for r in T.exec_risks(exe)))

    def test_own_binary_is_fine(self):
        d = tempfile.mkdtemp()
        exe = os.path.join(d, "fio")
        with open(exe, "w") as f:
            f.write("#!/bin/sh\n")
        os.chmod(exe, stat.S_IRWXU)
        self.assertEqual(T.exec_risks(exe), [])

    def test_system_binary_is_fine(self):
        self.assertEqual(T.exec_risks("/bin/sh"), [])


class UntrustedReports(unittest.TestCase):
    def test_bad_shapes(self):
        self.assertTrue(validate_report([]))
        self.assertTrue(validate_report({"phases": "x"}))
        self.assertTrue(validate_report({"phases": [{"name": "a", "title": "A", "results": [{"metric": "m"}]}]}))
        self.assertTrue(validate_report({"phases": [{"name": "a", "title": "A", "results": [
            {"metric": "m", "tool": "t", "unit": "u", "value": "9; rm -rf"}]}]}))
        self.assertTrue(validate_report({"phases": [{"name": "a", "title": "A", "extra": {"settings": [1]}}]}))

    def test_good_shape(self):
        self.assertEqual(validate_report({"meta": {}, "phases": [{"name": "a", "title": "A", "results": [
            {"metric": "m", "tool": "t", "unit": "u", "value": 1.5}]}]}), [])

    def test_unreadable_and_huge(self):
        p = os.path.join(tempfile.mkdtemp(), "report.json")
        with open(p, "w") as f:
            f.write("{not json")
        self.assertIsNone(load_report(p)[0])
        with open(p, "w") as f:
            f.write(" " * 10)
        f_size = os.path.getsize
        try:
            os.path.getsize = lambda _: 60 * 2 ** 20
            data, errs = load_report(p)
        finally:
            os.path.getsize = f_size
        self.assertIsNone(data)
        self.assertIn("larger than", errs[0])

    def test_invalid_reports_left_out_of_history(self):
        from suite.report import json_out as J
        root = tempfile.mkdtemp()
        for name, body in (("2026-01-01_000000", '{"meta": {"status": "complete"}, "phases": 5}'),
                           ("2026-01-01_000001", '{"meta": {"status": "complete", "quick": true}, "phases": []}')):
            os.makedirs(os.path.join(root, name))
            with open(os.path.join(root, name, "report.json"), "w") as f:
                f.write(body)
        J.SKIPPED_REPORTS.clear()
        prev = J.comparable_runs(root, os.path.join(root, "x"), True)
        self.assertEqual([d["meta"]["quick"] for d in prev], [True])
        self.assertEqual(len(J.SKIPPED_REPORTS), 1)


class FixturesAreScrubbed(unittest.TestCase):
    PATTERNS = [
        re.compile(r"\b(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b"),   # private IPv4
        re.compile(r"\b(?!02:00:00:00:00:)(?!00:00:00:00:00:00)(?!ff:ff:ff:ff:ff:ff)(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\b",
                   re.I),                                                                           # real MACs
        re.compile(r"/home/(?!user\b)[a-z_][a-z0-9_-]*"),                                           # other homes
    ]

    def files(self):
        for base in (FIXTURES, os.path.join(ROOT, "tests", "golden")):
            for dp, _, fs in os.walk(base):
                for f in fs:
                    if f not in (".scrubbed", "make_fixtures.py"):
                        yield os.path.join(dp, f)

    def test_no_identifying_patterns(self):
        for p in self.files():
            with open(p, errors="replace") as f:
                text = f.read()
            for rx in self.PATTERNS:
                m = rx.search(text)
                self.assertIsNone(m, f"{p}: {m.group(0) if m else ''}")

    def test_scrubbed_values_absent(self):
        """The real values make_fixtures.py replaced (only on the machine that made the fixtures)."""
        p = os.path.join(FIXTURES, ".scrubbed")
        if not os.path.exists(p):
            self.skipTest("no .scrubbed list on this machine")
        with open(p) as f:
            values = [v.strip().lower() for v in f if v.strip()]
        for fp in self.files():
            with open(fp, errors="replace") as f:
                text = f.read().lower()
            for v in values:
                self.assertNotIn(v, text, f"{fp} still contains a scrubbed value")


if __name__ == "__main__":
    unittest.main()
