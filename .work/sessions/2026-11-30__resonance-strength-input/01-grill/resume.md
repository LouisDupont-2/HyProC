# Session: resonance strength input

**Date:** 2026-11-30T16:14:14.134Z
**Status:** Grill phase complete

## Problem Statement

Allow resonances specified by resonance strength to be used in simulations that currently require a peak cross section.

## Context & Constraints

- **Current behavior:** The reaction dialog accepts peak cross section, resonance energy and width; simulations use the peak cross section.
- **Pain point:** Some resonances are reported by resonance strength instead of peak cross section.
- **Dependencies:** Preserve existing settings and version-1 simulation files; GUI and CLI share the calculation.
- **Tech stack:** Python, Tkinter, periodictable and the shared simulation workflow.

## Success Metrics

- The reaction dialog offers peak cross section in barn or resonance strength in eV, with only the selected input editable.
- In strength mode the calculated peak cross section is displayed and used in simulations.
- The selected mode and input persist; existing files retain their peak-cross-section behavior.
- The conversion uses centre-of-mass resonance energy and width, with the de Broglie wavelength calculated from centre-of-mass energy.

## Architecture & Approach

Keep the existing energy and width inputs in the laboratory frame. Convert them using the projectile and profiled isotope masses, then calculate peak cross section from the supplied formula: sigma_R = 4 pi reduced-lambda squared times omega-gamma divided by Gamma, with Gamma and omega-gamma in the same energy units. Convert the cross section to barn. The shared simulation resolves the selected input for both GUI and CLI. The dialog displays the derived peak in strength mode.

## Assumptions & Trade-offs

The selected mode and its input are persisted. Existing inputs without a mode represent peak cross section. The locked peak field in strength mode is derived from the current reaction and resonance parameters.

## Open Questions

None identified.

## Notes

The supplied image specifies centre-of-mass frame for Gamma and wavelength, and resonance strength in the centre-of-mass frame.
