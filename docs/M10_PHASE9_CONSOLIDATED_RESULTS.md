# M10 Phase 9 — Consolidated scientific results

## Executive result

This package independently recalculates the saved M10 Phase 1–8 evidence. It
does not launch SUMO, install dependencies, retune a detector, or alter earlier
data. The evidence supports a **simulation-only GPS anomaly detection and
energy-aware routing study**, not a demonstrated physical multi-sensor fusion
system. Phase 5 has zero energy-aware test savings. Phase 6/7 establish four
predefined composite mitigation matches in 48 protected comparisons, but not
four independent attack scenarios or proof that alerts alone caused all four.
Phase 8 establishes fixed-observation detector-response route and emitted-energy
effects in all four ablation cases; it does not establish a generalizable,
closed-loop benefit or attack-specific causation in every case.

The verification code is [m10_phase9_verify.py](../src/experiments/m10_phase9_verify.py).
Its saved recalculation, raw-source hash manifest and tables are in the unique
Phase 9 output package:
[SESSION_REPORT.md](../reports/m10/phase9/m10_phase9_consolidated_20261116_002/SESSION_REPORT.md),
[independent_verification.json](../reports/m10/phase9/m10_phase9_consolidated_20261116_002/independent_verification.json),
[evidence_manifest.csv](../reports/m10/phase9/m10_phase9_consolidated_20261116_002/evidence_manifest.csv).
The derivation command and exact test result appear in that session report.

## Evidence inventory

