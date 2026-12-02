"""Command-line parsing and the start-up write estimate shown in the drive consent question."""

import contextlib
import io
import unittest

import helpers  # noqa: F401

import hwbench as H


def parse(*argv):
    with contextlib.redirect_stderr(io.StringIO()):
        return H.parse_args(list(argv))


class Args(unittest.TestCase):
    def test_only_and_skip(self):
        self.assertEqual(parse("--only", "cpu,mem", "--skip", "mem").components, {"cpu"})

    def test_misspelled_skip_is_an_error(self):
        with self.assertRaises(SystemExit):
            parse("--skip", "nett")

    def test_misspelled_only_is_an_error(self):
        with self.assertRaises(SystemExit):
            parse("--only", "cpuu")

    def test_iperf_implies_net_unless_skipped(self):
        self.assertIn("net", parse("--only", "cpu", "--iperf", "192.0.2.1").components)
        self.assertNotIn("net", parse("--skip", "net", "--iperf", "192.0.2.1").components)

    def test_contradictions(self):
        for a in (["--allow-disruptive", "--no-disruptive"], ["--slc-test", "--no-slc-test"],
                  ["--allow-drive", "sdb", "--no-extra-drives"], ["--repeat", "9"], ["--interval", "0.1"]):
            with self.subTest(a=a), self.assertRaises(SystemExit):
                parse(*a)


class WriteEstimate(unittest.TestCase):
    def test_quick_loops_the_small_file(self):
        t = {"path": "/"}
        dp = {"file_size": "1G", "seqwrite_io_size": "8G", "randwrite_io_size": "1G"}
        self.assertEqual(H._drive_write_bytes(dp, t), 9 * 2 ** 30)

    def test_full_one_pass(self):
        dp = {"file_size": "1G", "seqwrite_io_size": "1G", "randwrite_io_size": "4G"}
        self.assertEqual(H._drive_write_bytes(dp, {"path": "/"}), 5 * 2 ** 30)


if __name__ == "__main__":
    unittest.main()


class SudoWhy(unittest.TestCase):
    """setup_sudo says why sudo is off, so a skipped root test can say so (runs 2026-12-02_063938 / _064314)."""

    def _setup(self, cached=False, tty=True, answer="y", password_ok=True, no_sudo=False):
        from types import SimpleNamespace
        from unittest import mock
        tools = [SimpleNamespace(key="dmidecode", needs_root=True, available=True)]
        with mock.patch.object(H, "run", return_value=SimpleNamespace(ok=cached)), \
                mock.patch.object(H, "is_tty", return_value=tty), \
                mock.patch.object(H, "ask", return_value=answer), \
                mock.patch.object(H.subprocess, "call", return_value=0 if password_ok else 1), \
                mock.patch.object(H.threading, "Thread"):
            return H.setup_sudo(SimpleNamespace(no_sudo=no_sudo), tools, ["Latency emulation"])

    def test_reasons(self):
        self.assertEqual(self._setup(cached=True), (True, "already authorised"))
        self.assertEqual(self._setup(), (True, "password entered"))
        self.assertEqual(self._setup(answer="n"), (False, "you answered no to sudo"))
        self.assertFalse(self._setup(password_ok=False)[0])
        self.assertIn("password", self._setup(password_ok=False)[1])
        self.assertEqual(self._setup(tty=False), (False, "no terminal to ask for the password"))
        self.assertEqual(self._setup(no_sudo=True), (False, "--no-sudo"))
