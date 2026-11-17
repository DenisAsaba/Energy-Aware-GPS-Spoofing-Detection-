# M10 Phase 4: frozen GPS-only detector transfer

Scope: measure unchanged M5/M8 on the completed Phase 3 observations. No fitting,
threshold selection, simulation, navigation actions, mitigation or energy claims.
Historical README/TASKS files are preserved; this additive runbook and the run's
TASKS.md record this explicitly authorized phase.

## Reproduce

From the nested `Energy-Aware-GPS-Spoofing-Detection-` project directory:

```powershell
python -B -m unittest discover -s tests -p test_m10_phase4.py -v
python -B -m src.experiments.m10_phase4 --config config/m10_phase4.yaml --run-id YOUR_UNIQUE_RUN_ID
$env:M10_PHASE4_RESULTS='reports/m10/phase4/YOUR_UNIQUE_RUN_ID'
python -B -m unittest discover -s tests -p test_m10_phase4.py -v
```

The measured acceptance test is skipped only if its environment variable is
absent. Output creation uses exclusive modes; repeat commands require fresh IDs.
The existing historical-file hash scans can take several minutes. Required local
dependencies are Python, NumPy, PyYAML, Matplotlib (historical M5 import) and
SUMO's sumolib (offline intersection context). No installation is performed.
Verification: `python -B -c "import numpy,yaml,matplotlib,sumolib; print(numpy.__version__,yaml.__version__,matplotlib.__version__,sumolib.__file__)"`.
No SUMO executable or TraCI process is started by this phase.

## Frozen provenance and causality

`config/m10_phase4.yaml` references the reviewed `config/m8_stage2b.yaml` paired
detector settings. Exact values are checked against the existing
`reports/m8/stage2a/m8_stage2a_repro_04/calibration.json` and its validation-only
`validation_selection.json`. Their hashes, detector source hashes, calibration
seed list and thresholds are saved in `threshold_provenance.json`.
M5 uses the matched Stage 2A M5 threshold subset, as in Stage 2B; it does not use
the earlier M5 single-trip calibration. No M10 sample is used for fitting or
selection. This is frozen transfer evaluation, not a newly calibrated M10 model.

The M10 adapter accepts only a four-column GPS CSV, detector name and frozen
settings. Extra columns (including truth, route and label fields) are rejected
for both detectors. Timestamp and X/Y must be finite; per-vehicle fixes must
advance exactly one second. Vehicle ID only indexes independent temporal state.
Route/profile/case IDs are reporting keys outside prediction. Source validation
necessarily reads labels first to inspect the requested dataset; these values
are never passed to either adapter. During evaluation, all 300 prediction files
are persisted before labels/truth are opened for scoring or context annotation.

M5 calls historical `extract_gps_features` and `apply_temporal_thresholds`.
It thresholds speed (m/s), absolute speed change (m/s), and compass bearing
change (degrees) with strict `>` OR rules. Heading uses atan2(dx,dy): 0 north,
90 east. Zero displacement has undefined heading. First fix initializes state
and is excluded; second fix has speed but no speed/heading change yet.

M8 calls historical `extract_m8_features` and `apply_m8_thresholds`. It adds
absolute acceleration (m/s²), and the absolute difference between displacement
speed over four intervals and the median of four prior eligible GPS speeds.
Acceleration first appears at index 2; rolling consistency at index 5 (zero-based
indices in a valid trace). Missing rolling features do not make the entire fix
ineligible: the available rules are used. There is no extra five-fix exclusion.
No future GPS fix, truth position, motion signal, label or map is a detector input.

M8 persistence remains exactly the implementation: 2 hits in 5 eligible fixes
sets or refreshes the alarm and resets a counter. Otherwise, an active alarm's
counter increments and clears at 3. This is not equivalent to counting three
raw-clean fixes: a lone raw hit below 2-of-5 can increment the counter, and old
hits can refresh it. The historical docstring's raw-clean description is less
precise than the code. Nothing is silently corrected. The saved states expose
historical raw rules, hit count, final alarm, feature availability and adapter
alarm onset/clear transitions. Historical internal counters not returned by the
API are not fabricated. State resets independently for every observation case.

