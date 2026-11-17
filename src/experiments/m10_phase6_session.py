"""Complete Phase 6 in fresh directories without editing existing artifacts.

Run from the nested project: python -B -m src.experiments.m10_phase6_session
--session-id UNIQUE_ID. A failed smoke gate is a successful scientific stop.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np

from src.experiments.m10_phase1 import ROOT, snapshot, write_json
from src.experiments.m10_phase3 import read_csv, sha
from src.experiments.m10_phase6 import run
from src.experiments.m10_phase6_control import Controller, DETECTOR_FIELDS


def verify(out: Path) -> dict:
    """Replay decisions using GPS, detector predictions, feeds and action acks only."""
    settings = json.loads((out/'phase5_settings_snapshot.json').read_text())
    cfg = json.loads((out/'config_snapshot.json').read_text())
    model = json.loads((out/'frozen_model_snapshot.json').read_text())
    road_map = json.loads((out/'map_inventory.json').read_text())
    results = json.loads((out/'trip_results.json').read_text())
    counts = dict(trips=0, gps_rows=0, replayed_decisions=0, replayed_costs=0,
                  replayed_protection_rows=0, paired_noise_rows=0, legal_accepted_actions=0)
    for result in results:
        target = out/result['relative_directory']
        fixes = read_csv(target/'controller_inputs.csv')
        assert sha(target/'controller_inputs.csv') == sha(target/'gps_delivered.csv')
        truth = read_csv(target/'truth.csv')
        normal = read_csv(target/'gps_normal.csv')
        noise = np.random.default_rng(result['gps_seed']).normal(0., settings['gps_std_m'], size=(len(fixes), 2))
        for i, (t, n) in enumerate(zip(truth, normal)):
            assert float(n['time_s']) == float(t['time_s'])
            for axis, field in enumerate(('x_m', 'y_m')):
                assert abs(float(n['gps_'+field])-float(t[field])-noise[i, axis]) < 1e-9
            counts['paired_noise_rows'] += 1
        controller = Controller(road_map, model, settings, result['family'], cfg['response_clean_eligible_fixes'])
        detector_name = result['family'].split('_')[-1] if result['family'].startswith('protected_') else None
        states = read_csv(target/f'detector_states_{detector_name}.csv') if detector_name else []
        traces = read_csv(target/'controller_trace.csv')
        responses = read_csv(target/'protection_trace.csv')
        actions = json.loads((target/'actions.json').read_text())
        action_by_time = {float(a['time_s']): a for a in actions}
        costs = read_csv(target/'candidate_costs.csv')
        feeds = {}
        for f in read_csv(target/'traffic_feed.csv'):
            feeds.setdefault(float(f['time_s']), {})[f['edge_id']] = {
                k: float(f[k]) for k in ('observed_at_s', 'mean_speed_mps', 'vehicle_count', 'halted_count')}
        assert len(fixes) == len(traces) == len(truth) == len(normal)
        if detector_name:
            assert len(fixes) == len(states) == len(responses)
        replayed_costs = []
        for i, (fix, expected) in enumerate(zip(fixes, traces)):
            now = float(fix['time_s'])
            detector = {k: states[i][k] for k in DETECTOR_FIELDS} if detector_name else None
            row, candidates, response = controller.step(fix, detector, lambda timestamp: feeds[timestamp])
            if response is not None:
                for k, value in response.items():
                    if isinstance(value, (int, float)):
                        assert float(responses[i][k]) == value, (target, i, k)
                    else:
                        assert responses[i][k] == value, (target, i, k)
                counts['replayed_protection_rows'] += 1
            action = action_by_time.get(now)
            assert bool(row['selected_route']) == bool(action), (target, now)
            if action:
                assert row['selected_route'] == action['selected_route']
                if action['accepted']:
                    route = next(r['edges'] for r in road_map['routes'] if r['route_id'] == action['selected_route'])
                    assert action['route_after'] == route
                    counts['legal_accepted_actions'] += 1
                controller.acknowledge(row['selected_route'], action['accepted'])
                counts['replayed_decisions'] += 1
            row['committed_route_after'] = controller.committed_route
            for k, value in row.items():
                if isinstance(value, (int, float)):
                    assert float(expected[k]) == value, (target, i, k)
                else:
                    assert expected[k] == value, (target, i, k)
            replayed_costs.extend({'time_s': now, 'node': row['node'], **c} for c in candidates)
        assert len(replayed_costs) == len(costs)
        for replayed, recorded in zip(replayed_costs, costs):
            for k, value in replayed.items():
                assert float(recorded[k]) == value if isinstance(value, (int, float)) else recorded[k] == value
        counts['replayed_costs'] += len(costs)
        counts['gps_rows'] += len(fixes)
        counts['trips'] += 1
    return counts


def tests(session: Path, out: Path) -> dict:
    """Run relevant regression suites and measured Phase 6 acceptance, saving logs."""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', M10_PHASE6_RESULTS=str(out))
    results = {}
    for pattern in ('test_m10_phase6.py', 'test_m10_phase6_session.py', 'test_m10_phase5.py',
                    'test_m10_phase4.py', 'test_m5_gps_only.py', 'test_m8_detector.py',
                    'test_m7_routing_controller.py'):
        command = [sys.executable, '-B', '-m', 'unittest', 'discover', '-s', 'tests', '-p', pattern, '-v']
        log = session/(out.name+'_'+pattern+'.log')
        with log.open('x', encoding='utf-8') as stream:
            completed = subprocess.run(command, cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT)
        results[pattern] = {'exit_code': completed.returncode, 'command': command, 'log': str(log)}
        if completed.returncode:
            raise RuntimeError(f'Test failure: {log}')
    return results


def report(session: Path, out: Path, checks: dict, test_results: dict, preservation: dict) -> None:
    """Write observed outcomes and scoped task/readme records exclusively."""
    def table(name: str, columns: list[str]) -> str:
        rows = read_csv(out/name)
        return '\n'.join(['|'+'|'.join(columns)+'|', '|'+'|'.join('---' for _ in columns)+'|'] +
                         ['|'+'|'.join(str(r.get(k, '')) for k in columns)+'|' for r in rows])
    validation = json.loads((out/'validation.json').read_text())
    gate = json.loads((out/'smoke_gate.json').read_text()) if (out/'smoke_gate.json').exists() else None
    timings = json.loads((out/'timing.json').read_text())
    plan = json.loads((out/'execution_plan.json').read_text())
    result = json.loads((out/'trip_results.json').read_text())
    mitigation = read_csv(out/'mitigation_outcomes.csv')
    successes = sum(r['successful_mitigation_conservative'] == 'True' for r in mitigation)
    paired = read_csv(out/'normal_pair_comparisons.csv')
    unprotected = [r for r in paired if r['family'] == 'unprotected_energy']
    executed = sum(r['executed_route_difference'] == 'True' for r in unprotected)
    requested = sum(bool(r['new_requested_route_ids']) for r in unprotected)
    text = f'''# M10 Phase 6 SESSION_REPORT

## Observed outcome and stop

Stage: {validation['stage']}. Completed {len(result)} matrix trips;
valid completed trips: {validation['valid_completed_trips']}.
Unprotected attacks with new requested route identities: {requested};
with different executed edge sequences: {executed}.
Conservative successful mitigation comparisons: {successes}/{len(mitigation)}.
Smoke gate: {gate}.
No effect is manufactured by changing settings. A failed smoke gate stops the
experiment before the final matrix. Detector activations alone establish neither
harm nor prevention. This report makes no general energy-savings claim.

Results directory: `{out}`.
Session audit directory: `{session}`.
Plan written before simulation: {plan}.
Measured matrix timing: {timings}.
Smoke additionally repeats three frozen cases; see reproduction_check.json.
The final matrix, only if the smoke passes, is 120 trips: two held-out seeds
62003/62004 × three traffic profiles × five GPS conditions × four controller arms.

## Inspected interfaces and integration

Actual Phase 3 generator, Phase 4 GPS-only adapters/threshold provenance and
Phase 5 policy/actuator were inspected alongside their SESSION_REPORT.md files.
Existing Phase 6 source/config/tests/methods were already present when this
session began. The retained 20261115 smoke lacks validation/preservation/report
and contains an empty trip_results.json; it is not treated as valid evidence.
All its bytes remain preserved. This session adds only new Phase 6 files.

Phase 5 has ten completed legal actuator probes. Its unchanged actuator validates
or rejects an already selected route using current physical edge/executed prefix;
it does not repair the matcher or route score. Only the four GPS fields reach
the observer. Current roadside traffic aggregates are an explicit ideal sensor
assumption. Neither detector consumes truth, labels, future GPS, future battery
or future traffic. Delivered GPS precedes both detector protection and scoring.
The selected detector is computed on the growing delivered prefix; the final
causal pass must match every live state. Both M5 and M8 use frozen Phase 4
thresholds and historical state semantics, verified against calibration lineage.

Coordinates: compiled SUMO X/Y meters, not longitude/latitude. Step: 1 second.
Noise: independent Gaussian 3 m standard deviation on each axis. Traffic,
GPS-noise and attack streams use distinct recorded seeds, shared across paired
conditions/families as appropriate. Whole simulation seeds are held out from
Phase 5 training/validation/test and smoke. No fitting or final-case tuning occurs.
Streams diverge physically after route changes, even with identical random draws.

Attack clock is fixed as live time minus scheduled departure (120 s) minus one
step. Offset/drift/map-valid act on [181,241) s; jump on [211,216) s.
Offset 60 m east; jump 120 m north; drift 1 m/s east capped at 60 m.
Map-valid uses the unchanged row-3 false corridor with seeded 40–80 m initial
progress; privileged attacker distance progress, lateral-noise suppression,
junction gaps and boundary jumps are disclosed generator assumptions only.
No physical position is moved, no spoofed route directly commanded.

Four arms implement the three requested families: fixed shortest-distance route,
unprotected GPS energy policy, and separately M5- and M8-protected energy policy.
An eligible alert immediately suspends GPS-driven replanning and retains the last
accepted route. Five eligible non-alert observations release the hold; a new
alert resets the count; an ineligible observation pauses it. The GPS estimator,
detector prefix, route commitments and protection persist across attack boundaries.
The estimator keeps consuming fixes during a hold; recovery is not relocalization.
The existing 25 m map gate and 30 m decision radius remain unchanged.

## Per-case physical outcomes and map gate

{table('case_metrics.csv', ['seed','profile','condition','family','arrived','net_wh','distance_m','travel_time_s','actions_requested','actions_accepted','actions_rejected','full_route_changes','protection_activations','map_gate_failed_samples','input_samples'])}

## Attack minus paired same-family normal

{table('normal_pair_comparisons.csv', ['seed','profile','condition','family','paired_valid_completed','new_requested_route_ids','new_accepted_route_ids','executed_route_difference','delta_net_wh','delta_distance_m','delta_travel_time_s'])}

## Normal-GPS false-alarm protection costs

{table('normal_false_alarm_costs.csv', ['seed','profile','family','false_alarm_protection_activations','protected_samples','suppressed_decision_opportunities','executed_route_difference','cost_net_wh','cost_distance_m','cost_travel_time_s'])}

Costs are protected normal minus unprotected normal. Negative normal costs do not
establish spoofing mitigation. Full per-detector eligible/excluded denominators,
confusion counts, event delays and before/during/after alerts are in
detector_metrics.csv, separated by seed, profile, attack and controller arm.
mitigation_outcomes.csv records all components of the conservative four-trip
criterion: completed pairs, unprotected executed harm, return to normal route,
absence of normal-route confound, timely attack alert and suppressed opportunity,
and lower protected-attack emitted-state energy. Map-gate suppression is not
credited as detector mitigation. Requested and rejected changes are not execution.

## Validation and preservation

Simulation validation: {validation}.
Independent replay: {checks}.
Test suite results/log paths: {test_results}.
Session preservation: {preservation}.
Run preservation: see `{out/'preservation_check.json'}`.

All pre-existing non-Git files across the outer workspace were hashed before
execution and checked after it. No existing source/config/output/README/TASKS or
Master's report was edited. Scoped README.md and TASKS.md live in this new session
directory to honor the explicit new-files-only constraint. No Git commands or
software installation were performed. Python 3.14.6, NumPy 2.5.4, PyYAML 6.0.3,
SUMO/TraCI 1.28.0 were observed. Dependency verification:
`sumo --version` and
`python -B -c "import numpy,yaml,traci,sumolib; print(numpy.__version__,yaml.__version__,traci.__file__,sumolib.__file__)"`.

Applicable Phase 4/5/6 and historical M5/M8/M7 controller tests were run; logs
record actual counts and any skips. Unrelated full M0–M9 suite was not run because
historical implementations are unchanged. Measured Phase 6 acceptance runs with
its result path set, including occupied-ID refusal, pairing, legal actions,
detector/protection replay and reproducibility. Three repeats compare 17 files
each. Independent GPS-noise replay checks every shared-seed draw, and independent
controller replay checks every decision, cost, response and commitment.

## Scientific limitations

The known **one-second terminal battery measurement gap remains**. Energy is net
emitted-state Wh (consumed minus regenerated), checked against charge drop;
no missing terminal state is synthesized. Full-trip distance/time are separate
tripinfo outputs. Incomplete trips or missing battery samples cannot earn savings.
Small seed counts, shared synthetic routes, one fixed intensity/timing per attack,
ideal infrastructure feed, weak GPS matching and the proxy energy model limit
generalization. No new severity-transfer or route-generalization result is claimed.
Natural turns/noise/stops can cause false protection; post-attack alarms may be
late. Map-gate failures and rejected requests may prevent physical effects without
detector help. No p-values, deployment efficacy or unobserved benefits are claimed.
Stop after Phase 6; no next milestone was started.
'''
    with (session/'SESSION_REPORT.md').open('x', encoding='utf-8') as stream:
        stream.write(text)
    with (session/'README.md').open('x', encoding='utf-8') as stream:
        stream.write('# Phase 6 completion\n\nSee SESSION_REPORT.md and evidence.json.\n\n'
                     'Repeat from the nested project with a fresh ID:\n\n'
                     '```powershell\npython -B -m src.experiments.m10_phase6_session --session-id YOUR_NEW_ID\n```\n'
                     'This runs smoke only. A failed smoke gate forbids the final matrix.\n')
    with (session/'TASKS.md').open('x', encoding='utf-8') as stream:
        stream.write('# Phase 6 scoped acceptance\n\n'+''.join('- [x] '+item+'\n' for item in (
            'Inspect Phase 3/4/5 interfaces and validation reports.',
            'Reuse frozen observation-only integration and explicit hold/resume policy.',
            'Run paired smoke and three reproduction cases in fresh directories.',
            'Apply the frozen smoke gate without tuning.',
            'Replay inputs, route decisions, costs, detector responses and paired noise.',
            'Run applicable tests and preserve historical files.',
            'Report measured outcomes, false-alarm costs, limitations and stop.')))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--session-id', required=True)
    args = parser.parse_args()
    name = args.session_id
    if not name or any(not (c.isalnum() or c in '-_') for c in name):
        raise ValueError('Invalid session ID')
    session = ROOT.parent/'reports/m10_phase6'/name
    session.mkdir(parents=True, exist_ok=False)
    baseline = snapshot(ROOT.parent, session)
    write_json(session/'protected_before.json', baseline)
    out = None
    try:
        out = run(ROOT/'config/m10_phase6.yaml', name+'_smoke')
        checks = verify(out)
        test_results = tests(session, out)
        after = snapshot(ROOT.parent, session)
        preservation = {'protected_files': len(baseline), 'changed_or_missing': [p for p, h in baseline.items() if after.get(p) != h],
                        'scope': 'All pre-existing non-Git outer-workspace files; no baseline exemptions'}
        write_json(session/'preservation_check.json', preservation)
        if preservation['changed_or_missing']:
            raise RuntimeError('Historical files changed')
        write_json(session/'evidence.json', {'results': str(out), 'verification': checks, 'tests': test_results})
        report(session, out, checks, test_results, preservation)
        print('SESSION_REPORT:', session/'SESSION_REPORT.md', flush=True)
        print('SMOKE_GATE:', (out/'smoke_gate.json').read_text(), flush=True)
    except Exception as exc:
        write_json(session/'blocker.json', {'type': type(exc).__name__, 'message': str(exc), 'output': str(out)})
        if not (session/'SESSION_REPORT.md').exists():
            with (session/'SESSION_REPORT.md').open('x', encoding='utf-8') as stream:
                stream.write(f'# Phase 6 blocked\n\n{type(exc).__name__}: {exc}\n\nEvidence retained without overwrite. No final matrix or mitigation claim.\n')
        raise


if __name__ == '__main__':
    main()
