# M10 Phase 7 scientific audit — SESSION_REPORT

## Verdict and scope

The independent raw-output accounting confirms **6/24 final unprotected
attack/control pairs with executed-route changes**, including **4/24 with higher
emitted-state net battery Wh**, and **4/48 protected comparisons meeting the
published composite mitigation criterion**. All four also have an eligible
alert inside the attack interval before the relevant commit, but paired
comparison shows attack-only alert samples in only three cases. Heavy-drift M8
has none, and the normal light-jump M8 comparison is also protection-held at
the decisive 234 s time. These composite outcomes do not establish that detector
activity caused mitigation. They are descriptive matched simulation outcomes,
not four independent attack events, a deployment success rate, or unconditional
complete-trip energy savings.

Of 48 final protected comparisons: 40 had no harmful unprotected
energy-route change to mitigate; 4 had such harm but failed the criterion;
4 met it. There are 8 detector-specific opportunities from the 4 harmful attack
cases: 4/8 meet the criterion (M5 1/4, M8 3/4). Across **all** attacked protected
runs the denominators are M5 1/24 and M8 3/24. These ratios answer different
questions and must never be substituted for one another. Both detectors'
map-valid matches reuse one unprotected attack, its normal control and traffic.
Only three unique final attacked scenarios contribute the four matches, all
on simulation seed 62004. Neutral comparisons are not detector failures.

Audited 148 original matrix trips (28 smoke + 120 final), distinct from the
three original smoke repeats. Phase 6's total of 151 research simulations is
consistent with that distinction. Phase 7 independently repeated 15
shared whole-trip counterfactuals, kept separately under this audit directory.
No new policy, threshold, response rule, attack magnitude or timing was introduced.
No Master's report was modified; no Git command or software installation occurred.

## Exact evidence paths and independent method

Canonical source final: `reports/m10/phase6/m10_phase6_bounded_20261116_001_final/`.
Canonical source smoke: `reports/m10/phase6/m10_phase6_completion_20261116_002_smoke/`.
Audit run: `C:\Users\Rolly\Downloads\ev-gps-agent-starter (1)\ev-gps-agent-starter\Energy-Aware-GPS-Spoofing-Detection-\reports\m10\phase7\m10_phase7_audit_20261116_001`.
Scripts: `src/experiments/m10_phase7_raw.py`, `src/experiments/m10_phase7.py`,
`src/experiments/m10_phase7_report.py`, `src/experiments/m10_phase7_attribution.py`;
tests: `tests/test_m10_phase7.py`.
Documentation: `docs/M10_PHASE7_SCIENTIFIC_AUDIT.md` (this report).

The complete Phase 6 SESSION_REPORT, configuration, frozen provenance, source
policy/controller/attacker/detector and battery-accounting code were read.
Every raw battery.xml, tripinfo.xml, truth/GPS/label stream, transition,
commitment, action, candidate cost, traffic feed, controller trace and detector
state for both matrices was parsed. Independent accounting imports no Phase 6
metric, pairing, detector-feature, protection or route-policy function. It
re-derives M5/M8 temporal features/predictions from GPS, reconstructs protection,
GPS matching, candidate arithmetic, legal acceptance, executed routes, battery
sums and every mitigation component. Original evaluator flags are read only
afterward for crosschecks. Repetition executes the unchanged historical
integration; it is a reproducibility check, not a second implementation of SUMO.

Raw audit summary:

```json
{
  "audited_matrix_trips": 148,
  "raw_battery_samples": 37371,
  "independent_detector_streams": 296,
  "independent_cost_rows": 1389,
  "independent_gps_match_samples": 37371,
  "final_unprotected_pairs": 24,
  "final_executed_changes": 6,
  "final_harmful_changes": 4,
  "final_protected_comparisons": 48,
  "final_strict_matches": 4,
  "normal_comparisons": 18,
  "nonzero_normal_cost_cases": 2,
  "published_results_crosschecks": {
    "pair_rows": 112,
    "mitigation_rows": 56,
    "normal_cost_rows": 18
  },
  "independent_repeated_trips": 15,
  "no_new_policies_or_tuning": true,
  "full_trip_energy_sign_unconditionally_certified": false
}
```