| Phase | Question and purpose | Scenario, routes, traffic and GPS | Runs, seeds and provenance | Recalculated result and denominator | Validation, limitations, missing/inconsistent evidence |
|---|---|---|---|---|---|
| 1 | Is the ten-route SUMO EV network legal and measurable? | Ten route alternatives; local road-network X/Y in meters; no background traffic; SUMO EV battery output. | 10 trips; simulation seed 10001. [Validation](./M10_PHASE1_VALIDATION.md), [route metrics](../reports/m10/m10_phase1_20261114_002/route_metrics.csv), [route inventory](../reports/m10/m10_phase1_20261114_002/route_inventory.json). | 10/10 arrived and matched legal executed edge sequences. Distance 2,400.00–4,784.82 m; emitted-state net battery energy 159.921575–325.994142 Wh. | Route-level results independently checked for arrival, legality and net = consumed − regenerated Wh. The phase's global battery-output endpoint was not an EV-specific terminal sample; Phase 2 clarified that equal global output time does not establish a terminal EV measurement. |
| 2 | How do fixed traffic profiles affect route metrics? | 10 routes × no/light/heavy synthetic traffic; same Phase 1 route set. GPS not used for routing. Demand profiles were 0/480/2,400 expected vehicles/hour over [0,600) s. | 30 trips; simulation seed 10001; traffic seeds 10200, 10201, 10202; one schedule per profile. [Validation](./M10_PHASE2_VALIDATION.md), [paired data](../reports/m10/phase2/m10_phase2_smoke_20261114_002/comparison_summary.csv). | All 30 EV trips legal/arrived; all scheduled background vehicles admitted and drained. Mean travel time: 353.0 s no-traffic/light, 368.7 s heavy. Mean emitted net Wh: 258.834946 no-traffic/light, 257.297250 heavy. Light exactly matches no-traffic for all 10 route pairs; heavy has mixed route-level time/energy effects. | Each profile has a single synthetic traffic schedule/seed; no stochastic replication or confidence interval. Heavy mean energy is not a causal traffic energy benefit because route-specific effects differ. The EV's last emitted battery sample is 1 s before arrival. |
| 3 | Can attack-conditioned GPS observations be constructed without changing physical trips? | 30 inherited physical traces (10 routes × 3 profiles), each with 5 observation conditions: normal, offset, jump, drift and map-valid false location. GPS noise is independent zero-mean Gaussian, 3 m standard deviation per axis. | 30 physical trips; 150 observation cases, not 150 new physical simulations. Simulation seed 10001; traffic seeds inherited from Phase 2; GPS base 10300 and attack base 10400. [Methods](./M10_PHASE3_OBSERVATIONS.md), [output report](../reports/m10/phase3/m10_phase3_validation_20261115_001/SESSION_REPORT.md). | Each condition has 30 cases and 10,747 samples. Across five conditions: 53,735 observation samples. Affected samples: offset 1,800; jump 150; drift 1,800; map-valid 1,800; normal 0. Physical truth/metrics hashes match across all five observations for each of the 30 traces. | Observation-only attacks do not alter trajectories, routes, or battery outcomes. Offset +60 m east on [60,120); jump +120 m north on [90,95); drift 1 m/s east capped at 60 m on [60,120); map-valid false corridor starts 40–80 m along an eastbound row-3 corridor on [60,120). Map-valid generation uses privileged truth for offline construction; it is not detector input. Single fixed attack magnitude grid; no intensity transfer. |
| 4 | How do frozen M5 and M8 GPS-only detectors perform on the Phase 3 cases? | 150 saved GPS observation cases; M5 and M8 evaluated separately; no SUMO reruns. Labels are evaluation-only. | 300 detector × case-condition evaluations; 107,470 prediction rows, 107,170 eligible and 300 first-fix exclusions. [Methods](./M10_PHASE4_METHODS.md), [condition summary](../reports/m10/phase4/m10_phase4_frozen_20261115_001/condition_summary.csv), raw prediction/label CSVs under that run. | Normal false positives: M5 584/10,717 = 5.449%; M8 943/10,717 = 8.799%. Event detection: M5 30/30 for each attack type; M8 30/30 offset, jump and map-valid, 27/30 drift. Sample recall is much lower than event-level recall in several conditions; see table below. | Thresholds frozen; 30 eligible events per detector/condition; adjacent timesteps are not independent. These are GPS-only features derived from position/time, including speed/heading/acceleration proxies and map consistency, not physical IMU/odometry fusion. First fixes excluded. |
| 5 | Does an energy-aware policy reduce normal-GPS route energy versus shortest distance? | Normal-GPS route selection; fixed ten-route inventory; no spoofing mitigation. Same profile schedule and matched RNG seeds within policy pairs. | 30 training + 6 validation + 12 test trips, 10 legal actuator probes, 1 rejection probe and 3 saved deterministic repeats = 62 simulations. Seeds 51001–51004 across split; traffic/GPS seeds derived and recorded. [Methods](./M10_PHASE5_METHODS.md), [paired test data](../reports/m10/phase5/m10_phase5_normal_20261115_001/matched_policy_comparisons.csv). | Validation: 1/3 pairs used +56.540249 Wh, +788.85 m and +49 s; 2/3 neutral. Test: 0/6 lower energy, 0/6 higher energy, 6/6 neutral (same route). **Zero demonstrated test energy savings.** | Legal live actuator probes exercised all 10 alternatives; one invalid probe rejected. Train/validation/test trips are separated, but all ten routes occur in training, so this is not held-out-route generalization. A 1 s terminal battery gap is retained. The energy model and idealized roadside feed are assumptions, not a calibrated physical vehicle or demonstrated real infrastructure service. |
| 6 | Can attack observations induce route changes, and can protection meet a strict paired criterion? | Frozen M5/M8, four GPS conditions (offset/jump/drift/map-valid), normal controls, no/light/heavy profiles; fixed Phase 6 controller and actuator. | Canonical final: 120 simulations = 24 unprotected attack/control pairs plus protected detector arms. Preserved history: 28 smoke + 3 smoke repeats; total Phase 6 research simulations 151. Seeds 62003/62004; final matrix shares the same conditions/profiles. [Methods](./M10_PHASE6_METHODS.md), [final report](../reports/m10/phase6/m10_phase6_bounded_20261116_001_final/SESSION_REPORT.md). | Attack/control route changes: 6/24; harmful higher-emitted-energy route changes: 4/24. Strict composite matches: 4/48 protected comparisons, corresponding to 3 unique attacked scenarios because M5/M8 map-valid cases share the same underlying attack/control. Final normal controls: 12, 79 false-alarm protection activations, 0 route changes, 0 Wh net cost. Two earlier normal smoke comparisons each cost 73.856969 Wh. | Composite criteria include matched completed/legal trips, harmful unprotected route, normal-route agreement, eligible alert, a held opportunity before diverging commit and lower protected emitted Wh. This is not equivalent to detector-caused mitigation. |
| 7 | Do raw data and decision chronology support the published Phase 6 interpretation? | Independent audit of Phase 6 smoke + final; reconstructs detector streams, protection, GPS alignment, candidate costs, route legality, battery accounting and match criteria. | 148 original matrix trips audited (28 smoke + 120 final), plus 15 independent repeats. 37,371 raw battery samples, 296 detector streams, 1,389 cost rows. [Audit report](../reports/m10/phase7/m10_phase7_audit_20261116_001/SESSION_REPORT.md), [audit summary](../reports/m10/phase7/m10_phase7_audit_20261116_001/audit_summary.json). | Independently confirms 6/24 route changes, 4/24 harmful changes and 4/48 strict matches. Three of four matches have attack-only alerts before the decisive commit; heavy-drift M8 has zero. Normal light-jump M8 is also held at the decisive 234 s time. | The four matches are three attack scenarios, all on seed 62004. Earlier attack-only alerts do not by themselves establish that recognition caused the decisive action. Complete-trip energy sign is not unconditionally certified because of the one-second terminal gap. |
| 8 | Does disabling only detector-triggered protection response change decisions/outcomes in the four verified matches? | Fixed saved attack and normal-GPS observations; identical detector predictions over each shared causal prefix; protection enabled vs disabled; two eligible detector-independent scheduled-hold controls. | 18 case-arm runs + 1 deterministic repeat = 19 simulations, 10 paired effects, all arrived. Phase 6 conditions/settings, seed 62004, same traffic, energy model and decision settings. [Methods/results](../reports/m10/phase8/m10_phase8_detector_ablation_20261116_004/SESSION_REPORT.md), [effects](../reports/m10/phase8/m10_phase8_detector_ablation_20261116_004/paired_effects.csv). | All 4 enabled-vs-disabled attack arms took different routes; enabled-minus-disabled emitted net Wh: light jump M8 −55.323581; heavy drift M8 −65.760912; heavy map-valid M5 −65.760912; heavy map-valid M8 −65.760912. All 4 normal controls: same route and 0 Wh delta. Both eligible scheduled holds reproduce enabled outcomes exactly. | Fixed-observation replay is not closed-loop GNSS/vehicle-path performance: after route divergence, reused GPS may not match counterfactual physical truth. Two scheduled holds only; two historical schedules censored while active. One-second terminal sample gap remains. |

