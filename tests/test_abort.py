"""Paths that stop a run before it starts write nothing at all: no results folder, no temp files, no
__pycache__ (the user's rule: declining a required tool leaves the disk as it was)."""

import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest

from helpers import ROOT

from suite import lock

HWBENCH = os.path.join(ROOT, "hwbench.py")


def _pycache() -> set[str]:
    return {dp for dp, dn, _ in os.walk(ROOT) if os.path.basename(dp) == "__pycache__"}


class NothingWritten(unittest.TestCase):
    def setUp(self):
        if lock.holder_pid() not in (None, os.getpid()):
            self.skipTest("a real hwbench run holds the lock right now")
        self.tmp = tempfile.mkdtemp()          # the child's TMPDIR: must stay empty
        self.results = os.path.join(tempfile.mkdtemp(), "results")
        self.before = _pycache()
        # no required tool can be found (python itself is called by absolute path)
        self.env = {**os.environ, "PATH": tempfile.mkdtemp(), "TMPDIR": self.tmp, "NO_COLOR": "1"}
        self.env.pop("PYTHONDONTWRITEBYTECODE", None)   # prove hwbench itself stops bytecode writes

    def tearDown(self):
        lock.release()

    def run_hwbench(self, *args, timeout=120):
        return subprocess.run([sys.executable, HWBENCH, "--results-dir", self.results, *args],
                              env=self.env, capture_output=True, text=True, timeout=timeout,
                              stdin=subprocess.DEVNULL)

    def assert_nothing_written(self):
        self.assertFalse(os.path.exists(self.results), "results folder was created")
        self.assertEqual(os.listdir(self.tmp), [], "temp files were left")
        self.assertEqual(_pycache() - self.before, set(), "__pycache__ was written")

    def test_required_tools_declined(self):
        r = self.run_hwbench("--no-install", "--only", "cpu")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("nothing was written to disk", r.stdout + r.stderr)
        self.assert_nothing_written()

    def test_second_run_refused(self):
        ok, _ = lock.acquire()
        self.assertTrue(ok)
        r = self.run_hwbench("--no-install", "--only", "cpu")
        self.assertEqual(r.returncode, 1)
        self.assertIn(f"another hwbench run is in progress (pid {os.getpid()})", r.stdout + r.stderr)
        self.assert_nothing_written()

    def test_leftovers_is_read_only(self):
        r = self.run_hwbench("--leftovers")
        self.assertIn(r.returncode, (0, 1), r.stdout + r.stderr)
        self.assert_nothing_written()

    def test_ctrl_c_before_the_run_starts(self):
        """Ctrl+C during the read-only pre-flight check (the last step before the first write)."""
        env = {**self.env, "PATH": os.environ.get("PATH", "")}
        p = subprocess.Popen([sys.executable, "-u", HWBENCH, "--results-dir", self.results, "--no-install",
                              "--only", "cpu", "--no-sudo"],
                             env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, text=True)
        seen = []
        try:
            for line in p.stdout:
                seen.append(line)
                if "pre-flight check" in line:
                    p.send_signal(signal.SIGINT)
                    break
            else:
                p.wait(timeout=60)
                self.skipTest("required tools missing here; the run never reached the pre-flight check")
            out = "".join(seen) + p.stdout.read()
            p.wait(timeout=60)
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
            p.stdout.close()
        self.assertEqual(p.returncode, 130, out)
        self.assertIn("nothing was written to disk", out)
        self.assertNotIn("Traceback", out)
        self.assert_nothing_written()

if __name__ == "__main__":
    unittest.main()
