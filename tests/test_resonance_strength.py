import copy
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import numpy as np

from hyproc.simulation import simulate
from hyproc.dialog_reaction import ReactionDialog
from hyproc.simulation_io import validate_physics


REACTION = {"Z1": 1, "A1": 1, "Z2": 7, "A2": 15}
STRENGTH = {"E_R": 429, "Gamma": 0.12, "input_mode": "strength", "strength": 1}


class ResonanceStrengthTests(unittest.TestCase):
    def test_dialog_calculates_both_directions(self):
        class Entry:
            def __init__(self, value):
                self.value = str(value)
                self.state = "normal"

            def get(self):
                return self.value

            def configure(self, *, state):
                self.state = state

            def delete(self, *args):
                self.value = ""

            def insert(self, index, value):
                self.value = value

        entries = {key: Entry(value) for key, value in {
            **REACTION, "E_R": 429, "Gamma": 0.12, "Sigma": 0.0615278349,
            "strength": "", "Off-resonance": 0,
        }.items()}
        mode = SimpleNamespace(value="peak")
        mode.get = lambda: mode.value
        dialog = SimpleNamespace(entries=entries, input_mode=mode)
        ReactionDialog._update_derived(dialog)
        self.assertAlmostEqual(float(entries["strength"].get()), 1.0, places=5)
        self.assertEqual(entries["strength"].state, "disabled")
        entries["Gamma"].value = "0.24"
        ReactionDialog._update_derived(dialog)
        self.assertAlmostEqual(float(entries["strength"].get()), 2.0, places=5)
        mode.value = "strength"
        entries["strength"].value = "1"
        ReactionDialog._update_derived(dialog)
        self.assertAlmostEqual(float(entries["Sigma"].get()), 0.0307639, places=6)
        self.assertEqual(entries["Sigma"].state, "disabled")

    def test_conversion_and_recalculation(self):
        # 1H + 15N: E_cm ~= 401.98 keV, Gamma_cm ~= 112.44 eV;
        # 4*pi*hbar^2/(2*mu*E_cm) * (1 eV/Gamma_cm) ~= 0.06153 b.
        reaction, result = validate_physics(REACTION, {**STRENGTH, "Sigma": 999})
        self.assertAlmostEqual(result["Sigma"], 0.06153, places=5)
        _, changed = validate_physics(reaction, {**result, "strength": 2})
        self.assertAlmostEqual(changed["Sigma"], 2 * result["Sigma"])
        self.assertEqual(changed["input_mode"], "strength")

    def test_legacy_peak_and_invalid_strength(self):
        old = {"E_R": 429, "Gamma": 0.12, "Sigma": 1.65}
        before = copy.deepcopy(old)
        _, result = validate_physics(REACTION, old)
        self.assertEqual(result["Sigma"], 1.65)
        self.assertEqual(result["input_mode"], "peak")
        self.assertEqual(old, before)
        for value in (0, -1, float("nan"), float("inf"), "bad"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_physics(REACTION, {**STRENGTH, "strength": value})

    def test_simulation_uses_strength_instead_of_saved_peak(self):
        target = {"layers": [{"areal_density": 10, "stopping": 0.1,
                               "elements": [{"Z": 7, "percent_at": 100}]}]}
        simulation = {
            "reaction": REACTION, "resonance": {**STRENGTH, "Sigma": 999},
            "target": target, "standard": target,
            "options": {"offset": 0, "beam_width": 1, "stopping_model": "SCS-25-Solid",
                        "straggling_model": "None", "doppler": False, "manual_k_factor": "1", "target_charge_state": "3"},
            "simulated_curve": {"energy": [429]}, "experimental_curve": {"energy": []},
        }
        x, y = np.array([0., 1., 2.]), np.zeros(3)
        with patch("hyproc.simulation.calc_stopping.assign_stopping", side_effect=lambda t, *a, **k: t), \
             patch("hyproc.simulation.calc_broadening.broadening", return_value=(0, x, y, [], 0)) as broadening:
            simulate(simulation)
        self.assertAlmostEqual(broadening.call_args.kwargs["sigma_R"], 0.06153, places=5)


if __name__ == "__main__":
    unittest.main()
