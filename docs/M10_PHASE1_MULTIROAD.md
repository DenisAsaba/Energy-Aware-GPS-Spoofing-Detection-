# M10 Phase 1: normal EV trips on a 5 x 5 network

This independent extension leaves M0-M9 and existing reports unchanged. It does
not implement GPS observations, spoofing, detectors, mitigation, energy-aware
selection or policy comparisons. All results describe simulation only.

## Inputs and topology

`config/m10_phase1.yaml` is independent of historical configurations and inputs.
The grid has 25 intersections at 400 m spacing, 80 directed grid edges (both
directions on every neighboring pair), and a common 400 m entry and exit.
Two terminal nodes are additional to the 25 grid intersections. Coordinates
are local x/y meters; the entire network is flat. Horizontal edges permit
13.89 m/s and vertical edges 11.11 m/s, configurable before a new build.
Five intersections are signalized: n1_2, n2_2, n3_2, n2_1, n2_3.
Netconvert generates static conflict-aware signal programs with 25 s green
and 3 s yellow settings; compiled phase durations and link counts are validated.
No background vehicles are used in Phase 1.

The deterministic route generator selects ten node-simple routes with 4, 6, 8,
or 10 grid edges. Every route begins on `origin_approach`, ends on
`destination_exit`, and has a distinct ordered connected edge sequence.
Short/medium/long refer to geometry, not energy efficiency. `route_inventory.json`
contains the full sequences and the compiled external-lane lengths, which exclude
internal junction paths and must not be confused with measured trip distance.

## EV and measurement assumptions

Reviewed M7 numeric values are retained: mass 1500 kg, battery 50000 Wh,
initial charge 25000 Wh, front area 2.2 m2, drag coefficient .29, rotating mass
.01 kg (legacy internalMomentOfInertia numeric value), radial drag .5, rolling
drag .01, auxiliary power 100 W, acceleration 2 m/s2 and deceleration 4.5 m/s2.
The M10 vehicle uses current SUMO parameter names rather than historical
device.battery-prefixed energy-model aliases. These are simulation assumptions,
not a calibrated physical EV. No charging stations are present. SUMO's remaining
energy-model defaults apply and the exact version and XML inputs are retained.
Driver sigma and speed deviation are zero for this normal deterministic baseline.

Each route runs in a fresh SUMO process with seed 10001 and 1 s timestep,
1800 s timeout, no teleport recovery, and one EV. Distance and travel duration
come from full-trip tripinfo output. Consumed and regenerated Wh are positive
and negative parts respectively of signed per-step battery-output energyConsumed;
net Wh = consumed minus regenerated. Battery charge drop is cross-checked.
The output retains arrival time, last battery-output time, and last-queryable
TraCI cumulative totals so terminal coverage can be evaluated explicitly.
Unprovided battery fields remain null. Route success requires arrival, zero
teleports and an exact executed external-edge sequence match.

## Reproduce

From the nested research repository root with installed SUMO, netconvert,
TraCI, sumolib and PyYAML available:

```powershell
python -B -m unittest discover -s tests -p test_m10_phase1.py -v
python -B -m src.experiments.m10_phase1 --config config/m10_phase1.yaml --run-id m10_phase1_001
```

Use a fresh run ID for a repeat. `sumo/m10/` is created exclusively on the first
run; later runs validate and reuse it only with an identical configuration.
Changed network settings require a separately approved build/version; this
script refuses to overwrite the existing build. Failed runs remain for diagnosis.
No historical CSVs or M9 preservation manifest are required. A current-workspace
hash snapshot protects all existing non-Git files during execution. Outputs go
only to a new `reports/m10/<run_id>/`; SUMO inputs are under new `sumo/m10/`.
These directories are not covered by the historical M6-only report ignore rule;
do not stage generated data wholesale. No Git operations are performed.

## Phase boundary

Passing ten normal trips validates route feasibility and measurement plumbing.
It does not establish an optimal route, energy savings, spoofing robustness,
mitigation effectiveness, statistical generalization or physical deployment.
Measured outcomes and test results are recorded separately after execution.
