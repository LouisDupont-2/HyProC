# Session: physical-k-charge-state

**Date:** 2026-12-14T14:32:57.995Z
**Status:** Grill phase complete

## Problem Statement

HyProC's K factor absorbs missing unit conversions and does not represent the physical dimensionless detection probability. The standard and target can have different projectile charge states.

## Context & Constraints

- **Current behavior:** Experimental and displayed yields are already in counts/µC. An unconverted cross-section and depth integral is normalized against the standard yield or a manual K.
- **Pain point:** The reported and manual K values are not physical; differing charge states cannot be modeled.
- **Dependencies:** Preserve version-1 simulation compatibility, saved extension fields, shared GUI and CLI workflow, and parsing before changing session state.
- **Tech stack:** Python, Tkinter, NumPy, SciPy.

## Success Metrics

- K is dimensionless, physical, and satisfies 0 < K <= 1, for manual and standard-derived values.
- Standard and target charge states are independently entered and saved; each needed charge state is a positive integer.
- When the standard and target have the same charge state, including 3+, standard-derived target yields remain unchanged; unequal charge states apply the appropriate ratio.
- Older simulations prompt for missing charge states, and legacy manual K values are cleared; yields remain in counts/µC.

## Architecture & Approach

Add charge state fields to the main interface for the standard and target. Apply the physical conversion between the intermediate integral and counts/µC independently for the standard and target, and expose physical K in the shared simulation workflow. Show a migration dialog only for older files, collecting missing charge states and clearing legacy manual K. Update CLI behavior, documentation, tests, and glossary.

## Assumptions & Trade-offs

K is the probability of detecting the relevant emitted radiation for a total cross section, bounded by one; the simple solid-angle expression assumes isotropic emission and one relevant emission per reaction. Existing manual K numbers cannot be interpreted as physical values without conversion and must be cleared on migration.

## Open Questions

None.

## Notes

The charge states of standard and target need not match. Keep the application yield units counts/µC.
