"""Frozen M5/M8 multi-road observation evaluation. No simulation or route actions."""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
from collections import defaultdict
import platform

import numpy as np
import yaml

from src.experiments.m10_phase1 import ROOT, snapshot, write_json
from src.experiments.m10_phase2 import create_run_directory
from src.experiments.m10_phase3 import read_csv, sha
from src.experiments.m10_phase3_audit import audit, require
from src.experiments.m10_phase4_adapters import read_gps, predict

DETECTORS = ('M5', 'M8')


def csv_new(path: Path, rows: list[dict], fields: list[str] | None = None) -> None:
    """Exclusive CSV creation, including header-only outputs when no alerts occur."""
    columns = fields or list(dict.fromkeys(k for row in rows for k in row))
    with path.open('x', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def key(row: dict) -> tuple[float, str]:
    return float(row['time_s']), row['vehicle_id']


def align(predictions: list[dict], labels: list[dict]) -> None:
    """Require complete ordered one-to-one alignment, never silently intersect."""
    keys = [key(r) for r in predictions]
    require(len(keys) == len(set(keys)), 'Duplicate prediction key')
    require(keys == [key(r) for r in labels], 'Prediction/label alignment mismatch')
    require(all(str(r['attack_active']) in ('0', '1') for r in labels), 'Invalid binary labels')


def rates(counts: dict) -> dict:
    """Undefined ratios are null, not zero; all denominators are explicit."""
    tp, fp, tn, fn = (counts[k] for k in ('tp', 'fp', 'tn', 'fn'))
    ratio = lambda n, d: n/d if d else None
    return {**counts, 'eligible_normal': fp+tn, 'eligible_attack': tp+fn,
            'precision': ratio(tp, tp+fp), 'recall': ratio(tp, tp+fn),
            'f1': ratio(2*tp, 2*tp+fp+fn), 'false_positive_rate': ratio(fp, fp+tn)}


def confusion(predictions: list[dict], labels: list[dict]) -> dict:
    align(predictions, labels)
    counts = dict(tp=0, fp=0, tn=0, fn=0, input_samples=len(predictions), eligible_samples=0, excluded_samples=0)
    for p, label in zip(predictions, labels):
        if not p['eligible']:
            counts['excluded_samples'] += 1
            continue
        require(str(p['predicted_attack']) in ('0', '1'), 'Invalid eligible prediction')
        counts['eligible_samples'] += 1
        actual, predicted = int(label['attack_active']), int(p['predicted_attack'])
        counts[{(1, 1): 'tp', (0, 1): 'fp', (0, 0): 'tn', (1, 0): 'fn'}[actual, predicted]] += 1
    return rates(counts)


def event_metrics(predictions: list[dict], labels: list[dict], guard_s: float) -> dict:
    """One configured event per attacked trip; pre-existing alarms are disclosed."""
    align(predictions, labels)
    active = [label for label in labels if int(label['attack_active'])]
    if not active:
        return {'event_count': 0, 'detected_events': 0, 'missed_events': 0,
                'detection_delay_s': None, 'new_alarm_delay_s': None,
                'alarm_at_onset': 0, 'onset_alarm_carried_from_before': 0,
                **{f'{phase}_{suffix}': 0 for phase in ('before', 'during', 'after')
                   for suffix in ('eligible', 'alert_samples', 'alarm_onsets')}}
    onset = float(active[0]['onset_s']); offset = float(active[0]['offset_exclusive_s'])
    output = {'event_count': 1}
    for phase, selected in (
        ('before', [p for p in predictions if float(p['time_s']) < onset]),
        ('during', [p for p in predictions if onset <= float(p['time_s']) < offset]),
        ('after', [p for p in predictions if float(p['time_s']) >= offset])):
        eligible = [p for p in selected if p['eligible']]
        output[f'{phase}_eligible'] = len(eligible)
        output[f'{phase}_alert_samples'] = sum(int(p['predicted_attack']) for p in eligible)
        output[f'{phase}_alarm_onsets'] = sum(int(p['alarm_onset']) for p in eligible)
    detected = [float(p['time_s']) for p in predictions if p['eligible'] and int(p['predicted_attack']) and onset <= float(p['time_s']) < offset]
    new = [float(p['time_s']) for p in predictions if p['eligible'] and p['alarm_onset'] and onset <= float(p['time_s']) < offset]
    onset_row = next(p for p in predictions if float(p['time_s']) == onset)
    output.update(detected_events=int(bool(detected)), missed_events=int(not detected),
                  detection_delay_s=min(detected)-onset if detected else None,
                  new_alarm_delay_s=min(new)-onset if new else None,
                  alarm_at_onset=int(onset_row['predicted_attack'] or 0),
                  onset_alarm_carried_from_before=int(bool(onset_row['predicted_attack']) and not onset_row['alarm_onset']))
    for name, lo, hi in (('onset_boundary', onset, onset+guard_s),
                         ('stable', onset+guard_s, offset-guard_s),
                         ('recovery_boundary', offset, offset+guard_s)):
        subset = [p for p in predictions if p['eligible'] and lo <= float(p['time_s']) < hi]
        output[f'{name}_eligible'] = len(subset)
        output[f'{name}_alert_samples'] = sum(int(p['predicted_attack']) for p in subset)
        output[f'{name}_raw_anomalies'] = sum(int(p.get('m8_raw_anomaly', p['predicted_attack'])) for p in subset)
        output[f'{name}_alarm_onsets'] = sum(int(p['alarm_onset']) for p in subset)
    return output


def frozen_settings(cfg: dict) -> tuple[dict, dict]:
    """Verify threshold and policy lineage against historical normal calibration."""
    historical = ROOT/cfg['frozen_detector_config']
    settings = yaml.safe_load(historical.read_text(encoding='utf-8'))['detector']
    calibration = json.loads((ROOT/cfg['calibration_report']).read_text())
    selection = json.loads((ROOT/cfg['selection_report']).read_text())
    require(settings['m8_thresholds'] == calibration['thresholds'], 'Frozen threshold mismatch')
    require(settings['m5_thresholds'] == {k: calibration['thresholds'][k] for k in settings['m5_thresholds']}, 'M5 frozen subset mismatch')
    require(settings['m8_persistence'] == selection['selected']['policy'], 'Frozen persistence mismatch')
    require(settings['rolling_speed_window'] == 4, 'Unexpected historical rolling window')
    paths = [cfg['frozen_detector_config'], cfg['calibration_report'], cfg['selection_report'],
             'src/detection/gps_only.py', 'src/detection/m8_detector.py']
    provenance = {'settings': settings, 'source_hashes': {p: sha(ROOT/p) for p in paths},
                  'tuning_on_m10': False, 'calibration_trips': calibration['calibration_trips'],
                  'selection_criterion': selection['criterion'], 'threshold_variant': 'Stage 2A paired M5 subset; not original single-trip M5 thresholds',
                  'm8_implementation_semantics': 'hits>=k sets/refreshes alarm; otherwise active alarm increments counter regardless of raw hit; clear at 3 such fixes'}
    return settings, provenance


def preflight(source: Path, step_s: float) -> tuple[list[dict], dict]:
    """Verify all observations, labels and truth keys before any evaluation."""
    rows = read_csv(source/'observation_summary.csv')
    expected = {(f'm10_route_{i:02}', p, c) for i in range(1, 11)
                for p in ('no_traffic', 'light', 'heavy') for c in ('normal', 'offset', 'jump', 'drift', 'map_valid')}
    require(len(rows) == 150 and {(r['route_id'], r['traffic_profile'], r['condition']) for r in rows} == expected, 'Incomplete Phase 3 matrix')
    checked = 0
    for row in rows:
        case = source/row['case']
        observations = read_gps(case/row['condition']/'gps_delivered.csv', step_s)
        normal = read_gps(case/'gps_normal.csv', step_s)
        labels = read_csv(case/row['condition']/'attack_labels.csv')
        truth = read_csv(case/'truth.csv')
        align(observations, labels)
        require([key(r) for r in observations] == [key(r) for r in normal] == [key(r) for r in truth], 'Source keys mismatch')
        require(len(observations) == int(row['samples']), 'Source sample mismatch')
        for ob, n, label in zip(observations, normal, labels):
            t = float(ob['time_s'])
            active = row['condition'] != 'normal' and float(label['onset_s']) <= t < float(label['offset_exclusive_s'])
            require(int(label['attack_active']) == active, 'Source label interval mismatch')
            if not active:
                require(ob == n, 'Source inactive observation mismatch')
        require(sum(int(r['attack_active']) for r in labels) == int(row['affected_samples']), 'Source active sample mismatch')
        checked += len(observations)
    return rows, {'cases': len(rows), 'observation_rows': checked, 'aligned': True, 'step_s': step_s,
                  'coordinate_units': 'SUMO local x/y meters', 'independent_phase3_audit': audit(source)}


def context_rows(truth: list[dict], labels: list[dict], condition: str, cfg: dict, junctions: list[tuple]) -> list[dict]:
    """Privileged offline annotations only. Never called by prediction adapters."""
    align(truth, labels)
    output = []
    for t, label in zip(truth, labels):
        distance = min(math.hypot(float(t['x_m'])-x, float(t['y_m'])-y) for x, y in junctions)
        time = float(t['time_s'])
        near = condition != 'normal' and min(abs(time-float(label['onset_s'])), abs(time-float(label['offset_exclusive_s']))) <= cfg['boundary_guard_s']
        output.append({'time_s': t['time_s'], 'vehicle_id': t['vehicle_id'],
                       'at_intersection': int(t['road_id'].startswith(':') or distance <= cfg['intersection_radius_m']),
                       'internal_junction': int(t['road_id'].startswith(':')),
                       'junction_distance_m': distance, 'stopped': int(float(t['speed_mps']) <= cfg['stop_speed_mps']),
                       'near_attack_boundary': int(near)})
    return output


def aggregate(rows: list[dict], dimensions: list[str]) -> list[dict]:
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row[d] for d in dimensions)].append(row)
    output = []
    for values, group in sorted(groups.items()):
        totals = {k: sum(r[k] for r in group) for k in ('tp', 'fp', 'tn', 'fn', 'input_samples', 'eligible_samples', 'excluded_samples')}
        events = sum(r['event_count'] for r in group)
        delays = [r['detection_delay_s'] for r in group if r['detection_delay_s'] is not None]
        output.append({**dict(zip(dimensions, values)), 'cases': len(group), **rates(totals),
                       'event_count': events, 'detected_events': sum(r['detected_events'] for r in group),
                       'event_detection_rate': sum(r['detected_events'] for r in group)/events if events else None,
                       'missed_events': sum(r['missed_events'] for r in group),
                       'mean_delay_detected_only_s': sum(delays)/len(delays) if delays else None,
                       'delay_denominator_detected_events': len(delays),
                       **{k: sum(r[k] for r in group) for k in ('before_alert_samples', 'during_alert_samples', 'after_alert_samples',
                                                               'before_eligible', 'during_eligible', 'after_eligible',
                                                               'before_alarm_onsets', 'during_alarm_onsets', 'after_alarm_onsets',
                                                               'onset_alarm_carried_from_before')}})
    return output


