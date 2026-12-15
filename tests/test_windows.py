"""Native Windows smoke tests and portable workload/report regression tests."""

import ctypes
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import hwbench
from suite import lock, windows


class WindowsWorkloads(unittest.TestCase):
    def run_smoke(self, interrupted=False):
        with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
            root = Path(folder)
            output = root / "results"
            stack.enter_context(redirect_stdout(StringIO()))
            stderr = stack.enter_context(redirect_stderr(StringIO()))
            stack.enter_context(patch.dict(os.environ, {}))
            stack.enter_context(patch.object(tempfile, "tempdir", str(root)))
            if sys.platform != "win32":
                stack.enter_context(patch.object(sys, "platform", "win32"))
                stack.enter_context(patch.object(lock, "acquire", return_value=(True, None)))
                stack.enter_context(patch.object(windows, "memory_status", return_value=(2**30, 2**30)))
                stack.enter_context(patch.object(windows, "_cpu_model", return_value="Test CPU"))
                stack.enter_context(patch.object(windows.WindowsSampler, "_discover", lambda _: None))
            build_plan = windows.build_plan

            def short_plan(args, specs):
                plan = build_plan(args, specs)
                plan["cpu"].update(short_secs=0.05, sustained_secs=0.05, workers=2)
                plan["mem"]["buffer_bytes"] = 16 * windows.MIB
                return plan

            stack.enter_context(patch.object(windows, "build_plan", short_plan))
            stack.enter_context(patch.object(hwbench, "idle_phase"))
            if interrupted:
                stack.enter_context(patch.object(windows.os, "fsync", side_effect=KeyboardInterrupt))
            args = ["--quick", "--no-open", "--disk-path", str(root), "--disk-size", "1M",
                    "--results-dir", str(output), "--interval", "0.25"]
            self.assertEqual(hwbench.main(args), 130 if interrupted else 0, stderr.getvalue())
            self.assertNotIn("Traceback", stderr.getvalue())
            self.assertFalse(list(root.glob(".hwbench-fio-*")))
            report_path, = output.glob("*/report.json")
            run_dir = report_path.parent
            for name in ("report.md", "report.html", "samples.csv"):
                self.assertTrue((run_dir / name).read_text(encoding="utf-8"))
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["meta"]["os"], "windows")
            self.assertIn("assessment unavailable", report["verdict"])
            phases = {p["name"]: p for p in report["phases"]}
            for name in ("cpu_single", "cpu_multi", "mem"):
                self.assertEqual(phases[name]["status"], "ok")
                self.assertGreater(phases[name]["results"][0]["value"], 0)
            if interrupted:
                self.assertEqual(report["meta"]["status"], "interrupted")
                self.assertEqual(phases["disk_seqwrite"]["status"], "interrupted")
            else:
                self.assertEqual(report["meta"]["status"], "complete")
                self.assertEqual(phases["disk_seqwrite"]["status"], "ok")
                self.assertEqual(phases["cpu_sustained"]["status"], "ok")
                for name in ("gpu_graphics", "net_local"):
                    self.assertEqual(phases[name]["status"], "unsupported")
                self.assertEqual(hwbench.main(["--reanalyse", str(run_dir), "--no-open"]), 0)
                rebuilt = json.loads(report_path.read_text(encoding="utf-8"))
                self.assertEqual(rebuilt["phases"], report["phases"])
            if hasattr(ctypes, "WinDLL"):
                self.assertIn("cpu_load", report["columns"])

    def test_windows_reports_and_reanalysis(self):
        self.run_smoke()

    def test_interrupt_writes_partial_report_and_removes_scratch(self):
        self.run_smoke(interrupted=True)

    @unittest.skipUnless(sys.platform == "win32", "Windows kernel lock")
    def test_windows_lock_blocks_another_process(self):
        self.assertEqual(lock.acquire(), (True, None))
        try:
            result = subprocess.run(
                [sys.executable, "-B", "-c", "from suite import lock; print(lock.acquire())"],
                cwd=Path(hwbench.__file__).parent, capture_output=True, text=True, timeout=15,
                check=True,
            )
            self.assertEqual(result.stdout.strip(), "(False, None)")
        finally:
            lock.release()
        self.assertEqual(lock.acquire(), (True, None))
        lock.release()
