"""Causal GPS/map/roadside-feed policy. No TraCI or simulator truth imports."""
from __future__ import annotations

from dataclasses import dataclass, field
import itertools
import math

import numpy as np

FEATURES = ('remaining_km', 'aero_km', 'signal_count', 'travel_hours')
GPS_FIELDS = {'time_s', 'vehicle_id', 'gps_x_m', 'gps_y_m'}
FEED_FIELDS = {'observed_at_s', 'mean_speed_mps', 'vehicle_count', 'halted_count'}


def project(x: float, y: float, shape: list[tuple]) -> tuple[float, float]:
    """Return distance in meters and arc-length fraction on a compiled lane."""
    best = (math.inf, 0.)
    walked = 0.
    total = sum(math.dist(a, b) for a, b in zip(shape, shape[1:]))
    for a, b in zip(shape, shape[1:]):
        dx, dy = b[0]-a[0], b[1]-a[1]
        length = math.hypot(dx, dy)
        if not length:
            continue
        u = max(0., min(1., ((x-a[0])*dx+(y-a[1])*dy)/(length*length)))
        distance = math.hypot(x-a[0]-u*dx, y-a[1]-u*dy)
        candidate = (distance, (walked+u*length)/total)
        if candidate[0] < best[0]:
            best = candidate
        walked += length
    return best


@dataclass
class Observer:
    """One vehicle, chronological normal-GPS fixes; topology-constrained matching."""
    road_map: dict
    history: list[str] = field(default_factory=list)
    last_time: float | None = None
    vehicle_id: str | None = None
    state: dict = field(default_factory=dict)

    def update(self, fix: dict) -> dict:
        if set(fix) != GPS_FIELDS:
            raise ValueError('Only the four GPS fields are permitted')
        t, x, y = (float(fix[k]) for k in ('time_s', 'gps_x_m', 'gps_y_m'))
        if not all(math.isfinite(v) for v in (t, x, y)) or not fix['vehicle_id']:
            raise ValueError('Invalid GPS fix')
        if self.last_time is not None and t <= self.last_time:
            raise ValueError('GPS time must strictly increase')
        if self.vehicle_id is not None and fix['vehicle_id'] != self.vehicle_id:
            raise ValueError('Observer state is per vehicle')
        allowed = self.road_map['edges'] if not self.history else [self.history[-1], *self.road_map['edges'][self.history[-1]]['next']]
        matches = [(project(x, y, self.road_map['edges'][e]['shape']), e) for e in allowed]
        (distance, fraction), edge = min(matches, key=lambda v: (v[0][0], v[1]))
        if not self.history or edge != self.history[-1]:
            self.history.append(edge)
        self.last_time, self.vehicle_id = t, fix['vehicle_id']
        self.state = {'time_s': t, 'estimated_edge': edge, 'fraction': fraction,
                      'map_distance_m': distance, 'gps_x_m': x, 'gps_y_m': y}
        return dict(self.state)


def compatible(routes: list[dict], observer: Observer) -> list[dict]:
    """Full candidates must contain the observed external-edge prefix exactly."""
    return [r for r in routes if r['edges'][:len(observer.history)] == observer.history]


def decision_node(observer: Observer, settings: dict) -> str | None:
    state = observer.state
    if not state or state['map_distance_m'] > settings['max_map_distance_m']:
        return None
    edge = observer.road_map['edges'][state['estimated_edge']]
    point = (state['gps_x_m'], state['gps_y_m'])
    for node in (edge['to'], edge['from']):
        if node in observer.road_map['decision_nodes'] and math.dist(point, observer.road_map['nodes'][node]) <= settings['decision_radius_m']:
            return node
    return None


