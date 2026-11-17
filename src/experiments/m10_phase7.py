"""Independent Phase 7 scientific audit of the preserved Phase 6 experiment."""
from __future__ import annotations

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

import numpy as np
import yaml

from src.experiments.m10_phase7_raw import (need, number, load, rows, digest, read_trip, pair,
                                          mitigation, identity, key)

ROOT = Path(__file__).resolve().parents[2]
SOURCES = {'smoke': ROOT/'reports/m10/phase6/m10_phase6_completion_20261116_002_smoke',
           'final': ROOT/'reports/m10/phase6/m10_phase6_bounded_20261116_001_final'}


def json_new(path: Path, value) -> None:
    with path.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, indent=2, allow_nan=False)


def csv_new(path: Path, records: list[dict]) -> None:
    columns = list(dict.fromkeys(k for r in records for k in r))
    with path.open('x', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader(); writer.writerows(records)


def snapshot(root: Path, exclude: Path) -> dict:
    files = []
    for directory, dirs, names in os.walk(root):
        base = Path(directory)
        dirs[:] = [d for d in dirs if d != '.git' and not (base/d).is_relative_to(exclude)]
        files.extend(base/name for name in names)
    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(pool.map(lambda p: (p.relative_to(root).as_posix(), digest(p)), files))


def seed(base: int, *parts: str) -> int:
    return int.from_bytes(hashlib.sha256((str(base)+'|'+'|'.join(parts)).encode()).digest()[:4], 'big')


def provenance() -> dict:
    cfg = yaml.safe_load((ROOT/'config/m10_phase6.yaml').read_text(encoding='utf-8'))
    five = yaml.safe_load((ROOT/cfg['phase5_settings']).read_text(encoding='utf-8'))
    four = yaml.safe_load((ROOT/cfg['detector_settings']).read_text(encoding='utf-8'))
    historical = yaml.safe_load((ROOT/four['frozen_detector_config']).read_text(encoding='utf-8'))['detector']
    calibration, selection = load(ROOT/four['calibration_report']), load(ROOT/four['selection_report'])
    need(historical['m8_thresholds'] == calibration['thresholds'], 'Detector calibration lineage mismatch')
    need(historical['m5_thresholds'] == {k: calibration['thresholds'][k] for k in historical['m5_thresholds']}, 'M5 lineage mismatch')
    need(historical['m8_persistence'] == selection['selected']['policy'], 'Persistence selection mismatch')
    five_source = ROOT/cfg['source_phase5_run']
    need(five == load(five_source/'config_snapshot.json'), 'Phase5 settings mismatch')
    model = load(five_source/'frozen_model.json')
    need(digest(five_source/'frozen_model.json') == load(five_source/'freeze_record.json')['model_sha256'], 'Model freeze mismatch')
    freeze = load(SOURCES['smoke']/'frozen_provenance.json')
    need(freeze == load(SOURCES['final']/'frozen_provenance.json'), 'Smoke/final provenance differs')
    hashes = {**freeze['source_hashes'], **freeze['detector_provenance']['source_hashes'], 'config/m10_phase6.yaml': freeze['config_sha256']}
    for name, expected in hashes.items():
        need(digest(ROOT/name) == expected, f'Frozen source changed: {name}')
    for source in SOURCES.values():
        need(load(source/'config_snapshot.json') == cfg and load(source/'phase5_settings_snapshot.json') == five, 'Run settings mismatch')
        need(load(source/'detector_settings_snapshot.json') == historical and load(source/'frozen_model_snapshot.json') == model, 'Run detector/model snapshot mismatch')
    prior = {s for group in five['splits'].values() for s in group}
    smoke, final = set(cfg['smoke']['seeds']), set(cfg['final']['seeds'])
    calibration_seeds = set(historical['calibration_trip_seeds'])
    need(not (prior & (smoke | final) or smoke & final or calibration_seeds & (smoke | final)), 'Seed overlap')
    return {'verified_source_hashes': hashes, 'model': model, 'detectors': historical,
            'phase5_splits': five['splits'], 'smoke_seeds': sorted(smoke), 'final_seeds': sorted(final),
            'detector_calibration_seeds': sorted(calibration_seeds),
            'calibration_selection_criterion': selection['criterion'],
            'no_refitting': True, 'same_routes_used_in_training_and_evaluation': True,
            'limits': 'Hash equality establishes present consistency and saved lineage, not an independent timestamped proof of when freezing occurred.'}


def planned_cases(stage: str, cfg: dict) -> set[tuple]:
    profiles = cfg['smoke']['conditions_by_profile'] if stage == 'smoke' else {p: cfg['final']['conditions'] for p in cfg['final']['profiles']}
    return {(stage, s, p, f, c) for s in cfg[stage]['seeds'] for p, conditions in profiles.items() for c in conditions for f in cfg['families']}


def load_all() -> list[dict]:
    cfg = yaml.safe_load((ROOT/'config/m10_phase6.yaml').read_text(encoding='utf-8'))
    all_trips = []
    for stage, source in SOURCES.items():
        saved = load(source/'trip_results.json')
        need({identity(r) for r in saved} == planned_cases(stage, cfg) and len(saved) == len(planned_cases(stage, cfg)), 'Missing/duplicate planned case')
        results = []
        for index, saved_row in enumerate(saved):
            directory = source/saved_row['relative_directory']
            need(load(directory/'summary.json') == {k: v for k, v in saved_row.items() if k != 'relative_directory'}, 'Trip list/case summary mismatch')
            trip = read_trip(directory, source)
            for name, base, parts in [('traffic_seed', cfg['traffic_seed_base'], (stage,str(trip['seed']),trip['profile'])),
                                      ('gps_seed', cfg['gps_seed_base'], (stage,str(trip['seed']),trip['profile'])),
                                      ('attack_seed', cfg['attack_seed_base'], (stage,str(trip['seed']),trip['profile'],trip['condition']))]:
                need(trip[name] == seed(base, *parts), f'Seed derivation mismatch: {name}')
            # Verify the noise realization independently from the physical truth.
            noise = np.random.default_rng(trip['gps_seed']).normal(0., 3., size=(trip['gps_samples'], 2))
            for i, (truth, normal) in enumerate(zip(trip['_truth'], trip['_normal'])):
                for axis, field in enumerate(('x_m','y_m')):
                    need(abs(number(normal['gps_'+field])-number(truth[field])-noise[i, axis]) < 1e-9, 'GPS noise stream mismatch')
            results.append(trip)
            if (index+1) % 20 == 0 or index+1 == len(saved):
                print(f'Independent raw audit: {stage} {index+1}/{len(saved)}', flush=True)
        indexed = {identity(t): t for t in results}
        for trip in results:
            if trip['condition'] == 'normal':
                continue
            normal = indexed[identity(trip, condition='normal')]
            pair(trip, normal)
            # No pre-onset physical or observation differences within an arm.
            prefix = lambda records: [r for r in records if number(r['time_s']) < trip['onset_s']]
            need(prefix(trip['_truth']) == prefix(normal['_truth']) and prefix(trip['_gps']) == prefix(normal['_gps']), 'Pre-attack paired prefix differs')
            if trip['family'] == 'fixed_shortest':
                need(digest(Path(trip['case_directory'])/'truth.csv') == digest(Path(normal['case_directory'])/'truth.csv'), 'Fixed baseline physically changed under observation attack')
        all_trips.extend(results)
    return all_trips


def aggregations(records: list[dict], fields: list[str], dimensions: list[str]) -> list[dict]:
    groups = defaultdict(list)
    for r in records:
        groups[tuple(r[d] for d in dimensions)].append(r)
    result = []
    for values, group in sorted(groups.items()):
        result.append({**dict(zip(dimensions, values)), 'evaluated_comparisons': len(group),
                       **{name: sum(int(r[name]) for r in group) for name in fields}})
    return result


def comparisons(trips: list[dict]) -> tuple[list, list, list]:
    indexed = {identity(t): t for t in trips}
    pairs, mitigations, normal_costs = [], [], []
    for trip in trips:
        if trip['condition'] == 'normal':
            if trip['family'].startswith('protected_'):
                reference = indexed[identity(trip, family='unprotected_energy')]
                # Same condition, traffic, seed, departure and initial EV.
                for f in ('traffic_sha256','gps_seed','simulation_seed','traffic_seed','depart_s'):
                    need(trip[f] == reference[f], 'Normal protection counterfactual mismatch')
                normal_costs.append({k: trip[k] for k in ('stage','seed','profile','source_run_id','case_id','case_directory','family')} |
                    {'detector': trip['family'].split('_')[-1], 'reference_case_id': reference['case_id'],
                     'unprotected_route': reference['route_id'], 'protected_route': trip['route_id'],
                     'normal_route_difference': trip['route_id'] != reference['route_id'],
                     'false_alarm_activations': trip['protection_activations'], 'protected_samples': trip['protected_samples'],
                     'suppressed_opportunities': trip['suppressed_opportunities'],
                     **{'cost_'+k: trip[k]-reference[k] for k in ('net_wh','distance_m','travel_time_s','waiting_time_s','time_loss_s')},
                     'requested_actions': json.dumps(trip['_actions'], separators=(',',':'))})
            continue
        normal = indexed[identity(trip, condition='normal')]
        delta = pair(trip, normal)
        requested = {a['selected_route'] for a in trip['_actions']}
        original = {a['selected_route'] for a in normal['_actions']}
        accepted = {a['selected_route'] for a in trip['_actions'] if a['accepted']}
        original_accepted = {a['selected_route'] for a in normal['_actions'] if a['accepted']}
        pairs.append({k: trip[k] for k in ('stage','seed','profile','condition','family','case_id','source_run_id')} |
                     {**delta, 'normal_case_id': normal['case_id'], 'normal_route': normal['route_id'], 'attacked_route': trip['route_id'],
                      'new_requested_route_ids': '|'.join(sorted(requested-original)),
                      'new_accepted_route_ids': '|'.join(sorted(accepted-original_accepted)),
                      'energy_increased': delta['delta_net_wh'] > 1e-5,
                      'harmful_executed_change': delta['route_difference'] and delta['delta_net_wh'] > 1e-5,
                      'beneficial_executed_change': delta['route_difference'] and delta['delta_net_wh'] < -1e-5})
        if trip['family'].startswith('protected_'):
            attack = indexed[identity(trip, family='unprotected_energy')]
            reference = indexed[identity(trip, family='unprotected_energy', condition='normal')]
            mitigations.append(mitigation(trip, normal, attack, reference))
    return pairs, mitigations, normal_costs


def consistency(pairs: list[dict], matches: list[dict], normal: list[dict]) -> dict:
    """Only after independent accounting, compare against published rows."""
    checked = dict(pair_rows=0, mitigation_rows=0, normal_cost_rows=0)
    for stage, source in SOURCES.items():
        published_pairs = {(int(r['seed']),r['profile'],r['condition'],r['family']): r for r in rows(source/'normal_pair_comparisons.csv')}
        for independent in [r for r in pairs if r['stage'] == stage]:
            r = published_pairs[int(independent['seed']),independent['profile'],independent['condition'],independent['family']]
            need((r['executed_route_difference'] == 'True') == independent['route_difference'], 'Published executed-route result mismatch')
            need(all(abs(number(r['delta_'+k])-independent['delta_'+k]) < 1e-6 for k in ('net_wh','distance_m','travel_time_s')), 'Published paired delta mismatch')
            need(r['new_requested_route_ids'] == independent['new_requested_route_ids'] and r['new_accepted_route_ids'] == independent['new_accepted_route_ids'], 'Published route-identity result mismatch')
            checked['pair_rows'] += 1
        published_m = {(int(r['seed']),r['profile'],r['condition'],r['family'].split('_')[-1]): r for r in rows(source/'mitigation_outcomes.csv')}
        for independent in [r for r in matches if r['stage'] == stage]:
            r = published_m[int(independent['seed']),independent['profile'],independent['condition'],independent['detector']]
            need((r['successful_mitigation_conservative'] == 'True') == independent['published_criterion_match'], 'Published mitigation criterion mismatch')
            need(abs(number(r['protected_minus_unprotected_attack_wh'])+independent['protected_benefit_wh']) < 1e-6, 'Published mitigation energy mismatch')
            checked['mitigation_rows'] += 1
        published_n = {(int(r['seed']),r['profile'],r['family'].split('_')[-1]): r for r in rows(source/'normal_false_alarm_costs.csv')}
        for independent in [r for r in normal if r['stage'] == stage]:
            r = published_n[int(independent['seed']),independent['profile'],independent['detector']]
            need(abs(number(r['cost_net_wh'])-independent['cost_net_wh']) < 1e-6 and int(r['false_alarm_protection_activations']) == independent['false_alarm_activations'], 'Published false-alarm cost mismatch')
            checked['normal_cost_rows'] += 1
    return checked


def mechanism_evidence(trips: list[dict], matches: list[dict], normal_costs: list[dict]) -> tuple[list,list,list]:
    indexed = {identity(t): t for t in trips}
    selected = [m for m in matches if m['strict_criterion_match']]
    selected += [r for r in normal_costs if abs(r['cost_net_wh']) > 1e-5]
    timelines, sensitivity, state_differences = [], [], []
    for result in selected:
        family = 'protected_'+result['detector']
        condition = result.get('condition','normal')
        protected = indexed[result['stage'],result['seed'],result['profile'],family,condition]
        unprotected = indexed[result['stage'],result['seed'],result['profile'],'unprotected_energy',condition]
        focus = result.get('first_diverging_commit_s')
        if focus is None:
            focus = next(a['time_s'] for a in protected['_actions'] if a['accepted'] and a['full_route_changed'])
        for arm in (protected, unprotected):
            actions = {a['time_s']: a for a in arm['_actions']}
            response = {number(r['time_s']): r for r in arm['_responses']}
            truths = {number(r['time_s']): r for r in arm['_truth']}
            # Include all alerts/activations and all suppressed/selected decisions,
            # plus every fix near the decisive opportunity, without cherry-picking.
            for trace in arm['_trace']:
                t = number(trace['time_s']); r = response.get(t, {})
                if not (focus-35 <= t <= focus+25 or trace['selected_route'] or trace['suppressed_decision'] == '1'):
                    continue
                a = actions.get(t, {})
                timelines.append({'evidence_case': protected['case_id'], 'arm': arm['family'], 'source_run_id': arm['source_run_id'],
                                  'time_s': t, 'attack_active': int(arm['condition'] != 'normal' and arm['onset_s'] <= t < arm['offset_s']),
                                  'detector_alert': r.get('detector_alert',''), 'activation': r.get('activation',''),
                                  'resume': r.get('resume',''), 'protection_active': trace['protection_active'],
                                  'map_distance_m': trace['map_distance_m'], 'map_gate_failed': trace['map_gate_failed'],
                                  'node': trace['node'], 'estimated_edge': trace['estimated_edge'],
                                  'estimated_prefix': trace['estimated_prefix'], 'reason': trace['reason'],
                                  'suppressed_decision': trace['suppressed_decision'], 'selected_route': trace['selected_route'],
                                  'action_accepted': a.get('accepted',''), 'action_reason': a.get('reason',''),
                                  'truth_road': truths[t]['road_id'], 'truth_speed_mps': truths[t]['speed_mps']})
        difference = abs(unprotected['net_wh']-protected['net_wh'])
        bound = difference/2
        observed = max(protected['max_abs_sample_wh'], unprotected['max_abs_sample_wh'])
        sensitivity.append({'evidence_case': protected['case_id'], 'source_run_id': protected['source_run_id'],
                            'absolute_emitted_difference_wh': difference, 'terminal_gap_s_each': 1.,
                            'signed_terminal_bound_per_trip_to_guarantee_sign_wh': bound,
                            'equivalent_abs_terminal_power_bound_kw': bound*3.6,
                            'max_observed_abs_one_second_wh': observed,
                            'sign_survives_empirical_envelope': difference > 2*observed,
                            'empirical_envelope_is_certified_bound': False,
                            'protected_last_speed_mps': protected['last_speed_mps'],
                            'unprotected_last_speed_mps': unprotected['last_speed_mps'],
                            'protected_last_acceleration_mps2': protected['last_acceleration_mps2'],
                            'unprotected_last_acceleration_mps2': unprotected['last_acceleration_mps2'],
                            'protected_last_sample_wh': protected['last_sample_wh'],
                            'unprotected_last_sample_wh': unprotected['last_sample_wh'],
                            'protected_remaining_distance_m': protected['remaining_distance_m'],
                            'unprotected_remaining_distance_m': unprotected['remaining_distance_m'],
                            'classification_scope': 'Confirmed emitted-state sign; complete-trip sign conditional on unknown terminal differential'})
        # Establish whether a physical divergence precedes the observed decision.
        for t in sorted(set(number(r['time_s']) for r in protected['_truth']) & set(number(r['time_s']) for r in unprotected['_truth'])):
            p = next(r for r in protected['_truth'] if number(r['time_s']) == t)
            u = next(r for r in unprotected['_truth'] if number(r['time_s']) == t)
            if any(abs(number(p[k])-number(u[k])) > 1e-8 for k in ('x_m','y_m','speed_mps','battery_charge_wh')):
                state_differences.append({'evidence_case': protected['case_id'], 'first_physical_difference_s': t,
                                          'decisive_unprotected_commit_s': focus, 'physical_difference_after_commit': t > focus})
                break
    return timelines, sensitivity, state_differences


def traffic_context(trips: list[dict]) -> tuple[list, list]:
    """Describe realized stops/energy and static signals, without causal apportionment."""
    net = ET.parse(ROOT/'sumo/m10/m10.net.xml').getroot()
    programs = {r.get('id'): r for r in net.findall('tlLogic')}
    links = {r.get('via'): r for r in net.findall('connection') if r.get('tl')}

    def phase(tls: str, time: float) -> str:
        logic = programs[tls]
        phases = logic.findall('phase')
        duration = sum(number(p.get('duration')) for p in phases)
        local = (time-number(logic.get('offset')))%duration
        for p in phases:
            if local < number(p.get('duration')):
                return p.get('state')
            local -= number(p.get('duration'))
        raise ValueError('Unresolved static signal phase')

    edges, signals = [], []
    for trip in trips:
        grouped = defaultdict(lambda: {'samples': 0, 'stopped_samples': 0, 'net_wh': 0.})
        previous = None
        for truth, energy in zip(trip['_truth'], trip['_signed_energy']):
            road = truth['road_id']
            group = grouped[road]
            group['samples'] += 1
            group['stopped_samples'] += int(number(truth['speed_mps']) <= .1)
            group['net_wh'] += energy
            if road != previous and road.startswith(':'):
                link = links.get(road+'_0')
                if link is not None:
                    t, tls, index = number(truth['time_s']), link.get('tl'), int(link.get('linkIndex'))
                    signals.append({'source_run_id': trip['source_run_id'], 'case_id': trip['case_id'],
                                    'time_s': t, 'native_time_s': t-1., 'road_id': road, 'signal_id': tls,
                                    'link_index': index, 'static_state_at_t_minus_1': phase(tls,t-1)[index],
                                    'static_state_at_t': phase(tls,t)[index],
                                    'interpretation': 'Static program reconstruction at both clock conventions; not a logged signal sensor or isolated causal effect'})
            previous = road
        for road, group in sorted(grouped.items()):
            edges.append({'source_run_id': trip['source_run_id'], 'case_id': trip['case_id'], 'road_id': road, **group})
    return edges, signals


def repeats(out: Path, trips: list[dict], matches: list[dict], normal_costs: list[dict]) -> list[dict]:
    """Reproduce only the complete counterfactual sets behind the six key findings."""
    selected = set()
    for m in matches:
        if m['strict_criterion_match']:
            for case in (m['protected_case_id'], m['protected_normal_case_id'], m['unprotected_attack_case_id'], m['unprotected_normal_case_id']):
                selected.add((m['stage'], case))
    for n in normal_costs:
        if abs(n['cost_net_wh']) > 1e-5:
            selected.update(((n['stage'], n['case_id']), (n['stage'], n['reference_case_id'])))
    plan = {'planned_repeated_trips': len(selected), 'selected_cases': sorted(selected),
            'estimated_simulation_wall_s': len(selected)*10.,
            'reason': 'Phase6 independently repeated only three smoke cases, not the four final matches or both false-cost counterfactuals. Repeat their shared whole-trip counterfactual union; no new conditions or tuning.'}
    json_new(out/'reproduction_plan.json', plan)
    print(f'Bounded reproducibility plan: {len(selected)} whole trips; estimate {plan["estimated_simulation_wall_s"]} s.', flush=True)
    # Reuse the untouched implementation for execution only. Independent outcome
    # calculations above never import its evaluators or protection/controller.
    from src.experiments.m10_phase6 import simulate
    comparable = ['gps_normal.csv','gps_delivered.csv','controller_inputs.csv','attack_labels.csv','continuity.csv',
                  'map_validity.csv','truth.csv','executed_edge_transitions.csv','controller_trace.csv','protection_trace.csv',
                  'candidate_costs.csv','traffic_feed.csv','actions.json','route_commitments.json',
                  'detector_states_M5.csv','detector_states_M8.csv','summary.json']
    checked = []
    for stage, case in sorted(selected):
        original = next(t for t in trips if t['stage'] == stage and t['case_id'] == case)
        source = SOURCES[stage]
        directory = out/'reproduction'/stage/case
        metadata = {k: original[k] for k in ('stage','seed','profile','condition','family')}
        simulate(directory, metadata, load(source/'config_snapshot.json'), load(source/'phase5_settings_snapshot.json'),
                 load(source/'frozen_model_snapshot.json'), load(source/'detector_settings_snapshot.json'),
                 load(source/'attack_settings_snapshot.json'), load(source/'map_inventory.json'),
                 Path(original['_traffic_path']), original['traffic_seed'], original['gps_seed'], original['attack_seed'])
        mismatches = [p for p in comparable if digest(directory/p) != digest(Path(original['case_directory'])/p)]
        need(not mismatches, f'Independent repeat mismatch {case}: {mismatches}')
        # Reparse every newly emitted battery state and validate it independently.
        read_trip(directory, source)
        checked.append({'source_run_id': source.name, 'stage': stage, 'case_id': case,
                        'new_directory': str(directory), 'compared_files': len(comparable), 'mismatches': mismatches})
        print(f'Reproduced {stage}/{case}: {len(comparable)} files identical', flush=True)
    return checked


def run(out: Path, prepared: bool = False, repeat_critical: bool = False) -> Path:
    if out.exists():
        need(prepared and sorted(p.name for p in out.iterdir()) == ['protected_before.json'], 'Occupied audit output; use a fresh run ID')
    else:
        out.mkdir(parents=True, exist_ok=False)
        json_new(out/'protected_before.json', snapshot(ROOT.parent, out))
    baseline = load(out/'protected_before.json')
    try:
        lineage = provenance(); json_new(out/'provenance_audit.json', lineage)
        trips = load_all()
        pairs, matches, normal = comparisons(trips)
        checked = consistency(pairs, matches, normal)
        csv_new(out/'raw_trip_audit.csv', [{k: v for k, v in t.items() if not k.startswith('_')} for t in trips])
        csv_new(out/'all_attack_normal_pairs.csv', pairs)
        csv_new(out/'all_protected_comparisons.csv', matches)
        csv_new(out/'all_normal_protection_costs.csv', normal)
        csv_new(out/'mitigation_matches.csv', [m for m in matches if m['strict_criterion_match']])
        from src.experiments.m10_phase7_attribution import audit as specificity_audit
        csv_new(out/'detector_specificity_audit.csv', specificity_audit(out))
        csv_new(out/'false_alarm_cost_cases.csv', [n for n in normal if abs(n['cost_net_wh']) > 1e-5])
        final_u = [r for r in pairs if r['stage'] == 'final' and r['family'] == 'unprotected_energy']
        csv_new(out/'six_unprotected_executed_changes.csv', [r for r in final_u if r['route_difference']])
        for dimensions in (['stage'],['stage','detector'],['stage','condition'],['stage','profile'],['stage','seed'],['stage','detector','condition','profile','seed']):
            csv_new(out/('mitigation_by_'+'_'.join(dimensions)+'.csv'), aggregations(matches,
                ['unprotected_harmful','attack_interval_alert_before_commit','returned_normal_route','normal_route_confound_absent',
                 'lower_protected_energy','published_criterion_match','strict_criterion_match'], dimensions))
        for dimensions in (['stage'],['stage','condition'],['stage','profile'],['stage','seed']):
            unprotected = [r for r in pairs if r['family'] == 'unprotected_energy']
            csv_new(out/('unprotected_by_'+'_'.join(dimensions)+'.csv'), aggregations(unprotected,
                ['route_difference','harmful_executed_change','beneficial_executed_change'], dimensions))
        detector_metrics = []
        for trip in trips:
            for m in trip['_detector_metrics']:
                record = {k: trip[k] for k in ('stage','seed','profile','condition','family','case_id')} | m
                published = next(r for r in rows(SOURCES[trip['stage']]/'detector_metrics.csv')
                                 if int(r['seed']) == trip['seed'] and all(r[k] == trip[k] for k in ('profile','condition','family')) and r['detector'] == m['detector'])
                need(all(int(published[k]) == m[k] for k in ('tp','fp','tn','fn','eligible_attack','eligible_normal')), 'Published detector denominator mismatch')
                record['attack_event_detected'] = int(m['tp'] > 0)
                record['attack_events'] = int(trip['condition'] != 'normal')
                detector_metrics.append(record)
        csv_new(out/'independent_detector_counts.csv', detector_metrics)
        for dimensions in (['stage','family','detector'], ['stage','family','detector','condition'],
                           ['stage','family','detector','profile'], ['stage','family','detector','seed']):
            grouped = aggregations(detector_metrics, ['tp','fp','tn','fn','eligible_attack','eligible_normal','excluded','attack_event_detected','attack_events'], dimensions)
            for record in grouped:
                record['normal_false_positive_rate'] = record['fp']/record['eligible_normal'] if record['eligible_normal'] else None
                record['attack_recall'] = record['tp']/record['eligible_attack'] if record['eligible_attack'] else None
            csv_new(out/('detectors_by_'+'_'.join(dimensions)+'.csv'), grouped)
        timeline, terminal, physical = mechanism_evidence(trips, matches, normal)
        csv_new(out/'key_case_timelines.csv', timeline)
        csv_new(out/'terminal_uncertainty.csv', terminal)
        csv_new(out/'first_physical_divergence.csv', physical)
        edge_energy, signal_context = traffic_context(trips)
        csv_new(out/'energy_and_stops_by_edge.csv', edge_energy)
        csv_new(out/'signal_entry_context.csv', signal_context)
        repeated = repeats(out, trips, matches, normal) if repeat_critical else []
        json_new(out/'reproduction_check.json', repeated)
        summary = {'audited_matrix_trips': len(trips), 'raw_battery_samples': sum(t['battery_samples'] for t in trips),
                   'independent_detector_streams': len(detector_metrics), 'independent_cost_rows': sum(t['cost_rows'] for t in trips),
                   'independent_gps_match_samples': sum(t['gps_match_samples'] for t in trips),
                   'final_unprotected_pairs': len(final_u), 'final_executed_changes': sum(r['route_difference'] for r in final_u),
                   'final_harmful_changes': sum(r['harmful_executed_change'] for r in final_u),
                   'final_protected_comparisons': sum(m['stage'] == 'final' for m in matches),
                   'final_strict_matches': sum(m['strict_criterion_match'] for m in matches if m['stage'] == 'final'),
                   'normal_comparisons': len(normal), 'nonzero_normal_cost_cases': sum(abs(n['cost_net_wh']) > 1e-5 for n in normal),
                   'published_results_crosschecks': checked, 'independent_repeated_trips': len(repeated),
                   'no_new_policies_or_tuning': True, 'full_trip_energy_sign_unconditionally_certified': False}
        json_new(out/'audit_summary.json', summary)
        env = dict(os.environ, M10_PHASE7_RESULTS=str(out), PYTHONDONTWRITEBYTECODE='1')
        command = [sys.executable,'-B','-m','unittest','discover','-s','tests','-p','test_m10_phase7.py','-v']
        with (out/'phase7_tests.log').open('x', encoding='utf-8') as stream:
            tested = subprocess.run(command, cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT)
        need(tested.returncode == 0, 'Phase7 audit tests failed; see phase7_tests.log')
        after = snapshot(ROOT.parent, out)
        preservation = {'protected_files': len(baseline), 'changed_or_missing': [p for p, h in baseline.items() if after.get(p) != h],
                        'scope': 'All pre-existing non-Git outer-workspace files including all M0-M9 and M10 Phases1-6 outputs; no baseline exemptions'}
        json_new(out/'preservation_check.json', preservation)
        need(not preservation['changed_or_missing'], 'Historical evidence changed during audit')
        from src.experiments.m10_phase7_report import write_report
        write_report(out, summary, lineage, matches, normal, pairs, terminal, physical, preservation, command)
        print('Phase7 complete:', out/'SESSION_REPORT.md', flush=True)
        return out
    except Exception as exc:
        if not (out/'blocker.json').exists():
            json_new(out/'blocker.json', {'type': type(exc).__name__, 'message': str(exc)})
        if not (out/'SESSION_REPORT.md').exists():
            with (out/'SESSION_REPORT.md').open('x', encoding='utf-8') as stream:
                stream.write(f'# Phase7 stopped on inconsistent or missing evidence\n\n{type(exc).__name__}: {exc}\n\nNo original evidence overwritten; no invented finding. Retained outputs are partial, not acceptance evidence.\n')
        raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-id', required=True)
    parser.add_argument('--prepared-baseline', action='store_true')
    parser.add_argument('--repeat-critical', action='store_true')
    args = parser.parse_args()
    need(bool(args.run_id) and all(c.isalnum() or c in '-_' for c in args.run_id), 'Invalid run ID')
    run(ROOT/'reports/m10/phase7'/args.run_id, args.prepared_baseline, args.repeat_critical)