### Ten-route network and Phase 1 outcomes

The ten legal route IDs and measured summaries below are recalculated from
`route_metrics.csv`; route geometry and complete edge sequences are in the
[route inventory](../reports/m10/m10_phase1_20261114_002/route_inventory.json).
Distances are reported SUMO trip distances (m); energy is emitted-state net Wh.

| Route | Category | Distance (m) | Travel time (s) | Net Wh |
|---|---:|---:|---:|---:|
| m10_route_01 | short | 2,400.00 | 229 | 159.921575 |
| m10_route_02 | medium | 3,188.85 | 305 | 219.315406 |
| m10_route_03 | medium | 3,188.84 | 304 | 218.535695 |
| m10_route_04 | medium | 3,188.85 | 278 | 216.461824 |
| m10_route_05 | long | 3,990.40 | 379 | 267.661499 |
| m10_route_06 | long | 3,990.39 | 378 | 266.626832 |
| m10_route_07 | long | 3,984.83 | 354 | 271.323624 |
| m10_route_08 | long | 4,784.82 | 439 | 325.994142 |
| m10_route_09 | long | 4,784.82 | 438 | 324.939587 |
| m10_route_10 | long | 4,784.82 | 426 | 317.569277 |

Source: `reports/m10/m10_phase1_20261114_002/route_metrics.csv`; independent
extract: [phase1_route_results.csv](../reports/m10/phase9/m10_phase9_consolidated_20261116_002/phase1_route_results.csv).