def features(route: dict, observer: Observer, feed: dict, settings: dict) -> dict:
    """Suffix features from observed progress and current aggregate infrastructure data."""
    state = observer.state
    if state['estimated_edge'] not in route['edges']:
        raise ValueError('Estimated edge absent from candidate')
    values = dict.fromkeys(FEATURES, 0.)
    suffix = route['edges'][route['edges'].index(state['estimated_edge']):]
    for index, name in enumerate(suffix):
        edge = observer.road_map['edges'][name]
        sample = feed[name]
        if set(sample) != FEED_FIELDS:
            raise ValueError('Traffic feed must contain only permitted current aggregates')
        if float(sample['observed_at_s']) > state['time_s']:
            raise ValueError('Future traffic information forbidden')
        if not all(math.isfinite(float(sample[k])) for k in FEED_FIELDS):
            raise ValueError('Nonfinite traffic feed')
        if float(sample['halted_count']) < 0 or float(sample['vehicle_count']) < 0:
            raise ValueError('Negative traffic counts')
        length = edge['length_m']*(1-state['fraction'] if index == 0 else 1.)
        speed = max(settings['speed_floor_mps'], min(edge['speed_mps'], max(0., float(sample['mean_speed_mps']))))
        signal = int(edge['to'] in observer.road_map['signals'])
        values['remaining_km'] += length/1000
        values['aero_km'] += length/1000*(speed/10)**2
        values['signal_count'] += signal
        values['travel_hours'] += (length/speed + settings['queue_headway_s']*float(sample['halted_count']) + settings['mean_signal_delay_s']*signal)/3600
    return values


def choose(observer: Observer, feed: dict, model: dict, settings: dict, policy: str) -> tuple[str, list[dict]]:
    if policy not in ('shortest_distance', 'energy_aware'):
        raise ValueError('Unknown policy')
    candidates = compatible(observer.road_map['routes'], observer)
    if not candidates:
        raise ValueError('No route agrees with GPS-derived prefix')
    costs = []
    for route in candidates:
        values = features(route, observer, feed, settings)
        predicted = sum(values[k]*model['coefficients'][k] for k in FEATURES)
        costs.append({'route_id': route['route_id'], **values, 'predicted_remaining_wh': predicted})
    if policy == 'shortest_distance':
        selected = observer.road_map['fixed_shortest_route']
    else:
        selected = min(costs, key=lambda c: (c['predicted_remaining_wh'], c['route_id']))['route_id']
    return selected, costs


def fit_model(rows: list[dict]) -> dict:
    """Enumerate NNLS active subsets deterministically; training targets only."""
    if not rows or any(r['split'] != 'training' for r in rows):
        raise ValueError('Model fitting accepts training trips only')
    x = np.asarray([[float(r[k]) for k in FEATURES] for r in rows])
    y = np.asarray([float(r['target_remaining_net_wh']) for r in rows])
    if not np.isfinite(x).all() or not np.isfinite(y).all() or np.any(x < 0):
        raise ValueError('Invalid training data')
    best = None
    for size in range(len(FEATURES)+1):
        for subset in itertools.combinations(range(len(FEATURES)), size):
            beta = np.zeros(len(FEATURES))
            if subset:
                fitted = np.linalg.lstsq(x[:, subset], y, rcond=None)[0]
                if np.any(fitted < -1e-10):
                    continue
                beta[list(subset)] = np.maximum(fitted, 0.)
            error = float(np.sum((x@beta-y)**2))
            candidate = (error, size, subset, beta)
            if best is None or error < best[0]-1e-10:
                best = candidate
    return {'coefficients': dict(zip(FEATURES, best[3].tolist())), 'training_rows': len(rows),
            'training_rmse_wh': math.sqrt(best[0]/len(rows)), 'design_rank': int(np.linalg.matrix_rank(x)),
            'feature_count': len(FEATURES), 'feature_units': {'remaining_km': 'km', 'aero_km': 'km*(speed/10mps)^2',
                'signal_count': 'count', 'travel_hours': 'hours'},
            'target': 'Emitted-state net battery Wh remaining after training GPS decision fix',
            'method': 'Nonnegative least squares; all 16 active subsets, no test data'}
