"""Independent, read-only acceptance audit of serialized Phase 3 observations."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import sumolib

from src.experiments.m10_phase1 import ROOT
from src.experiments.m10_phase3 import GPS_FIELDS, read_csv, segment_distance, sha


def require(condition: bool, message: str) -> None:
    """Fail explicitly even when Python assertions are disabled."""
    if not condition:
        raise ValueError(message)


def audit(out: Path) -> dict:
    """Recompute timing, displacement, lane membership and physical isolation."""
    cfg = json.loads((out / 'config_snapshot.json').read_text())
    rows = read_csv(out / 'observation_summary.csv')
    expected = {(f'm10_route_{i:02}', p, c) for i in range(1, 11)
                for p in ('no_traffic', 'light', 'heavy') for c in cfg['conditions']}
    require(len(rows) == 150 and {(r['route_id'], r['traffic_profile'], r['condition'])
                                 for r in rows} == expected, 'Incomplete matrix')
    net = sumolib.net.readNet(str(ROOT / 'sumo/m10/m10.net.xml'))
    totals = {}
    for row in rows:
        condition = row['condition']
        directory = out / row['case']
        truth = read_csv(directory / 'truth.csv')
        normal = read_csv(directory / 'gps_normal.csv')
        delivered = read_csv(directory / condition / 'gps_delivered.csv')
        labels = read_csv(directory / condition / 'attack_labels.csv')
        continuity = read_csv(directory / condition / 'continuity.csv')
        require(len(truth) == len(normal) == len(delivered) == len(labels), 'Alignment count')
        require(len(continuity) == len(truth)-1, 'Missing continuity samples')
        require(sha(directory / 'truth.csv') == row['truth_sha256'], 'Truth changed')
        require(sha(directory / 'physical_metrics.json') == row['physical_metrics_sha256'], 'Physical metrics changed')
        physical = json.loads((directory / 'physical_metrics.json').read_text())
        require(physical == next(r for r in read_csv(ROOT / cfg['source_phase2_run'] / 'route_metrics.csv')
                                if r['route_id'] == row['route_id'] and r['traffic_profile'] == row['traffic_profile']), 'Source physical mismatch')
        require(float(physical['arrival_s']) - float(truth[-1]['time_s']) == 1., 'Terminal limitation changed')
        settings = cfg['conditions'][condition]
        magnitudes = []
        for t, n, d, label in zip(truth, normal, delivered, labels):
            require(set(d) == set(GPS_FIELDS), 'GPS schema leakage')
            require(len({(float(r['time_s']), r['vehicle_id']) for r in (t, n, d, label)}) == 1, 'Key mismatch')
            time = float(t['time_s'])
            active = condition != 'normal' and settings['onset_s'] <= time < settings['onset_s'] + settings['duration_s']
            require(int(label['attack_active']) == active, 'Attack timing mismatch')
            dx, dy = float(d['gps_x_m'])-float(n['gps_x_m']), float(d['gps_y_m'])-float(n['gps_y_m'])
            magnitude = math.hypot(dx, dy)
            require(math.isclose(magnitude, float(label['applied_displacement_m']), abs_tol=1e-8), 'Magnitude mismatch')
            if not active:
                require(n == d, 'Inactive observation changed')
            else:
                magnitudes.append(magnitude)
                if condition in ('offset', 'jump', 'drift'):
                    amount = settings.get('magnitude_m', min(settings.get('rate_mps', 0)*(time-settings['onset_s']+1), settings.get('max_displacement_m', 0)))
                    angle = math.radians(settings['direction_deg'])
                    require(math.isclose(dx, amount*math.sin(angle), abs_tol=1e-8) and
                            math.isclose(dy, amount*math.cos(angle), abs_tol=1e-8), 'Compass/units mismatch')
        for previous, current, record in zip(delivered, delivered[1:], continuity):
            speed = math.hypot(float(current['gps_x_m'])-float(previous['gps_x_m']),
                               float(current['gps_y_m'])-float(previous['gps_y_m'])) / (float(current['time_s'])-float(previous['time_s']))
            require(math.isclose(speed, float(record['implied_speed_mps']), abs_tol=1e-8), 'Continuity mismatch')
            require(int(record['teleport_like']) == (speed > cfg['artifact_threshold_mps']), 'Hidden artifact')
        if condition == 'map_valid':
            maps = read_csv(directory / condition / 'map_validity.csv')
            keyed = {d['time_s']: d for d in delivered}
            require(len(maps) == len(magnitudes), 'Map count mismatch')
            for record in maps:
                require(record['intended_lane'] in cfg['map_corridor_lanes'], 'Wrong corridor')
                shape = net.getLane(record['intended_lane']).getShape()
                d = keyed[format(float(record['time_s']), '.15g')]
                point = (float(d['gps_x_m']), float(d['gps_y_m']))
                require(min(segment_distance(point, a, b) for a, b in zip(shape, shape[1:])) <= cfg['map_tolerance_m'], 'Not on declared lane')
        stats = totals.setdefault(condition, {'cases': 0, 'affected_samples': 0, 'boundary_transitions': 0,
                                             'teleport_like_steps': 0, 'teleport_like_boundary_steps': 0,
                                             'min_m': math.inf, 'max_m': 0., 'max_implied_speed_mps': 0.})
        stats['cases'] += 1
        stats['affected_samples'] += len(magnitudes)
        for key in ('boundary_transitions', 'teleport_like_steps', 'teleport_like_boundary_steps'):
            stats[key] += int(row[key])
        stats['min_m'] = min(stats['min_m'], min(magnitudes, default=0.))
        stats['max_m'] = max(stats['max_m'], max(magnitudes, default=0.))
        stats['max_implied_speed_mps'] = max(stats['max_implied_speed_mps'], float(row['max_implied_speed_mps']))
    for provenance in json.loads((out / 'source_provenance.json').read_text()):
        for path, digest in provenance['source_hashes'].items():
            require(sha(ROOT / path) == digest, 'Source modified')
    require(not json.loads((out / 'preservation_check.json').read_text())['changed_or_missing'], 'Preservation failed')
    return {'observation_cases': len(rows), 'conditions': totals, 'failures': []}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_directory', type=Path)
    print(json.dumps(audit(parser.parse_args().run_directory), indent=2))
