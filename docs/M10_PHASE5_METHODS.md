# M10 Phase 5: causal normal-GPS route selection

This phase adds isolated map/GPS routing, training-only predicted energy,
normal-GPS matched policy evaluation and live SUMO actuator validation. Existing
M0–M9 and M10 Phases 1–4 files, Master's report, README and TASKS remain untouched.
The completed run has its own report and TASKS acceptance tracker. No attacks,
M5/M8 alerts, fallback/mitigation or energy-aware defense are implemented.

## Run and verify

From the nested `Energy-Aware-GPS-Spoofing-Detection-` project directory:

```powershell
python -B -m unittest discover -s tests -p test_m10_phase5.py -v
python -B -m src.experiments.m10_phase5 --config config/m10_phase5.yaml --run-id YOUR_FRESH_RUN_ID
$env:M10_PHASE5_RESULTS='reports/m10/phase5/YOUR_FRESH_RUN_ID'
python -B -m unittest discover -s tests -p test_m10_phase5.py -v
```

Measured acceptance is skipped only until its result path is supplied. All
destinations are exclusively created; existing IDs are refused. Dependencies
are the already installed Python, NumPy, PyYAML, SUMO, sumolib and TraCI. Historical
CSV helper imports also load Matplotlib. No installation is performed. Verify:
`sumo --version` and
`python -B -c "import numpy,yaml,traci,sumolib; print(numpy.__version__,yaml.__version__,traci.__file__,sumolib.__file__)"`.
Scans hash all existing non-Git nested-project files and may take minutes.

## Network and decisions

The existing compiled network, EV, signals and ten complete simple routes are
reused unchanged. Candidate edges use compiled passenger-lane shapes, lengths,
speed limits and verified passenger-permitted connections. The inventory has
five incoming-edge decision geometries at four junctions:

| Incoming edge | Junction | Inventory next-edge alternatives |
|---|---|---|
| n1_2__n2_2 | n2_2 | east or north |
| n2_2__n3_2 | n3_2 | east, north or south |
| n3_2__n3_3 | n3_3 | east, north or west |
| n3_2__n3_1 | n3_1 | east, south or west |
| n2_3__n3_3 | n3_3 | east, north or south |

All ten alternatives share the incoming edge at n2_2. Earlier junctions have
only one next edge in this inventory even though the full network may offer
other roads. The framework does not invent routes outside the ten candidates.
All ten suffixes are separately requested from that common incoming edge in live
actuator probes, with completed executed sequences checked against selected routes.

The fixed shortest-distance baseline always selects route 01, using the sum of
compiled external-lane lengths, independent of GPS costs. Its unique shortest
inventory route also agrees with earlier measured full-trip distances.
The energy policy uses nonnegative predicted remaining Wh among routes compatible
with the observed external-edge prefix. Candidates are identified by known map
route IDs, never by a simulator's true current route ID.

Normal GPS is current position plus independent zero-mean Gaussian X/Y noise,
3 m standard deviation per axis, seeded NumPy default_rng. GPS has only timestamp,
vehicle ID and X/Y in SUMO local meters. Unlike offline Phase 3 battery-clock
observations, online GPS uses TraCI time t; corresponding native battery XML
timestamp is t−1 s. GPS CSV floats retain round-trip Python precision; no degree
conversion or invented geographic coordinates are used.

Map matching projects the current fix onto the last estimated external edge or
its known successor edges. First-fix matching considers the candidate inventory.
Only past GPS-derived history is retained. Decisions occur once per mapped branch
node when GPS is within 30 m and map distance is <=25 m. No future fix, true lane,
true position or true route progress enters this policy. Matching errors are not
silently corrected from truth; no compatible candidate means no new action.

## Predicted energy and information contract

At decision time an explicitly assumed ideal roadside infrastructure feed supplies
each candidate edge's last-step mean speed, vehicle count and halted count.
SUMO is used to simulate this feed, not to reveal future traffic. Empty edges use
the map speed limit; observed speed is capped by the map limit and floored at
2 m/s. The feed has zero assumed latency and full coverage; its real-world
availability is not established. It can include the EV in edge aggregates, but
does not expose per-vehicle truth position/motion to scoring. Feed timestamps and
fields are validated; future timestamps and extra truth/outcome fields are refused.

Four remaining-suffix features are computed from GPS-projected progress:

- Remaining external-lane distance (km).
- Aerodynamic distance proxy: sum of km × (current aggregate speed / 10 m/s)².
- Number of remaining signal encounters from the known static map.
- Predicted hours: sum of distance/current aggregate speed, plus 2 s per currently
  halted vehicle on each suffix edge, plus a fixed 14 s mean delay per signal.

Predicted remaining Wh is the nonnegative linear combination of those features,
without an intercept. Queue headway and signal delay are predeclared assumptions,
not future realized waits. The speed snapshot is held stationary for suffix
prediction; there is no privileged traffic forecast. Internal junction distance,
exact phase arrival, turning dynamics and future regenerative braking are not
modeled explicitly. Coefficients are empirical and are not a calibrated physical EV.

