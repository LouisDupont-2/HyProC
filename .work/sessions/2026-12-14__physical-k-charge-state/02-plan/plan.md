# Implementation Plan

**Session:** physical-k-charge-state
**Date:** 2026-12-14T14:49:04.409Z
**Estimated effort:** 1-2 days

## Strategy

Implement the shared physical normalization, charge-state validation and GUI migration together, then verify the UI, CLI, saved files, documentation, and numerical regressions.

## Tickets Overview

- **Ticket 1:** Make K physical and support independent target and standard charge states across simulation, interface, and saved files.

## Sequencing Rationale

A single integrated ticket keeps the saved format, shared calculation, and user interface consistent and allows end-to-end verification.

## Risks & Mitigation

- **Risk:** Unit conversions change results unexpectedly. → **Mitigation:** Check physical reference values, equal-charge regression, unequal-charge ratios, and manual K.
- **Risk:** Old files lose or misinterpret data. → **Mitigation:** Parse fully before updating UI; prompt for missing charge states, clear legacy manual K, and preserve extension fields.

## Assumptions

- Physical K is a detection probability for a total cross section, bounded by one.
- Existing displayed yields are already in counts/µC.