### Traffic-profile outcomes

| Profile | Trips | Scheduled background vehicles/trip | Mean travel time (s) | Mean net Wh | Mean EV waiting (s) | Matched difference vs no-traffic |
|---|---:|---:|---:|---:|---:|---|
| No traffic | 10 | 0 | 353.0 | 258.834946 | 40.1 | Reference |
| Light | 10 | 74 | 353.0 | 258.834946 | 40.1 | 10/10 route pairs exactly neutral |
| Heavy | 10 | 423 | 368.7 | 257.297250 | 52.4 | Route-specific: 7 higher, 3 lower net Wh; time increases on 8 routes |

Source: Phase 2 `route_metrics.csv`; paired calculations:
[phase2_paired_route_deltas.csv](../reports/m10/phase9/m10_phase9_consolidated_20261116_002/phase2_paired_route_deltas.csv).
The heavy-profile mean is not evidence that traffic saves energy: route changes
include mixed signs, and this one-schedule-per-profile matrix has no replication.

### GPS attack conditions and detector performance

GPS coordinates are local SUMO X/Y in meters. Geographic longitude/latitude
were not synthesized. Every GPS condition has 30 observation cases; each
condition's 10,747 samples are sourced from the same 30 physical trips.

| Condition | Active interval | Configured observation manipulation | Affected samples (30 cases) |
|---|---|---|---:|
| Normal | None | 3 m/axis independent Gaussian noise | 0 |
| Offset | [60,120) s | +60 m east | 1,800 |
| Jump | [90,95) s | +120 m north, then recovery | 150 |
| Drift | [60,120) s | 1 m/s east, capped at 60 m | 1,800 |
| Map-valid | [60,120) s | False row-3 eastbound corridor position, start 40–80 m along corridor | 1,800 |

Source: [Phase 3 config](../config/m10_phase3.yaml), [methods](./M10_PHASE3_OBSERVATIONS.md),
and [phase3_condition_counts.csv](../reports/m10/phase9/m10_phase9_consolidated_20261116_002/phase3_condition_counts.csv).
Map-valid construction uses simulator truth offline to create the scenario; that
privileged position is not detector input.

| Detector | Condition | Normal FPR | Sample recall | Event detection | Mean delay among detected events (s) |
|---|---|---:|---:|---:|---:|
| M5 | Normal | 5.449% | — | — | — |
| M8 | Normal | 8.799% | — | — | — |
| M5 | Offset | 5.596% | 10.944% | 30/30 | 0.000 |
| M8 | Offset | 9.633% | 28.833% | 30/30 | 0.767 |
| M5 | Jump | 5.896% | 46.000% | 30/30 | 0.000 |
| M8 | Jump | 10.485% | 88.667% | 30/30 | 0.567 |
| M5 | Drift | 5.596% | 8.000% | 30/30 | 11.600 |
| M8 | Drift | 9.644% | 16.500% | 27/30 | 25.074 |
| M5 | Map-valid | 5.596% | 36.722% | 30/30 | 0.000 |
| M8 | Map-valid | 9.757% | 67.778% | 30/30 | 0.767 |

Each FPR denominator is 10,717 eligible normal samples (30 initial-fix
exclusions). Each event detection denominator is 30 events. Sample recall is
the number of attack-active eligible samples predicted positive divided by
1,800 attack samples (150 for jump). It must not be conflated with event-level
detection. Source: Phase 4 raw detector predictions and `evaluation_labels.csv`;
recalculated table:
[phase4_detector_results.csv](../reports/m10/phase9/m10_phase9_consolidated_20261116_002/phase4_detector_results.csv).