def evaluate(source: Path, out: Path, cfg: dict, cases: list[dict], settings: dict) -> list[dict]:
    # All predictions are persisted before any scoring labels/truth are opened here.
    cached = {}
    for case in cases:
        identity, condition = case['case'], case['condition']
        for detector in DETECTORS:
            target = out/'cases'/identity/condition/detector
            target.mkdir(parents=True, exist_ok=False)
            predictions = predict(source/identity/condition/'gps_delivered.csv', detector, settings, cfg['step_s'])
            cached[identity, condition, detector] = predictions
            csv_new(target/'predictions.csv', [{k: p[k] for k in ('time_s', 'vehicle_id', 'predicted_attack')} for p in predictions])
            csv_new(target/'eligibility.csv', [{k: p[k] for k in ('time_s', 'vehicle_id', 'eligible', 'exclusion_reason', 'rolling_feature_available')} for p in predictions])
            csv_new(target/'detector_states.csv', [{k: v for k, v in p.items() if not k.startswith('_')} for p in predictions])
        print(f"predicted {identity}/{condition}: M5 and M8", flush=True)
    import sumolib
    net = sumolib.net.readNet(str(ROOT/'sumo/m10/m10.net.xml'))
    junctions = [node.getCoord() for node in net.getNodes() if node.getID().startswith('n')]
    metrics, events, contexts, false_alerts, map_segments = [], [], [], [], []
    context_fields = ['detector', 'case', 'route_id', 'traffic_profile', 'condition', 'time_s', 'vehicle_id', 'at_intersection', 'internal_junction', 'junction_distance_m', 'stopped', 'near_attack_boundary']
    for case in cases:
        identity, condition = case['case'], case['condition']
        base = {k: case[k] for k in ('case', 'route_id', 'traffic_profile', 'condition')}
        labels = read_csv(source/identity/condition/'attack_labels.csv')
        truth = read_csv(source/identity/'truth.csv')
        annotations = context_rows(truth, labels, condition, cfg, junctions)
        csv_new(out/'cases'/identity/condition/'evaluation_labels.csv', labels)
        csv_new(out/'cases'/identity/condition/'context_annotations.csv', annotations)
        for detector in DETECTORS:
            predictions = cached[identity, condition, detector]
            event = event_metrics(predictions, labels, cfg['boundary_guard_s'])
            metrics.append({'detector': detector, **base, **confusion(predictions, labels), **event})
            events.append({'detector': detector, **base, **event})
            for name, predicate in (('all_inactive', lambda a: True), ('intersection', lambda a: a['at_intersection']),
                                    ('stopped', lambda a: a['stopped']), ('near_attack_boundary', lambda a: a['near_attack_boundary']),
                                    ('away_from_intersections_stops_boundaries', lambda a: not (a['at_intersection'] or a['stopped'] or a['near_attack_boundary']))):
                selected = [(p, a) for p, label, a in zip(predictions, labels, annotations) if p['eligible'] and not int(label['attack_active']) and predicate(a)]
                contexts.append({'detector': detector, **base, 'context': name, 'eligible_inactive_samples': len(selected),
                                 'false_alert_samples': sum(int(p['predicted_attack']) for p, a in selected)})
            for p, label, a in zip(predictions, labels, annotations):
                if p['eligible'] and int(p['predicted_attack']) and not int(label['attack_active']):
                    false_alerts.append({'detector': detector, **base, **a})
            if condition == 'map_valid':
                normal = cached[identity, 'normal', detector]
                onset, offset = float(labels[0]['onset_s']), float(labels[0]['offset_exclusive_s'])
                guard = cfg['boundary_guard_s']
                for segment, lo, hi in (('onset_sample', onset, onset+cfg['step_s']), ('onset_window', onset, onset+guard),
                                         ('stable', onset+guard, offset-guard), ('active_end_window', offset-guard, offset),
                                         ('recovery_sample', offset, offset+cfg['step_s']), ('recovery_window', offset, offset+guard)):
                    pairs = [(p, n) for p, n in zip(predictions, normal) if p['eligible'] and lo <= float(p['time_s']) < hi]
                    map_segments.append({'detector': detector, **base, 'segment': segment, 'start_s': lo, 'end_exclusive_s': hi,
                        'eligible_samples': len(pairs), 'alert_samples': sum(int(p['predicted_attack']) for p, n in pairs),
                        'raw_anomalies': sum(int(p.get('m8_raw_anomaly', p['predicted_attack'])) for p, n in pairs),
                        'new_alarm_onsets': sum(p['alarm_onset'] for p, n in pairs),
                        'paired_normal_alert_samples': sum(int(n['predicted_attack']) for p, n in pairs),
                        'attack_only_alert_samples': sum(int(p['predicted_attack']) == 1 and int(n['predicted_attack']) == 0 for p, n in pairs),
                        'events_with_alert': int(any(int(p['predicted_attack']) for p, n in pairs)),
                        'events_with_new_alarm': int(any(p['alarm_onset'] for p, n in pairs))})
    csv_new(out/'case_metrics.csv', metrics)
    csv_new(out/'event_metrics.csv', events)
    csv_new(out/'false_alert_context.csv', contexts)
    csv_new(out/'false_alert_samples.csv', false_alerts, context_fields)
    csv_new(out/'map_valid_segments.csv', map_segments)
    grouped_context = defaultdict(list)
    for row in contexts:
        grouped_context[row['detector'], row['condition'], row['context']].append(row)
    context_summary = []
    for (detector, condition, context), group in sorted(grouped_context.items()):
        denominator = sum(r['eligible_inactive_samples'] for r in group)
        alerts = sum(r['false_alert_samples'] for r in group)
        context_summary.append({'detector': detector, 'condition': condition, 'context': context,
                                'cases': len(group), 'eligible_inactive_samples': denominator,
                                'false_alert_samples': alerts, 'false_positive_rate': alerts/denominator if denominator else None})
    csv_new(out/'false_alert_context_summary.csv', context_summary)
    grouped_map = defaultdict(list)
    for row in map_segments:
        grouped_map[row['detector'], row['segment']].append(row)
    csv_new(out/'map_valid_summary.csv', [{'detector': detector, 'segment': segment, 'cases': len(group),
        **{k: sum(r[k] for r in group) for k in ('eligible_samples', 'alert_samples', 'raw_anomalies',
              'new_alarm_onsets', 'paired_normal_alert_samples', 'attack_only_alert_samples', 'events_with_alert', 'events_with_new_alarm')}}
        for (detector, segment), group in sorted(grouped_map.items())])
    for name, dimensions in (('condition_summary', ['detector', 'condition']),
                              ('profile_summary', ['detector', 'traffic_profile', 'condition']),
                              ('route_summary', ['detector', 'route_id', 'condition']),
                              ('route_profile_summary', ['detector', 'route_id', 'traffic_profile', 'condition'])):
        csv_new(out/f'{name}.csv', aggregate(metrics, dimensions))
    return metrics


