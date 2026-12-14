import unittest
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from scipy.constants import elementary_charge

from hyproc.simulation import charge_state, counts_per_microcoulomb_factor, simulate
from hyproc.cli import main


class ChargeNormalizationTest(unittest.TestCase):
    def setUp(self):
        layer = {"areal_density": 10, "stopping": 0.1, "elements": [{"Z": 1, "percent_at": 100}]}
        self.doc = {
            "reaction": {"Z1": "1", "A1": "1", "Z2": "1", "A2": "1"},
            "resonance": {"E_R": 100, "Gamma": 1, "Sigma": 2},
            "target": {"layers": [layer]}, "standard": {"layers": [layer]},
            "options": {"offset": 0, "beam_width": 1, "straggling_model": "None", "doppler": False,
                        "standard_yield": 10, "manual_k_factor": "", "standard_charge_state": "3", "target_charge_state": "3"},
            "simulated_curve": {"energy": [100]}, "experimental_curve": {"energy": []},
        }

    def run_simulation(self, integrals=(2, 4)):
        x = np.array([0., 1., 2.])
        with patch("hyproc.simulation.calc_stopping.calc_stopping_cross_section", return_value=0.1), \
             patch("hyproc.simulation.calc_stopping.assign_stopping", side_effect=lambda t, *a, **k: t), \
             patch("hyproc.simulation.calc_curve.compute_yield", side_effect=integrals), \
             patch("hyproc.simulation.calc_broadening.broadening", return_value=(0, x, x, [], 0)):
            return simulate(self.doc)

    def test_conversion_and_matching_charge(self):
        self.assertAlmostEqual(counts_per_microcoulomb_factor(3), 1e-17 / (3 * elementary_charge))
        result = self.run_simulation()
        self.assertAlmostEqual(result.yield_values[0], 20)
        self.assertAlmostEqual(result.normalization_factor, 10 / (2 * counts_per_microcoulomb_factor(3)))

    def test_different_charge_and_manual_k(self):
        self.doc["options"]["target_charge_state"] = "2"
        self.assertAlmostEqual(self.run_simulation().yield_values[0], 30)
        self.doc["options"]["manual_k_factor"] = "0.5"
        self.doc["options"]["standard_charge_state"] = ""
        result = self.run_simulation((4,))
        self.assertAlmostEqual(result.yield_values[0], 0.5 * 4 * counts_per_microcoulomb_factor(2))

    def test_validation(self):
        for value in ("", "0", "-1", "1.5", True, "nan"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                charge_state(value, "Target")
        for value in ("0", "1.1", "nan"):
            self.doc["options"]["manual_k_factor"] = value
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "Manual K"):
                self.run_simulation(())
        self.doc["options"]["manual_k_factor"] = ""
        self.doc["options"]["standard_yield"] = 10000
        with self.assertRaisesRegex(ValueError, "standard-derived K"):
            self.run_simulation((2,))

    def test_cli_retains_curve_extensions_and_charge_states(self):
        self.doc.update(format="HyProC simulation", version=1)
        self.doc["simulated_curve"]["extension"] = "keep"
        with tempfile.TemporaryDirectory() as directory:
            source, output = Path(directory) / "input.json", Path(directory) / "output.json"
            source.write_text(json.dumps(self.doc), encoding="utf-8")
            with patch("hyproc.simulation.simulate", return_value=SimpleNamespace(energy=[1], yield_values=[2])):
                self.assertEqual(main(["simulate", str(source), "--output", str(output)]), 0)
            saved = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(saved["simulated_curve"], {"energy": [1], "yield": [2], "extension": "keep"})
            self.assertEqual(saved["options"]["target_charge_state"], "3")


if __name__ == "__main__":
    unittest.main()
