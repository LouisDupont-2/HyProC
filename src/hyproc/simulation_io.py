"""Read and write the desktop application's version 1 simulation format."""

import copy
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import periodictable
from scipy import constants

from .class_models import Layer, Target


def validate_temperature(value: object, label: str) -> float:
    try:
        if isinstance(value, bool):
            raise ValueError
        temperature = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{label} temperature must be a finite number at or above -273.15 °C.") from exc
    if not np.isfinite(temperature) or temperature < -273.15:
        raise ValueError(f"{label} temperature must be a finite number at or above -273.15 °C.")
    return temperature


def load_simulation(path: str | Path) -> dict:
    with Path(path).open(encoding="utf-8") as source:
        data = json.load(source)
    if not isinstance(data, dict):
        raise ValueError("The simulation file must contain a JSON object.")
    if data.get("format") != "HyProC simulation" or data.get("version") != 1:
        raise ValueError("This file is not a supported HyProC simulation.")
    return data


def save_simulation(path: str | Path, simulation: dict) -> None:
    path = Path(path)
    temporary_path = None
    try:
        with NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as destination:
            temporary_path = Path(destination.name)
            json.dump(simulation, destination, indent=4, allow_nan=False)
        temporary_path.replace(path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def make_target(data: dict) -> Target:
    layers = data["layers"]
    if not isinstance(layers, list) or not layers:
        raise ValueError("A target or standard must contain a nonempty layer list.")
    target = Target()
    target.update(copy.deepcopy(data))
    target["layers"] = [Layer(layer) for layer in target["layers"]]
    return target


def peak_from_strength(energy: float, width: float, strength: float, projectile_mass: float, target_mass: float) -> float:
    """Return the peak in barns from lab-frame keV and CM strength in eV."""
    frame_factor = target_mass / (projectile_mass + target_mass)
    reduced_mass = projectile_mass * target_mass / (projectile_mass + target_mass) * constants.atomic_mass
    energy_cm_j = energy * frame_factor * 1000 * constants.electron_volt
    width_cm_ev = width * frame_factor * 1000
    reduced_wavelength_squared = constants.hbar**2 / (2 * reduced_mass * energy_cm_j)
    return 4 * np.pi * reduced_wavelength_squared * strength / width_cm_ev / 1e-28


def strength_from_peak(energy: float, width: float, peak: float, projectile_mass: float, target_mass: float) -> float:
    """Return the CM resonance strength in eV for a peak in barns."""
    return peak / peak_from_strength(energy, width, 1.0, projectile_mass, target_mass)


def validate_physics(
    reaction: object,
    resonance: object,
)->tuple[dict[str, str], dict]:
    if not isinstance(reaction, dict) or not isinstance(resonance, dict):
        raise ValueError("Saved reaction and resonance settings must be JSON objects.")

    reaction_values: dict[str, str] = {}
    for key in ("Z1", "A1", "Z2", "A2"):
        value = reaction.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise ValueError(f"Saved reaction value {key} must be an integer.")
        try:
            int_value = int(value)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"Saved reaction value {key} must be an integer.") from exc
        if str(int_value) != str(value).strip():
            raise ValueError(f"Saved reaction value {key} must be an integer.")
        reaction_values[key] = str(int_value)

    for z_key, a_key in (("Z1", "A1"), ("Z2", "A2")):
        z_value = int(reaction_values[z_key])
        a_value = int(reaction_values[a_key])
        if not 1 <= z_value <= 118 or a_value <= 0:
            raise ValueError(f"Saved {z_key} must be between 1 and 118 and {a_key} must be positive.")
        isotope_mass = periodictable.elements[z_value][a_value].mass
        if isotope_mass is None or not np.isfinite(float(isotope_mass)):
            raise ValueError(f"No isotope mass is available for {z_key}={z_value}, {a_key}={a_value}.")

    mode = resonance.get("input_mode", "peak")
    if mode not in ("peak", "strength"):
        raise ValueError("Resonance input mode must be peak or strength.")
    resonance_values = {"input_mode": mode}
    for key in ("E_R", "Gamma", "Sigma" if mode == "peak" else "strength"):
        try:
            value = float(resonance[key])
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"Saved resonance value {key} must be numeric.") from exc
        if not np.isfinite(value) or value <= 0:
            raise ValueError(f"Saved resonance value {key} must be finite and greater than zero.")
        resonance_values[key] = value
    if mode == "strength":
        m1 = periodictable.elements[int(reaction_values["Z1"])][int(reaction_values["A1"])].mass
        m2 = periodictable.elements[int(reaction_values["Z2"])][int(reaction_values["A2"])].mass
        try:
            sigma = peak_from_strength(resonance_values["E_R"], resonance_values["Gamma"], resonance_values["strength"], m1, m2)
        except (ArithmeticError, OverflowError) as exc:
            raise ValueError("Resonance strength produces an invalid peak cross section.") from exc
        if not np.isfinite(sigma) or sigma <= 0:
            raise ValueError("Resonance strength produces an invalid peak cross section.")
        resonance_values["Sigma"] = float(sigma)
    try:
        baseline = float(resonance.get("Off-resonance", 0.0))
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Saved resonance value Off-resonance must be numeric.") from exc
    if not np.isfinite(baseline) or baseline < 0:
        raise ValueError("Saved resonance value Off-resonance must be finite and nonnegative.")
    resonance_values["Off-resonance"] = baseline
    return reaction_values, resonance_values

