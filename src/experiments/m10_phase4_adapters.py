"""M10 adapters: GPS files and frozen settings are the only prediction inputs."""
from __future__ import annotations

import csv
import math
from pathlib import Path

from src.detection.gps_only import apply_temporal_thresholds, extract_gps_features
from src.detection.m8_detector import apply_m8_thresholds, extract_m8_features

GPS_FIELDS = ('time_s', 'vehicle_id', 'gps_x_m', 'gps_y_m')


def read_gps(path: Path, step_s: float = 1.) -> list[dict]:
    """Reject extra fields, duplicate keys, invalid fixes and nonuniform clocks."""
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None or len(reader.fieldnames) != 4 or set(reader.fieldnames) != set(GPS_FIELDS):
            raise ValueError('Prediction input must contain exactly the four GPS columns')
        rows = list(reader)
    if not rows:
        raise ValueError('Empty GPS observations')
    previous = {}
    for row in rows:
        if None in row or not row['vehicle_id']:
            raise ValueError('Malformed GPS row')
        t, x, y = (float(row[k]) for k in ('time_s', 'gps_x_m', 'gps_y_m'))
        if not all(math.isfinite(v) for v in (t, x, y)):
            raise ValueError('Nonfinite GPS observation')
        vehicle = row['vehicle_id']
        if vehicle in previous and not math.isclose(t-previous[vehicle], step_s, abs_tol=1e-9, rel_tol=0):
            raise ValueError('Expected chronological one-step GPS observations')
        previous[vehicle] = t
    return rows


def predict(path: Path, detector: str, settings: dict, step_s: float = 1.) -> list[dict]:
    """Call unchanged historical GPS-only APIs; retain their exact warm-up/state."""
    read_gps(path, step_s)
    if detector == 'M5':
        rows = apply_temporal_thresholds(extract_gps_features(path), settings['m5_thresholds'])
    elif detector == 'M8':
        rows = apply_m8_thresholds(extract_m8_features(path, rolling_speed_window=settings['rolling_speed_window']),
                                   settings['m8_thresholds'], settings['m8_persistence'])
    else:
        raise ValueError(f'Unknown detector: {detector}')
    # Reporting state only; no labels or map context are accepted by this adapter.
    active = {}
    for row in rows:
        previous = active.get(row['vehicle_id'], 0)
        alarm = int(row['predicted_attack']) if row['eligible'] else previous
        row['alarm_onset'] = int(bool(row['eligible']) and alarm == 1 and previous == 0)
        row['alarm_clear'] = int(bool(row['eligible']) and alarm == 0 and previous == 1)
        row['rolling_feature_available'] = int(row.get('speed_consistency_mps') is not None)
        active[row['vehicle_id']] = alarm
    return rows
