"""Offline paired outcomes; truth and labels never flow back to live policies."""
from __future__ import annotations

import json
from pathlib import Path

from src.experiments.m10_phase1 import write_json
from src.experiments.m10_phase3 import read_csv, sha
from src.experiments.m10_phase4 import csv_new, confusion, event_metrics


def identity(row: dict, family: str | None = None, condition: str | None = None) -> tuple:
    return row['stage'], row['seed'], row['profile'], condition or row['condition'], family or row['family']


def compare(attack: dict, normal: dict) -> dict:
    for field in ('stage', 'seed', 'profile', 'family', 'traffic_seed', 'gps_seed', 'traffic_sha256'):
        if attack[field] != normal[field]:
            raise ValueError(f'Invalid matched normal control: {field}')
    valid = bool(attack['valid_completed_trip'] and normal['valid_completed_trip'])
    return {'paired_valid_completed': valid, 'executed_route_difference': attack['executed_edges'] != normal['executed_edges'],
            **{f'delta_{field}': attack[field]-normal[field] if valid else None for field in ('net_wh', 'distance_m', 'travel_time_s')}}


def evaluate_results(out: Path, results: list[dict]) -> dict:
    indexed = {identity(r): r for r in results}
    if len(indexed) != len(results):
        raise ValueError('Duplicate experiment case')
    comparisons, detector_metrics, false_costs, mitigations = [], [], [], []
    fixed_checks = []
    for row in results:
        target = out/row['relative_directory']
        metadata = {k: row[k] for k in ('stage', 'seed', 'profile', 'condition', 'family')}
        labels = read_csv(target/'attack_labels.csv')
        scored_labels = [{**r, 'onset_s': r['onset_live_s'], 'offset_exclusive_s': r['offset_exclusive_live_s']} for r in labels]
        for name in ('M5', 'M8'):
            states = read_csv(target/f'detector_states_{name}.csv')
            predictions = [{**p, 'eligible': int(p['eligible']), 'predicted_attack': int(p['predicted_attack']) if p['predicted_attack'] != '' else '',
                            'alarm_onset': int(p['alarm_onset'])} for p in states]
            detector_metrics.append({**metadata, 'detector': name, **confusion(predictions, scored_labels),
                                     **event_metrics(predictions, scored_labels, 12.)})
        if row['condition'] == 'normal':
            if row['family'].startswith('protected_'):
                unprotected = indexed[identity(row, family='unprotected_energy')]
                valid = row['valid_completed_trip'] and unprotected['valid_completed_trip']
                false_costs.append({**metadata, 'paired_valid_completed': valid,
                    'false_alarm_protection_activations': row['protection_activations'], 'protected_samples': row['protected_samples'],
                    'suppressed_decision_opportunities': row['suppressed_decision_opportunities'],
                    'executed_route_difference': row['executed_edges'] != unprotected['executed_edges'],
                    **{f'cost_{field}': row[field]-unprotected[field] if valid else None for field in ('net_wh', 'distance_m', 'travel_time_s')}})
            continue
        normal = indexed[identity(row, condition='normal')]
        paired = compare(row, normal)
        attack_actions = json.loads((target/'actions.json').read_text())
        normal_actions = json.loads((out/normal['relative_directory']/'actions.json').read_text())
        requested = {a['selected_route'] for a in attack_actions}
        normal_requested = {a['selected_route'] for a in normal_actions}
        accepted = {a['selected_route'] for a in attack_actions if a['accepted']}
        normal_accepted = {a['selected_route'] for a in normal_actions if a['accepted']}
        comparisons.append({**metadata, **paired, 'normal_control_directory': normal['relative_directory'],
            'new_requested_route_ids': '|'.join(sorted(requested-normal_requested)),
            'new_accepted_route_ids': '|'.join(sorted(accepted-normal_accepted)),
            'actions_requested': row['actions_requested'], 'actions_accepted': row['actions_accepted'], 'actions_rejected': row['actions_rejected'],
            'attack_active_samples': row['attack_active_samples'], 'map_gate_failed_samples': row['map_gate_failed_samples'],
            'input_samples': row['input_samples'], 'protection_activations': row['protection_activations'],
            'suppressed_decision_opportunities': row['suppressed_decision_opportunities']})
        if row['family'] == 'fixed_shortest':
            unchanged = sha(target/'truth.csv') == sha(out/normal['relative_directory']/'truth.csv')
            fixed_checks.append({**metadata, 'physical_truth_byte_identical': unchanged})
            if not unchanged:
                raise RuntimeError('Observation-only isolation failed in fixed-baseline arm')
        if row['family'].startswith('protected_'):
            unprotected = indexed[identity(row, family='unprotected_energy')]
            unprotected_normal = indexed[identity(row, family='unprotected_energy', condition='normal')]
            unprotected_delta = compare(unprotected, unprotected_normal)
            protected_normal = indexed[identity(row, condition='normal')]
            all_valid = all(r['valid_completed_trip'] for r in (row, protected_normal, unprotected, unprotected_normal))
            normal_commits = json.loads((out/unprotected_normal['relative_directory']/'route_commitments.json').read_text())
            unprotected_actions = json.loads((out/unprotected['relative_directory']/'actions.json').read_text())
            diverging = []
            for action in unprotected_actions:
                past = [r for r in normal_commits if float(r['time_s']) <= float(action['time_s'])]
                if action['accepted'] and past and action['selected_route'] != past[-1]['route_id']:
                    diverging.append(float(action['time_s']))
            first_divergence = min(diverging) if diverging else None
            response = read_csv(target/'protection_trace.csv')
            controller = read_csv(target/'controller_trace.csv')
            onset = float(labels[0]['onset_live_s'])
            timely_alert = first_divergence is not None and any(r['detector_alert'] == '1' and onset <= float(r['time_s']) <= first_divergence for r in response)
            suppressed = first_divergence is not None and any(r['suppressed_decision'] == '1' and onset <= float(r['time_s']) <= first_divergence for r in controller)
            harmful = bool(all_valid and unprotected_delta['executed_route_difference'] and unprotected_delta['delta_net_wh'] > 1e-5)
            returned_normal_route = row['executed_edges'] == unprotected_normal['executed_edges']
            no_normal_route_confound = protected_normal['executed_edges'] == unprotected_normal['executed_edges']
            energy_improved = bool(all_valid and row['net_wh'] < unprotected['net_wh']-1e-5)
            successful = bool(harmful and returned_normal_route and no_normal_route_confound and timely_alert and suppressed and energy_improved)
            mitigations.append({**metadata, 'all_four_trips_valid_completed': all_valid,
                'unprotected_harmful_energy_route_difference': harmful, 'first_diverging_unprotected_commit_s': first_divergence,
                'eligible_attack_alert_before_diverging_commit': timely_alert, 'suppressed_opportunity_before_divergence': suppressed,
                'protected_executes_unprotected_normal_route': returned_normal_route,
                'protected_normal_same_route_as_unprotected_normal': no_normal_route_confound,
                'protected_energy_lower_than_unprotected_attack': energy_improved,
                'protected_minus_unprotected_attack_wh': row['net_wh']-unprotected['net_wh'] if all_valid else None,
                'protected_minus_unprotected_attack_distance_m': row['distance_m']-unprotected['distance_m'] if all_valid else None,
                'protected_minus_unprotected_attack_time_s': row['travel_time_s']-unprotected['travel_time_s'] if all_valid else None,
                'successful_mitigation_conservative': successful})
    csv_new(out/'normal_pair_comparisons.csv', comparisons)
    csv_new(out/'detector_metrics.csv', detector_metrics)
    csv_new(out/'normal_false_alarm_costs.csv', false_costs)
    csv_new(out/'mitigation_outcomes.csv', mitigations)
    csv_new(out/'fixed_baseline_isolation.csv', fixed_checks)
    flat = [{k: v for k, v in row.items() if k not in ('detectors', 'executed_edges', 'expected_edges')} |
            {'executed_edges': '|'.join(row['executed_edges'])} for row in results]
    csv_new(out/'case_metrics.csv', flat)
    examples = [r for r in comparisons if r['family'] == 'unprotected_energy' and r['paired_valid_completed'] and
                (r['new_requested_route_ids'] != '' or r['executed_route_difference'])]
    return {'passed': bool(examples) and all(r['valid_completed_trip'] for r in results),
            'all_smoke_trips_valid_completed': all(r['valid_completed_trip'] for r in results),
            'unprotected_route_difference_cases': len(examples), 'examples': examples,
            'gate_definition': 'Completed unprotected attack requests a route identity absent from its paired normal requests, or executes a different full edge sequence. Suppression/timing alone is insufficient.',
            'stop_reason_if_failed': 'No attack-induced requested-route identity or executed-route differences, or invalid trip. No large final matrix; no tuning to manufacture effects.'}


