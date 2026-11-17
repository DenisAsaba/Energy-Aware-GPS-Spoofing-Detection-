"""Live observation-only Phase 3 attack conventions; privileged generator only."""
from __future__ import annotations

import math
import numpy as np

from src.experiments.m10_phase3 import Corridor, vector


class AttackStream:
    """Clock shift is predeclared, never selected from future route decisions."""
    def __init__(self, condition: str, settings: dict, cfg: dict, seed: int, corridor: Corridor, clock_origin_s: float):
        if condition not in ('normal', 'offset', 'jump', 'drift', 'map_valid'):
            raise ValueError('Unknown observation condition')
        self.condition, self.settings, self.cfg = condition, settings, cfg
        self.corridor, self.clock_origin_s = corridor, clock_origin_s
        self.start_distance = None
        self.start_offset = float(np.random.default_rng(seed).uniform(settings['start_offset_min_m'], settings['start_offset_max_m'])) if condition == 'map_valid' else 0.
        self.previous = None
        self.previous_active = False

    def deliver(self, normal: dict, generator_truth: dict) -> tuple[dict, dict, dict, dict | None]:
        """Truth is restricted to map-valid attacker construction, never routing."""
        time = float(normal['time_s'])
        elapsed = time-self.clock_origin_s
        onset = float(self.settings['onset_s'])
        offset = onset+float(self.settings['duration_s'])
        active = self.condition != 'normal' and onset <= elapsed < offset
        gx, gy = float(normal['gps_x_m']), float(normal['gps_y_m'])
        lane, clamped = '', False
        if active:
            if self.condition in ('offset', 'jump'):
                dx, dy = vector(float(self.settings['magnitude_m']), float(self.settings['direction_deg']))
                gx, gy = gx+dx, gy+dy
            elif self.condition == 'drift':
                magnitude = min(float(self.settings['rate_mps'])*(elapsed-onset+self.cfg['step_s']), float(self.settings['max_displacement_m']))
                dx, dy = vector(magnitude, float(self.settings['direction_deg']))
                gx, gy = gx+dx, gy+dy
            else:
                if self.start_distance is None:
                    self.start_distance = float(generator_truth['distance_m'])
                progress = self.start_offset+float(generator_truth['distance_m'])-self.start_distance+(float(normal['gps_x_m'])-float(generator_truth['x_m']))
                gx, gy, lane, clamped = self.corridor.position(progress)
        delivered = {'time_s': format(time, '.15g'), 'vehicle_id': normal['vehicle_id'],
                     'gps_x_m': format(gx, '.15g'), 'gps_y_m': format(gy, '.15g')}
        gx, gy = float(delivered['gps_x_m']), float(delivered['gps_y_m'])
        dx, dy = gx-float(normal['gps_x_m']), gy-float(normal['gps_y_m'])
        magnitude = math.hypot(dx, dy)
        label = {'time_s': delivered['time_s'], 'vehicle_id': normal['vehicle_id'], 'condition': self.condition,
                 'attack_active': int(active), 'attack_elapsed_s': elapsed, 'onset_elapsed_s': onset,
                 'offset_exclusive_elapsed_s': offset, 'onset_live_s': onset+self.clock_origin_s,
                 'offset_exclusive_live_s': offset+self.clock_origin_s, 'applied_displacement_m': magnitude,
                 'configured_direction_deg': self.settings.get('direction_deg', ''),
                 'applied_bearing_deg': math.degrees(math.atan2(dx, dy))%360 if magnitude and active else ''}
        continuity = {'time_s': delivered['time_s'], 'vehicle_id': normal['vehicle_id'], 'boundary': int(active != self.previous_active),
                      'displacement_m': '', 'implied_speed_mps': '', 'teleport_like': 0}
        if self.previous is not None:
            dt = time-float(self.previous['time_s'])
            if dt <= 0:
                raise ValueError('Attack stream must be chronological')
            displacement = math.hypot(gx-float(self.previous['gps_x_m']), gy-float(self.previous['gps_y_m']))
            continuity.update(displacement_m=displacement, implied_speed_mps=displacement/dt,
                              teleport_like=int(displacement/dt > self.cfg['artifact_threshold_mps']))
        map_row = None
        if active and self.condition == 'map_valid':
            distance = self.corridor.distance(gx, gy)
            if distance > self.cfg['map_tolerance_m']:
                raise ValueError('False observation off intended corridor')
            map_row = {'time_s': delivered['time_s'], 'vehicle_id': normal['vehicle_id'], 'intended_lane': lane,
                       'corridor_distance_m': distance, 'clamped': int(clamped), 'valid': True}
        self.previous, self.previous_active = delivered, active
        return delivered, label, continuity, map_row