![M5 and M8 false-positive rate on normal GPS](../reports/m10/phase9/m10_phase9_consolidated_20261116_002/figure_phase4_normal_fpr.svg)

![Event-level detection rates by detector and attack condition](../reports/m10/phase9/m10_phase9_consolidated_20261116_002/figure_phase4_event_detection.svg)

### Routing and energy results

Phase 5 trained on normal-GPS trips, then compared matched shortest-distance
and energy-aware policies. Its one non-neutral validation pair selected a
longer route and consumed more emitted net energy; the six test pairs were
neutral. Thus the defensible result is **no demonstrated test energy
improvement**, not that the policy is universally ineffective or that it saves
energy. The idealized roadside edge statistics are an assumed service.

Phase 6's unprotected attack/control comparison has 24 final pairs: 6 executed
route changes, 4 of which increase emitted net Wh. The other route-changing
pairs lower Wh and are not harmful under the predeclared energy comparison.
These are paired outcomes in two simulation seeds, not a general attack risk
rate.

| Phase 6 comparison | Denominator | Result |
|---|---:|---|
| Unprotected attack/control route changed | 24 | 6 |
| Route changed and attack arm emitted higher net Wh | 24 | 4 |
| Strict protected composite match | 48 | 4 |
| Unique attack/control scenarios represented by the 4 matches | 4 matches | 3 |

Source: raw final `trip_results.json`, `mitigation_outcomes.csv` and Phase 7
independent audit; derived rows:
[phase6_attack_pair_results.csv](../reports/m10/phase9/m10_phase9_consolidated_20261116_002/phase6_attack_pair_results.csv).
All four composite matches use route 01 as normal/direct and route 04 as the
unprotected attacked route; the protected arm follows route 01. The two
map-valid detector matches share one underlying attacked scenario.

| Preserved Phase 6 composite case | Attack-only alerts before decisive commit | Normal protection active at commit? | Phase 8 enabled vs disabled: route / delta net Wh | Attribution summary |
|---|---:|---|---|---|
| 62004 light jump M8 | 4 | Yes | Route differs; −55.323581 Wh; 358 vs 412 s arrival | Attack-specific recognition evidence exists, but normal protection is also active at decisive time; attribution to attack recognition unresolved. |
| 62004 heavy drift M8 | 0 | Yes | Route differs; −65.760912 Wh; 371 vs 440 s | No attack-only alert before decisive time. Exact scheduled hold reproduces the enabled outcome; detector-specific attribution unsupported. |
| 62004 heavy map-valid M5 | 14 | No | Route differs; −65.760912 Wh; 371 vs 440 s | Strongest attack-specific evidence: attack protection active and normal inactive at commit. Detector-response effect is isolated, but no eligible full scheduled-hold control (source trace censored active). |
| 62004 heavy map-valid M8 | 11 | No | Route differs; −65.760912 Wh; 371 vs 440 s | Attack-specific recognition evidence exists; exact scheduled hold also reproduces enabled outcome, separating generic hold from detector recognition remains unresolved. |

Phase 7's three attack-only-alert matches support **attack-specific recognition
evidence**, not detector-caused mitigation for all three. The heavy-drift match
is a verified composite outcome with no attack-only alert. Phase 8's disabled
arm preserves the exact detector predictions on common causal prefixes but
prevents those predictions from activating protection; therefore, its
enabled-versus-disabled route/energy difference is attributable to the
protection-response intervention under the replayed observations. It does not
prove that spoofing recognition, rather than a generic hold, was necessary in
every case. Source tables:
[Phase 7 specificity audit](../reports/m10/phase7/m10_phase7_audit_20261116_001/detector_specificity_audit.csv),
[Phase 8 paired effects](../reports/m10/phase8/m10_phase8_detector_ablation_20261116_004/paired_effects.csv).

![Phase 8 enabled minus disabled emitted-state net energy](../reports/m10/phase9/m10_phase9_consolidated_20261116_002/figure_phase8_energy_delta.svg)

