# Implementation Plan

**Session:** resonance strength input
**Date:** 2026-11-30T16:20:16.709Z
**Estimated effort:** 1 day

## Strategy

Implement the shared conversion and persistence together with the reaction dialog, preserving existing documents. Verify the physics with an independent numerical example and exercise both input modes and saved-file compatibility.

## Tickets Overview

- **Ticket 1:** Support resonance strength as an alternative to peak cross section throughout the dialog and simulation workflow.

## Sequencing Rationale

The conversion, saved input, and dialog form one user-visible behavior and should be reviewed together.

## Risks & Mitigation

- **Risk:** Frame or unit conversion gives an incorrect peak cross section → **Mitigation:** Test against an independently calculated result, including laboratory-to-centre-of-mass conversion.
- **Risk:** Existing simulations change behavior → **Mitigation:** Test legacy documents and preserve peak-cross-section defaults.

## Assumptions

- Resonance energy and width remain laboratory-frame inputs; resonance strength is in eV in the centre-of-mass frame.
- Isotope masses already available through periodictable are used for the frame and reduced-mass calculations.
