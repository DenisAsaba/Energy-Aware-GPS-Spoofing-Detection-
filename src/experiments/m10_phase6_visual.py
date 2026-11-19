"""Live GPS-only attacks, frozen detectors and commitment-preserving protection."""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import shutil; import time
import subprocess
import time as wallclock
import xml.etree.ElementTree as ET

import numpy as np
import yaml

from src.experiments.m10_phase1 import ROOT, snapshot, write_json, write_xml
from src.experiments.m10_phase2 import create_run_directory, make_schedule, write_traffic, battery_metrics
from src.experiments.m10_phase3 import Corridor, seed_for, sha, read_csv
from src.experiments.m10_phase4 import csv_new, frozen_settings
from src.experiments.m10_phase4_adapters import predict, GPS_FIELDS
from src.experiments.m10_phase5 import load_map, infrastructure_feed, apply_action, VEHICLE
from src.experiments.m10_phase6_control import Controller, DETECTOR_FIELDS
from src.experiments.m10_phase6_attacks import AttackStream


def freeze(config: Path) -> tuple[dict, dict, dict, dict, dict, dict]:
    cfg = yaml.safe_load(config.read_text(encoding='utf-8'))
    settings = yaml.safe_load((ROOT/cfg['phase5_settings']).read_text())
    source = ROOT/cfg['source_phase5_run']
    if settings != json.loads((source/'config_snapshot.json').read_text()):
        raise ValueError('Phase 5 settings no longer match validated run')
    model = json.loads((source/'frozen_model.json').read_text())
    if sha(source/'frozen_model.json') != json.loads((source/'freeze_record.json').read_text())['model_sha256']:
        raise ValueError('Frozen Phase 5 model mismatch')
    historical = json.loads((source/'protected_before.json').read_text())
    for name in ('src/experiments/m10_phase5.py', 'src/experiments/m10_phase5_policy.py'):
        if sha(ROOT/name) != historical[name]:
            raise ValueError('Validated Phase 5 controller source changed')
    detector_cfg = yaml.safe_load((ROOT/cfg['detector_settings']).read_text())
    detectors, detector_provenance = frozen_settings(detector_cfg)
    attacks = yaml.safe_load((ROOT/cfg['attack_settings']).read_text())
    if settings['step_s'] != attacks['step_s'] or settings['step_s'] != detector_cfg['step_s']:
        raise ValueError('Timestep incompatibility')
    seeds = set(cfg['smoke']['seeds']) | set(cfg['final']['seeds'])
    prior = {s for group in settings['splits'].values() for s in group}
    if seeds & prior or set(cfg['smoke']['seeds']) & set(cfg['final']['seeds']):
        raise ValueError('Smoke/final/Phase 5 seed overlap')
    paths = [cfg['phase5_settings'], cfg['attack_settings'], cfg['detector_settings'],
             str((source/'frozen_model.json').relative_to(ROOT)), 'sumo/m10/m10.net.xml',
             'src/experiments/m10_phase3.py', 'src/experiments/m10_phase4_adapters.py',
             'src/experiments/m10_phase5.py', 'src/experiments/m10_phase5_policy.py',
             'src/experiments/m10_phase6.py', 'src/experiments/m10_phase6_control.py',
             'src/experiments/m10_phase6_attacks.py', 'src/experiments/m10_phase6_metrics.py']
    frozen = {'config_sha256': sha(config), 'source_hashes': {p: sha(ROOT/p) for p in paths},
              'model_sha256': sha(source/'frozen_model.json'), 'detector_provenance': detector_provenance,
              'response_clean_eligible_fixes': cfg['response_clean_eligible_fixes'],
              'no_fitting_or_tuning': True, 'clock_origin_live_s': settings['ev_depart_s']+settings['step_s']}
    return cfg, settings, model, detectors, attacks, frozen


