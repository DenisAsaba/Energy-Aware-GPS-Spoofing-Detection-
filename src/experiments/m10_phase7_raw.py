"""Independent, read-only Phase 7 accounting; no Phase 6 evaluator imports.

These functions audit saved observations and outcomes. They are not routing
policies and never issue vehicle commands. Energy units are Wh, SUMO XY meters,
and timestamps seconds. Fail closed on missing, nonfinite or misaligned evidence.
"""
from __future__ import annotations

from collections import deque
import csv
import hashlib
import json
import math
from pathlib import Path
from statistics import median
import xml.etree.ElementTree as ET

GPS = {'time_s', 'vehicle_id', 'gps_x_m', 'gps_y_m'}
FEATURES = ('remaining_km', 'aero_km', 'signal_count', 'travel_hours')


def need(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def number(value) -> float:
    result = float(value)
    need(math.isfinite(result), 'Nonfinite evidence value')
    return result


def load(path: Path):
    with path.open(encoding='utf-8-sig') as stream:
        return json.load(stream)


def rows(path: Path) -> list[dict]:
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        need(reader.fieldnames is not None and len(reader.fieldnames) == len(set(reader.fieldnames)), f'Invalid CSV header: {path}')
        result = list(reader)
    need(all(None not in r and None not in r.values() for r in result), f'Malformed CSV: {path}')
    return result


def digest(path: Path) -> str:
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def key(row: dict) -> tuple[float, str]:
    return number(row['time_s']), row['vehicle_id']


def aligned(*streams: list[dict]) -> None:
    expected = [key(r) for r in streams[0]]
    need(bool(expected) and len(expected) == len(set(expected)), 'Empty/duplicate sample keys')
    need(all([key(r) for r in stream] == expected for stream in streams), 'Evidence key alignment failed')


def energy_records(path: Path, vehicle: str, expected: list[float], initial: float) -> dict:
    records = [(number(t.get('time')), v) for t in ET.parse(path).getroot()
               for v in t if v.get('id') == vehicle]
    need(bool(records) and [t for t, _ in records] == expected, 'Missing/duplicate/misaligned battery sample')
    need(all(math.isclose(b-a, 1., abs_tol=1e-9) for a, b in zip(expected, expected[1:])), 'Battery clock gap')
    signed = [number(v.get('energyConsumed')) for _, v in records]
    net = math.fsum(signed)
    last = records[-1][1]
    need(abs(initial-number(last.get('actualBatteryCapacity'))-net) < 1e-5, 'Battery charge-drop mismatch')
    return {'net_wh': net, 'consumed_wh': math.fsum(max(0., x) for x in signed),
            'regenerated_wh': math.fsum(max(0., -x) for x in signed),
            'battery_samples': len(signed), 'battery_first_s': expected[0], 'battery_last_s': expected[-1],
            'max_abs_sample_wh': max(abs(x) for x in signed), 'last_sample_wh': signed[-1],
            'last_battery_speed_mps': number(last.get('speed')), 'last_battery_acceleration_mps2': number(last.get('acceleration')),
            '_signed': signed, '_charges': [number(v.get('actualBatteryCapacity')) for _, v in records]}


def independent_detectors(fixes: list[dict], settings: dict) -> dict[str, list[dict]]:
    """Re-derive M5/M8 from raw GPS; no historical feature/prediction API is called."""
    need(bool(fixes) and all(set(r) == GPS for r in fixes), 'Detector input must be exactly GPS fields')
    output = {'M5': [], 'M8': []}
    prior, prior_speed, prior_heading = None, None, None
    positions, speeds = deque(maxlen=5), deque(maxlen=4)
    policy = settings['m8_persistence']
    hits = deque(maxlen=policy['trigger_window'])
    active, clean = False, 0
    for fix in fixes:
        t, vehicle = key(fix)
        x, y = number(fix['gps_x_m']), number(fix['gps_y_m'])
        if prior is None:
            for name in output:
                output[name].append({'time_s': t, 'vehicle_id': vehicle, 'eligible': 0, 'predicted_attack': '', 'alarm_onset': 0})
            prior = t, vehicle, x, y
            continue
        need(vehicle == prior[1] and math.isclose(t-prior[0], 1., abs_tol=1e-9), 'Detector requires uniform per-trip clock')
        dt = t-prior[0]
        distance = math.hypot(x-prior[2], y-prior[3])
        speed = distance/dt
        heading = math.degrees(math.atan2(x-prior[2], y-prior[3])) % 360 if distance > 1e-9 else None
        values = {'estimated_speed_mps': speed,
                  'speed_change_mps': abs(speed-prior_speed) if prior_speed is not None else None,
                  'heading_change_deg': abs((heading-prior_heading+180) % 360-180) if heading is not None and prior_heading is not None else None,
                  'abs_acceleration_mps2': abs(speed-speeds[-1])/dt if speeds else None,
                  'speed_consistency_mps': None}
        if len(speeds) >= 4 and len(positions) >= 4:
            old = list(positions)[-4]
            values['speed_consistency_mps'] = abs(math.hypot(x-old[1], y-old[2])/(t-old[0])-median(speeds))
        threshold_names = {'estimated_speed_mps': 'max_speed_mps', 'speed_change_mps': 'max_speed_change_mps',
                           'heading_change_deg': 'max_heading_change_deg', 'abs_acceleration_mps2': 'max_abs_acceleration_mps2',
                           'speed_consistency_mps': 'max_speed_consistency_mps'}
        predicted = int(any(v is not None and threshold_names[k] in settings['m5_thresholds'] and
                            v > settings['m5_thresholds'][threshold_names[k]] for k, v in values.items()))
        raw = int(any(v is not None and v > settings['m8_thresholds'][threshold_names[k]] for k, v in values.items()))
        hits.append(raw)
        # Preserve the actual historical semantics, including non-raw-clean clearing.
        if sum(hits) >= policy['trigger_count']:
            active, clean = True, 0
        elif active:
            clean += 1
            if clean >= policy['clear_after_clean_fixes']:
                active, clean = False, 0
        for name, prediction in [('M5', predicted), ('M8', int(active))]:
            previous = output[name][-1]['predicted_attack'] or 0
            output[name].append({'time_s': t, 'vehicle_id': vehicle, 'eligible': 1,
                                 'predicted_attack': prediction, 'alarm_onset': int(prediction == 1 and previous == 0)})
        positions.append((t, x, y)); speeds.append(speed)
        prior, prior_speed, prior_heading = (t, vehicle, x, y), speed, heading
    return output


def protection(predictions: list[dict], required: int) -> list[dict]:
    need(isinstance(required, int) and required > 0, 'Invalid protection clean period')
    active, clean, result = False, 0, []
    for p in predictions:
        previous = active
        if p['eligible']:
            if p['predicted_attack']:
                active, clean = True, 0
            elif active:
                clean += 1
                if clean >= required:
                    active, clean = False, 0
        result.append({'time_s': p['time_s'], 'active': int(active), 'clean_count': clean,
                       'activation': int(active and not previous), 'resume': int(previous and not active)})
    return result


def detector_counts(predictions: list[dict], labels: list[dict]) -> dict:
    aligned(predictions, labels)
    counts = dict(tp=0, fp=0, tn=0, fn=0, eligible_attack=0, eligible_normal=0, excluded=0)
    for p, label in zip(predictions, labels):
        if not p['eligible']:
            counts['excluded'] += 1
            continue
        actual, predicted = int(label['attack_active']), int(p['predicted_attack'])
        counts[{(1, 1): 'tp', (1, 0): 'fn', (0, 1): 'fp', (0, 0): 'tn'}[actual, predicted]] += 1
        counts['eligible_attack' if actual else 'eligible_normal'] += 1
    return counts


def projection(x: float, y: float, shape: list) -> tuple[float, float]:
    lengths = [math.dist(a, b) for a, b in zip(shape, shape[1:])]
    total, walked, best = sum(lengths), 0., (math.inf, 0.)
    for a, b, length in zip(shape, shape[1:], lengths):
        if not length:
            continue
        u = min(1., max(0., ((x-a[0])*(b[0]-a[0])+(y-a[1])*(b[1]-a[1]))/(length*length)))
        candidate = math.hypot(x-a[0]-u*(b[0]-a[0]), y-a[1]-u*(b[1]-a[1])), (walked+u*length)/total
        if candidate[0] < best[0]:
            best = candidate
        walked += length
    return best


def audit_scores(fixes: list[dict], trace: list[dict], costs: list[dict], feeds: list[dict], road_map: dict,
                 model: dict, settings: dict) -> dict:
    """Recompute saved GPS matching and cost arithmetic, never choose a live route."""
    aligned(fixes, trace)
    feed_by_time = {}
    for f in feeds:
        feed_by_time.setdefault(number(f['time_s']), {})[f['edge_id']] = f
    costs_by_time = {}
    for c in costs:
        costs_by_time.setdefault(number(c['time_s']), []).append(c)
    history = []
    count = 0
    for fix, row in zip(fixes, trace):
        x, y, t = number(fix['gps_x_m']), number(fix['gps_y_m']), number(fix['time_s'])
        allowed = list(road_map['edges']) if not history else [history[-1], *road_map['edges'][history[-1]]['next']]
        # The implementation orders by distance, then edge ID, not fraction.
        (distance, fraction), edge = min(((projection(x, y, road_map['edges'][e]['shape']), e) for e in allowed), key=lambda q: (q[0][0], q[1]))
        if not history or history[-1] != edge:
            history.append(edge)
        need(row['estimated_edge'] == edge and row['estimated_prefix'] == '|'.join(history), 'GPS matcher replay mismatch')
        need(abs(number(row['fraction'])-fraction) < 1e-10 and abs(number(row['map_distance_m'])-distance) < 1e-8, 'GPS map distance/fraction mismatch')
        gate = distance > settings['max_map_distance_m']
        need(int(row['map_gate_failed']) == gate, 'Map gate flag mismatch')
        if not row['selected_route']:
            need(t not in costs_by_time, 'Unexpected cost records without proposal')
            continue
        need(not gate and row['protection_active'] == '0', 'Proposal during map failure or hold')
        candidates = [r for r in road_map['routes'] if r['edges'][:len(history)] == history]
        recorded = costs_by_time.get(t, [])
        need({r['route_id'] for r in candidates} == {c['route_id'] for c in recorded} and len(candidates) == len(recorded), 'Candidate set mismatch')
        totals = []
        for route in candidates:
            c = next(c for c in recorded if c['route_id'] == route['route_id'])
            values = dict.fromkeys(FEATURES, 0.)
            suffix = route['edges'][route['edges'].index(edge):]
            for index, name in enumerate(suffix):
                e, f = road_map['edges'][name], feed_by_time[t][name]
                need(number(f['observed_at_s']) <= t and set(f) == {'time_s','edge_id','observed_at_s','mean_speed_mps','vehicle_count','halted_count'}, 'Traffic feed leakage/schema mismatch')
                length = e['length_m']*(1-fraction if index == 0 else 1)
                speed = max(settings['speed_floor_mps'], min(e['speed_mps'], max(0., number(f['mean_speed_mps']))))
                signal = int(e['to'] in road_map['signals'])
                values['remaining_km'] += length/1000
                values['aero_km'] += length/1000*(speed/10)**2
                values['signal_count'] += signal
                values['travel_hours'] += (length/speed+settings['queue_headway_s']*number(f['halted_count'])+settings['mean_signal_delay_s']*signal)/3600
            predicted = sum(values[k]*model['coefficients'][k] for k in FEATURES)
            need(all(abs(values[k]-number(c[k])) < 1e-9 for k in FEATURES) and abs(predicted-number(c['predicted_remaining_wh'])) < 1e-8, 'Candidate cost arithmetic mismatch')
            totals.append((predicted, route['route_id']))
            count += 1
        need(min(totals)[1] == row['selected_route'], 'Saved proposal not minimum scored candidate')
    return {'gps_match_samples': len(fixes), 'cost_rows': count}


def read_trip(case: Path, source: Path) -> dict:
    summary = load(case/'summary.json')
    settings = load(source/'phase5_settings_snapshot.json')
    route_map = load(source/'map_inventory.json')
    model = load(source/'frozen_model_snapshot.json')
    detectors = load(source/'detector_settings_snapshot.json')
    cfg = load(source/'config_snapshot.json')
    inputs, delivered, normal = (rows(case/name) for name in ('controller_inputs.csv', 'gps_delivered.csv', 'gps_normal.csv'))
    truth, labels, trace = (rows(case/name) for name in ('truth.csv','attack_labels.csv','controller_trace.csv'))
    need(all(set(r) == GPS for r in inputs+delivered+normal), 'Truth/label fields leaked into GPS schema')
    aligned(inputs, delivered, normal, truth, labels, trace)
    need(digest(case/'controller_inputs.csv') == digest(case/'gps_delivered.csv'), 'Delivered/controller stream mismatch')
    vehicle = truth[0]['vehicle_id']
    evroot = ET.parse(case/'ev.rou.xml').getroot()
    ev = evroot.find('vehicle')
    initial = float(next(p.get('value') for p in ev.findall('param') if p.get('key') == 'device.battery.chargeLevel'))
    energy = energy_records(case/'battery.xml', vehicle, [number(r['native_battery_time_s']) for r in truth], initial)
    running = initial
    for t, charge, used in zip(truth, energy['_charges'], energy['_signed']):
        running -= used
        need(abs(running-charge) < 1e-5 and abs(number(t['battery_charge_wh'])-charge) < 1e-7, 'Per-state battery/truth charge mismatch')
    trips = ET.parse(case/'tripinfo.xml').getroot().findall('tripinfo')
    trip = next(t for t in trips if t.get('id') == vehicle)
    need(number(trip.get('arrival')) >= 0 and not trip.get('vaporized'), 'Incomplete/vaporized EV trip')
    gap = number(trip.get('arrival'))-energy['battery_last_s']
    need(math.isclose(gap, settings['step_s'], abs_tol=1e-9), 'Unexpected terminal battery gap')
    edges = []
    for r in truth:
        edge = r['road_id']
        if edge and not edge.startswith(':') and (not edges or edges[-1] != edge):
            edges.append(edge)
    route_ids = [r['route_id'] for r in route_map['routes'] if r['edges'] == edges]
    need(len(route_ids) == 1, 'Executed edges not a unique inventory route')
    actions = load(case/'actions.json')
    commits = [{'time_s': number(truth[0]['time_s']), 'route_id': ev.get('route'), 'changed': False, 'reason': 'initial_legal_vehicle_route'}]
    committed = ev.get('route')
    truth_by_time = {number(r['time_s']): r for r in truth}
    trace_by_time = {number(r['time_s']): r for r in trace}
    need(len({a['time_s'] for a in actions}) == len(actions), 'Duplicate action timestamps')
    for a in actions:
        t = number(a['time_s'])
        need(trace_by_time[t]['selected_route'] == a['selected_route'], 'Action/controller mismatch')
        need(a['actuator_truth_current_edge'] == truth_by_time[t]['road_id'], 'Actuator truth log mismatch')
        selected = next(r['edges'] for r in route_map['routes'] if r['route_id'] == a['selected_route'])
        if a['accepted']:
            prefix = []
            for r in truth:
                if number(r['time_s']) > t:
                    break
                if not r['road_id'].startswith(':') and (not prefix or prefix[-1] != r['road_id']):
                    prefix.append(r['road_id'])
            need(not truth_by_time[t]['road_id'].startswith(':') and selected[:len(prefix)] == prefix and a['route_after'] == selected, 'Illegal accepted action')
            changed = a['selected_route'] != committed
            committed = a['selected_route']
            commits.append({'time_s': t, 'route_id': committed, 'changed': changed, 'reason': 'accepted_selected_route'})
        else:
            need(a['route_before'] == a['route_after'], 'Rejected action changed installed route')
    need(commits == load(case/'route_commitments.json') and committed == route_ids[0], 'Commitment/execution mismatch')
    need(sum(bool(r['selected_route']) for r in trace) == len(actions), 'Unlogged route proposal')
    transitions = rows(case/'executed_edge_transitions.csv')
    rebuilt = []
    for r in truth:
        if not rebuilt or rebuilt[-1]['road_id'] != r['road_id']:
            rebuilt.append({'time_s': r['time_s'], 'road_id': r['road_id']})
    need(transitions == rebuilt, 'Executed transition log mismatch')
    score_check = audit_scores(inputs, trace, rows(case/'candidate_costs.csv'), rows(case/'traffic_feed.csv'), route_map, model, settings)
    predictions = independent_detectors(inputs, detectors)
    metrics = []
    for name, independent in predictions.items():
        stored = rows(case/f'detector_states_{name}.csv')
        aligned(independent, stored)
        for independent_row, saved in zip(independent, stored):
            need(int(saved['eligible']) == independent_row['eligible'] and str(saved['predicted_attack']) == str(independent_row['predicted_attack'])
                 and int(saved['alarm_onset']) == independent_row['alarm_onset'], f'Independent {name} detector mismatch: {case} time {saved["time_s"]}')
        metrics.append({'detector': name, **detector_counts(independent, labels)})
    responses = rows(case/'protection_trace.csv')
    if summary['family'].startswith('protected_'):
        name = summary['family'].split('_')[-1]
        derived = protection(predictions[name], cfg['response_clean_eligible_fixes'])
        aligned(inputs, responses)
        for d, r, c in zip(derived, responses, trace):
            need(all(number(r[k]) == v for k, v in d.items()) and int(c['protection_active']) == d['active'], 'Protection replay mismatch')
        need(all(not c['selected_route'] for c in trace if c['protection_active'] == '1'), 'Route proposal during protected hold')
    else:
        need(not responses, 'Unexpected non-protected response records')
    active = [r for r in labels if int(r['attack_active'])]
    delivered_count = 0
    onset, offset = number(labels[0]['onset_live_s']), number(labels[0]['offset_exclusive_live_s'])
    for n, d, label in zip(normal, delivered, labels):
        expected_active = summary['condition'] != 'normal' and onset <= number(d['time_s']) < offset
        need(int(label['attack_active']) == expected_active, 'Attack label interval mismatch')
        different = (n['gps_x_m'], n['gps_y_m']) != (d['gps_x_m'], d['gps_y_m'])
        need(expected_active == different, 'Attack delivery/inactive observations mismatch')
        delivered_count += int(different)
    command = load(case/'command.json')
    need(int(command[command.index('--seed')+1]) == summary['simulation_seed'] == summary['seed'], 'Simulation seed mismatch')
    traffic = Path(command[command.index('-r')+1].split(',')[1])
    need(digest(traffic) == summary['traffic_sha256'], 'Traffic input hash mismatch')
    background = [t for t in trips if t.get('id').startswith('bg_')]
    scheduled = len(ET.parse(traffic).getroot().findall('vehicle'))
    need(len(background) == scheduled and all(number(t.get('arrival')) >= 0 for t in background), 'Background traffic incomplete')
    actual = {**{k: summary[k] for k in ('stage','seed','profile','condition','family','simulation_seed','traffic_seed','gps_seed','attack_seed','traffic_sha256')},
              'source_run_id': source.name, 'case_id': case.name, 'case_directory': str(case),
              'net_wh': energy['net_wh'], 'consumed_wh': energy['consumed_wh'], 'regenerated_wh': energy['regenerated_wh'],
              'distance_m': number(trip.get('routeLength')), 'travel_time_s': number(trip.get('duration')),
              'arrival_s': number(trip.get('arrival')), 'depart_s': number(trip.get('depart')),
              'waiting_time_s': number(trip.get('waitingTime')), 'time_loss_s': number(trip.get('timeLoss')),
              'route_id': route_ids[0], 'executed_edges': edges, 'valid': True,
              'battery_gap_s': gap, 'battery_samples': energy['battery_samples'], 'max_abs_sample_wh': energy['max_abs_sample_wh'],
              'last_sample_wh': energy['last_sample_wh'], 'last_speed_mps': energy['last_battery_speed_mps'],
              'last_acceleration_mps2': energy['last_battery_acceleration_mps2'],
              'remaining_distance_m': number(trip.get('routeLength'))-number(truth[-1]['distance_m']),
              'actions_requested': len(actions), 'actions_accepted': sum(a['accepted'] for a in actions),
              'actions_rejected': sum(not a['accepted'] for a in actions),
              'protection_activations': sum(int(r['activation']) for r in responses),
              'protected_samples': sum(int(r['active']) for r in responses),
              'suppressed_opportunities': sum(int(r['suppressed_decision']) for r in trace),
              'map_gate_failures': sum(int(r['map_gate_failed']) for r in trace), 'gps_samples': len(inputs),
              'attack_delivered_samples': delivered_count, 'onset_s': onset, 'offset_s': offset,
              **score_check, '_actions': actions, '_commits': commits, '_trace': trace, '_responses': responses,
              '_truth': truth, '_normal': normal, '_gps': inputs, '_labels': labels, '_predictions': predictions,
              '_detector_metrics': metrics, '_traffic_path': str(traffic), '_signed_energy': energy['_signed']}
    for field in ('net_wh','consumed_wh','regenerated_wh','distance_m','travel_time_s','arrival_s'):
        need(abs(actual[field]-number(summary[field])) < 1e-6, f'Summary/raw mismatch {case} {field}')
    need(actual['route_id'] in route_ids and edges == summary['executed_edges'] and summary['valid_completed_trip'], 'Invalid recorded completion')
    need(actual['map_gate_failures'] == summary['map_gate_failed_samples'] and actual['protection_activations'] == summary['protection_activations'], 'Summary state count mismatch')
    return actual


def identity(row: dict, family: str | None = None, condition: str | None = None) -> tuple:
    return row['stage'], row['seed'], row['profile'], family or row['family'], condition or row['condition']


def pair(attack: dict, normal: dict) -> dict:
    need(normal['condition'] == 'normal', 'Counterfactual must be normal GPS')
    for field in ('stage','seed','profile','family','simulation_seed','traffic_seed','gps_seed','traffic_sha256','depart_s'):
        need(attack[field] == normal[field], f'Mismatched counterfactual: {field}')
    need(attack['valid'] and normal['valid'], 'Incomplete pair cannot earn energy savings')
    return {'route_difference': attack['executed_edges'] != normal['executed_edges'],
            **{f'delta_{k}': attack[k]-normal[k] for k in ('net_wh','distance_m','travel_time_s','waiting_time_s','time_loss_s')}}


def mitigation(protected: dict, protected_normal: dict, attack: dict, normal: dict) -> dict:
    """Rebuild every component without reading Phase 6 mitigation flags."""
    delta = pair(attack, normal)
    pair(protected, protected_normal)
    for other in (protected, protected_normal):
        for field in ('stage','seed','profile','simulation_seed','traffic_seed','gps_seed','traffic_sha256','depart_s'):
            need(other[field] == normal[field], f'Mitigation counterfactual mismatch: {field}')
    need(protected['condition'] == attack['condition'], 'Protected/unprotected attack mismatch')
    need(protected['attack_seed'] == attack['attack_seed'], 'Attack seed mismatch across detectors')
    diverging = []
    # Reproduce the published temporal-commit definition, while separately
    # requiring a genuine final executed difference and positive energy harm.
    for action in attack['_actions']:
        previous = [c for c in normal['_commits'] if c['time_s'] <= action['time_s']]
        if action['accepted'] and previous and action['selected_route'] != previous[-1]['route_id']:
            diverging.append(action['time_s'])
    first = min(diverging) if diverging else None
    before = lambda t: first is not None and protected['onset_s'] <= t <= first
    alerts = [number(r['time_s']) for r in protected['_responses'] if r['eligible'] == '1' and r['detector_alert'] == '1' and before(number(r['time_s']))]
    attack_alerts = [t for t in alerts if t < protected['offset_s']]
    holds = [number(r['time_s']) for r in protected['_trace'] if r['suppressed_decision'] == '1' and before(number(r['time_s']))]
    harmful = delta['route_difference'] and delta['delta_net_wh'] > 1e-5
    returned = protected['executed_edges'] == normal['executed_edges']
    confound_free = protected_normal['executed_edges'] == normal['executed_edges']
    benefit = attack['net_wh']-protected['net_wh']
    published = bool(harmful and returned and confound_free and alerts and holds and benefit > 1e-5)
    strict = bool(published and attack_alerts)
    if not harmful:
        status = 'neutral_no_unprotected_energy_harm'
    elif strict:
        status = 'criterion_match_emitted_states'
    else:
        status = 'failed_to_meet_mitigation_criterion'
    return {'source_run_id': protected['source_run_id'], 'stage': protected['stage'], 'seed': protected['seed'],
            'profile': protected['profile'], 'condition': protected['condition'], 'detector': protected['family'].split('_')[-1],
            'protected_case_id': protected['case_id'], 'protected_case_directory': protected['case_directory'],
            'protected_normal_case_id': protected_normal['case_id'], 'unprotected_attack_case_id': attack['case_id'],
            'unprotected_normal_case_id': normal['case_id'], 'normal_route': normal['route_id'],
            'spoofed_unprotected_route': attack['route_id'], 'protected_route': protected['route_id'],
            'normal_net_wh': normal['net_wh'], 'unprotected_attack_net_wh': attack['net_wh'],
            'protected_attack_net_wh': protected['net_wh'], 'attack_harm_wh': delta['delta_net_wh'],
            'protected_benefit_wh': benefit, 'unprotected_harmful': harmful, 'first_diverging_commit_s': first,
            'attack_interval_alert_before_commit': bool(attack_alerts), 'first_attack_alert_s': min(attack_alerts) if attack_alerts else None,
            'any_alert_before_commit': bool(alerts), 'first_suppressed_opportunity_s': min(holds) if holds else None,
            'returned_normal_route': returned, 'normal_route_confound_absent': confound_free,
            'lower_protected_energy': benefit > 1e-5, 'protection_activations': protected['protection_activations'],
            'suppressed_opportunities': len(holds), 'published_criterion_match': published, 'strict_criterion_match': strict,
            'status': status, 'original_route_id': 'm10_route_01',
            'protected_actions': json.dumps(protected['_actions'], separators=(',', ':')),
            'terminal_per_trip_signed_bound_to_preserve_benefit_wh': benefit/2 if benefit > 0 else None}
