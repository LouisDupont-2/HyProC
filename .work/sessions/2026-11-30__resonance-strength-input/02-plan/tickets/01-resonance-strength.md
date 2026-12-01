# Ticket 01: resonance-strength

**Effort:** high

**Acceptance Criteria:**
- [ ] The reaction dialog selects peak cross section or resonance strength, locks the inactive field, and displays the derived peak in strength mode.
- [ ] The shared simulation calculates peak cross section using centre-of-mass energy and width and the supplied formula, with correct units.
- [ ] The chosen mode and input survive settings and simulation save/load; legacy files retain their behavior.
- [ ] Invalid active inputs are rejected and the existing peak-cross-section path continues to work.

**Files to Touch:**
- `src/hyproc/dialog_reaction.py`
- `src/hyproc/simulation.py`
- `src/hyproc/simulation_io.py`
- `src/hyproc/UI.py`
- `src/hyproc/settings.example.json`
- `tests/` and documentation as appropriate

**Verification Step:**

Run:
```bash
.venv/Scripts/python -m pytest
```

Expected:
The relevant physics, persistence, dialog, and existing regression tests pass.

**Notes:**

Use the image's reduced-wavelength expression and convert square metres to barns. Verify the derived display updates when inputs affecting it change.
