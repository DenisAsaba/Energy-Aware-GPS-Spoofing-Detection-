# M10 Phase 9 â€” Master's thesis readiness

## Recommendation

**Conditionally ready for a cautious results/methods update; not ready to support
the current title if it claims â€œMulti-Sensor Fusion.â€** The saved M10 work
supports a bounded, simulation-only study of GPS-derived spoofing anomalies,
route choice and controller protection response. It does not demonstrate
physical multi-sensor fusion, a general energy-saving routing policy, or
complete-trip battery energy. Do not copy the four composite matches as four
detector-caused successes.

Before updating the Master's report, either remove/reframe â€œMulti-Sensor
Fusionâ€ or perform new, explicitly approved research with independent physical
sensor modalities and a valid fusion design. Phase 9 does not modify the
existing report files. The claim-level disposition is in
[M10_PHASE9_CLAIM_EVIDENCE_MATRIX.md](./M10_PHASE9_CLAIM_EVIDENCE_MATRIX.md).

## Scope and evidence that can be cited

All reported experiments are local SUMO/TraCI simulations. M10 reuses a
10-route network, a synthetic EV and configured battery model, three finite
traffic profiles, and reproducible seeded GPS observations/attacks. Phase 3
changes observations only, not the physical trajectory. Phase 4 evaluates
frozen M5/M8 GPS-only detectors offline. Phase 5 evaluates normal-GPS routing.
Phase 6 records attack-conditioned route changes and composite protection
matches; Phase 7 independently audits raw evidence and causal chronology.
Phase 8 disables only the detector-to-protection response while retaining
predictions and fixed observations on common causal prefixes.

Independent recalculation from canonical saved raw outputs is documented in
[M10_PHASE9_CONSOLIDATED_RESULTS.md](./M10_PHASE9_CONSOLIDATED_RESULTS.md).
The verification code and run artifacts are
[m10_phase9_verify.py](../src/experiments/m10_phase9_verify.py) and the
[Phase 9 SESSION_REPORT](../reports/m10/phase9/m10_phase9_consolidated_20261116_002/SESSION_REPORT.md).
The Phase 9 verifier found no material discrepancy in the main reported
denominators or headline outcomes. It did preserve the correction that a
global battery output endpoint in Phase 1 is not proof of an EV terminal
sample; the other relevant phases have a 1 s last-sample-to-arrival gap.

## Draft-ready Experimental Methodology

> The study used a local SUMO/TraCI simulation with ten legal routes and a
> configured electric-vehicle battery model. No physical GNSS transmitter,
> vehicle, or navigation system was used. The base route experiment used
> simulation seed 10001. A traffic experiment paired ten routes with no,
> light, and heavy synthetic traffic profiles, using traffic seeds 10200,
> 10201, and 10202. GPS coordinates were represented in the SUMO local
> Cartesian coordinate system in meters. Normal observations used independent,
> zero-mean Gaussian perturbations with a 3 m standard deviation on each axis.
> Four deterministic attack conditions were applied to saved observations:
> a +60 m eastward offset over [60,120) s; a +120 m northward jump over
> [90,95) s; an eastward drift of 1 m/s capped at 60 m over [60,120) s; and a
> map-valid false location along a configured eastbound corridor over
> [60,120) s. These Phase 3 attacks changed GPS observations, not the
> underlying simulated trips.
>
> Frozen M5 and M8 detectors were evaluated on the saved observation set.
> Thirty initial-fix samples per detector-condition evaluation were excluded,
> leaving 10,717 eligible samples in each of the ten detector-condition
> aggregates. Event detection was counted per injected event (30 events per
> attacked condition); sample recall used attack-active samples as its
> denominator. Phase 5 trained an energy predictor on 30 normal-GPS trips,
> validated on six trips, and tested on twelve trips. Phase 6 compared
> matched attacked and normal controls using unchanged detectors, protection
> behavior and route actuators. Phase 7 independently reconstructed raw
> detector, protection, route, and battery measurements. Phase 8 compared
> the original detector-driven response with the same predictions logged and
> protection response disabled; normal-GPS controls and eligible scheduled
> protection-hold controls were also retained. Phase 8 is a fixed-observation
> counterfactual, not a closed-loop GNSS experiment.
>
> Net energy is the sum of emitted EV battery increments, with consumed and
> regenerated energy reported separately. No missing arrival-timestep battery
> state was imputed. For Phases 2â€“8, the final emitted EV battery sample is
> one simulation second before tripinfo arrival. Accordingly, results are
> described as emitted-state energy and not exact complete-trip energy.

## Draft-ready Results

