"""A run analysed live and the same run re-analysed later give identical results."""

import copy
import os
import unittest
from unittest import mock

from helpers import copy_run, load_json

from suite import reanalyse as RE
from suite.analysis import analyse_run

FIELDS = ("findings", "verdict", "comparison", "history", "sensor_stats", "crosschecks", "coverage")


class LiveVsReanalysis(unittest.TestCase):
    def check(self, version: str, extra_runs=()):
        parent = os.path.dirname(copy_run(version))
        for v in extra_runs:                    # earlier runs, so comparison and history aren't empty
            copy_run(v, parent)
        run_dir = sorted(os.path.join(parent, x) for x in os.listdir(parent))[-1]
        data = load_json(os.path.join(run_dir, "report.json"))
        samples = RE.load_samples(os.path.join(run_dir, "samples.csv"))
        with mock.patch("suite.hw.storage_stack", return_value={"fs": "ext4", "layers": ["ext4"]}):
            live = analyse_run(copy.deepcopy(data), samples, parent, run_dir, older_only=False)
            again = RE.reanalyse_data(copy.deepcopy(data), samples, run_dir)
        for k in FIELDS:
            self.assertEqual(live[k], again[k], f"{version}: {k} differs")
        return live

    def test_current_version(self):
        self.check("v0.7.0")

    def test_with_history(self):
        live = self.check("v0.7.0", extra_runs=("v0.3.0", "v0.4.0", "v0.5.0"))
        self.assertIsNotNone(live["previous_run"])


if __name__ == "__main__":
    unittest.main()
