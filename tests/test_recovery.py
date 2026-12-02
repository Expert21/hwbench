"""Leftovers of killed runs (suite/recovery.py) and the one-run-at-a-time lock (suite/lock.py)."""

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from helpers import ROOT, copy_run, load_json

from suite import cleanup, lock, recovery as R
from suite.report.json_out import write_json


def _proc(root, pid, cmd, env=None):
    d = os.path.join(root, str(pid))
    os.makedirs(d)
    with open(os.path.join(d, "cmdline"), "wb") as f:
        f.write(b"\0".join(c.encode() for c in cmd) + b"\0")
    with open(os.path.join(d, "environ"), "wb") as f:
        f.write(b"\0".join(f"{k}={v}".encode() for k, v in (env or {}).items()) + b"\0")


class Scan(unittest.TestCase):
    def test_running_report_is_found(self):
        run_dir = copy_run("v0.7.0")
        data = load_json(os.path.join(run_dir, "report.json"))
        data["meta"]["status"] = "running"
        write_json(os.path.join(run_dir, "report.json"), data)
        found = R.scan(os.path.dirname(run_dir), [], proc=tempfile.mkdtemp(), netem=False)
        self.assertEqual([r["dir"] for r in found["runs"]], [run_dir])

    def test_complete_runs_are_not_leftovers(self):
        run_dir = copy_run("v0.7.0")
        self.assertTrue(R.empty(R.scan(os.path.dirname(run_dir), [], proc=tempfile.mkdtemp(), netem=False)))

    def test_scratch_needs_the_owner_marker(self):
        root = tempfile.mkdtemp()
        ours = os.path.join(root, ".hwbench-fio-abc")
        os.makedirs(ours)
        with open(os.path.join(ours, cleanup.OWNER), "w") as f:
            f.write("2026-01-01_000000\n")
        with open(os.path.join(ours, "fio-testfile"), "wb") as f:
            f.write(b"x" * 4096)
        os.makedirs(os.path.join(root, "hwbench-notours"))          # no marker: never touched
        os.symlink(ours, os.path.join(root, "hwbench-link"))          # links: never followed
        found = R._scratch([root])
        self.assertEqual([(d["path"], d["run"]) for d in found], [(os.path.realpath(ours), "2026-01-01_000000")])
        self.assertGreaterEqual(found[0]["bytes"], 4096)

    def test_make_dir_writes_the_marker(self):
        with mock.patch.dict(os.environ, {R.ENV: "2026-02-02_020202"}):
            d = cleanup.make_dir(prefix="hwbench-", parent=tempfile.mkdtemp())
        try:
            self.assertEqual(R._scratch([os.path.dirname(d)])[0]["run"], "2026-02-02_020202")
        finally:
            cleanup.cleanup(verbose=False)

    def test_processes_by_env_tag(self):
        proc = tempfile.mkdtemp()
        _proc(proc, 4242, ["stress-ng", "--cpu", "8"], {R.ENV: "2026-01-01_000000", "HOME": "/x"})
        _proc(proc, 4243, ["bash"], {"HOME": "/x"})
        _proc(proc, os.getpid(), ["python3"], {R.ENV: "now"})        # ourselves: never
        found = R._procs(proc, os.getpid())
        self.assertEqual([(p["pid"], p["owner"], p["run"]) for p in found], [(4242, "you", "2026-01-01_000000")])

    def test_processes_of_a_finished_run_are_not_leftovers(self):
        # the browser opened on the report outlives its run (2026-12-01_235234): never a leftover
        run_dir = copy_run("v0.7.0")
        tag = os.path.basename(run_dir)
        proc = tempfile.mkdtemp()
        _proc(proc, 4242, ["firefox", "report.html"], {R.ENV: tag})
        _proc(proc, 4243, ["fio", "x.fio"], {R.ENV: "1999-01-01_000000"})   # no report: a dead run's
        found = R.scan(os.path.dirname(run_dir), [], proc=proc, netem=False)
        self.assertEqual([p["pid"] for p in found["procs"]], [4243])
        data = load_json(os.path.join(run_dir, "report.json"))
        data["meta"]["status"] = "running"                                 # died mid-run: still ours
        write_json(os.path.join(run_dir, "report.json"), data)
        found = R.scan(os.path.dirname(run_dir), [], proc=proc, netem=False)
        self.assertEqual(sorted(p["pid"] for p in found["procs"]), [4242, 4243])

    def test_netem_only_with_our_handle(self):
        ours = f"qdisc netem {R.NETEM_HANDLE} root refcnt 2 limit 100000 delay 10ms"
        self.assertEqual(R.parse_netem("qdisc noqueue 0: root refcnt 2\n"), None)
        self.assertEqual(R.parse_netem("qdisc netem 8001: root refcnt 2 limit 1000 delay 50ms\n"), None)
        self.assertEqual(R.parse_netem(ours + "\n"), ours)
        self.assertEqual(R.parse_netem(""), None)


