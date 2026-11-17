# M10 Phase 1 measured validation results

Complete run: `reports/m10/m10_phase1_20261114_002/`.
SUMO and netconvert: 1.28.0. One normal EV per isolated route, seed 10001, timestep 1 s; no background traffic.

## Acceptance results

- 25 strongly connected grid junctions at 400 m spacing, plus two terminal nodes.
- 80 directed grid edges and two common entry/exit edges (82 external edges total).
- 10 distinct, node-simple, connected passenger-permitted routes share `origin_approach` and `destination_exit`.
- Five compiled static traffic-light programs; each has two 25 s green phases and two 3 s yellow phases (56 s cycle).
- All 10 EV trips arrived; no teleports; all executed external-edge sequences match the route inventory.
- All 6 automated tests passed after the preservation-scan correction.
- Battery-output final time equals tripinfo arrival time on every trip. Consumed minus regenerated energy matches battery charge drop within 1e-5 Wh.
- Full battery-output consumption agrees with last-queryable TraCI cumulative consumption within 5.31e-9 Wh in this run.
- Preservation check: 7,073 existing non-Git files protected, zero changed or missing.

## Measured trip results

| Route | Class | Distance m | Travel time s | Arrival | Consumed Wh | Regenerated Wh | Net Wh |
|---|---|---:|---:|---|---:|---:|---:|
| m10_route_01 | short | 2400.00 | 229 | yes | 234.368965 | 74.447390 | 159.921575 |
| m10_route_02 | medium | 3188.85 | 305 | yes | 358.493075 | 139.177668 | 219.315406 |
| m10_route_03 | medium | 3188.84 | 304 | yes | 348.202594 | 129.666899 | 218.535695 |
| m10_route_04 | medium | 3188.85 | 278 | yes | 314.340319 | 97.878494 | 216.461824 |
| m10_route_05 | long | 3990.40 | 379 | yes | 444.223452 | 176.561953 | 267.661499 |
| m10_route_06 | long | 3990.39 | 378 | yes | 433.182545 | 166.555712 | 266.626832 |
| m10_route_07 | long | 3984.83 | 354 | yes | 439.799625 | 168.476001 | 271.323624 |
| m10_route_08 | long | 4784.82 | 439 | yes | 533.957562 | 207.963420 | 325.994142 |
| m10_route_09 | long | 4784.82 | 438 | yes | 517.199717 | 192.260130 | 324.939587 |
| m10_route_10 | long | 4784.82 | 426 | yes | 490.841808 | 173.272531 | 317.569277 |

Measured distances include SUMO junction geometry; geometric block counts need not equal driven distance.
Energy is signed per-step battery-output accounting under the configured SUMO model, not measured physical EV energy. Net Wh = consumed Wh minus regenerated Wh.

## Exact route sequences

Every sequence below additionally begins with `origin_approach` and ends with `destination_exit`. Grid edges between adjacent listed nodes are named `<from>__<to>`; there are no repeated grid nodes.

- `m10_route_01` (short, 4 grid edges): `n0_2 -> n1_2 -> n2_2 -> n3_2 -> n4_2`.
- `m10_route_02` (medium, 6 grid edges): `n0_2 -> n1_2 -> n2_2 -> n3_2 -> n3_3 -> n4_3 -> n4_2`.
- `m10_route_03` (medium, 6 grid edges): `n0_2 -> n1_2 -> n2_2 -> n3_2 -> n3_1 -> n4_1 -> n4_2`.
- `m10_route_04` (medium, 6 grid edges): `n0_2 -> n1_2 -> n2_2 -> n2_3 -> n3_3 -> n4_3 -> n4_2`.
- `m10_route_05` (long, 8 grid edges): `n0_2 -> n1_2 -> n2_2 -> n3_2 -> n3_3 -> n3_4 -> n4_4 -> n4_3 -> n4_2`.
- `m10_route_06` (long, 8 grid edges): `n0_2 -> n1_2 -> n2_2 -> n3_2 -> n3_1 -> n3_0 -> n4_0 -> n4_1 -> n4_2`.
- `m10_route_07` (long, 8 grid edges): `n0_2 -> n1_2 -> n2_2 -> n2_3 -> n3_3 -> n3_4 -> n4_4 -> n4_3 -> n4_2`.
- `m10_route_08` (long, 10 grid edges): `n0_2 -> n1_2 -> n2_2 -> n3_2 -> n3_3 -> n2_3 -> n2_4 -> n3_4 -> n4_4 -> n4_3 -> n4_2`.
- `m10_route_09` (long, 10 grid edges): `n0_2 -> n1_2 -> n2_2 -> n3_2 -> n3_1 -> n2_1 -> n2_0 -> n3_0 -> n4_0 -> n4_1 -> n4_2`.
- `m10_route_10` (long, 10 grid edges): `n0_2 -> n1_2 -> n2_2 -> n2_3 -> n3_3 -> n3_2 -> n3_1 -> n3_0 -> n4_0 -> n4_1 -> n4_2`.

## Outputs and repeat command

Network/route/SUMO inputs: `sumo/m10/`. Configuration: `config/m10_phase1.yaml`. Code: `src/experiments/m10_phase1.py`. Tests: `tests/test_m10_phase1.py`. Methods: `docs/M10_PHASE1_MULTIROAD.md`.

The complete run retains `route_metrics.csv`, `route_inventory.json`, `network_validation.json`, `summary.json`, the config snapshot and preservation checks. Each route directory retains vehicle XML, tripinfo, full battery XML, sampled telemetry, SUMO log and summary.

```powershell
python -B -m unittest discover -s tests -p test_m10_phase1.py -v
python -B -m src.experiments.m10_phase1 --config config/m10_phase1.yaml --run-id m10_phase1_repeat_001
```

Use a fresh run ID. Existing compiled M10 inputs are reused only for identical build configuration; they are not overwritten.

## Diagnostic run and limitations

`reports/m10/m10_phase1_20261114_001/` is an interrupted partial run retained unchanged. A slow preflight scan was corrected to prune Git internals. The first process advanced into simulations before cancellation took effect; its outputs were preserved, and a fresh complete run used `_002`. A retry with the occupied `_001` ID was correctly refused.

These are ten normal trips from one seed and fixed signals with no background traffic, not a statistical comparison or generalization study. Route enumeration favors a common initial corridor; ten distinct sequences do not imply equal coverage of all grid roads. Current SUMO parameter names use reviewed M7 numerical values, including the legacy .01 rotating-mass assumption; this is not a physically calibrated EV.

No GPS, spoofing, detectors, routing-policy comparisons, energy savings or mitigation claims are implemented. No existing README, TASKS, M0-M9 artifacts, report versions or Git configuration were changed. Phase 1 ends here.