## Four mitigation-criterion matches

Every row below belongs to run
`m10_phase6_bounded_20261116_001_final`. Initial installed route is 01. Route
IDs below use full `m10_route_XX` identifiers. Each exact protected case path is
that run's `cases/<protected_case_id>/`. Its raw summary/actions/GPS/detector/
protection/traffic/battery files and the three counterfactual IDs are enumerated
in `mitigation_matches.csv` and `all_protected_comparisons.csv`.

|protected_case_id|condition|detector|profile|seed|original_route_id|normal_route|spoofed_unprotected_route|protected_route|normal_net_wh|unprotected_attack_net_wh|protected_attack_net_wh|protected_benefit_wh|first_attack_alert_s|first_suppressed_opportunity_s|first_diverging_commit_s|mechanism|
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
|62004_light_jump_protected_M8|jump|M8|light|62004|m10_route_01|m10_route_01|m10_route_04|m10_route_01|165.661548|220.985129|165.661548|55.3235809|212|234|234|hold; later proposal rejected on internal junction|
|62004_heavy_drift_protected_M8|drift|M8|heavy|62004|m10_route_01|m10_route_01|m10_route_04|m10_route_01|167.80531|233.566221|167.80531|65.7609119|181|226|226|hold; later normal-route proposal accepted|
|62004_heavy_map_valid_protected_M5|map_valid|M5|heavy|62004|m10_route_01|m10_route_01|m10_route_04|m10_route_01|167.80531|233.566221|167.80531|65.7609119|181|244|244|hold; later proposal rejected after passing the branch|
|62004_heavy_map_valid_protected_M8|map_valid|M8|heavy|62004|m10_route_01|m10_route_01|m10_route_04|m10_route_01|167.80531|233.566221|167.80531|65.7609119|181|244|244|no proposal; hold and GPS/map/decision-zone gates|

Full edge sequences are in raw_trip_audit.csv and the unchanged inventory.
Route 01 is the six-edge direct path; route 04 uses the north corridor through
n2_3, n3_3 and n4_3, adding 788.85 m of tripinfo route length in these cases.
The returned route alone is not sufficient for success: every row requires
completed matched trips, positive unprotected executed-route energy harm,
normal-route agreement, an eligible alert, a held opportunity before the
accepted diverging commit, and lower protected-attack emitted energy.

The light-jump M8 match depends on holding at 234 s, then rejecting the still
corrupted route-04 proposal at 235 s on an internal junction. This is a
protection-plus-actuator timing effect, not relocalization or clean scoring.
Heavy map-valid M5 similarly proposes route 04 at 247 s, rejected because the
physical EV has already entered an edge absent from that route. Heavy map-valid
M8 makes no route request; its continuing matcher/map gate and opportunity-zone
state must be included in the explanation. Heavy drift M8 eventually accepts
route 01 at 240 s after holding earlier opportunities. The matcher continues
processing corrupted fixes during a hold in all arms. There is no hidden
truth-based reset or rollback. Counterfactual success is conditional on these
specific geometries, detector states, release times and legal-action checks.

### Attribution: separate composite mitigation from detector evidence

|protected_case_id|attack_only_alert_samples_in_interval_before_commit|additional_protected_samples_before_commit|normal_protection_active_at_commit|attack_protection_active_at_commit|protected_normal_physical_truth_identical|
|---|---|---|---|---|---|
|62004_light_jump_protected_M8|4|16|1|1|True|
|62004_heavy_drift_protected_M8|0|0|1|1|True|
|62004_heavy_map_valid_protected_M5|14|23|0|1|True|
|62004_heavy_map_valid_protected_M8|11|11|0|1|True|

The four composite matches are verified under the predeclared matched-trip
criterion: the unprotected attacked arm executes the harmful route, the
protected arm returns to the normal route, has a held opportunity before the
diverging commit, and uses less emitted-state net battery energy than the
unprotected attacked arm. This establishes a composite protection/controller/
actuator outcome, not detector-only causation.

