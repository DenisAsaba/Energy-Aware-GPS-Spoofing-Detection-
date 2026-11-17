# M10 Phase 3: observation-only GPS attacks

This phase generates offline observation conditions from the 30 completed Phase 2
physical traces. It does not start SUMO, select routes, detect attacks or modify
physical trajectories, traffic, routes or battery outcomes. All files are created
exclusively under a new `reports/m10/phase3/<run_id>/`. Existing files are protected
by a current-workspace hash snapshot; historical raw-byte manifests are not changed.

## Source validity, clocks and the terminal limitation

Phase 2 telemetry CSVs lack X/Y, but their battery XML retains exact simulator
X/Y, speed, acceleration, lane, charge and cumulative energy. Before reuse,
Phase 3 checks every EV row against Phase 2 telemetry: equal counts, matching
road/lane, speed and cumulative energy. Native battery timestamp t matches
telemetry timestamp t+1 s. The truth file retains both `time_s` (native battery
time) and `telemetry_time_s`. Attack timing and GPS use the native battery clock.
The coordinate system is the compiled SUMO local x/y frame in meters, not
longitude/latitude; no geographic or assumed unshifted-grid conversion is applied.

The last emitted EV battery state is one native-clock second before tripinfo
arrival. Empty arrival timesteps do not contain terminal EV measurements.
The existing one-second terminal battery limitation is retained; no missing
arrival state or terminal energy is invented. Physical metrics are inherited
unchanged from Phase 2 and do not depend on observation condition.

## Seeds and conditions

Simulation seed 10001 and traffic seeds 10200/10201/10202 are inherited from the
no/light/heavy Phase 2 traces. GPS and attack seeds are independent local RNG
streams derived from separate bases 10300 and 10400 using SHA-256 of the base,
case identity and (for attacks) condition; first four digest bytes form the seed.
Actual derived seeds are recorded. No Python randomized hash or global RNG is used.
Offset/jump/drift have fixed configured parameters and consume no attack randomness;
their seeds are recorded as unused. Map-valid attack randomness selects its initial
longitudinal corridor position. This is a fixed smoke grid, not severity transfer.

M2 conventions are retained exactly: independent zero-mean Gaussian noise,
3 m standard deviation per axis, NumPy default_rng draws of shape (N,2), and
.15g GPS serialization. One normal realization is shared by all five conditions
within each physical trip. Normal noise is a simplified independent error model,
not calibrated receiver noise, multipath or temporal GNSS error.

| Condition | Active native-clock interval | Parameters |
|---|---|---|
| Normal | None | Seeded Gaussian observations |
| Offset | [60,120) s | +60 m east |
| Jump | [90,95) s | +120 m north, abrupt recovery |
| Drift | [60,120) s | 1 m/s east, capped at 60 m |
| Map-valid false location | [60,120) s | Eastbound row-3 corridor, starting 40-80 m along it |

Compass bearings follow M3: 0 degrees north (+Y), 90 east (+X), clockwise.
Drift uses min(rate*(elapsed+1 s), cap), matching M3's sampled first increment
at onset; it resets at offset. Fixed offset refers to constant displacement,
not freezing the receiver at a stationary coordinate.

## Map validity and explicit artifacts

The intended false corridor comprises passenger lanes n0_3__n1_3_0 through
n3_3__n4_3_0. Positions are interpolated on actual compiled lane-centerline
segments, with 1e-6 m tolerance verified after serialization. Progress follows
distance traveled since attack onset plus the original longitudinal GPS error.
Lateral error is suppressed during this attack so delivered positions remain on
the intended corridor. This changes the active noise model and is disclosed.
Using truth distance is an explicit privileged offline attacker-generator
assumption, not an available detector or navigation input.

At junctions, interpolation switches between external lane shapes and skips
their internal-junction gaps. All delivered-step displacement and implied speed
are retained, including backwards jitter, onset/offset jumps and geometry gaps.
Start/end clamping is counted if reached. A configurable 40 m/s implied-speed
threshold is an artifact-reporting flag only, not a detector or attack classifier.
On-map position does not establish continuous or physically plausible traversal.
No artifact is smoothed, dropped or silently relabeled.

## Outputs and repeat commands

Each physical case has one `truth.csv`, `gps_normal.csv`, `physical_metrics.json`
and `provenance.json`. Each condition has a four-column `gps_delivered.csv`,
separate `attack_labels.csv`, `continuity.csv` and metadata; map-valid conditions
also have `map_validity.csv`. Labels record active interval, actual displacement
and compass bearing. Delivered GPS never includes truth or labels.

Run-level files include `observation_summary.csv`, `boundary_events.csv`,
`physical_outcomes.csv`, source hashes, config snapshot, validation and preservation
checks. Truth and physical-metric hashes link all five conditions to the same
physical run. There are no detector predictions or altered energy outcomes.

```powershell
python -B -m unittest discover -s tests -p test_m10_phase3.py -v
python -B -m src.experiments.m10_phase3 --config config/m10_phase3.yaml --run-id m10_phase3_smoke_001
```

Use a fresh run ID. Set `M10_PHASE3_RESULTS` to a completed output directory to
enable the measured 150-case test. Source Phase 2 artifacts must be present;
the generator refuses missing or misaligned truth rather than approximating
position from speed/odometer or rerunning historical simulations automatically.
Successful local generation does not establish that all generated inputs are
already committed or distributed in a clean clone. Existing historical missing
inputs and preservation issues remain unchanged.

The smoke matrix is ten routes x three traffic profiles x five observation
conditions = 150 observation cases from 30 physical traces, not 150 independent
physical experiments. No new SUMO trip is required. Actual measurements and
validation results are documented separately after generation. Stop after Phase 3.
