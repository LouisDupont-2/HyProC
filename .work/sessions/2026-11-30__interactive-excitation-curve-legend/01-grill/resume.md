# Session: interactive excitation curve legend

**Date:** 2026-11-30T10:38:55.340Z
**Status:** Grill phase complete

## Problem Statement

Let users hide and show excitation curves by clicking their legend entries.

## Context & Constraints

- **Current behavior:** The excitation curve legend is static.
- **Pain point:** Curves cannot be temporarily hidden from the graph.
- **Dependencies:** Include experimental error bars and preserve visibility across graph redraws.
- **Tech stack:** Python, Tkinter, Matplotlib.

## Success Metrics

- Clicking a legend entry toggles its corresponding curve.
- A hidden curve's legend text has alpha 0.25; visible text has full opacity.
- The legend row, including its symbol and whitespace, provides a forgiving click target.

## Architecture & Approach

Handle canvas clicks against legend row bounds, update the curve artists together, and retain visibility state when rebuilding the plot.

## Assumptions & Trade-offs

Visibility is a session display preference; graph data and calculations remain intact.

## Open Questions

N/A

## Notes

Small, focused GUI change.