The dimensions are distinct: all four attacked protection arms are active at
the decisive commit, while their paired normal arms are also active for
light-jump and heavy-drift but not for either map-valid case. All four protected
arms finish on route 01 while their unprotected attacked counterparts execute
route 04. Emitted-state net-energy differences are 55.3236 Wh for light-jump
and 65.7609 Wh for each heavy case. These protection, route, and energy
observations do not by themselves establish attack-specific detector causation.

The heavy-drift M8 comparison has **zero attack-only alerts, zero differing alert
samples and zero additional protected samples** from onset through the harmful
226 s commit. Its matched normal-GPS M8 arm was already held at that time and
alerted at the nominal attack onset too. Its complete protected physical truth
is byte-identical to its normal counterpart. The composite benefit is confirmed,
but it is not evidence of attack-specific drift recognition: the normal arm's
false-alarm protection is sufficient to explain the observed hold.

The other three matches have attack-only alert evidence before the harmful
commit: 4 samples for light-jump M8, 14 for heavy map-valid M5, and 11 for heavy
map-valid M8. Attack-only alerts show that detector outputs differed on those
paired traces; they do not prove that the alerts caused the mitigation. The
normal light-jump M8 arm was also protection-active at the decisive 234 s time,
so earlier attack-only alerts did not distinguish the decisive hold. For both
map-valid matches the normal arm was not protection-active at 244 s while the
attacked arm was. That is stronger observational evidence of an
attack-associated protection-state difference, but not a causal intervention.
The subsequent M5 proposal is rejected after the vehicle passes the branch;
M8 makes no route proposal under its matcher/map/opportunity gates. Mitigation
caused by detector activity therefore remains unresolved for all four matches.
A detector-response ablation would be needed to establish necessity or
separate natural false alarms and ordinary gates from attack-triggered
protection; no such ablation was introduced in Phase 7.

## Six unprotected executed-route changes

|case_id|seed|profile|condition|normal_route|attacked_route|delta_net_wh|delta_distance_m|delta_travel_time_s|delta_waiting_time_s|harmful_executed_change|beneficial_executed_change|
|---|---|---|---|---|---|---|---|---|---|---|---|
|62003_light_offset_unprotected_energy|62003|light|offset|m10_route_04|m10_route_01|-55.6383403|-788.85|-52|10|False|True|
|62003_light_map_valid_unprotected_energy|62003|light|map_valid|m10_route_04|m10_route_01|-55.6383403|-788.85|-52|10|False|True|
|62004_light_jump_unprotected_energy|62004|light|jump|m10_route_01|m10_route_04|55.3235809|788.85|54|-2|True|False|
|62004_heavy_jump_unprotected_energy|62004|heavy|jump|m10_route_01|m10_route_04|65.7609119|788.85|69|17|True|False|
|62004_heavy_drift_unprotected_energy|62004|heavy|drift|m10_route_01|m10_route_04|65.7609119|788.85|69|17|True|False|
|62004_heavy_map_valid_unprotected_energy|62004|heavy|map_valid|m10_route_01|m10_route_04|65.7609119|788.85|69|17|True|False|

The denominator 24 is **2 seeds × 3 traffic profiles × 4 attacks**, exclusively
the unprotected energy family, each paired to its same-seed/profile normal run.
There are six reusable normal controls, not 24 independent control trips.
The other 18 pairs have no executed-route change. Four of the six changes
increase emitted energy; two reduce it because seed 62003's normal light-traffic
energy policy chose route 04 and the attacks left route 01 installed. Those
reductions are not detector mitigation and do not establish an optimal policy.
Requested, accepted and executed route identities are separately retained:
sets of requested identities can miss suppressed requests or timing changes;
all timestamped actions are therefore also audited. The first temporal commit
disagreement can exist even when the final route agrees; it is not itself an
executed-route change. The composite criterion separately requires execution
and positive energy harm, preventing that diagnostic from creating a success.