The tiny four-feature NNLS fit enumerates all 16 active subsets with deterministic
NumPy least squares. No additional package is installed. Only completed normal-GPS
training trips supply examples, one at their first GPS-based n2_2 decision zone.
Features use that time's map/GPS/feed; the supervised target is decision-time
reported battery charge minus last emitted charge. Future energy is a training
label only, never a route-scoring input. Training RMSE and feature rank are saved;
rank deficiency/zero coefficients must be disclosed, not hidden by synthetic data.

The model is fitted on 30 independent-trip runs (ten routes × three profiles),
simulation seed 51001. Coefficients and settings are hashed/frozen **before both
validation and test**. Validation seed 51002 has six trips (two policies × three
profiles), with no tuning afterward. Test seeds 51003 and 51004 supply twelve
trips and six matched policy pairs. This is trip/seed separation, not held-out-route
generalization: all ten map routes appear in training. Traffic and GPS seeds are
independently SHA-256 derived from separate bases, split, seed and profile; training
GPS also includes route identity. Matched policies share exactly the same traffic
schedule, simulation seed and GPS RNG seed. If routes diverge, physical trajectories
and the resulting GPS means can differ even though their random noise draws match.

Traffic demand models/rates remain Phase 2's no/light/heavy 0/480/2400 expected
vehicles/hour over [0,600) s. Phase 5 explicitly moves EV departure to 120 s to
give background traffic time to enter; this is a new documented experiment, not a
rewrite of Phase 2. All scheduled traffic drains before the 2400 s timeout.

## GPS relevance and actuator trust boundary

The controlled fixture presents two plausible GPS positions near n2_2 with a
shared observed incoming prefix and the same feed/model. The second fix differs
from the incoming endpoint by +6.5 m X and +5.1 m Y (within three configured
per-axis noise standard deviations). Incoming versus outgoing-north matching
changes the compatible suffix set and can select route 01 versus route 04.
Both full routes contain the actual common incoming edge and are separately
executed in live probes. The fixture is a static localization-sensitivity test,
not an attack injected into policy evaluation or a matched energy-effect claim.

This is a discrete location/feasibility dependency. When candidates share a
common leading edge, reducing its remaining distance changes all additive costs
by the same amount and need not reverse their ordering. The framework does not
claim a smooth within-edge cost-rank reversal that the geometry/model cannot show.
If the compiled geometry or fitted model cannot produce the declared distinct
GPS selections, execution stops with a blocker rather than fabricating results.

Only **after selection**, the actuator boundary reads current simulator edge and
logged executed prefix. It accepts the selected full inventory route only if the
traveled prefix agrees and the current external edge is present. It requests that
route's current-edge suffix. Internal-edge/missing-edge/prefix mismatches are
rejections; no true-position shortest-path lookup, alternate selection, suffix
repair or hidden rescore occurs. The existing installed legal route is retained
after a rejection. Rejection feedback is logged, not fed into a truth-based policy.

SUMO 1.28's `getRoute()` retains traveled prefix after `setRoute(suffix)`. Acceptance
therefore requires full-route readback equal to the selected route, plus completed
external-edge sequence agreement. A deliberately disconnected request is sent in
a separate negative probe and must raise a TraCI rejection while leaving the route
unchanged. Accepted setRoute requests that merely restate the same full route are
reported separately from actual full-route changes.

Truth has three explicit research uses outside scoring: generating simulated
measurements, actuator validation/testing, and offline outcome/training-target
measurement. No actual per-vehicle position, road ID, future outcome, attack
label or M5/M8 alert is available to `Observer`, `features` or `choose`.

## Outputs, accounting and limits

Each trip saves exact command/EV input, normal GPS, estimated progress, separate
truth, current traffic feeds, candidate costs, decisions, accepted/rejected actions,
SUMO logs, tripinfo, battery XML and a summary. Run-level artifacts include map
inventory, training examples, frozen model/hash record, GPS sensitivity fixtures,
matched comparisons, all outcomes, actuator validation, three-profile reproduction,
tests, documentation, acceptance tracker and historical preservation checks.
Three test energy-policy trips (one per profile) are independently repeated;
GPS, truth, progress, feeds, costs, decisions, actions and summaries must match
byte-for-byte. Machine/path-dependent SUMO logs and command paths are not compared.

Full-trip time and distance come from tripinfo. Emitted battery signed energy is
split into consumed and regenerated Wh, net=consumed−regenerated, checked against
charge drop within 1e-5 Wh. The **one-second terminal battery measurement limitation
is preserved**: the last emitted EV state precedes arrival; no missing terminal
state or energy is synthesized. Online telemetry t and XML t−1 clocks are recorded
separately. Predicted energy is not confused with measured battery energy.

Only two test seeds and a synthetic uncalibrated map/EV are used. Stationary traffic
snapshots and naive map matching can mispredict or reject choices. Normal operation
may choose the shortest route for both policies; legal alternatives and a GPS
dependency do not imply demonstrated energy savings. Report completed paired
deltas as measured, with model errors, rejections and limitations. There is no
spoofing mitigation, detector-controlled routing or energy-savings generalization.
Stop after Phase 5.