def simulate(directory: Path, case: dict, cfg: dict, settings: dict, model: dict, detectors: dict,
             attacks: dict, road_map: dict, traffic: Path, traffic_seed: int, gps_seed: int, attack_seed: int) -> dict:
    """Observation intervention precedes detector and scoring; no physical GPS move."""
    import traci
    directory.mkdir(parents=True, exist_ok=False)
    xml = ET.parse(ROOT/'sumo/m10/m10.rou.xml').getroot()
    initial = road_map['fixed_shortest_route']
    xml.find('vehicle').set('route', initial)
    xml.find('vehicle').set('depart', str(settings['ev_depart_s']))
    write_xml(directory/'ev.rou.xml', xml)
    command = [shutil.which('sumo-gui') or 'sumo-gui', '-n', str(ROOT/'sumo/m10/m10.net.xml'),
        '-r', str(directory/'ev.rou.xml')+','+str(traffic), '--seed', str(case['seed']),
        '--step-length', str(settings['step_s']), '--end', str(settings['end_s']), '--delay', '200',
        '--tripinfo-output', str(directory/'tripinfo.xml'), '--tripinfo-output.write-unfinished', 'true',
        '--battery-output', str(directory/'battery.xml'), '--device.battery.probability', '0', '--precision', '10',
        '--no-step-log', 'true', '--duration-log.disable', 'true', '--time-to-teleport', '-1', '--log', str(directory/'sumo.log')]
    write_json(directory/'command.json', command)
    corridor = Corridor(ROOT/'sumo/m10/m10.net.xml', attacks['map_corridor_lanes'])
    attacker = AttackStream(case['condition'], attacks['conditions'][case['condition']], attacks, attack_seed,
                            corridor, settings['ev_depart_s']+settings['step_s'])
    controller = Controller(road_map, model, settings, case['family'], cfg['response_clean_eligible_fixes'])
    detector_name = case['family'].split('_')[-1] if case['family'].startswith('protected_') else None
    rng = np.random.default_rng(gps_seed)
    normal_rows, delivered_rows, labels, continuity, maps, truth, transitions = [], [], [], [], [], [], []
    trace, responses, costs, feeds, actions, commitments, live_detector = [], [], [], [], [], [], []
    sequence, last_road = [], None
    expected = next(r['edges'] for r in road_map['routes'] if r['route_id'] == initial)
    arrived, teleports = False, 0
    admitted, bg_arrived = set(), set()
    path = directory/'gps_delivered.csv'
    with path.open('x', encoding='utf-8', newline='') as stream, (directory/'sumo_stdout.log').open('x', encoding='utf-8') as stdout:
        writer = csv.DictWriter(stream, fieldnames=GPS_FIELDS)
        writer.writeheader(); stream.flush()
        traci.start(command, stdout=stdout)
        try:
            while traci.simulation.getMinExpectedNumber() and traci.simulation.getTime() < settings['end_s']:
                traci.simulationStep()
                time.sleep(0.3)
                now = traci.simulation.getTime()
                teleports += len(traci.simulation.getStartingTeleportIDList())
                admitted.update(v for v in traci.simulation.getDepartedIDList() if v.startswith('bg_'))
                arrived_ids = traci.simulation.getArrivedIDList()
                bg_arrived.update(v for v in arrived_ids if v.startswith('bg_'))
                arrived = arrived or VEHICLE in arrived_ids
                if VEHICLE not in traci.vehicle.getIDList():
                    continue
                # Privileged sensor-generator/logging boundary, NOT a policy input.
                x, y = traci.vehicle.getPosition(VEHICLE)
                road = traci.vehicle.getRoadID(VEHICLE)
                source = {'time_s': now, 'native_battery_time_s': now-settings['step_s'], 'vehicle_id': VEHICLE,
                    'x_m': x, 'y_m': y, 'road_id': road, 'distance_m': traci.vehicle.getDistance(VEHICLE),
                    'speed_mps': traci.vehicle.getSpeed(VEHICLE),
                    'battery_charge_wh': float(traci.vehicle.getParameter(VEHICLE, 'device.battery.chargeLevel')),
                    'consumed_wh': float(traci.vehicle.getParameter(VEHICLE, 'device.battery.totalEnergyConsumed')),
                    'regenerated_wh': float(traci.vehicle.getParameter(VEHICLE, 'device.battery.totalEnergyRegenerated'))}
                truth.append(source)
                if road != last_road:
                    transitions.append({'time_s': now, 'road_id': road})
                    last_road = road
                if road and not road.startswith(':') and (not sequence or sequence[-1] != road):
                    sequence.append(road)
                noise = rng.normal(0., settings['gps_std_m'], size=2)
                normal = {'time_s': format(now, '.15g'), 'vehicle_id': VEHICLE,
                          'gps_x_m': format(x+float(noise[0]), '.15g'), 'gps_y_m': format(y+float(noise[1]), '.15g')}
                normal_rows.append(normal)
                delivered, label, artifact, map_row = attacker.deliver(normal, source)
                delivered_rows.append(delivered); labels.append(label); continuity.append(artifact)
                if map_row is not None:
                    maps.append(map_row)
                writer.writerow(delivered); stream.flush()
                detector_input = None
                if detector_name:
                    # Recompute unchanged historical causal state from the full
                    # observed prefix. Never reset at an attack boundary.
                    latest = predict(path, detector_name, detectors, settings['step_s'])[-1]
                    if any(float(latest[k]) != float(delivered[k]) for k in ('time_s', 'gps_x_m', 'gps_y_m')):
                        raise RuntimeError('Detector did not consume delivered GPS')
                    live_detector.append({k: v for k, v in latest.items() if not k.startswith('_')})
                    detector_input = {k: latest[k] for k in DETECTOR_FIELDS}
                def feed_provider(timestamp):
                    feed = infrastructure_feed(traci, road_map, timestamp)
                    feeds.extend({'time_s': timestamp, 'edge_id': name, **v} for name, v in feed.items())
                    return feed
                row, candidate_costs, response = controller.step(delivered, detector_input, feed_provider)
                if response is not None:
                    responses.append(response)
                costs.extend({'time_s': now, 'node': row['node'], **c} for c in candidate_costs)
                if not commitments:
                    commitments.append({'time_s': now, 'route_id': initial, 'changed': False, 'reason': 'initial_legal_vehicle_route'})
                if row['selected_route']:
                    selected = row['selected_route']
                    # Only here may SUMO truth validate a chosen action. No repair.
                    action = apply_action(traci, road_map, selected, sequence)
                    action['full_route_changed'] = bool(action['accepted']) and selected != controller.committed_route
                    actions.append({'time_s': now, 'decision_node': row['node'], **action})
                    controller.acknowledge(selected, action['accepted'])
                    if action['accepted']:
                        expected = next(r['edges'] for r in road_map['routes'] if r['route_id'] == selected)
                        commitments.append({'time_s': now, 'route_id': selected, 'changed': action['full_route_changed'], 'reason': 'accepted_selected_route'})
                row['committed_route_after'] = controller.committed_route
                trace.append(row)
        finally:
            traci.close(wait=True)
    csv_new(directory/'gps_normal.csv', normal_rows, list(GPS_FIELDS))
    csv_new(directory/'controller_inputs.csv', delivered_rows, list(GPS_FIELDS))
    if sha(path) != sha(directory/'controller_inputs.csv'):
        raise RuntimeError('Controller/detector GPS stream mismatch')
    csv_new(directory/'attack_labels.csv', labels)
    csv_new(directory/'continuity.csv', continuity)
    csv_new(directory/'map_validity.csv', maps, ['time_s', 'vehicle_id', 'intended_lane', 'corridor_distance_m', 'clamped', 'valid'])
    csv_new(directory/'truth.csv', truth)
    csv_new(directory/'executed_edge_transitions.csv', transitions)
    csv_new(directory/'controller_trace.csv', trace)
    csv_new(directory/'protection_trace.csv', responses, ['time_s', 'vehicle_id', 'eligible', 'detector_alert', 'was_active', 'active', 'clean_count', 'activation', 'resume'])
    csv_new(directory/'candidate_costs.csv', costs, ['time_s', 'node', 'route_id', 'remaining_km', 'aero_km', 'signal_count', 'travel_hours', 'predicted_remaining_wh'])
    csv_new(directory/'traffic_feed.csv', feeds, ['time_s', 'edge_id', 'observed_at_s', 'mean_speed_mps', 'vehicle_count', 'halted_count'])
    write_json(directory/'actions.json', actions)
    write_json(directory/'route_commitments.json', commitments)
    diagnostics = {}
    for name in ('M5', 'M8'):
        rows = predict(path, name, detectors, settings['step_s'])
        public = [{k: v for k, v in r.items() if not k.startswith('_')} for r in rows]
        csv_new(directory/f'detector_states_{name}.csv', public)
        if name == detector_name and public != live_detector:
            raise RuntimeError('Live detector prefix output changed with future samples')
        diagnostics[name] = {'eligible': sum(r['eligible'] for r in rows),
                             'alert_samples': sum(int(r['predicted_attack']) for r in rows if r['eligible']),
                             'live_used_for_protection': name == detector_name}
    trip = next((t for t in ET.parse(directory/'tripinfo.xml').getroot().findall('tripinfo') if t.get('id') == VEHICLE), None)
    energy, battery_error = {}, ''
    try:
        energy = battery_metrics(directory/'battery.xml', VEHICLE)
    except (ValueError, OSError) as exc:
        battery_error = str(exc)
    arrival = float(trip.get('arrival')) if trip is not None else -1.
    completed = arrived and arrival >= 0
    gap = arrival-energy['battery_last_time_s'] if completed and energy else None
    eligible = bool(completed and energy and gap is not None and 0 <= gap <= settings['step_s'] and not teleports and sequence == expected)
    scheduled = len(ET.parse(traffic).getroot().findall('vehicle'))
    result = {**case, 'simulation_seed': case['seed'], 'traffic_seed': traffic_seed, 'gps_seed': gps_seed,
        'attack_seed': attack_seed, 'attack_seed_used': case['condition'] == 'map_valid', 'traffic_sha256': sha(traffic),
        'arrived': completed, 'arrival_s': arrival, 'depart_s': float(trip.get('depart')) if trip is not None else None,
        'depart_delay_s': float(trip.get('departDelay')) if trip is not None else None,
        'travel_time_s': float(trip.get('duration')) if trip is not None else None,
        'distance_m': float(trip.get('routeLength')) if trip is not None else None,
        **{k: energy.get(k) for k in ('consumed_wh', 'regenerated_wh', 'net_wh', 'battery_last_time_s', 'energy_balance_error_wh')},
        'battery_terminal_gap_s': gap, 'battery_error': battery_error, 'eligible_for_energy_comparison': eligible,
        'energy_scope': 'Emitted EV states only; one-second terminal gap is not synthesized',
        'executed_edges': sequence, 'expected_edges': expected, 'execution_matches': sequence == expected, 'teleports': teleports,
        'background_scheduled': scheduled, 'background_admitted': len(admitted), 'background_arrived': len(bg_arrived),
        'input_samples': len(delivered_rows), 'attack_active_samples': sum(r['attack_active'] for r in labels),
        'attack_reached_controller_samples': sum(int(a['attack_active']) and (n['gps_x_m'], n['gps_y_m']) != (d['gps_x_m'], d['gps_y_m']) for n, d, a in zip(normal_rows, delivered_rows, labels)),
        'map_gate_failed_samples': sum(r['map_gate_failed'] for r in trace), 'max_map_distance_m': max(r['map_distance_m'] for r in trace),
        'actions_requested': len(actions), 'actions_accepted': sum(bool(a['accepted']) for a in actions),
        'actions_rejected': sum(not a['accepted'] for a in actions), 'full_route_changes': sum(a['full_route_changed'] for a in actions),
        'protection_activations': sum(r['activation'] for r in responses), 'protection_resumes': sum(r['resume'] for r in responses),
        'protected_samples': sum(r['active'] for r in responses), 'suppressed_decision_opportunities': sum(r['suppressed_decision'] for r in trace),
        'map_valid_samples': len(maps), 'map_failures': sum(not r['valid'] for r in maps),
        'boundary_artifact_steps': sum(r['boundary'] and r['teleport_like'] for r in continuity),
        'detectors': diagnostics, 'controller_input_sha256': sha(directory/'controller_inputs.csv'),
        'delivered_gps_sha256': sha(path), 'live_detector_verified': detector_name is None or bool(live_detector)}
    result['valid_completed_trip'] = bool(eligible and scheduled == len(admitted) == len(bg_arrived))
    write_json(directory/'summary.json', result)
    return result