## Metrics and event definitions

All rates use eligible matched observations; ordered keys must match exactly,
with no silent dropping/intersection joins. Confusion counts and eligible attack,
normal, input and excluded denominators are explicit. Undefined ratios are null
(blank in CSV). Precision=TP/(TP+FP), recall=TP/(TP+FN),
F1=2TP/(2TP+FP+FN), FPR=FP/(FP+TN).

Normal-condition FPR is the primary false-alarm estimate, using 30 normal trips
once per detector. Attack-case FPR includes their inactive pre/post periods;
those rows are paired repeats of the same physical/noisy baseline and can have
post-attack detector-state contamination. Do not pool five conditions as five
independent normal experiments. Conditions, routes and profiles have separate
summaries, and every route/profile/condition/detector combination has case metrics.

Each attacked case has one configured half-open event. An event is detected if
any eligible active sample has an alarm; a pre-existing alarm at onset counts
under this conventional definition but is separately disclosed. Delay is first
active alarm time minus configured onset, null for a missed event. A separate
new-alarm delay requires a 0-to-1 transition during the event. Before/during/after
sample counts, eligible denominators and alarm-onset counts are retained.
An after-only alert does not detect the active event. Carry-in alarms do not
establish attack recognition.

Map-valid attacks receive exact onset/recovery sample counts and predeclared
12-second boundary windows. Stable false-corridor interval is [72,108) s,
excluding 12 s at each end of [60,120). This descriptive guard was fixed before
running Phase 4, exceeds the nominal combined short detector memories, and is
not a proof of complete independence from earlier alarm state. Stable raw
anomalies, alarm samples, new alarm onsets, event counts, and paired normal GPS
alarms are reported separately. Segment windows overlap (exact boundary samples
are subsets of boundary windows); they must not be summed as disjoint intervals.
Stable alerts alone do not establish awareness of false road membership: neither
detector reads a map. Jitter, geometry gaps and ordinary speed variability remain.

## Offline false-alert context

Only after prediction, annotations use Phase 3 truth in the same native clock:
intersection if road ID is internal or truth position is within 20 m of a grid
junction; stopped if simulator speed <=0.1 m/s; boundary-near if within 12 s
(inclusive) of onset or recovery. Stop cause is not inferred: signals and
interactions can both stop the vehicle, including in no-background-traffic runs.
These truth-derived flags are privileged descriptive evaluation context, never
features. Context groups overlap. Counts and denominators show association,
not causal attribution of false alarms. `false_alert_samples.csv` retains keys
and context for every eligible inactive alarm.

## Outputs and limitations

Only new `reports/m10/phase4/<run_id>/` results are created. Each case stores
separate detector `predictions.csv`, `eligibility.csv`, `detector_states.csv`,
plus separate `evaluation_labels.csv` and `context_annotations.csv` sidecars.
Run-level outputs include source validation/manifest, config and environment,
threshold provenance, case/event metrics, condition/profile/route/route-profile
summaries, map segment/summary, false-alert context/summary and individual
false-alert keys, validation and preservation hashes. The session report records
measured results and test outcomes. There is no combined per-sample operational
input file containing truth and labels.

The 150 cases share 30 physical trips and use one simulation seed, one normal
GPS realization per trip and fixed attack settings. No statistical independence,
confidence intervals, cross-version reproducibility, deployment performance or
severity-transfer claim follows. Constant shifts and slow drift can appear
temporally normal. M8 alarm persistence can inflate sample recall or post-attack
false alerts without adding independent attack evidence. Map-valid boundary
jumps are conspicuous artifacts, not proof of stable-corridor detection.
The one-second terminal battery measurement gap remains unchanged: no terminal
arrival state or energy is synthesized. There are no energy or routing outcomes
to attribute to these detectors in this phase. Stop after Phase 4.
