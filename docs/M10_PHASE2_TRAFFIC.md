# M10 Phase 2: reproducible background traffic smoke matrix

Phase 2 reuses `sumo/m10/` unchanged: the 5x5 grid, five fixed signal plans,
ten exact EV edge sequences and all physical/battery EV attributes are preserved.
The EV still departs at time zero. This is a cold-start simulation, not a
stationary congestion experiment. There is no GPS, attack, detector or adaptive
route selection. No energy savings or mitigation claim is made.

## Demand and assumptions

`config/m10_phase2.yaml` defines no traffic (0 veh/hour, seed 10200), light
(480 veh/hour, seed 10201), and heavy (2400 veh/hour, seed 10202).
These are total expected demand rates across six streams over [0,600) seconds.
An independent seeded Python RNG generates exponential interarrival times
(Poisson demand), route choices and fixed individual speed factors [0.85,1.15].
Actual finite-window counts and realized rates need not equal their expectations.
The common eastbound center route gets 40% expected demand; eastbound rows 1/3
and northbound columns 1/2/3 each get 12%. All are acyclic, passenger-permitted
through-routes, with no prescribed stops. The background passenger type has
acceleration 2.6 m/s2, deceleration 4.5 m/s2, tau 1.2 s, minGap 2.5 m,
length 5 m, sigma .5, maxSpeed 16 m/s and speedDev zero. This is simplified
synthetic car-following traffic, not a calibrated real-city traffic model.

One immutable traffic XML and CSV schedule per profile is reused by all ten EV
route runs. SUMO seed 10001 and 1 s timestep match Phase 1. Other vehicles'
interactions and admission delays may change with the EV route despite identical
scheduled demand and seed; identical schedules do not mean identical trajectories.
Signals are unchanged. No warm-up or traffic calibration is performed.

## Execution and outputs

```powershell
python -B -m unittest discover -s tests -p test_m10_phase2.py -v
python -B -m src.experiments.m10_phase2 --config config/m10_phase2.yaml --run-id m10_phase2_smoke_001
```

Use a unique run ID. Every output is newly created under
`reports/m10/phase2/<run_id>/`; no existing destination is overwritten.
The existing Phase 1 snapshot helper protects all historical files, including
Phase 1 outputs, and prunes Git internals without invoking Git.

The fixed smoke matrix is ten routes x three profiles x one SUMO seed (30 EV
trips). Each runs a fresh SUMO process, draining background traffic to completion
or the 2400 s timeout. Teleports are disabled, not used as recovery. Completion
requires the EV to arrive on its exact route, no teleports, and all scheduled
background vehicles to enter and arrive. A failed run is retained for diagnosis.

`route_metrics.csv` records full-trip tripinfo distance and duration, arrival,
depart delay, wait/time loss, consumed/regenerated/net Wh, energy-balance error,
teleports, schedule hash, demand rate, scheduled/admitted/arrived background
counts, admission delays, peak counts and counts admitted by EV arrival.
`comparison_summary.csv` gives each route/profile and changes relative to the
same route under no traffic. Negative energy differences, if any, are traffic
effects under this model, not demonstrated routing-policy savings.

Per-trip outputs retain unchanged EV parameters plus the selected route,
command, SUMO log, tripinfo, battery XML, telemetry, traffic-count time series,
background admission CSV and summary. The battery device is explicit only on
the EV; background vehicles do not generate irrelevant battery traces.
Energy conventions match Phase 1: positive/negative parts of signed battery
energyConsumed, consumed minus regenerated = net Wh; verify charge drop and
that the last emitted EV battery state is no more than one timestep before arrival,
ignoring empty arrival or later background timesteps. Record this gap explicitly:
energy is accounted through the last emitted EV state, not an invented arrival-step
state. The Phase 1 output's global final battery timestep can be empty; its equality
with arrival does not establish an EV state at that time. Phase 1 files are preserved.
Full-trip distance/time do not use GPS displacement or sampled duration.

## Tests and phase boundary

Tests cover deterministic schedule generation and serialization, independent
seeds, legal routes, bounded departures, exclusive output creation, signed energy
accounting, rejection of incomplete traffic admission and measured 30-trip
acceptance. Set `M10_PHASE2_RESULTS` to the completed run directory when running
the tests to enable measured integration acceptance.

Actual demand, measured comparisons and preservation outcomes will be recorded
in a separate new Phase 2 results document after the smoke execution. One seed,
a finite cold-start demand window and fixed signals cannot establish steady-state
capacity, real-world validity, statistical significance or deployment performance.
No existing M0-M9 or Phase 1 report, configuration, dataset or source is edited.
