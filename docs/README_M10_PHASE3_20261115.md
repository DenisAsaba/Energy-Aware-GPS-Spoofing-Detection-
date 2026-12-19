# Phase 3 observation dataset validation

This additive runbook preserves the historical README and TASKS files. Their M9
stop instruction is superseded only for Phase 3 by the explicit user request.
The existing Phase 3 generator, configuration, tests, documentation and prior
run are preserved as inspected; no historical module is replaced.

New configuration: `config/m10_phase3_validation_20261115.yaml`.
Generator reused: `src/experiments/m10_phase3.py`.
Independent serialized-data audit: `src/experiments/m10_phase3_audit.py`.
Additional tests: `tests/test_m10_phase3_audit.py`.
Methods and assumptions: `docs/M10_PHASE3_OBSERVATIONS.md`.

Run from the nested `Energy-Aware-GPS-Spoofing-Detection-` project directory:

```powershell
python -B -m src.experiments.m10_phase3 --config config/m10_phase3_validation_20261115.yaml --run-id YOUR_FRESH_RUN_ID
$env:M10_PHASE3_RESULTS='reports/m10/phase3/YOUR_FRESH_RUN_ID'
python -B -m unittest discover -s tests -p 'test_m10_phase3*.py' -v
python -B -m src.experiments.m10_phase3_audit $env:M10_PHASE3_RESULTS
```

Outputs are exclusive new files under `reports/m10/phase3/<run_id>/`. An existing
run ID is refused. Historical-file hashing can take several minutes. No SUMO
trip is run: 30 Phase 2 physical traces support 150 observation cases across
ten routes, three traffic profiles and five conditions. These are paired
observations, not 150 independent physical experiments.

GPS uses local SUMO X/Y meters and a native battery clock one second behind the
Phase 2 telemetry timestamp. The one-second terminal battery measurement gap
is preserved; no arrival state or terminal energy is synthesized. The copied
configuration fixes one intensity and timing per attack. It is not an attack
severity transfer experiment or a held-out evaluation dataset split.

The false corridor is a lane-centerline construction. Lateral noise suppression,
privileged truth-distance progress, skipped internal-junction gaps, onset and
recovery jumps, and any clamping remain explicit assumptions/artifacts. Map
membership does not establish realistic transitions or a physically plausible
attacker. No detection, navigation controller, mitigation or energy effect is
implemented or claimed.

Reproduction requires the referenced Phase 2 artifacts, compiled network and
installed Python/NumPy/PyYAML/SUMO tools. The local toolchain was verified without
installing software: Python 3.14.6, NumPy 2.5.4, PyYAML 6.0.3, SUMO 1.28.0.
Cross-version RNG/serialization and simulator portability are not established.
Measured results, test outcomes and final preservation checks are retained in
the new run directory, including its `SESSION_REPORT.md`.