All Phase 8 attack arms arrived; each enabled arm selected the direct route
(2,400 m), while its disabled arm selected the detour (3,188.85 m). An exact
negative enabled-minus-disabled Wh delta is an observed difference in emitted
battery states for that fixed-observation counterfactual; it is not complete
trip energy, a generalized saving, or proof of a real-world energy effect.

### Normal-GPS protection cost and false alarms

| Evidence set | Normal controls | False-alarm protection activations | Route changes | Net energy cost |
|---|---:|---:|---:|---:|
| Phase 6 final | 12 | 79 | 0 | 0/12 nonzero |
| Phase 6 smoke | 6 | See raw cost table | 0 | 2 cases at +73.856969 Wh each |
| Phase 8 enabled vs disabled | 4 pairs | Protection activations occur in enabled controls | 0/4 | 0/4 Wh delta |

The Phase 6 smoke costs are preserved rather than hidden by the later final
matrix's neutral costs. Phase 8's four normal controls are specific to those
four replay contexts and do not erase the smoke result or establish a
population-level false-alarm cost. Sources: Phase 6
[`normal_false_alarm_costs.csv`](../reports/m10/phase6/m10_phase6_bounded_20261116_001_final/normal_false_alarm_costs.csv)
and Phase 8 `paired_effects.csv`.

### Evidence lineage figure

![M10 evidence lineage](../reports/m10/phase9/m10_phase9_consolidated_20261116_002/figure_evidence_lineage.svg)

Source: phase implementation/configuration and canonical outputs named in the
inventory above. Phases 3–4 are offline observation/detector evaluations;
Phases 5–8 contain separate navigation or response interventions.

## Independent result verification and discrepancies

The Phase 9 verifier recalculates Phase 1 route completion, edge legality,
distance, time and signed net battery Wh; Phase 2 profile means and all 30
route-paired deltas; Phase 3 condition sample totals and matching physical
truth hashes; Phase 4 confusion counts, false-positive rates, sample recall,
event recall and delay from raw prediction/label rows; Phase 5 pair deltas and
legal trip outcomes; Phase 6 attack/control route and energy changes; and Phase
8 controller inputs, detector states, protection-disabled states, route
decisions, paired energy differences and per-arm battery XML sums. It also
checks the Phase 8-recorded Phase 6 input/source hashes and every hash in the
pre-Phase 9 workspace snapshot.

No material discrepancy was found in the Phase 1–8 headline counts above.
One important interpretive correction is retained: Phase 1's global battery
output timestamp is not an EV-specific terminal-state guarantee. Phases 2–8
explicitly expose the 1 s last-EV-sample-to-arrival gap; no terminal Wh was
imputed, and complete-trip energy-sign conclusions are correspondingly limited.
Phase 6 family-level rows duplicate underlying attack/control scenarios;
counts use unique seed/profile/condition pairs. The four composite matches are
not four independent attacks. Phase 8 route arms can differ in length, so
prediction/input identity is checked only on the common causal prefix.

## Reproducibility limits

- All results are local SUMO simulations and saved-data replay; none is a field
  trial, receiver study, or safety certification.
- Traffic profiles, attack intensities and phase 6/8 causal cases have limited
  seeds and are not a population sample.
- M5/M8 are GPS-only detectors. Derived speed, heading, acceleration proxy,
  map-match and temporal consistency features do not amount to physical
  multi-sensor fusion.
- Phase 5 infrastructure traffic is idealized; availability, latency, coverage
  and reliability were not experimentally validated outside SUMO.
- A fixed-observation Phase 8 replay is not a closed-loop simulation after
  routes diverge. No future samples were given to the controller, but later
  replayed GPS no longer necessarily matches counterfactual physical position.
- Net battery energy sums emitted states only. The one-second terminal gap is
  retained; do not describe these figures as exact complete-trip energy.
- Phase 4 sample counts are temporally autocorrelated; event and sample
  denominators must remain distinct.
- No new SUMO experiment was run for Phase 9. This package audits and
  consolidates existing evidence only.