def case_name(case: dict) -> str:
    return f"{case['seed']}_{case['profile']}_{case['condition']}_{case['family']}"


def run(config: Path, run_id: str, stage: str = 'smoke', smoke_run: Path | None = None) -> Path:
    if not run_id or any(not(c.isalnum() or c in '-_') for c in run_id):
        raise ValueError('Invalid run ID')
    out = ROOT/'reports/m10/phase6'/run_id
    if out.exists():
        raise FileExistsError(out)
    cfg, settings, model, detectors, attacks, frozen = freeze(config)
    if stage not in ('smoke', 'final'):
        raise ValueError('Unknown experiment stage')
    if stage == 'final':
        if smoke_run is None or not json.loads((smoke_run/'smoke_gate.json').read_text())['passed']:
            raise ValueError('Final matrix blocked: no passing completed smoke gate')
        previous = json.loads((smoke_run/'frozen_provenance.json').read_text())
        if previous != frozen:
            raise ValueError('Frozen settings/source changed after smoke; no test tuning permitted')
    cases = []
    for seed in cfg[stage]['seeds']:
        profiles = cfg['smoke']['conditions_by_profile'] if stage == 'smoke' else {p: cfg['final']['conditions'] for p in cfg['final']['profiles']}
        for profile, conditions in profiles.items():
            if 'normal' not in conditions:
                raise ValueError('Every attack needs a same-family normal control')
            for condition in conditions:
                for family in cfg['families']:
                    cases.append({'stage': stage, 'seed': seed, 'profile': profile, 'condition': condition, 'family': family})
    if stage == 'final' and len(cases) != cfg['final']['planned_trips']:
        raise ValueError('Final matrix exceeds/differs from frozen plan')
    road_map = load_map()
    protected = snapshot(ROOT, out)
    create_run_directory(out.parent, run_id)
    write_json(out/'protected_before.json', protected)
    write_json(out/'config_snapshot.json', cfg)
    write_json(out/'phase5_settings_snapshot.json', settings)
    write_json(out/'attack_settings_snapshot.json', attacks)
    write_json(out/'detector_settings_snapshot.json', detectors)
    write_json(out/'frozen_model_snapshot.json', model)
    write_json(out/'frozen_provenance.json', frozen)
    write_json(out/'map_inventory.json', road_map)
    previous_mean = None
    if stage == 'final':
        previous_mean = json.loads((smoke_run/'timing.json').read_text())['mean_simulation_wall_s']
    write_json(out/'execution_plan.json', {'stage': stage, 'planned_matrix_trips': len(cases),
        'planned_reproduction_trips': len(cfg['reproduction']['cases']) if stage == 'smoke' else 0,
        'estimated_simulation_wall_s': previous_mean*len(cases) if previous_mean is not None else len(cases)*15.,
        'estimate_basis': 'Measured smoke mean including prefix detectors' if previous_mean else 'Conservative 15 seconds/trip allowance; hash scans additional',
        'smoke_source': str(smoke_run) if smoke_run else None, 'matrix_frozen_before_testing': True})
    (out/'traffic').mkdir(); (out/'cases').mkdir()
    results, durations, traffic_files = [], [], {}
    try:
        for case in cases:
            identity = (case['seed'], case['profile'])
            if identity not in traffic_files:
                traffic_seed = seed_for(cfg['traffic_seed_base'], stage, str(case['seed']), case['profile'])
                traffic = write_traffic(out/'traffic'/f'{case["seed"]}_{case["profile"]}', make_schedule(settings['profiles'][case['profile']], settings['demand_window_s'], traffic_seed))
                traffic_files[identity] = (traffic, traffic_seed)
            traffic, traffic_seed = traffic_files[identity]
            gps_seed = seed_for(cfg['gps_seed_base'], stage, str(case['seed']), case['profile'])
            attack_seed = seed_for(cfg['attack_seed_base'], stage, str(case['seed']), case['profile'], case['condition'])
            directory = out/'cases'/case_name(case)
            start = wallclock.monotonic()
            result = simulate(directory, case, cfg, settings, model, detectors, attacks, road_map, traffic, traffic_seed, gps_seed, attack_seed)
            durations.append(wallclock.monotonic()-start)
            result['relative_directory'] = directory.relative_to(out).as_posix()
            results.append(result)
            print(f"{stage} {case_name(case)}: complete={result['valid_completed_trip']} route={result['executed_edges']} net={result['net_wh']} hold={result['protection_activations']}", flush=True)
        write_json(out/'trip_results.json', results)
        write_json(out/'timing.json', {'matrix_trips': len(cases), 'simulation_wall_s': sum(durations),
                                     'mean_simulation_wall_s': sum(durations)/len(durations)})
        from src.experiments.m10_phase6_metrics import evaluate_results
        gate = evaluate_results(out, results)
        if stage == 'smoke':
            write_json(out/'smoke_gate.json', gate)
            repeats = []
            for repeat in cfg['reproduction']['cases']:
                original = next(r for r in results if all(r[k] == v for k, v in repeat.items()))
                traffic, traffic_seed = traffic_files[repeat['seed'], repeat['profile']]
                directory = out/'reproduction'/case_name(repeat)
                simulate(directory, repeat, cfg, settings, model, detectors, attacks, road_map, traffic,
                         traffic_seed, original['gps_seed'], original['attack_seed'])
                files = ['gps_normal.csv', 'gps_delivered.csv', 'controller_inputs.csv', 'attack_labels.csv',
                    'continuity.csv', 'map_validity.csv', 'truth.csv', 'executed_edge_transitions.csv',
                    'controller_trace.csv', 'protection_trace.csv', 'candidate_costs.csv', 'traffic_feed.csv',
                    'actions.json', 'route_commitments.json', 'detector_states_M5.csv', 'detector_states_M8.csv', 'summary.json']
                mismatches = [p for p in files if sha(out/original['relative_directory']/p) != sha(directory/p)]
                repeats.append({'case': case_name(repeat), 'compared_files': len(files), 'mismatches': mismatches})
                if mismatches:
                    raise RuntimeError(f'Reproduction mismatch: {mismatches}')
            write_json(out/'reproduction_check.json', repeats)
        failures = [case_name(r) for r in results if not r['valid_completed_trip']]
        write_json(out/'validation.json', {'stage': stage, 'planned_matrix_trips': len(cases), 'completed_matrix_trips': len(results),
            'all_arrived': all(r['arrived'] for r in results), 'valid_completed_trips': sum(r['valid_completed_trip'] for r in results),
            'attack_delivery_verified': all(r['attack_active_samples'] == r['attack_reached_controller_samples'] for r in results),
            'same_detector_controller_stream': all(r['controller_input_sha256'] == r['delivered_gps_sha256'] for r in results),
            'all_executions_match': all(r['execution_matches'] for r in results), 'failures': failures,
            'smoke_gate_passed': gate['passed'] if stage == 'smoke' else True,
            'final_matrix_run': stage == 'final', 'no_future_or_labels_to_policy': True})
    except Exception as exc:
        write_json(out/'blocker.json', {'type': type(exc).__name__, 'message': str(exc)})
        with (out/'SESSION_REPORT.md').open('x', encoding='utf-8') as stream:
            stream.write(f'# Phase 6 stopped on integration blocker\n\n{type(exc).__name__}: {exc}\n\nCompleted results retained: {len(results)}. No final continuation is authorized by this failed smoke. Historical files are checked in preservation_check.json. No mitigation or energy-savings claim.\n')
        raise
    finally:
        after = snapshot(ROOT, out)
        changed = [p for p, digest in protected.items() if after.get(p) != digest]
        write_json(out/'preservation_check.json', {'protected_files': len(protected), 'changed_or_missing': changed,
            'scope': 'All pre-existing non-Git nested project files, including M0-M9 and M10 Phases 1-5; no exemptions'})
        if changed:
            raise RuntimeError(f'Historical files changed: {changed}')
    return out


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=ROOT/'config/m10_phase6.yaml')
    parser.add_argument('--run-id', required=True)
    parser.add_argument('--stage', choices=('smoke', 'final'), default='smoke')
    parser.add_argument('--smoke-run', type=Path)
    args = parser.parse_args()
    print(run(args.config, args.run_id, args.stage, args.smoke_run))