class Fix(unittest.TestCase):
    def setUp(self):   # fix() and reanalyse() report what they do on the console
        self._quiet = contextlib.ExitStack()
        self._quiet.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self._quiet.enter_context(contextlib.redirect_stderr(io.StringIO()))
        self.addCleanup(self._quiet.close)

    def test_killed_run_is_marked_and_reanalysed(self):
        run_dir = copy_run("v0.7.0")
        path = os.path.join(run_dir, "report.json")
        data = load_json(path)
        data["meta"]["status"] = "running"
        data["phases"][-1]["status"] = "running"
        data["phases"].append({"name": "gpu_graphics", "component": "gpu", "title": "GPU", "status": "pending",
                               "t_start": None, "t_end": None, "results": [], "notes": [], "extra": {}})
        write_json(path, data)
        scan = R.scan(os.path.dirname(run_dir), [], proc=tempfile.mkdtemp(), netem=False)
        with mock.patch("suite.hw.storage_stack", return_value={"fs": "ext4", "layers": ["ext4"]}):
            done = R.fix(scan, sudo=False, remove_netem=False)
        self.assertEqual(len(done), 1)
        after = load_json(path)
        self.assertEqual(after["meta"]["status"], "killed")
        self.assertNotIn("pending", [p["status"] for p in after["phases"]])
        self.assertEqual(after["phases"][-1]["status"], "interrupted")
        self.assertIn("incomplete run: killed", after["verdict"])
        self.assertTrue(os.path.exists(os.path.join(run_dir, "report.md")))

    def test_scratch_is_removed(self):
        root = tempfile.mkdtemp()
        d = os.path.join(root, "hwbench-x")
        os.makedirs(d)
        open(os.path.join(d, cleanup.OWNER), "w").close()
        R.fix({"runs": [], "scratch": R._scratch([root]), "procs": [], "netem": None}, sudo=False, remove_netem=False)
        self.assertFalse(os.path.exists(d))

    def test_leftover_process_is_stopped(self):
        p = subprocess.Popen(["sleep", "60"], env={**os.environ, R.ENV: "2026-01-01_000000"},
                             start_new_session=True)
        try:
            found = [x for x in R._procs("/proc", os.getpid()) if x["pid"] == p.pid]
            self.assertEqual(len(found), 1)
            R.fix({"runs": [], "scratch": [], "procs": found, "netem": None}, sudo=False, remove_netem=False)
            self.assertIsNotNone(p.wait(timeout=10))
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()

    def test_netem_never_touched_without_consent(self):
        with mock.patch.object(R, "run") as run:
            R.fix({"runs": [], "scratch": [], "procs": [], "netem": "qdisc netem 8b7e: root"}, sudo=True,
                  remove_netem=False)
        run.assert_not_called()


class Lock(unittest.TestCase):
    def setUp(self):
        if lock.holder_pid() not in (None, os.getpid()):
            self.skipTest("a real hwbench run holds the lock right now")

    def tearDown(self):
        lock.release()

    def test_second_run_is_refused_with_the_holders_pid(self):
        ok, _ = lock.acquire()
        self.assertTrue(ok)
        code = ("import sys; sys.path.insert(0, %r); from suite import lock; "
                "ok, pid = lock.acquire(); print(ok, pid)" % ROOT)
        out = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=30).stdout
        self.assertEqual(out.split(), ["False", str(os.getpid())])

    def test_released_lock_is_free(self):
        lock.acquire()
        lock.release()
        self.assertIsNone(lock.holder_pid())


if __name__ == "__main__":
    unittest.main()
