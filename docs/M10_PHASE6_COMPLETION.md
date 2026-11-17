# Phase 6 completion session

The existing Phase 6 modules, configuration, tests and methods are reused without
editing them. The retained `m10_phase6_smoke_20261115_001` output is incomplete
and is not acceptance evidence. Its bytes must remain untouched.

Run from the nested research project:

```powershell
python -B -m src.experiments.m10_phase6_session --session-id NEW_UNIQUE_ID
```

This creates a fresh nested Phase 6 smoke output and an outer-workspace session
directory at `reports/m10_phase6/NEW_UNIQUE_ID`. The session includes the report,
scoped README/TASKS, test logs, independent replay and a preservation manifest
covering all pre-existing non-Git files in both workspace copies. No existing
README/TASKS is changed because the user explicitly requires new files only.

The runner executes the frozen 28-trip smoke plus three independent repeats.
Independent replay checks every GPS noise draw, controller decision, candidate
cost, protection transition and commitment acknowledgment using operational
inputs only. Negative tests corrupt copied evidence to establish that the replay
detects discrepancies. Applicable Phase 4/5/6 and historical M5/M8/M7 tests run
with logs; no package installation or Git command occurs.

The completion runner runs smoke only. A failed smoke gate ends Phase 6 before
the large matrix. A passing smoke permits the existing final command only with
unchanged provenance, fresh output ID, and a communicated 120-trip cost estimate.
No change to intensity, timing, model, thresholds or response is authorized to
manufacture an effect. Interpret all results under M10_PHASE6_METHODS.md,
including the one-second terminal battery gap and 25 m map gate.
