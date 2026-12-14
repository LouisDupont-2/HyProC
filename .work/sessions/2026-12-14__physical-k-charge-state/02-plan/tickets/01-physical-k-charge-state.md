# Ticket 01: physical-k-charge-state

**Effort:** high

**Acceptance Criteria:**
- [ ] Use independent positive integer target and standard charge states in the shared simulation and expose physical K in the range 0 < K <= 1.
- [ ] Standard-derived simulations with matching charge states reproduce previous target yields; differing charge states follow the physical ratio; manual K is interpreted physically.
- [ ] Main UI provides both charge inputs; old simulations prompt for missing values and clear legacy manual K without partial session replacement.
- [ ] Persist charge states, preserve extension fields, support headless CLI, and document migration and units.
- [ ] Add meaningful numerical, validation, migration, and persistence tests and update the K glossary.

**Files to Touch:**
- `src/hyproc/simulation.py`
- `src/hyproc/simulation_io.py`
- `src/hyproc/UI.py`
- `src/hyproc/UI_geometry.py`
- `tests/`
- `README.md`
- `AGENTS.md`

**Verification Step:**

Run:
```bash
.venv/Scripts/python -m pytest
```

Expected:
All tests pass, including physical conversion, equal and unequal charge-state regressions, validation, saved-file migration, and CLI coverage.

**Notes:**
Confirm the repository's test runner and actual file locations before implementing. The conversion must account for barn, TFU, atomic-percent composition, elementary charge, and µC. Preserve GUI and headless behavior when no standard is needed for manual K.
