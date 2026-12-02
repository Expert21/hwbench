"""Consent decisions: flags per risk class, and "no terminal" always declines unless agreed in advance."""

import unittest
from types import SimpleNamespace
from unittest import mock

import helpers  # noqa: F401

from suite import consent as C


def args(**kw):
    base = dict(allow_disruptive=False, no_disruptive=False, allow_drive=[], no_extra_drives=False,
                slc_test=False, no_slc_test=False)
    base.update(kw)
    return SimpleNamespace(**base)


OFFERS = [C.Offer("nic", "NIC self-test", "disruptive", "x"),
          C.Offer("drive:sdb", "test files on sdb", "extra_drive", "x", match=("sdb", "/mnt/games")),
          C.Offer("slc:sdb", "SLC cache test on sdb", "high_wear", "x")]


class Flags(unittest.TestCase):
    def test_no_flags_no_terminal_declines_everything(self):
        with mock.patch.object(C, "is_tty", return_value=False):
            out = C.decide(OFFERS, args())
        self.assertFalse(any(v["granted"] for v in out.values()))
        self.assertIn("--allow-drive", out["drive:sdb"]["why"])

    def test_flags_agree(self):
        with mock.patch.object(C, "is_tty", return_value=False):
            out = C.decide(OFFERS, args(allow_disruptive=True, allow_drive=["/mnt/games"], slc_test=True))
        self.assertTrue(all(v["granted"] for v in out.values()))

    def test_allow_drive_by_name(self):
        self.assertEqual(C._flag_decision(OFFERS[1], args(allow_drive=["sdb"]))[0], True)
        self.assertIsNone(C._flag_decision(OFFERS[1], args(allow_drive=["sdc"])))

    def test_no_flags_win(self):
        self.assertEqual(C._flag_decision(OFFERS[0], args(no_disruptive=True, allow_disruptive=True))[0], False)
        self.assertEqual(C._flag_decision(OFFERS[2], args(no_slc_test=True, slc_test=True))[0], False)

    def test_interactive_default_is_no(self):
        with mock.patch.object(C, "is_tty", return_value=True), mock.patch.object(C, "ask", return_value="n"), \
                mock.patch("builtins.print"):
            out = C.decide(OFFERS, args())
        self.assertFalse(any(v["granted"] for v in out.values()))

    def test_slc_cap(self):
        self.assertEqual(C.slc_cap(10 ** 15), C.SLC_CAP_BYTES)
        self.assertEqual(C.slc_cap(100 * C.GB), 25 * C.GB)


if __name__ == "__main__":
    unittest.main()
