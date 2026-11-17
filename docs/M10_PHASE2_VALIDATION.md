# M10 Phase 2 measured validation

Complete smoke run: `reports/m10/phase2/m10_phase2_smoke_20261114_002/`.
Phase 2 only: normal EV trips, fixed candidate routes, existing Phase 1 roads/signals/EV parameters. No GPS, attack, detector, adaptive route selection or energy-aware routing comparison.

## Matrix and acceptance

- Ten routes x three profiles x one SUMO seed (10001): 30 planned and 30 completed EV trips.
- All trips arrived on their exact planned external-edge sequences, with zero teleports.
- All scheduled background vehicles were admitted and arrived in every trip; no permanent traffic blockage was observed.
- Seven automated Phase 2 tests passed, including measured 30-trip acceptance; no tests skipped in the final run.
- All 30 per-run EV type/physical/battery attributes, vehicle attributes other than the selected route ID, and ten route definitions were checked against Phase 1 and match.
- Same byte-identical traffic XML/schedule is shared across all ten route comparisons within each profile. Background interactions and admission timing need not be identical.
- Preservation check covers 7,196 pre-existing non-Git files, including Phase 1 and M0-M9: zero changed or missing.

## Expected and actual demand

The demand window is 600 s. Rates below are total network demand. Departures are seeded Poisson arrivals, not fixed counts. Simulation continues after the demand window and EV arrival to drain traffic, up to a 2400 s timeout.

| Profile | Traffic seed | Expected veh/hour | Scheduled per trip | Realized scheduled veh/hour | Admitted/arrived per trip | Peak active background range | Maximum admission delay s |
|---|---:|---:|---:|---:|---|---|---:|
| no_traffic | 10200 | 0 | 0 | 0 | 0/0 | 0-0 | 0.000 |
| light | 10201 | 480 | 74 | 444 | 74/74 | 30-30 | 2.749 |
| heavy | 10202 | 2400 | 423 | 2538 | 423/423 | 182-184 | 26.771 |

Counts are per independent simulation, not unique vehicles pooled across ten runs. Scheduled demand is identical within each profile; per-trip traffic-count and admission CSVs show actual observation and insertion differences.

## Measured route effects

Light traffic produced identical EV travel times and net energy to no traffic for all ten routes in this cold-start smoke matrix. Heavy traffic effects relative to the same route under no traffic are:

| Route | No-traffic time s | Heavy time s | Time delta s | No-traffic net Wh | Heavy net Wh | Net delta Wh |
|---|---:|---:|---:|---:|---:|---:|
| m10_route_01 | 229 | 229 | +0 | 159.921575 | 159.921575 | +0.000000 |
| m10_route_02 | 305 | 322 | +17 | 219.315406 | 221.348354 | +2.032948 |
| m10_route_03 | 304 | 331 | +27 | 218.535695 | 219.797964 | +1.262269 |
| m10_route_04 | 278 | 278 | +0 | 216.461824 | 216.461824 | +0.000000 |
| m10_route_05 | 379 | 393 | +14 | 267.661499 | 268.236321 | +0.574822 |
| m10_route_06 | 378 | 385 | +7 | 266.626832 | 267.324153 | +0.697321 |
| m10_route_07 | 354 | 378 | +24 | 271.323624 | 258.280430 | -13.043194 |
| m10_route_08 | 439 | 495 | +56 | 325.994142 | 327.808328 | +1.814187 |
| m10_route_09 | 438 | 441 | +3 | 324.939587 | 324.084079 | -0.855508 |
| m10_route_10 | 426 | 435 | +9 | 317.569277 | 309.709473 | -7.859803 |

Across these ten routes, arithmetic mean travel time is 353.0 s for no/light traffic and 368.7 s for heavy traffic (+15.7 s). Mean net energy is 258.834946 Wh for no/light traffic and 257.297250 Wh for heavy traffic (-1.537696 Wh). These unweighted descriptive means are not population estimates, energy savings from a policy, or evidence that congestion generally reduces consumption.

All measured route distances are unchanged across profiles. Heavy background traffic drains by simulation time 1096-1102 s; light drains by 848-849 s. Admission delays and changed speeds/stops can alter regenerative and consumption components differently.

## Energy terminal accounting limitation

Consumed and regenerated Wh come from the positive and negative parts of signed EV battery-output energyConsumed. Net Wh equals consumed minus regenerated. Every trip passed the charge-drop consistency test within 1e-5 Wh.

On all 30 trips the last emitted EV battery state is one second before tripinfo arrival. SUMO may emit an empty timestep at arrival, and background traffic continues later. Therefore these energy values cover emitted EV states only; a missing arrival-step state is not synthesized. Full-trip distance and travel time come separately from tripinfo.

Inspection exposed that Phase 1 recorded the global last battery-output timestep rather than the last timestep containing the EV. Its equality to arrival did not prove terminal EV-state coverage. Phase 1 files and numerical results remain unchanged; Phase 2 explicitly records `battery_last_time_s`, `arrival_s`, `step_s`, `battery_terminal_gap_s`, and `energy_scope`. The no-traffic numerical energy results match Phase 1.

## Files and commands

New source: `src/experiments/m10_phase2.py`. Configuration: `config/m10_phase2.yaml`. Tests: `tests/test_m10_phase2.py`. Methods: `docs/M10_PHASE2_TRAFFIC.md`.

Complete results include `route_metrics.csv`, `comparison_summary.csv`, `validation.json`, `environment.json`, config snapshot, and preservation manifests. Profile directories contain the shared traffic XML/CSV and demand metadata. Every route retains tripinfo, battery XML, telemetry, traffic-count series, background admission records, command, SUMO log, exact EV input and summary.

From the nested repository root, repeat with a fresh run ID:

```powershell
python -B -m src.experiments.m10_phase2 --config config/m10_phase2.yaml --run-id m10_phase2_smoke_repeat_001
$env:M10_PHASE2_RESULTS = "reports/m10/phase2/m10_phase2_smoke_20261114_002"
python -B -m unittest discover -s tests -p test_m10_phase2.py -v
```

The environment variable selects existing results for tests; it does not run simulations or alter files. Use the new repeat directory instead when validating a repeat.

## Retained diagnostic run and limitations

`reports/m10/phase2/m10_phase2_smoke_20261114_001/` retains one diagnostic no-traffic EV trip and a passing preservation check. Execution stopped on an overly strict terminal-timestamp equality check, before the complete matrix. No diagnostic output was overwritten; the corrected full matrix used `_002`.

This is synthetic, finite-window cold-start demand with one seed, fixed signals and fixed route-selection policy (each route prescribed). It is not calibrated city demand or steady-state network capacity. The EV starts before traffic buildup, which limits exposure and explains why light traffic may have no effect. Background routes cover six selected corridors rather than all possible OD movements. Identical seeded schedules do not guarantee identical trajectories because route-dependent interactions and SUMO stochastic draw order can differ.

Phase 2 is complete. No modifications were made to Phase 1, M0-M9, report versions, archived files, existing README/TASKS or Git configuration. No Git commands or installation were used. No Phase 3 work was started.