def run(config: Path, run_id: str) -> Path:
    out = ROOT/'reports/m10/phase4'/run_id
    # Validate ID and refuse before expensive reads/scans, with no path traversal.
    require(bool(run_id) and all(c.isalnum() or c in '-_' for c in run_id), 'Invalid run ID')
    if out.exists():
        raise FileExistsError(out)
    cfg = yaml.safe_load(config.read_text(encoding='utf-8'))
    settings, provenance = frozen_settings(cfg)
    source = ROOT/cfg['source_phase3_run']
    cases, source_validation = preflight(source, cfg['step_s'])
    protected = snapshot(ROOT, out)
    create_run_directory(out.parent, run_id)
    write_json(out/'protected_before.json', protected)
    write_json(out/'config_snapshot.json', cfg)
    write_json(out/'threshold_provenance.json', provenance)
    write_json(out/'source_validation.json', source_validation)
    write_json(out/'source_manifest.json', {p.relative_to(ROOT).as_posix(): sha(p) for p in source.rglob('*') if p.is_file()})
    write_json(out/'environment.json', {'python': platform.python_version(), 'numpy': np.__version__, 'PyYAML': yaml.__version__,
                                       'new_simulations': 0, 'software_installed': False})
    try:
        metrics = evaluate(source, out, cfg, cases, settings)
        require(len(metrics) == 300, 'Not all detector cases evaluated')
        write_json(out/'validation.json', {'source_cases': 150, 'detector_cases': len(metrics),
            'prediction_rows': sum(r['input_samples'] for r in metrics),
            'eligible_rows': sum(r['eligible_samples'] for r in metrics),
            'excluded_rows': sum(r['excluded_samples'] for r in metrics),
            'failures': [], 'tuning': False, 'terminal_battery_limitation': 'One-second terminal gap remains; no energy measurement or route changes'})
    except Exception as exc:
        write_json(out/'failure.json', {'type': type(exc).__name__, 'message': str(exc)})
        raise
    finally:
        after = snapshot(ROOT, out)
        changed = [p for p, digest in protected.items() if after.get(p) != digest]
        write_json(out/'preservation_check.json', {'protected_count': len(protected), 'changed_or_missing': changed,
                    'scope': 'All existing non-Git nested-project files including M0-M9 and M10 Phases 1-3'})
        require(not changed, 'Historical files changed')
    return out


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=ROOT/'config/m10_phase4.yaml')
    parser.add_argument('--run-id', required=True)
    args = parser.parse_args()
    print(run(args.config, args.run_id))
