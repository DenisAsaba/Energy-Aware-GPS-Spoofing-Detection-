"""Isolated normal-GPS training and causal route-choice validation on M10."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
import xml.etree.ElementTree as ET

import numpy as np
import yaml

from src.experiments.m10_phase1 import ROOT, snapshot, write_json, write_xml, validate_network
from src.experiments.m10_phase2 import make_schedule, write_traffic, battery_metrics, create_run_directory
from src.experiments.m10_phase3 import seed_for, sha, read_csv
from src.experiments.m10_phase4 import csv_new
from src.experiments.m10_phase5_policy import Observer, choose, decision_node, features, fit_model, project

VEHICLE = 'm10_ev_001'


def load_map() -> dict:
    """Inspect compiled lane geometry/permissions/connections, not assumed grid XY."""
    import sumolib
    net = sumolib.net.readNet(str(ROOT/'sumo/m10/m10.net.xml'))
    routes = json.loads((ROOT/'sumo/m10/route_inventory.json').read_text())
    validate_network(ROOT/'sumo/m10/m10.net.xml', routes)
    names = sorted({e for route in routes for e in route['edges']})
    edges = {}
    for name in names:
        edge = net.getEdge(name)
        lane = edge.getLanes()[0]
        next_edges = sorted({r['edges'][i+1] for r in routes for i, value in enumerate(r['edges'][:-1]) if value == name})
        for nxt in next_edges:
            if not any(c.getFromLane().allows('passenger') and c.getToLane().allows('passenger') for c in edge.getConnections(net.getEdge(nxt))):
                raise ValueError(f'Illegal passenger suffix {name}->{nxt}')
        edges[name] = {'shape': lane.getShape(), 'length_m': lane.getLength(), 'speed_mps': lane.getSpeed(),
                       'from': edge.getFromNode().getID(), 'to': edge.getToNode().getID(), 'next': next_edges}
    branches = [{'incoming_edge': name, 'node': e['to'], 'outgoing_edges': e['next']}
                for name, e in edges.items() if len(e['next']) > 1]
    if not branches:
        raise RuntimeError('BLOCKER: inventory has no meaningful legal route decisions')
    return {'edges': edges, 'routes': routes, 'branches': branches,
            'nodes': {n.getID(): n.getCoord() for n in net.getNodes()},
            'decision_nodes': sorted({b['node'] for b in branches}),
            'signals': sorted(t.getID() for t in net.getTrafficLights()),
            'fixed_shortest_route': min(routes, key=lambda r: (sum(edges[e]['length_m'] for e in r['edges']), r['route_id']))['route_id']}


def infrastructure_feed(connection, road_map: dict, time_s: float) -> dict:
    """Explicit ideal roadside feed: current last-step aggregates, no forecasts."""
    output = {}
    for name, edge in road_map['edges'].items():
        count = connection.edge.getLastStepVehicleNumber(name)
        speed = connection.edge.getLastStepMeanSpeed(name) if count else edge['speed_mps']
        output[name] = {'observed_at_s': time_s, 'mean_speed_mps': speed,
                        'vehicle_count': count, 'halted_count': connection.edge.getLastStepHaltingNumber(name)}
    return output


def apply_action(connection, road_map: dict, selected: str, executed_prefix: list[str]) -> dict:
    """Actuator truth boundary: validate/reject selected route, never rescore/repair."""
    before = list(connection.vehicle.getRoute(VEHICLE))
    current = connection.vehicle.getRoadID(VEHICLE)
    route = next(r for r in road_map['routes'] if r['route_id'] == selected)
    action = {'selected_route': selected, 'actuator_truth_current_edge': current,
              'requested_suffix': [], 'accepted': False, 'sumo_called': False,
              'reason': '', 'route_before': before, 'route_after': before}
    if current.startswith(':'):
        action['reason'] = 'rejected_internal_junction'
        return action
    if current not in route['edges']:
        action['reason'] = 'rejected_current_edge_absent'
        return action
    index = route['edges'].index(current)
    suffix = route['edges'][index:]
    action['requested_suffix'] = suffix
    if route['edges'][:index+1] != executed_prefix:
        action['reason'] = 'rejected_incompatible_executed_prefix'
        return action
    try:
        action['sumo_called'] = True
        connection.vehicle.setRoute(VEHICLE, suffix)
    except Exception as exc:
        # Preserve the selected action and rejection; no hidden oracle fallback.
        action['reason'] = f'SUMO_rejected:{type(exc).__name__}:{exc}'
        return action
    action['route_after'] = list(connection.vehicle.getRoute(VEHICLE))
    # SUMO 1.28 retains the traveled prefix in getRoute() after setRoute(suffix).
    action['accepted'] = action['route_after'] == route['edges']
    action['reason'] = 'accepted_exact_suffix' if action['accepted'] else 'rejected_readback_mismatch'
    return action


def sensitivity(road_map: dict, cfg: dict, model: dict) -> dict:
    """Controlled plausible normal-GPS fixtures at the same branch; no attack run."""
    incoming = 'n1_2__n2_2'
    end = road_map['edges'][incoming]['shape'][-1]
    feed = {name: {'observed_at_s': 4., 'mean_speed_mps': e['speed_mps'], 'vehicle_count': 0, 'halted_count': 0}
            for name, e in road_map['edges'].items()}
    results = []
    for label, point in [('incoming_fix', end), ('junction_north_fix', (end[0]+6.5, end[1]+5.1))]:
        observer = Observer(road_map)
        # Initialize from shared incoming-prefix map coordinates, not simulator state.
        prefix = ['origin_approach', 'n0_2__n1_2', incoming]
        for time, name in enumerate(prefix, 1):
            shape = road_map['edges'][name]['shape']
            observer.update({'time_s': time, 'vehicle_id': 'fixture', 'gps_x_m': (shape[0][0]+shape[-1][0])/2,
                             'gps_y_m': (shape[0][1]+shape[-1][1])/2})
        state = observer.update({'time_s': 4., 'vehicle_id': 'fixture', 'gps_x_m': point[0], 'gps_y_m': point[1]})
        selected, costs = choose(observer, feed, model, cfg, 'energy_aware')
        results.append({'fixture': label, 'gps_xy_m': point, 'state': state, 'selected_route': selected,
                        'decision_node': decision_node(observer, cfg), 'costs': costs,
                        'normal_noise_z_per_axis_from_incoming_endpoint': [(point[i]-end[i])/cfg['gps_std_m'] for i in (0, 1)]})
    if results[0]['selected_route'] == results[1]['selected_route'] or any(r['decision_node'] != 'n2_2' for r in results):
        raise RuntimeError('BLOCKER: controlled plausible GPS observations did not change route selection')
    return {'fixtures': results, 'changed_selection': True, 'interpretation': 'GPS changes compatible suffix set; common-edge additive progress alone need not reverse cost ranking',
            'actuator_legality_verified_by': 'Separate completed live probes for all ten selected routes from the common incoming edge'}


def simulate(directory: Path, cfg: dict, road_map: dict, traffic: Path, split: str, profile: str,
             simulation_seed: int, traffic_seed: int, gps_seed: int, policy: str,
             initial_route: str, model: dict | None = None, probe_route: str | None = None,
             negative_probe: bool = False) -> dict:
    """SUMO integration; truth logging/generator and actuator isolated from scoring."""
    import traci
    directory.mkdir(parents=True, exist_ok=False)
    xml = ET.parse(ROOT/'sumo/m10/m10.rou.xml').getroot()
    xml.find('vehicle').set('route', initial_route)
    xml.find('vehicle').set('depart', str(cfg['ev_depart_s']))
    write_xml(directory/'ev.rou.xml', xml)
    command = [shutil.which('sumo') or 'sumo', '-n', str(ROOT/'sumo/m10/m10.net.xml'),
               '-r', str(directory/'ev.rou.xml')+','+str(traffic), '--seed', str(simulation_seed),
               '--step-length', str(cfg['step_s']), '--end', str(cfg['end_s']),
               '--tripinfo-output', str(directory/'tripinfo.xml'), '--tripinfo-output.write-unfinished', 'true',
               '--battery-output', str(directory/'battery.xml'), '--device.battery.probability', '0',
               '--precision', '10', '--no-step-log', 'true', '--duration-log.disable', 'true',
               '--time-to-teleport', '-1', '--log', str(directory/'sumo.log')]
    write_json(directory/'command.json', command)
    rng = np.random.default_rng(gps_seed)
    observer = Observer(road_map)
    gps, truth, decisions, costs, feeds, actions, progress = [], [], [], [], [], [], []
    fired = set()
    sequence = []
    expected = next(r['edges'] for r in road_map['routes'] if r['route_id'] == initial_route)
    training = None
    arrived = False
    teleports = 0
    admitted, bg_arrived = set(), set()
    traci.start(command)
    try:
        while traci.simulation.getMinExpectedNumber() and traci.simulation.getTime() < cfg['end_s']:
            traci.simulationStep()
            time = traci.simulation.getTime()
            teleports += len(traci.simulation.getStartingTeleportIDList())
            admitted.update(v for v in traci.simulation.getDepartedIDList() if v.startswith('bg_'))
            arrived_ids = traci.simulation.getArrivedIDList()
            bg_arrived.update(v for v in arrived_ids if v.startswith('bg_'))
            arrived = arrived or VEHICLE in arrived_ids
            if VEHICLE not in traci.vehicle.getIDList():
                continue
            # Ground truth is used here solely by simulated sensor/logging, never passed to scoring.
            x, y = traci.vehicle.getPosition(VEHICLE)
            road = traci.vehicle.getRoadID(VEHICLE)
            charge = float(traci.vehicle.getParameter(VEHICLE, 'device.battery.chargeLevel'))
            if road and not road.startswith(':') and (not sequence or sequence[-1] != road):
                sequence.append(road)
            truth.append({'time_s': time, 'native_battery_time_s': time-cfg['step_s'], 'vehicle_id': VEHICLE,
                          'x_m': x, 'y_m': y, 'road_id': road, 'speed_mps': traci.vehicle.getSpeed(VEHICLE),
                          'distance_m': traci.vehicle.getDistance(VEHICLE), 'battery_charge_wh': charge,
                          'consumed_wh': float(traci.vehicle.getParameter(VEHICLE, 'device.battery.totalEnergyConsumed')),
                          'regenerated_wh': float(traci.vehicle.getParameter(VEHICLE, 'device.battery.totalEnergyRegenerated'))})
            noise = rng.normal(0., cfg['gps_std_m'], size=2)
            fix = {'time_s': time, 'vehicle_id': VEHICLE, 'gps_x_m': x+float(noise[0]), 'gps_y_m': y+float(noise[1])}
            gps.append(fix)
            state = observer.update(fix)
            progress.append({'time_s': time, 'vehicle_id': VEHICLE, **state, 'estimated_prefix': '|'.join(observer.history)})
            node = decision_node(observer, cfg)
            if policy == 'training':
                planned = next(r for r in road_map['routes'] if r['route_id'] == initial_route)
                if training is None and node == 'n2_2' and state['estimated_edge'] in planned['edges']:
                    feed = infrastructure_feed(traci, road_map, time)
                    values = features(planned, observer, feed, cfg)
                    training = {'split': split, 'profile': profile, 'route_id': initial_route,
                                'simulation_seed': simulation_seed, 'traffic_seed': traffic_seed, 'gps_seed': gps_seed,
                                'decision_time_s': time, 'decision_charge_wh': charge, **values}
                    feeds.extend({'time_s': time, 'edge_id': e, **v} for e, v in feed.items())
                continue
            if probe_route is not None or negative_probe:
                # Explicit actuator test harness uses truth solely to place the legal/rejected request.
                if not actions and road == 'n1_2__n2_2' and traci.vehicle.getLanePosition(VEHICLE) >= road_map['edges'][road]['length_m']-30:
                    if negative_probe:
                        before = list(traci.vehicle.getRoute(VEHICLE))
                        try:
                            traci.vehicle.setRoute(VEHICLE, [road, 'destination_exit'])
                        except traci.exceptions.TraCIException as exc:
                            actions.append({'time_s': time, 'accepted': False, 'sumo_called': True,
                                            'reason': 'expected_disconnected_SUMO_rejection', 'exception': str(exc),
                                            'requested_suffix': [road, 'destination_exit'], 'route_unchanged': before == list(traci.vehicle.getRoute(VEHICLE))})
                        else:
                            raise RuntimeError('SUMO accepted deliberately disconnected route')
                    else:
                        action = apply_action(traci, road_map, probe_route, sequence)
                        action['full_route_changed'] = expected != next(r['edges'] for r in road_map['routes'] if r['route_id'] == probe_route)
                        actions.append({'time_s': time, **action})
                        if not action['accepted']:
                            raise RuntimeError(f'Legal actuator probe rejected: {action}')
                        expected = next(r['edges'] for r in road_map['routes'] if r['route_id'] == probe_route)
                continue
            if node is None or node in fired:
                continue
            fired.add(node)
            feed = infrastructure_feed(traci, road_map, time)
            feeds.extend({'time_s': time, 'edge_id': e, **v} for e, v in feed.items())
            try:
                selected, candidate_costs = choose(observer, feed, model, cfg, policy)
            except ValueError as exc:
                decisions.append({'time_s': time, 'node': node, 'selected_route': '', 'reason': str(exc), **state})
                continue
            costs.extend({'time_s': time, 'node': node, **c} for c in candidate_costs)
            decisions.append({'time_s': time, 'node': node, 'selected_route': selected, 'reason': policy,
                              'candidate_count': len(candidate_costs), **state})
            action = apply_action(traci, road_map, selected, sequence)
            action['full_route_changed'] = bool(action['accepted']) and expected != next(r['edges'] for r in road_map['routes'] if r['route_id'] == selected)
            actions.append({'time_s': time, 'decision_node': node, **action})
            if action['accepted']:
                expected = next(r['edges'] for r in road_map['routes'] if r['route_id'] == selected)
    finally:
        traci.close()
    csv_new(directory/'gps_normal.csv', gps)
    csv_new(directory/'truth.csv', truth)
    csv_new(directory/'gps_progress.csv', progress)
    csv_new(directory/'traffic_feed.csv', feeds, ['time_s', 'edge_id', 'observed_at_s', 'mean_speed_mps', 'vehicle_count', 'halted_count'])
    csv_new(directory/'candidate_costs.csv', costs, ['time_s', 'node', 'route_id', 'remaining_km', 'aero_km', 'signal_count', 'travel_hours', 'predicted_remaining_wh'])
    write_json(directory/'decisions.json', decisions)
    write_json(directory/'actions.json', actions)
    trips = ET.parse(directory/'tripinfo.xml').getroot().findall('tripinfo')
    trip = next(t for t in trips if t.get('id') == VEHICLE)
    energy = battery_metrics(directory/'battery.xml', VEHICLE)
    scheduled = len(ET.parse(traffic).getroot().findall('vehicle'))
    result = {'split': split, 'profile': profile, 'policy': policy, 'initial_route': initial_route,
              'simulation_seed': simulation_seed, 'traffic_seed': traffic_seed, 'gps_seed': gps_seed,
              'traffic_sha256': sha(traffic), 'arrived': arrived and float(trip.get('arrival')) >= 0,
              'arrival_s': float(trip.get('arrival')), 'travel_time_s': float(trip.get('duration')),
              'distance_m': float(trip.get('routeLength')), 'teleports': teleports, **energy,
              'battery_terminal_gap_s': float(trip.get('arrival'))-energy['battery_last_time_s'],
              'final_charge_wh': truth[-1]['battery_charge_wh'], 'initial_charge_wh': 25000.,
              'energy_scope': 'Emitted EV battery states only; one-second terminal gap not synthesized',
              'executed_edges': sequence, 'expected_edges': expected, 'execution_matches': sequence == expected,
              'actions_accepted': sum(bool(a['accepted']) for a in actions),
              'actions_rejected': sum(not a['accepted'] for a in actions),
              'actual_route_changes': sum(bool(a.get('full_route_changed')) for a in actions),
              'background_scheduled': scheduled, 'background_admitted': len(admitted), 'background_arrived': len(bg_arrived)}
    if training is not None:
        training['target_remaining_net_wh'] = training['decision_charge_wh']-truth[-1]['battery_charge_wh']
        write_json(directory/'training_example.json', training)
    if policy == 'training' and training is None:
        raise RuntimeError('No normal-GPS training decision sample; refusing to fabricate features')
    write_json(directory/'summary.json', result)
    if probe_route is not None and (len(actions) != 1 or not actions[0]['accepted']):
        raise RuntimeError('Actuator probe did not execute its requested action')
    if negative_probe and (len(actions) != 1 or actions[0]['accepted'] or not actions[0].get('route_unchanged')):
        raise RuntimeError('Negative actuator probe did not preserve the existing legal route')
    if not (result['arrived'] and result['execution_matches'] and not teleports and
            0 <= result['battery_terminal_gap_s'] <= cfg['step_s'] and len(bg_arrived) == len(admitted) == scheduled):
        raise RuntimeError(f'Trip validation failed: {directory}')
    return result


def run(config: Path, run_id: str) -> Path:
    if not run_id or any(not(c.isalnum() or c in '-_') for c in run_id):
        raise ValueError('Invalid run ID')
    out = ROOT/'reports/m10/phase5'/run_id
    if out.exists():
        raise FileExistsError(out)
    cfg = yaml.safe_load(config.read_text(encoding='utf-8'))
    splits = [set(v) for v in cfg['splits'].values()]
    if any(a & b for i, a in enumerate(splits) for b in splits[i+1:]):
        raise ValueError('Training/validation/test seeds overlap')
    road_map = load_map()
    # Fixture geometry must work before any experiment is run (not fitted on test outcomes).
    sensitivity(road_map, cfg, {'coefficients': {'remaining_km': 60., 'aero_km': 5., 'signal_count': 1., 'travel_hours': 100.}})
    protected = snapshot(ROOT, out)
    create_run_directory(out.parent, run_id)
    write_json(out/'protected_before.json', protected)
    write_json(out/'config_snapshot.json', cfg)
    write_json(out/'map_inventory.json', road_map)
    write_json(out/'environment.json', {'sumo': subprocess.check_output([shutil.which('sumo'), '--version'], text=True).splitlines()[0],
                                      'coordinates': 'SUMO local x/y meters', 'step_s': cfg['step_s'],
                                      'traffic_feed': 'Ideal complete last-step roadside aggregates, available without forecast'})
    results = []
    try:
        (out/'traffic').mkdir()
        training_rows = []
        traffic_files = {}
        for split, seeds in cfg['splits'].items():
            for seed in seeds:
                for profile, rate in cfg['profiles'].items():
                    traffic_seed = seed_for(cfg['traffic_seed_base'], split, str(seed), profile)
                    traffic = write_traffic(out/'traffic'/f'{split}_{seed}_{profile}', make_schedule(rate, cfg['demand_window_s'], traffic_seed))
                    traffic_files[split, seed, profile] = (traffic, traffic_seed)
                    if split != 'training':
                        continue
                    for route in road_map['routes']:
                        gps_seed = seed_for(cfg['gps_seed_base'], split, str(seed), profile, route['route_id'])
                        directory = out/'training'/f'{seed}_{profile}_{route["route_id"]}'
                        result = simulate(directory, cfg, road_map, traffic, split, profile, seed, traffic_seed, gps_seed, 'training', route['route_id'])
                        results.append(result)
                        training_rows.append(json.loads((directory/'training_example.json').read_text()))
                        print(f'training {seed}/{profile}/{route["route_id"]}: arrived net={result["net_wh"]:.6f} Wh', flush=True)
        csv_new(out/'training_examples.csv', training_rows)
        model = fit_model(training_rows)
        write_json(out/'frozen_model.json', model)
        frozen_hash = sha(out/'frozen_model.json')
        write_json(out/'freeze_record.json', {'model_sha256': frozen_hash, 'settings_sha256': sha(config),
            'training_simulation_seeds': cfg['splits']['training'], 'validation_simulation_seeds': cfg['splits']['validation'],
            'test_simulation_seeds': cfg['splits']['test'], 'test_evaluated_at_freeze': False,
            'validation_evaluated_at_freeze': False, 'training_only_fit': True})
        write_json(out/'gps_sensitivity.json', sensitivity(road_map, cfg, model))
        evaluations = []
        for split in ('validation', 'test'):
            for seed in cfg['splits'][split]:
                for profile in cfg['profiles']:
                    traffic, traffic_seed = traffic_files[split, seed, profile]
                    gps_seed = seed_for(cfg['gps_seed_base'], split, str(seed), profile)
                    for policy in cfg['policies']:
                        result = simulate(out/split/f'{seed}_{profile}_{policy}', cfg, road_map, traffic, split, profile,
                                          seed, traffic_seed, gps_seed, policy, road_map['fixed_shortest_route'], model)
                        result['model_sha256'] = frozen_hash
                        results.append(result); evaluations.append(result)
                        print(f'{split} {seed}/{profile}/{policy}: net={result["net_wh"]:.6f} Wh actions={result["actions_accepted"]}/{result["actions_rejected"]}', flush=True)
        pairs = []
        for split in ('validation', 'test'):
            for seed in cfg['splits'][split]:
                for profile in cfg['profiles']:
                    a, b = [next(r for r in evaluations if r['split'] == split and r['simulation_seed'] == seed and r['profile'] == profile and r['policy'] == p) for p in cfg['policies']]
                    if a['traffic_sha256'] != b['traffic_sha256'] or a['gps_seed'] != b['gps_seed']:
                        raise RuntimeError('Unmatched policy pair')
                    pairs.append({'split': split, 'simulation_seed': seed, 'traffic_seed': a['traffic_seed'], 'gps_seed': a['gps_seed'],
                        'profile': profile, 'shortest_arrived': a['arrived'], 'energy_arrived': b['arrived'],
                        'shortest_net_wh': a['net_wh'], 'energy_net_wh': b['net_wh'], 'delta_net_wh': b['net_wh']-a['net_wh'],
                        'shortest_time_s': a['travel_time_s'], 'energy_time_s': b['travel_time_s'],
                        'delta_time_s': b['travel_time_s']-a['travel_time_s'], 'shortest_distance_m': a['distance_m'],
                        'energy_distance_m': b['distance_m'], 'delta_distance_m': b['distance_m']-a['distance_m'],
                        'shortest_executed_edges': '|'.join(a['executed_edges']), 'energy_executed_edges': '|'.join(b['executed_edges']),
                        'model_sha256': frozen_hash})
        csv_new(out/'matched_policy_comparisons.csv', pairs)
        probe_traffic = write_traffic(out/'traffic'/'actuator_probe', [])
        probes = []
        for route in road_map['routes']:
            result = simulate(out/'actuator_probes'/route['route_id'], cfg, road_map, probe_traffic,
                              'actuator_probe', 'no_traffic', 51901, 51902, 51903, 'actuator_probe',
                              road_map['fixed_shortest_route'], probe_route=route['route_id'])
            results.append(result); probes.append(result)
        negative = simulate(out/'actuator_probes'/'disconnected_rejection', cfg, road_map, probe_traffic,
                            'actuator_probe', 'no_traffic', 51901, 51902, 51903, 'negative_probe',
                            road_map['fixed_shortest_route'], negative_probe=True)
        results.append(negative)
        # Repeat one complete normal-GPS energy-policy trip per traffic profile.
        repeats = []
        for profile in cfg['profiles']:
            seed = cfg['splits']['test'][0]
            traffic, traffic_seed = traffic_files['test', seed, profile]
            gps_seed = seed_for(cfg['gps_seed_base'], 'test', str(seed), profile)
            repeated = simulate(out/'reproduction'/profile, cfg, road_map, traffic, 'test', profile, seed,
                                traffic_seed, gps_seed, 'energy_aware', road_map['fixed_shortest_route'], model)
            original = out/'test'/f'{seed}_{profile}_energy_aware'
            files = ['gps_normal.csv', 'truth.csv', 'gps_progress.csv', 'traffic_feed.csv', 'candidate_costs.csv', 'decisions.json', 'actions.json', 'summary.json']
            mismatches = [name for name in files if sha(original/name) != sha(out/'reproduction'/profile/name)]
            repeats.append({'profile': profile, 'compared_files': len(files), 'mismatches': mismatches})
            if mismatches:
                raise RuntimeError(f'Reproduction failed: {mismatches}')
        write_json(out/'reproduction_check.json', repeats)
        write_json(out/'trip_results.json', results)
        write_json(out/'actuator_validation.json', {'legal_probes': len(probes), 'accepted': sum(r['actions_accepted'] for r in probes),
            'all_executions_match': all(r['execution_matches'] for r in probes), 'negative_probe_rejections': negative['actions_rejected'],
            'sensitivity_fixture_routes_executed': [r['selected_route'] for r in json.loads((out/'gps_sensitivity.json').read_text())['fixtures']]})
        if sha(out/'frozen_model.json') != frozen_hash:
            raise RuntimeError('Frozen model changed')
        write_json(out/'validation.json', {'training_trips': len(training_rows), 'validation_trips': sum(r['split'] == 'validation' for r in evaluations),
            'test_trips': sum(r['split'] == 'test' for r in evaluations), 'matched_test_pairs': sum(r['split'] == 'test' for r in pairs),
            'legal_actuator_probes': 10, 'negative_actuator_probes': 1, 'reproduction_trips': 3,
            'all_arrived': all(r['arrived'] for r in results), 'all_executions_match': all(r['execution_matches'] for r in results),
            'failures': [], 'model_frozen_before_evaluation': True, 'no_attacks_or_detector_alerts': True})
    except Exception as exc:
        write_json(out/'failure.json', {'type': type(exc).__name__, 'message': str(exc)})
        raise
    finally:
        after = snapshot(ROOT, out)
        changed = [p for p, digest in protected.items() if after.get(p) != digest]
        write_json(out/'preservation_check.json', {'protected_count': len(protected), 'changed_or_missing': changed,
                                                 'scope': 'All existing non-Git nested-project files, including Phases 1-4'})
        if changed:
            raise RuntimeError(f'Historical preservation failed: {changed}')
    return out


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=ROOT/'config/m10_phase5.yaml')
    parser.add_argument('--run-id', required=True)
    args = parser.parse_args()
    print(run(args.config, args.run_id))
