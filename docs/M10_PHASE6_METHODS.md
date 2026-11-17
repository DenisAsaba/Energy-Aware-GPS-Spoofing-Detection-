# M10 Phase 6: live observation intervention and frozen protection

Phase 6 only. All prior sources, experiments, Master's report and outputs are
preserved. New config is `config/m10_phase6.yaml`; integration, causal response,
attacker and offline metrics modules are `src/experiments/m10_phase6*.py`.
Tests: `tests/test_m10_phase6.py`. Results use fresh directories under
`reports/m10/phase6/<run_id>/`, with their own SESSION_REPORT.md and TASKS.md.

## Inspect, freeze and run

Actual Phase 3/4/5 implementations and validation reports were inspected. Phase 5
has ten accepted/completed legal suffix probes and explicit rejection semantics,
so its actuator can support the integration. Its severe map-matching limitations
are retained, not silently fixed. No historical detector/controller is edited.

The Phase 5 frozen model is reused, with its original decision radius 30 m and
map-distance gate 25 m. Existing Phase 4 M5/M8 adapters and frozen Stage 2B settings
are used without tuning. Hashes verify Phase 5 settings/source/model against the
validated run and detector settings against normal-only Stage 2A calibration and
validation-selected persistence. All settings, source hashes, attack settings,
hold/resume policy and seed ranges are frozen before smoke/final simulations.

From the nested project root:

```powershell
sumo --version
python -B -m unittest discover -s tests -p test_m10_phase6.py -v
python -B -m src.experiments.m10_phase6 --stage smoke --run-id YOUR_NEW_SMOKE_ID
$env:M10_PHASE6_RESULTS='reports/m10/phase6/YOUR_NEW_SMOKE_ID'
python -B -m unittest discover -s tests -p test_m10_phase6.py -v
# Only with a passing smoke gate and unchanged frozen provenance:
python -B -m src.experiments.m10_phase6 --stage final --smoke-run reports/m10/phase6/YOUR_NEW_SMOKE_ID --run-id YOUR_NEW_FINAL_ID
```

Dependencies are existing Python/NumPy/PyYAML/Matplotlib/SUMO/TraCI/sumolib.
No installation is performed. Verification:
`python -B -c "import numpy,yaml,traci,sumolib; print(numpy.__version__,yaml.__version__,traci.__file__,sumolib.__file__)"`.
All creation is exclusive; repeating an occupied ID is refused before writes.
Historical non-Git file hash scans can take several minutes.

## Interface, clock and intervention

Live pipeline is simulator sensor generator -> normal GPS -> observation attack
-> exact delivered GPS stream -> causal detector/protection -> GPS matcher and
Phase 5 energy scoring -> separate actuator validation -> executed trajectory.
No physical move, speed command or attack-conditioned route selection is used.
Candidate route scores do not consume truth, labels, future traffic/energy or
detector metadata other than the separate explicit protection gate.

GPS uses compiled SUMO local X/Y meters; timestamps advance one second. Phase 3
offline time begins at native battery timestamp zero for immediate departure.
Phase 5 live GPS uses TraCI time and scheduled EV departure 120 s. Phase 6 fixes
the attack clock in advance as `live_time - (scheduled_departure + step)` = t−121.
Thus the existing [60,120) s attacks become live [181,241) s, and the existing
[90,95) s jump becomes [211,216) s. No future decision time or observed test result
is used to align onset. Delayed insertion, if any, is recorded rather than used
to move the attack. Native battery output clock remains t−1, recorded separately.

All arms use the same independent Gaussian 3 m per-axis noise and .15g GPS
serialization. This retains Phase 3 serialization, whereas Phase 5 stored full
round-trip floats; paired normal controls use the identical Phase 6 convention.
Offset/jump/drift magnitudes, bearings, cap and first sampled drift increment are
unchanged. Compass 0 north (+Y), 90 east (+X). Map-valid false fixes lie on the
same compiled eastbound row-3 corridor. Their longitudinal progress uses current
simulator distance plus current GPS longitudinal error solely in the privileged
synthetic attacker. Lateral noise suppression, skipped internal junction gaps,
initial random progress and clamping remain disclosed. Map validation follows
serialization; jumps and implied-speed artifacts are retained, not smoothed.

Truth is confined to sensor/attacker generation, actuator validity and offline
outcomes. The delivered CSV is strictly four columns. Its byte-identical
controller_inputs.csv sidecar proves that the controller sees the same stream
as the detector. Attack labels, normal GPS, truth, detector state, response state,
controller state and actual actions/edges remain separate files.

## Families, commitments and response

- Fixed shortest: initial route 01, no GPS-driven replanning or detector response.
- Unprotected energy: unchanged Phase 5 observer/candidate energy scoring.
- Protected M5: same policy with live frozen M5 gate.
- Protected M8: same policy with live frozen M8 gate.

Protected arms recompute the selected historical adapter on the complete growing
observed prefix at each fix; state is therefore preserved exactly, without a
new streaming rewrite. No future row is present. Each live result is checked
against the final causal complete-pass result. M8's actual historical k-of-n/
clear-counter semantics are reused, including the previously disclosed difference
from its raw-clean prose description. First fix is ineligible; rolling features
have their original warm-up availability without extra exclusions.

