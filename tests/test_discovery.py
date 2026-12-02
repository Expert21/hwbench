"""Hardware discovery helpers on fake sysfs trees and dmidecode-style data."""

import os
import tempfile
import unittest

import helpers  # noqa: F401

from suite import hw, specs


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


class Pcie(unittest.TestCase):
    def test_walks_up_same_vendor_switch(self):
        # an AMD dGPU behind its on-package switch: the real slot link is on the upstream port
        root = tempfile.mkdtemp()
        up = os.path.join(root, "0000:01:00.0")
        mid = os.path.join(up, "0000:02:00.0")
        gpu = os.path.join(mid, "0000:03:00.0")
        for p, speed, width in ((up, "16.0 GT/s PCIe", 16), (mid, "2.5 GT/s PCIe", 1), (gpu, "2.5 GT/s PCIe", 1)):
            write(os.path.join(p, "vendor"), "0x1002")
            write(os.path.join(p, "current_link_speed"), speed)
            write(os.path.join(p, "max_link_speed"), "16.0 GT/s PCIe")
            write(os.path.join(p, "current_link_width"), str(width))
            write(os.path.join(p, "max_link_width"), "16")
        link = hw.pcie_link(gpu, "0x1002")
        self.assertEqual((link["cur_gts"], link["cur_width"], link["port"]), (16.0, 16, "0000:01:00.0"))

    def test_missing_files(self):
        link = hw.pcie_link(tempfile.mkdtemp())
        self.assertIsNone(link["cur_gts"])
        self.assertIsNone(link["cur_width"])


class MemoryChannels(unittest.TestCase):
    def stick(self, locator, bank, speed="6000 MT/s", conf="4800 MT/s", part="F5-6000J3038F16G"):
        return {"Locator": locator, "Bank Locator": bank, "Speed": speed, "Configured Memory Speed": conf,
                "Part Number": part, "Type": "DDR5"}

    def test_two_channels(self):
        s = [self.stick("DIMM 1", "P0 CHANNEL A"), self.stick("DIMM 1", "P0 CHANNEL B")]
        self.assertEqual(specs.memory_channels(s), 2)

    def test_two_sticks_one_channel(self):
        s = [self.stick("DIMMA1", ""), self.stick("DIMMA2", "")]
        self.assertEqual(specs.memory_channels(s), 1)

    def test_server_board(self):          # Threadripper / Xeon: not hard-coded to 2 any more
        s = [self.stick(f"DIMM_{c}1", "") for c in "ABCDEFGH"]
        self.assertEqual(specs.memory_channels(s), 8)

    def test_intel_two_controllers(self):   # one channel A on each memory controller = 2 channels
        s = [self.stick("Controller0-ChannelA-DIMM0", "BANK 0"), self.stick("Controller1-ChannelA-DIMM0", "BANK 0")]
        self.assertEqual(specs.memory_channels(s), 2)

    def test_intel_one_controller_two_channels(self):
        s = [self.stick("ChannelA-DIMM0", "BANK 0"), self.stick("ChannelB-DIMM0", "BANK 2")]
        self.assertEqual(specs.memory_channels(s), 2)

    def test_unreadable_names(self):
        self.assertIsNone(specs.memory_channels([self.stick("", "")]))

    def test_bandwidth_and_rated_speed(self):
        bw = specs.theoretical_bandwidth([self.stick("DIMM 1", "P0 CHANNEL A"), self.stick("DIMM 1", "P0 CHANNEL B")])
        self.assertEqual(bw["theoretical_gbs"], 76.8)          # 4800 MT/s x 8 bytes x 2 channels
        self.assertEqual(bw["rated_mts"], 6000.0)
        self.assertEqual(bw["channels_source"], "DIMM slot names")


if __name__ == "__main__":
    unittest.main()