All 96 final attacked/same-family-normal comparisons, including the fixed
baseline and protected families, and all 16 smoke comparisons appear in
`all_attack_normal_pairs.csv`. All 48 final and 8 smoke protected
four-trip comparisons appear in `all_protected_comparisons.csv`, including
neutral and failed rows, not only the four selected examples.

## Both normal-GPS +73.8569689488 Wh protection costs

Run: `m10_phase6_completion_20261116_002_smoke`, seed 62001, light traffic.

|case_id|detector|unprotected_route|protected_route|last_nearby_activation_before_hold_s|branch_hold_times_s|changed_commit_s|unprotected_requests|false_alarm_activations|cost_net_wh|cost_distance_m|cost_travel_time_s|cost_waiting_time_s|
|---|---|---|---|---|---|---|---|---|---|---|---|---|
|62001_light_normal_protected_M5|M5|m10_route_01|m10_route_04|206|210.0|212|210.0:m10_route_01; 268.0:m10_route_01|8|73.8569689|788.85|38|-14|
|62001_light_normal_protected_M8|M8|m10_route_01|m10_route_04|207|210.0,212.0|217|210.0:m10_route_01; 268.0:m10_route_01|4|73.8569689|788.85|38|-14|

There is no attack in these two cases. Temporal false alerts hold a normal
decision opportunity; later GPS matching/compatible-candidate sets allow route
04 to be committed. The result is a genuine additional 788.85 m and 38 s, with
73.8569689488 Wh more emitted energy per protected trip. The two equal costs
are not independent physical effects: both protected arms execute the same
long route in the same seeded traffic. `key_case_timelines.csv` records every
fix near each decisive branch, every hold/activation/resume and all requests,
with the corresponding truth road logged solely for offline explanation.
All 18 normal protected/unprotected comparisons are in
`all_normal_protection_costs.csv`. Smoke has 6, two nonzero; final has 12,
all zero route/distance/time/energy differences despite 79 false activations.
Zero trip cost does not mean zero false alarms or zero suppressed opportunities.

## Aggregates and explicit denominators