For diagnostics, both detector state streams are saved for every arm. The other
detector and the unprotected/fixed-arm detector outputs are computed offline,
causally per sample, and do not affect route decisions. This computational
implementation is not a real-time latency/deployment claim.

An eligible predicted alert holds the last legally committed route immediately
before scoring that fix. Resume requires five consecutive eligible non-alert
predictions; a new alert resets the count and ineligible fixes do not advance
it. This uses detector predictions, not attack labels or raw-anomaly cleanliness.
There is no attack-boundary reset. The matcher continues consuming delivered
GPS during protection, so stale/corrupted progress can persist after release.
Holding is not relocalization or rollback of a harmful route already committed.
Suppressed opportunities do not consume a branch node; release can allow a later
decision only if its GPS location still falls in that zone.

Only acceptance of a selected proposal updates route commitment. The Phase 5
actuator reads actual current edge/executed prefix only after selection to accept
or reject a requested legal suffix. No findRoute oracle, alternative selection,
score correction or truth-based matcher recovery occurs. Rejected actions retain
the installed route; completed edge sequences must match the last accepted full
route. Initial route 01 is the previously validated legal baseline.

## Bounded plan and stop gate

Smoke seed 62001 is separate from Phase 5 seeds. No-traffic conditions are normal,
offset and jump; light conditions normal and drift; heavy conditions normal and
map-valid. All four arms run: **28 matrix trips**, with twelve reusable matched
normal controls and sixteen attack trips. Three frozen smoke cases are repeated
independently, including M5 offset, M8 map-valid and a normal unprotected case:
**31 planned smoke simulations** including repeats. Initial allowance is 15 s
per matrix trip (420 s), plus repeats, hash scans and validation; actual timings
are recorded rather than claimed in advance.

Smoke passes only if all trips are valid/completed and an unprotected attacked
run either requests a route identity absent from its paired normal requests or
executes a different full edge sequence. Missing requests, timing changes or
detector alerts alone do not pass. Requested-only effects may be rejected and
do not establish physical harm. If no such route differences occur, STOP before
the final matrix; do not change attacks, decision timing, model or thresholds.

With a passing smoke, the predeclared final is seeds 62003/62004 × three profiles
× five conditions × four arms = **120 additional trips**, in a separate fresh
directory. Its prior smoke path/provenance/gate must verify exactly. Record and
communicate estimated cost from measured smoke time before starting it. The
maximum planned total is 151 simulations, with no severity search or positive-
result tuning. Every final attacked arm has a matched same-family normal run.

Traffic/noise/attack seeds use separate SHA-256-derived streams. Family/condition
do not change traffic or normal-noise seeds; family does not change attack seed.
All pairs share schedule XML, simulation seed, model, EV, signals and departure.
Different decisions may cause subsequent physical/GPS/traffic divergence even
with identical noise draws. Demand profiles/rates and 120 s warm-up stay Phase 5's.

## Outcomes and interpretation

Each completed matched pair reports net emitted-state Wh, distance, travel time
and arrival. Incomplete trips/missing battery output have null paired deltas,
never claimed savings. Fixed-baseline truth traces must be byte-identical across
observations, demonstrating observation-only isolation without a causal route
action. Attempted proposals, accepted/restated/changed routes, executed edge
differences, alerts, response activations and holds are counted separately.

Normal false-alarm response cost compares protected normal to unprotected normal
under the same seeds/profile. Report false activations, held samples, suppressed
opportunities and physical deltas. A lower normal cost is not spoofing mitigation.
Map-gate failures and their sample denominators are reported by arm/condition/
profile/seed, especially under spoofing. Ordinary map-gate suppression is not
credited as detector protection.

Conservative mitigation success requires four valid matched runs, an unprotected
executed route difference with increased net Wh >1e-5, protected attack executing
the unprotected normal route, protected normal sharing that route, an eligible
attack-interval alert and suppressed opportunity before the diverging unprotected
commit, and lower protected attack Wh. Every component is reported separately.
This is a restrictive descriptive accounting rule, not a universal definition
or proof of deployment efficacy. Late alerts or mere holds do not demonstrate
prevention. Historical detector confusion metrics/delays are joined offline by
exact sample keys, never fed back to the policy.

Consumed/regenerated Wh come from signed battery output and net is their
difference, checked against charge drop. The **one-second terminal battery gap
is preserved**; no missing arrival state or energy is synthesized. Full-trip time
and distance are tripinfo values, distinct from GPS-estimated distance.

Small seed counts, uncalibrated EV/model, ideal roadside coverage, fixed onset/
intensity, naïve GPS matching, map-valid artifacts and state contamination limit
claims. The final matrix may legitimately remain unrun after a no-effect smoke.
No Master's report edit, installation, Git operation or physical GPS activity.
Stop after Phase 6 and document observed results/blockers in SESSION_REPORT.md.
