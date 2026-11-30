# Ticket 01: resonance-strength

**Status:** ✅ Done

## Local Test Result

`.venv/Scripts/python -m pytest` could not run because this checkout has no .venv. With the installed Python and `PYTHONPATH=src`, `python -m pytest -p no:cacheprovider` passed: 36 tests.

## Review Notes

Base: 80d8c686b62b8b24f488d47f116b3fd9d401bf93. The working tree was clean before implementation; all subsequent changes are ticket-owned.

Reviewed the diff against the criteria: the dialog locks the inactive field and refreshes the derived peak; validation recalculates it using isotope masses and CM energy and width; saved documents include mode and strength, and legacy documents default to peak. Tests cover a numerical example, invalid strengths, legacy behavior, and the shared simulation receiving the calculated peak. Dialog appearance has not been manually exercised.

## Blockers / Challenges

The repository has no .venv, so verification used the installed Python environment instead.

## Commits

- c217d33 feat: support resonance strength input (ticket 01)

## Time Spent

3m (ticket-start.js to ticket-complete.js)