> All ten Phase 1 routes were completed with legal executed edge sequences.
> Their simulated distances ranged from 2.40 to 4.78 km, and their emitted
> net-energy totals ranged from 159.92 to 325.99 Wh. In Phase 2, all 30 EV
> trips and scheduled background traffic completed. Mean travel time was
> 353.0 s in no-traffic and light profiles and 368.7 s in the heavy profile.
> The light profile matched no-traffic route metrics in all ten pairs. Heavy
> traffic effects varied by route; the one-schedule-per-profile matrix does
> not establish a general energy response.
>
> On normal GPS, M5 produced 584 false alarms among 10,717 eligible samples
> (5.449%), while M8 produced 943/10,717 (8.799%). Event-level detection and
> sample-level recall differed: M5 flagged all 30 events in each attack
> condition despite sample recall from 8.0% to 46.0%; M8 flagged 27/30 drift
> events and 30/30 in the other conditions, with sample recall from 16.5% to
> 88.7%. These are GPS-only detector results on this fixed test matrix.
>
> The Phase 5 energy-aware policy had no demonstrated test energy savings:
> all six matched test pairs had the same executed route and net emitted Wh.
> One of three validation pairs used 56.54 Wh more, travelled 788.85 m
> farther, and took 49 s longer under the energy-aware policy; two pairs were
> neutral. In Phase 6, six of 24 unprotected attack/control pairs changed
> executed route and four had higher emitted net Wh. Four of 48 protected
> comparisons met the predefined composite criterion, representing only
> three unique attacked scenarios.
>
> The Phase 8 fixed-observation ablation changed the executed route in all
> four preserved attack cases when detector-driven protection was enabled
> rather than disabled. Enabled-minus-disabled emitted net-energy differences
> were âˆ’55.32 Wh for light-jump M8 and âˆ’65.76 Wh for each of heavy-drift M8,
> heavy-map-valid M5, and heavy-map-valid M8. Four normal-GPS paired controls
> had no route or emitted-energy difference. Two eligible scheduled-hold
> controls reproduced the enabled result exactly. These results identify a
> protection-response effect under the replayed observations; they do not
> establish an attack-specific detector effect in every case.

## Draft-ready Discussion

The results separate signal recognition from navigation consequences. Event
recall can be high while only a minority of attack-active samples are positive,
and false alarms remain nonzero on normal GPS. Phase 6 provides examples where
attacked observations changed route decisions, including both higher- and
lower-emitted-energy outcomes. GPS manipulation therefore does not imply an
energy penalty by itself.

The Phase 6 composite criterion is intentionally stricter than a detector
alert. It requires the complete matched route/protection outcome, but a
composite match still does not isolate detector causality. Phase 7 found
attack-only alert evidence in three matches and none in heavy-drift M8. It also
found that the normal light-jump M8 run was protected at the decisive time.
Phase 8 then isolated the detector-to-protection response effect for all four
fixed-observation pairs. That intervention shows that protection response
changes routes and emitted energy in those four replay scenarios. However,
two scheduled hold-only controls duplicate the enabled route/energy outcome,
and other historical hold schedules end active and cannot be extended without
inventing states. Thus a generic hold can explain at least part of the observed
effect, and attack recognition cannot be credited with every outcome.

The normal-GPS protection cost is scenario-dependent. The final Phase 6 normal
matrix has 79 protection activations but no route change or net-Wh cost; two
smoke comparisons each incurred 73.856969 Wh. The four Phase 8 normal controls
are neutral but cannot erase this observed cost or estimate a population
false-alarm burden. Likewise, the Phase 5 test did not demonstrate energy
savings and should remain a negative result in the thesis narrative.

## Draft-ready Limitations and Threats to Validity

> The study is limited to a small, synthetic SUMO network and a finite set of
> seeds, traffic schedules, routes and attack magnitudes. Traffic profiles
> have one saved schedule each in Phase 2, and the four Phase 8 causal cases
> share seed 62004. Detector features derive from GPS observations, time and
> map consistency; no physical IMU, wheel odometry, compass, cellular or other
> independent sensor stream is fused by M5/M8. The Phase 5 roadside feed has
> idealized availability and latency. Phase 8 replays fixed observations;
> after route divergence, the replayed GPS trace may not correspond to the
> counterfactual physical position. The one-second gap between the last
> emitted EV battery state and arrival prevents exact complete-trip energy
> accounting. Sample-level detector metrics are temporally dependent, and
> event-level metrics use a small denominator. Neither the simulation nor
> these results establish real-world robustness, safety or energy savings.

## Future work

1. If retaining a multi-sensor title, implement and validate a detector that
   consumes independent physical-sensor modalities (for example simulated
   GNSS plus independently generated inertial/odometry streams), and compare
   GPS-only, sensor-only and fused baselines with strict inference-time
   provenance.
2. Expand held-out route, trip, traffic-seed and attack-intensity evaluation;
   freeze threshold selection on validation data and keep the test set
   untouched.
3. Use closed-loop re-simulation with physically consistent sensor outputs
   after a route change; test whether protection remains beneficial when
   observations follow the new physical trajectory.
4. Evaluate false-alarm activations and route/energy costs over a substantially
   larger normal-GPS sample, including costly cases.
5. Improve EV battery-output temporal resolution or capture a verified EV
   terminal sample so complete-trip energy differences can be bounded.
6. Preserve negative and neutral results; do not tune the current detector or
   routing policy to reproduce the Phase 6/8 outcomes.

## Readiness decision

The M10 results are sufficiently cross-checked for a careful thesis update
that calls the system **GPS-only anomaly detection with simulation-based
energy-aware routing and protection-response ablation**. The report should
state zero demonstrated Phase 5 test savings, nonzero detector false-positive
rates, Phase 6/7 attribution limits, Phase 8 fixed-observation scope, and the
1 s battery limitation. The project is **not ready to claim â€œMulti-Sensor
Fusionâ€ or detector-caused mitigation in all four cases** without additional
evidence or revised wording.

## Preservation Verification and Cache Exclusion

The M10 Phase 9 preservation baseline recorded 16,548 files, including 69 temporary Python and pytest cache entries.

The verification code was updated to exclude `__pycache__` directories, `.pytest_cache` directories, and `.pyc` files from both the original baseline comparison and the current workspace inventory.

The original preservation manifest was not modified. SHA-256 integrity checks remain active for non-cache files, along with checks for unexpected project files.

**Validation results:**
- Phase 9: 6 tests passed.
- Complete M10 test suite: 87 passed, 0 skipped, 0 failed.
- All 10 previously skipped integration tests passed using existing measured experimental results.