By detector (each row's evaluated_comparisons includes neutral outcomes):

|stage|detector|evaluated_comparisons|unprotected_harmful|attack_interval_alert_before_commit|strict_criterion_match|
|---|---|---|---|---|---|
|final|M5|24|4|6|1|
|final|M8|24|4|6|3|
|smoke|M5|4|0|0|0|
|smoke|M8|4|0|0|0|

By attack:

|stage|condition|evaluated_comparisons|unprotected_harmful|strict_criterion_match|
|---|---|---|---|---|
|final|drift|12|2|1|
|final|jump|12|4|1|
|final|map_valid|12|2|2|
|final|offset|12|0|0|
|smoke|drift|2|0|0|
|smoke|jump|2|0|0|
|smoke|map_valid|2|0|0|
|smoke|offset|2|0|0|

By traffic:

|stage|profile|evaluated_comparisons|unprotected_harmful|strict_criterion_match|
|---|---|---|---|---|
|final|heavy|16|6|3|
|final|light|16|2|1|
|final|no_traffic|16|0|0|
|smoke|heavy|2|0|0|
|smoke|light|2|0|0|
|smoke|no_traffic|4|0|0|

By seed:

|stage|seed|evaluated_comparisons|unprotected_harmful|strict_criterion_match|
|---|---|---|---|---|
|final|62003|24|0|0|
|final|62004|24|8|4|
|smoke|62001|8|0|0|

Joint detector/attack/profile/seed strata and unprotected-route aggregates are
separate CSVs. Independent detector confusion tables include TP/FP/TN/FN,
eligible attack/normal samples, excluded fixes, event counts and detection.
Pooled FPR/recall use pooled count denominators, not an unweighted average of
per-trip rates. Detector aggregations retain controller family because routes
and hence GPS streams can diverge. Offline other-arm diagnostics were not
operational alerts. Repeated observations, shared controls and reused traffic
are not independent statistical replications. No confidence interval, p-value,
population success probability or superiority claim is warranted by two seeds.

## Causality, frozen parameters and matching

The operational stream has exactly time_s, vehicle_id, gps_x_m, gps_y_m.
The audit reproduces both detectors and protection from this stream alone,
with chronological prefix tests and no boundary resets. Coordinates are SUMO
local meters; timestep is 1 s, per-axis Gaussian noise sigma is 3 m. All
recorded seeded draws reproduce. Attacks alter delivered GPS, never physical
position. Map-valid attacker construction does use simulator distance/current
truth in its privileged generator, suppresses lateral noise and retains boundary
jumps/junction gaps; this is not a deployable attacker realism result.

Policy scoring uses only the delivered-GPS map estimate, static road inventory
and assumed current roadside aggregate feed. Ground-truth position/current edge
and executed prefix are read only by the sensor generator, logger and separate
actuator validation. Current vehicle counts/mean speeds/halts are ideal sensor
assumptions backed by SUMO aggregate getters; they are not independent production
instrumentation. Independent cost recomputation checks all supplied fields,
no future feed timestamp, GPS-derived prefix compatibility and every saved
candidate value. Legal-action acknowledgment is an explicitly allowed truth
boundary; it is not a score repair. No labels, ground-truth error, true position,
future trajectory, realized future energy or future traffic enter scoring.

All saved smoke/final source hashes agree with the current frozen historical
sources; detector thresholds agree with normal calibration and persistence
selection. Coefficients are frozen Phase 5 values:
`{'remaining_km': 21.82580237617879, 'aero_km': 0.0, 'signal_count': 6.653020081709315, 'travel_hours': 1866.8850272515836}`. Full thresholds/provenance are in
provenance_audit.json. M5 is the Stage 2A paired threshold subset, not the earliest
single-trip M5. The M8 implementation clears after three eligible fixes with
the hit-window below trigger count, which is not exactly its docstring's three
raw-clean fixes. Actual semantics are independently reproduced, not silently
changed. Protection adds its own five eligible non-alert fixes for release.

Phase 5 split seeds: {'training': [51001], 'validation': [51002], 'test': [51003, 51004]}; smoke: [62001];
final: [62003, 62004]; detector calibration:
[2101, 2102, 2103, 2104, 2105, 2106]. Sets are disjoint.
Detector validation 2201–2206 and reserved historical final seeds 1301/1302 in
`config/m8_stage2a.yaml` are also disjoint; see additional_seed_separation.json.
Derived traffic,
GPS and attack seeds independently match SHA-256 derivation. Every comparison
has the same simulation/traffic/noise seeds, schedule hash, EV departure and
initial route; protected/unprotected attacked arms share attack seed.
Normal/attacked same-family physical/GPS prefixes match before onset. The fixed
baseline's truth is byte-identical under observation attacks. Shared noise draws
do not make GPS means or traffic interactions identical after physical divergence.
The same road inventory appears in model training and evaluation: this is a
held-out-trip/seed experiment, not held-out-route generalization or intensity transfer.
Saved hashes verify consistency/lineage, but cannot independently prove historical
wall-clock freeze ordering. No model refit or parameter change was made here.

## Terminal battery gap and classification uncertainty

Every expected native-time EV battery sample is present, unique and finite;
signed increments sum to consumed-minus-regenerated Wh and agree with charge
drop at every emitted state. Arrival is confirmed in tripinfo; incomplete trips
and missing samples are rejected, never credited as energy savings. Native XML
time t corresponds to live truth time t+1. Last XML battery time is one second
before tripinfo arrival; the known gap remains and is not filled by this audit.

|evidence_case|absolute_emitted_difference_wh|signed_terminal_bound_per_trip_to_guarantee_sign_wh|equivalent_abs_terminal_power_bound_kw|max_observed_abs_one_second_wh|sign_survives_empirical_envelope|protected_last_speed_mps|unprotected_last_speed_mps|protected_last_sample_wh|unprotected_last_sample_wh|
|---|---|---|---|---|---|---|---|---|---|
|62004_light_jump_protected_M8|55.3235809|27.6617905|99.5824456|15.5268145|True|13.89|13.89|0.898684297|0.898684297|
|62004_heavy_drift_protected_M8|65.7609119|32.880456|118.369641|19.7751819|True|13.6801785|13.89|11.659449|0.898684297|
|62004_heavy_map_valid_protected_M5|65.7609119|32.880456|118.369641|19.7751819|True|13.6801785|13.89|11.659449|0.898684297|
|62004_heavy_map_valid_protected_M8|65.7609119|32.880456|118.369641|19.7751819|True|13.6801785|13.89|11.659449|0.898684297|
|62001_light_normal_protected_M5|73.8569689|36.9284845|132.942544|15.4567026|True|13.89|11.387084|0.898684297|1.894912|
|62001_light_normal_protected_M8|73.8569689|36.9284845|132.942544|15.4567026|True|13.89|11.387084|0.898684297|1.894912|

For observed difference D, if each missing signed terminal contribution is
bounded in magnitude by B Wh, its paired differential is bounded by 2B; D's
sign is guaranteed only for B < abs(D)/2. The table gives the break-even bound
and its one-second power equivalent. Using the largest **observed** per-step
magnitude is an empirical sensitivity scenario, not a certified physical cap.
The saved vehicle file's maximumChargeRate is a charging parameter, not a proven
traction/regeneration bound. All relevant final observed terminal speeds and
last-step energies are close or equal, supporting a small-error interpretation,
but an unknown final contribution cannot be certified from absent data alone.
Thus none of the four **emitted-state** classifications changes; complete-trip
net-energy classifications remain conditional. A sufficiently large opposite
terminal differential could mathematically reverse the sign. Do not write
that the full-trip sign is unconditionally proven or that the missing sample
has been recovered. No synthetic terminal energy is added. This is a stated
measurement limitation, not a missing source file or fabricated completion.

## Map matching, actuator rejection, signals and traffic

The 25 m gate is unchanged. Failures are counted against input samples per trip
in raw_trip_audit.csv, including many normal failures after matcher loss. A
map-valid false corridor can still be incompatible with the controller's
topology-constrained current prefix; map-valid does not mean the matcher accepts
it. Some attack consequences are suppressed by the ordinary gate or actuator
without detector help, so alarms or retained routes alone are not mitigation.

key_case_timelines.csv and first_physical_divergence.csv distinguish held
opportunities from physical divergence. energy_and_stops_by_edge.csv allocates
emitted energy and stopped samples by actual road, including internal junctions;
all_attack_normal_pairs.csv includes waiting-time and time-loss differences.
The alternate route changes distance and signal exposure, while traffic affects
queues, braking and regenerative energy. signal_entry_context.csv reconstructs
the unchanged static signal program at both t and t-1 to disclose clock ambiguity;
it is not a missing live signal log. The route scorer uses fixed expected
signal delay, not actual future signal/traffic outcomes. Extra distance,
different signal arrivals and traffic interactions plausibly explain energy
consequences, but there is no factorial signal/traffic intervention that isolates
their individual contributions. Do not attribute every Wh solely to distance or
claim that signal timing or queues have been causally separated.

## Safe, unsafe and premature Master's-report claims

|Status|Claim or wording|
|---|---|
|Safe|In this frozen local SUMO matrix, 6/24 unprotected attacked/control pairs changed executed routes and 4/24 increased emitted-state net battery energy.|
|Safe|Four of 48 detector-protected comparisons met the stated composite criterion; these are three unique attack scenarios on one of two final seeds, with shared controls.|
|Safe|M5 matched 1/24 and M8 3/24 across all protected attacks; conditional on four harmful scenarios, the counts are 1/4 and 3/4.|
|Safe|Protection can incur false-alarm costs: two smoke normal-GPS runs used 73.8569689488 Wh more over emitted states; all 12 final normal-protection comparisons had zero trip-cost differences.|
|Safe|Some benefits depend on delay plus actuator rejection or map/decision gating; they do not demonstrate recovered true location.|
|Safe|Three composite-match traces contain attack-only alert samples (4, 14, and 11); this is evidence of attack-specific alert output, not proof the alerts caused route prevention.|
|Safe|The heavy-drift M8 composite match had the same pre-commit alert/protection trajectory as its normal control; it is not evidence of attack-specific drift recognition.|
|Conditional|The two map-valid cases show attacked protection active and normal protection inactive at 244 s; this association is consistent with attack-related protection but does not establish detector-caused mitigation.|
|Unresolved|For all four composite matches, whether attack-specific detector activity was necessary for the route/energy outcome; there was no detector-response ablation.|
|Conditional|The observed energy differences likely persist over full trips only under an explicit sufficiently small terminal-differential assumption; the final second was not measured.|
|Unsafe|The detectors prevented all harmful spoofing, proved spoofing from every alert, or repaired GPS localization.|
|Unsafe|All four composite matches demonstrate successful attack-specific detection causing the prevented route change.|
|Unsafe|Four independent attacks were successfully mitigated, or 4/48 is a population success probability.|
|Unsafe|Every spoofed GPS manipulation increases energy, or any requested/rejected reroute proves executed harm.|
|Unsafe|Missing/incomplete trips save energy, the terminal gap is zero, or a charging-rate parameter certifies missing traction energy.|
|Premature|M8 is statistically superior to M5, is deployable, produces general energy savings, or has an acceptable universal false-alarm rate.|
|Premature|Results generalize to unseen road networks/routes, other attack intensities/timings, realistic GNSS propagation or real EVs.|
|Premature|Signal timing, congestion, extra distance and detector specificity have been independently causally identified.|

## Reproducibility, commands, tests and preservation

Reproduction selected the union of complete counterfactuals behind the four
matches and both false-cost cases: 15 unique trips, not a new matrix.
The pre-run plan and estimate are in reproduction_plan.json. Each repeat has a
new Phase 7 path, reuses preserved input XML/schedules/seeds/frozen settings and
matches 17 deterministic artifacts byte-for-byte, including GPS, truth, labels,
detector states, protection, decisions, costs, feeds, actions, commitments and
summary. XML/log headers and absolute command paths are not claimed byte-identical.
New battery XML is also reparsed independently. Reproducibility is verified on
the current local toolchain, not another SUMO version or a clean clone without
ignored historical inputs. Required installed dependencies are available; none
was installed. SUMO 1.28.0, Python 3.14.6, NumPy 2.5.4 and PyYAML 6.0.3 were observed.

Commands from the nested project root:

```powershell
sumo --version
python -B -m unittest discover -s tests -p test_m10_phase7.py -v
python -B -m src.experiments.m10_phase7 --run-id m10_phase7_audit_20261116_001 --prepared-baseline --repeat-critical
$env:M10_PHASE7_RESULTS='reports/m10/phase7/m10_phase7_audit_20261116_001'
python -B -m unittest discover -s tests -p test_m10_phase7.py -v
```

The actual run used a separately prepared pre-edit SHA-256 baseline. For a
repeat, omit --prepared-baseline and use a new ID; occupied outputs are refused.
During this session the attribution helper was run separately while the main
audit was in progress:
`python -B -m src.experiments.m10_phase7_attribution --audit-run reports/m10/phase7/m10_phase7_audit_20261116_001`.
The completed runner now includes that same calculation automatically; do not
repeat the helper into an occupied output directory.
The runner automatically executes the last test command with the result path
set. Exact executable/test command: `['C:\\Users\\Rolly\\AppData\\Local\\Programs\\Python\\Python314\\python.exe', '-B', '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_m10_phase7.py', '-v']`. Initial unit-only testing skipped
measured acceptance until outputs existed. Final test log:

```text
test_aggregate_includes_neutral_and_failed_denominators (test_m10_phase7.Phase7Tests.test_aggregate_includes_neutral_and_failed_denominators) ... ok
test_attack_specific_alert_does_not_require_an_additional_commit_hold (test_m10_phase7.Phase7Tests.test_attack_specific_alert_does_not_require_an_additional_commit_hold) ... ok
test_bad_pairing_and_alignment_are_rejected (test_m10_phase7.Phase7Tests.test_bad_pairing_and_alignment_are_rejected) ... ok
test_complete_battery_and_missing_zero_energy_sample (test_m10_phase7.Phase7Tests.test_complete_battery_and_missing_zero_energy_sample) ... ok
test_duplicate_battery_sample_and_charge_mismatch (test_m10_phase7.Phase7Tests.test_duplicate_battery_sample_and_charge_mismatch) ... ok
test_independent_detector_prefix_and_leakage (test_m10_phase7.Phase7Tests.test_independent_detector_prefix_and_leakage) ... ok
test_measured_audit_denominators_matches_and_reproducibility (test_m10_phase7.Phase7Tests.test_measured_audit_denominators_matches_and_reproducibility) ... ok
test_occupied_run_refused_without_changes (test_m10_phase7.Phase7Tests.test_occupied_run_refused_without_changes) ... ok
test_post_attack_hold_can_prevent_delayed_consequence (test_m10_phase7.Phase7Tests.test_post_attack_hold_can_prevent_delayed_consequence) ... ok
test_preexisting_normal_alarm_not_attack_specific_detection (test_m10_phase7.Phase7Tests.test_preexisting_normal_alarm_not_attack_specific_detection) ... ok
test_protection_preserves_state_through_ineligible_fixes (test_m10_phase7.Phase7Tests.test_protection_preserves_state_through_ineligible_fixes) ... ok
test_recovery_only_alert_not_strict_match (test_m10_phase7.Phase7Tests.test_recovery_only_alert_not_strict_match) ... ok
test_rejected_request_and_incomplete_trip_not_mitigation (test_m10_phase7.Phase7Tests.test_rejected_request_and_incomplete_trip_not_mitigation) ... ok
test_valid_mitigation_requires_all_four_counterfactuals (test_m10_phase7.Phase7Tests.test_valid_mitigation_requires_all_four_counterfactuals) ... ok

----------------------------------------------------------------------
Ran 14 tests in 0.273s

OK
```

Tests cover independent causal prefixes and leakage rejection, protection state,
key alignment, counterfactual matching, charge balance and missing zero-energy
samples, recovery-only alarms, legitimate persistent post-attack holds, route
rejections, all four comparison components, neutral denominators, occupied-run
refusal and measured whole-matrix/reproduction acceptance. No unrelated full
M0–M9 suite was rerun: historical code remains untouched, and independent Phase 7
recomputation exercises all original Phase 6 trips and both detector streams.

Preservation: {'protected_files': 18987, 'changed_or_missing': [], 'scope': 'All pre-existing non-Git outer-workspace files including all M0-M9 and M10 Phases1-6 outputs; no baseline exemptions'}. The baseline was captured before Phase 7 source or
documentation edits and covers both workspace copies and every pre-existing
M0–M9/M10 Phase 1–6 source, config, output and report, without baseline exemptions.
Only new Phase 7 files were created. New scoped README.md/TASKS.md in this run
replace edits to historical trackers. The incomplete older 20261115 Phase 6
directory remains untouched and was not silently treated as valid data.

## Confirmed, conditional and unresolved; stop

Confirmed: raw emitted-state sums, valid arrivals, original published counts,
correct matching/denominators, all four component matches, both false costs,
current detector/model/source consistency, causal observable-score boundaries,
and selected whole-trip reproducibility. No primary count correction was required.
Corrected interpretations: four matches are not four independent attacks;
the drift benefit can arise from unchanged normal false-alarm protection and
the light-jump normal control is also held at the critical commit;
2/6 route changes are energy reductions; some prevention relies on actuator/map
gates; no observed final false-alarm cost does not mean no false alarms; the
full-trip energy sign is not certified by a terminal-gap assumption or charging cap.
Conditional: complete-trip energy signs, detector-specific causal attribution,
and robustness to release/branch/signal timing. Unresolved: the unmeasured final
energy contribution, external-validity/performance uncertainty, unlogged exact
live signal states, historical wall-clock freeze chronology, and deployment
latency (prefix recomputation is not a production latency benchmark).
No missing required raw file or incompatible source was hidden. Had such a
blocker occurred, the runner would stop and retain a blocker report rather than
manufacture findings. **Phase 7 stops here. No new routing policy or Master's
report change is included.**