def write_report(out: Path, tests: dict, verification: dict) -> None:
    """Create final report only after measured acceptance; never overwrite it."""
    results = json.loads((out/'trip_results.json').read_text())
    validation = json.loads((out/'validation.json').read_text())
    frozen = json.loads((out/'frozen_provenance.json').read_text())
    plan = json.loads((out/'execution_plan.json').read_text())
    comparisons = read_csv(out/'normal_pair_comparisons.csv')
    false_costs = read_csv(out/'normal_false_alarm_costs.csv')
    mitigation = read_csv(out/'mitigation_outcomes.csv')
    gate = json.loads((out/'smoke_gate.json').read_text()) if validation['stage'] == 'smoke' else None
    preservation = json.loads((out/'preservation_check.json').read_text())
    def table(rows, columns):
        return '\n'.join(['|'+'|'.join(columns)+'|', '|'+'|'.join(['---']*len(columns))+'|']+
            ['|'+'|'.join('' if r.get(k) is None else str(r.get(k, '')) for k in columns)+'|' for r in rows])
    physical = [{k: r[k] for k in ('seed', 'profile', 'condition', 'family', 'arrived', 'net_wh', 'distance_m', 'travel_time_s',
                   'actions_requested', 'actions_accepted', 'actions_rejected', 'protection_activations', 'map_gate_failed_samples', 'input_samples')} for r in results]
    repeat_path = out/'reproduction_check.json'
    repeats = json.loads(repeat_path.read_text()) if repeat_path.exists() else []
    decision_differences = [r for r in comparisons if r['family'] == 'unprotected_energy' and (r['new_requested_route_ids'] or r['executed_route_difference'] == 'True')]
    executed = [r for r in comparisons if r['family'] == 'unprotected_energy' and r['executed_route_difference'] == 'True']
    successes = sum(r['successful_mitigation_conservative'] == 'True' for r in mitigation)
    report = f'''# M10 Phase 6 {validation['stage']} SESSION_REPORT

Completed {len(results)} planned matrix trips and {len(repeats)} independent repeats.
Valid completed matrix trips: {validation['valid_completed_trips']}/{len(results)}.
Run: `{out.relative_to(out.parents[3]).as_posix()}/` (nested project relative).

## Scope, integration and exact new paths

New files: `config/m10_phase6.yaml`, `src/experiments/m10_phase6.py`,
`src/experiments/m10_phase6_control.py`, `src/experiments/m10_phase6_attacks.py`,
`src/experiments/m10_phase6_metrics.py`, `tests/test_m10_phase6.py`,
`docs/M10_PHASE6_METHODS.md`. Historical M0–M9/M10 Phases 1–5 sources and outputs,
Master's report, README/TASKS, network/EV/signals/model and detector implementations
remain untouched. No Git command or installation was performed. This directory
has its own TASKS.md acceptance record.

Inspected actual Phase 3 observation generator/report, Phase 4 GPS-only adapters,
threshold provenance/report, and Phase 5 policy/actuator/results. The frozen
Phase 5 model hash is `{frozen['model_sha256']}`. Historical controller hashes
match its validated Phase 5 manifest; detector thresholds match Stage 2A
calibration and Stage 2B frozen settings. No coefficients, attack magnitudes,
response settings or thresholds were tuned on smoke/final outcomes.

Normal GPS is generated from current simulator position plus independent seeded
3 m per-axis Gaussian noise. Attacks modify only delivered observations before
GPS map matching and route scoring, never physical position/speed or a direct
attack-conditioned route command. Four arms: fixed shortest route 01,
unprotected energy policy, M5-protected energy policy, M8-protected energy policy.
Physical changes can result only from GPS-driven proposals accepted by the
separate Phase 5 actuator boundary. It validates/rejects but does not repair,
choose another route or expose truth to scores.

Coordinates are compiled SUMO local X/Y meters, 1-second sampling. Online GPS
uses TraCI time t; XML battery time is t−1. To reuse Phase 3 attack timing without
letting the 120 s departure warm-up eliminate the attacks, elapsed attack clock
is t−121 s, tied to scheduled departure plus one step, not a future route event.
Offset/drift/map-valid active interval is online [181,241) s; jump [211,216) s.
Offset remains 60 m east, jump 120 m north, drift 1 m/s east capped at 60 m.
Compass 0 north, 90 east. Map-valid positions lie on the same compiled row-3
corridor, using independently seeded 40–80 m initial progress, with disclosed
privileged attacker distance progress and suppressed lateral noise. These
privileged generator fields are never detector/controller inputs. Boundaries,
implied-speed artifacts, junction gaps, clamping and map membership are recorded.
GPS CSVs use Phase 3's .15g serialization for every condition, including normal.

## Causal state and response

Protected routing computes its selected frozen detector on every observed GPS
prefix from the exact gps_delivered.csv used by the controller. Historical
functions are reapplied to the full growing prefix to reproduce their state;
this does not reset history or use a future sample. Live rows were compared with
the complete causal pass afterward. Both M5/M8 diagnostics are saved in all arms;
only the named detector runs live to control its corresponding protected arm.
Other-arm detector diagnostics are computed offline and never affect routing.

On an eligible alert, protection immediately holds the last accepted route.
It resumes after {frozen['response_clean_eligible_fixes']} consecutive eligible
non-alert predictions; an alert resets the clean counter, an ineligible fix
neither advances nor clears it. Detector state, GPS matcher, commitments and
protection persist across onset/recovery without consulting labels. GPS matching
continues during a hold, so corrupted history can persist after release. Held
opportunities do not consume a node; a later clean fix may replan if still inside
the GPS zone. No hidden truth-based recovery occurs. The existing 25 m map gate
and 30 m decision radius remain unchanged; initial commitment is legal route 01.

## Design, smoke gate and execution cost

Stage: {validation['stage']}; planned matrix trips {plan['planned_matrix_trips']},
planned repeats {plan['planned_reproduction_trips']}. Pre-execution simulation
estimate {plan['estimated_simulation_wall_s']} s, basis: {plan['estimate_basis']}.
Hash scans and validation add wall time; this is not detector latency measurement.
Smoke seed 62001 covers normal/offset/jump with no traffic, normal/drift with
light traffic, normal/map-valid with heavy traffic, all four arms (28 trips).
The predeclared bounded final matrix is two separate seeds 62003/62004 × three
profiles × five conditions × four arms = 120 trips, run only with a passing smoke
gate and unchanged frozen provenance. Phase 5 training/validation/test seeds are
distinct. Paired normal control exists for each attacked family/profile/seed.
Traffic/GPS/attack streams use separate bases and recorded SHA-256-derived seeds;
traffic and noise are shared across paired arms, attack seeds across families.
After a route divergence, GPS means and traffic interactions can diverge despite
identical noise/schedules. Current ideal roadside aggregate feed remains Phase 5's
explicit assumption, not future traffic knowledge.

Smoke gate in this directory: {gate if gate is not None else 'Passing source smoke required and checked; see execution_plan.json smoke_source'}.
Unprotected cases with new requested identities or executed differences: {len(decision_differences)}.
Unprotected executed route-difference cases: {len(executed)}.
If smoke gate fails, no large final matrix is run and the command refuses final
continuation. A timing change or suppression alone does not pass it. New requested
identities can be rejected: they do not establish harmful physical rerouting.

## Completed case results

{table(physical, ['seed','profile','condition','family','arrived','net_wh','distance_m','travel_time_s','actions_requested','actions_accepted','actions_rejected','protection_activations','map_gate_failed_samples','input_samples'])}

All exact seeds, traffic hashes, emitted battery consumed/regenerated/net Wh,
arrival/execution status, sample denominators and paths are in case_metrics.csv
and trip_results.json. Detector metrics have explicit eligible/excluded sample
denominators, confusion counts/rates, event detection, delay and before/during/
after alerts in detector_metrics.csv. No detector alert alone is a mitigation.

## Attack versus paired normal consequences

{table(comparisons, ['seed','profile','condition','family','paired_valid_completed','executed_route_difference','new_requested_route_ids','new_accepted_route_ids','delta_net_wh','delta_distance_m','delta_travel_time_s'])}

Deltas are attacked minus same-family normal. Invalid/incomplete pairs have null
deltas and are never credited as savings. Attempted, accepted and executed routes
are separate. Fixed-baseline truth CSVs were compared byte-for-byte across attack
conditions to validate observation-only isolation: fixed_baseline_isolation.csv.

## Normal false-alarm protection and costs

{table(false_costs, ['seed','profile','family','paired_valid_completed','false_alarm_protection_activations','protected_samples','suppressed_decision_opportunities','executed_route_difference','cost_net_wh','cost_distance_m','cost_travel_time_s'])}

Every normal-GPS protection activation is a false-alarm response. Costs are
protected normal minus unprotected normal, not attacked-trip benefits. Negative
costs can reflect prevention of a poor normal policy choice; this is not spoofing
mitigation. Time held and suppressed opportunities remain relevant even if the
physical route/cost does not change.

## Mitigation accounting

Conservative successful mitigations: {successes}/{len(mitigation)} protected
attack comparisons. A success requires four valid completed matched trips,
an unprotected executed-route difference with net energy harm >1e-5 Wh,
the protected attack executing the unprotected normal route, no normal-route
confound, an eligible attack-interval alert and suppressed opportunity before
the diverging accepted unprotected commit, and lower protected attack energy.
This restrictive descriptive definition is fixed and does not prove deployment
efficacy. Requested-only or rejected changes, late alerts, ordinary map-gate
suppression, retained routes and incomplete trips cannot independently establish
success. Per-case components are in mitigation_outcomes.csv.

{table(mitigation, ['seed','profile','condition','family','unprotected_harmful_energy_route_difference','eligible_attack_alert_before_diverging_commit','suppressed_opportunity_before_divergence','protected_minus_unprotected_attack_wh','successful_mitigation_conservative'])}

## Validation, tests, preservation and files

Validation: {validation}.
Tests: {tests}. Independent verification: {verification}.
Reproduction: {repeats}. Protected files: {preservation['protected_files']};
changed or missing: {preservation['changed_or_missing']}. The complete nested
project non-Git baseline covers M0–M9 and M10 Phases 1–5 without exemptions.
Outer workspace/Master's report were not edited. Historical detector/policy
suites were run as recorded in test logs; unrelated full M0–M9 suite was not run.

Each cases/<seed>_<profile>_<condition>_<family>/ contains separate gps_normal.csv,
gps_delivered.csv, controller_inputs.csv, attack_labels.csv, truth.csv,
detector_states_M5/M8.csv, protection_trace.csv, controller_trace.csv,
candidate_costs.csv, traffic_feed.csv, actions.json, route_commitments.json,
executed_edge_transitions.csv, continuity.csv, map_validity.csv, summary.json,
SUMO command/input/log, tripinfo.xml and battery.xml. No operational input file
mixes truth/labels with GPS. Live detector/control input hashes match.

Repeat commands (nested project root, fresh output IDs):

```powershell
python -B -m unittest discover -s tests -p test_m10_phase6.py -v
python -B -m src.experiments.m10_phase6 --stage smoke --run-id YOUR_NEW_SMOKE_ID
$env:M10_PHASE6_RESULTS='reports/m10/phase6/YOUR_NEW_SMOKE_ID'
python -B -m unittest discover -s tests -p test_m10_phase6.py -v
# Only if that smoke passes; settings/source must be byte-identical:
python -B -m src.experiments.m10_phase6 --stage final --smoke-run reports/m10/phase6/YOUR_NEW_SMOKE_ID --run-id YOUR_NEW_FINAL_ID
```

The report and TASKS were created after measured validation; existing outputs
are never overwritten. Source freeze hashes, exact execution plan and timing
are retained. Initial unit runs may skip measured acceptance until results exist;
final measured tests must have no skips.

## Scientific limits and stop

GPS-only alarms do not recognize absolute map correctness. Natural noise/stops/
turns can cause false holds; attack recovery can trigger late alarms. The Phase 5
GPS matcher can lose tracking, especially under spoofing; the 25 m gate can
suppress harmful proposals without detector protection. That is not credited as
detector mitigation. Model rank/coefficients remain the small uncalibrated Phase 5
proxy; snapshot traffic can mis-rank routes. Fixed attack timing may miss relevant
decision opportunities, especially the short jump. No severity or timing was
changed to manufacture route differences. Shared seeds/trips are not independent
statistical replicates; no significance, deployment or broad energy-savings
claim follows. Map-valid attacks retain privileged attacker progress, lateral
noise suppression, onset/recovery jumps and skipped internal-junction gaps.

The known **one-second terminal battery measurement gap remains**. Net Wh covers
emitted EV states only, checked against charge drop; no arrival state or missing
terminal energy is invented. Full distance/time come separately from tripinfo.
No physical GPS transmitter, physical vehicle teleport, or Master's report edit.
Stop after Phase 6. If the smoke gate fails, the final matrix remains unrun.
'''
    with (out/'SESSION_REPORT.md').open('x', encoding='utf-8') as stream:
        stream.write(report)
    with (out/'TASKS.md').open('x', encoding='utf-8') as stream:
        stream.write('# M10 Phase 6 scoped acceptance\n\n'+'\n'.join('- [x] '+s for s in (
            'Inspect and validate interfaces and prior reports.', 'Freeze existing attacks, model, detectors and explicit hold/resume policy.',
            'Integrate observation intervention before live detector and route scoring.',
            'Complete scoped paired matrix and apply predeclared smoke stop gate.',
            'Report attacks, actions, executed routes, false-alarm costs, map-gate failures and conservative mitigation outcomes.',
            'Validate causal prefixes, leakage, stream delivery, state, pairing, overwrite refusal and reproducibility.',
            'Preserve prior files, document terminal battery limitation, and stop after Phase 6.'))+'\n')
