"""Running tools: missing binaries, failures, timeouts and Ctrl+C never leave processes behind."""

import os
import signal
import tempfile
import time
import unittest
from types import SimpleNamespace

import helpers  # noqa: F401

from suite import cleanup
from suite.runner import Context
from suite.util import run


def alive(pid: int) -> bool:
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().split(")")[-1].split()[0] != "Z"     # a zombie is dead, just not reaped
    except OSError:
        return False


def wait_dead(pid: int, secs: float = 3.0) -> bool:
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if not alive(pid):
            return True
        time.sleep(0.05)
    return False


def ctx() -> Context:
    d = tempfile.mkdtemp()
    sampler = SimpleNamespace(now=lambda: 0.0, latest={}, set_phase=lambda n: None)
    return Context(SimpleNamespace(quick=True), [], None, sampler, d, d, on_change=lambda: None)


class Run(unittest.TestCase):
    def test_missing_binary(self):
        r = run(["/nonexistent/tool", "--x"])
        self.assertFalse(r.ok)
        self.assertTrue(r.error)

    def test_nonzero_exit(self):
        r = run(["sh", "-c", "echo out; echo err >&2; exit 3"])
        self.assertEqual((r.returncode, r.stdout.strip(), r.stderr.strip()), (3, "out", "err"))
        self.assertFalse(r.ok)

    def test_timeout(self):
        r = run(["sleep", "5"], timeout=0.3)
        self.assertTrue(r.timed_out)


class Exec(unittest.TestCase):
    def test_raw_output_saved(self):
        c = ctx()
        res = c.exec(["sh", "-c", "echo hello"], timeout=10, raw_name="t")
        self.assertTrue(res.ok)
        with open(os.path.join(c.raw_dir, "t.txt")) as f:
            self.assertIn("hello", f.read())

    def test_missing_binary(self):
        res = ctx().exec(["/nonexistent/tool"], timeout=5)
        self.assertFalse(res.ok)

    def test_timeout_kills_whole_group(self):
        res = ctx().exec(["sh", "-c", "sleep 30 >/dev/null 2>&1 & echo $!; sleep 30"], timeout=0.5)
        self.assertTrue(res.timed_out)
        self.assertTrue(wait_dead(int(res.stdout.split()[0])), "grandchild survived the timeout")

    def test_leftover_children_stopped_after_normal_exit(self):
        res = ctx().exec(["sh", "-c", "sleep 30 >/dev/null 2>&1 & echo $!"], timeout=10)
        self.assertTrue(res.ok)
        self.assertTrue(wait_dead(int(res.stdout.split()[0])), "background child outlived its tool")

    def test_ctrl_c_during_exec(self):
        c = ctx()

        def interrupt(*_):
            raise KeyboardInterrupt
        old = signal.signal(signal.SIGALRM, interrupt)
        pidfile = os.path.join(c.work_dir, "pid")
        try:
            signal.setitimer(signal.ITIMER_REAL, 0.5)
            with self.assertRaises(KeyboardInterrupt):
                c.exec(["sh", "-c", f"echo $$ > {pidfile}; sleep 30"], timeout=30)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old)
        with open(pidfile) as f:
            self.assertTrue(wait_dead(int(f.read())), "tool kept running after Ctrl+C")
        self.assertEqual(cleanup._procs, [])


class Cleanup(unittest.TestCase):
    def test_registered_paths_removed(self):
        d = cleanup.make_dir(prefix="hwbench-test-")
        self.assertTrue(os.path.isdir(d))
        self.assertEqual(oct(os.stat(d).st_mode & 0o777), "0o700")
        cleanup.cleanup(verbose=False)
        self.assertFalse(os.path.exists(d))


if __name__ == "__main__":
    unittest.main()


class Activity(unittest.TestCase):
    """The live status line names a phase's current sub-test (the latency test was invisible: 2026-12-02)."""

    def test_activity_is_shown_and_reset_per_phase(self):
        c = ctx()
        with c.phase("net_local", "net", "Local network") as ph:
            ph.extra["no_results_expected"] = True
            c.doing("latency emulation, TCP at 20 ms RTT (15 s)")
            self.assertEqual(c.activity, "latency emulation, TCP at 20 ms RTT (15 s)")
        self.assertIsNone(c.activity)
