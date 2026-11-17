"""Causal protection/route controller; no simulator or attack inputs accepted."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from src.experiments.m10_phase5_policy import Observer, choose, decision_node

DETECTOR_FIELDS = {'time_s', 'vehicle_id', 'eligible', 'predicted_attack'}


@dataclass
class Protection:
    """Hold legal commitment on alert; release only after eligible clean fixes."""
    required_clean: int
    active: bool = False
    clean_count: int = 0

    def __post_init__(self):
        if isinstance(self.required_clean, bool) or int(self.required_clean) != self.required_clean or self.required_clean < 1:
            raise ValueError('Clean-observation period must be a positive integer')

    def update(self, row: dict) -> dict:
        if set(row) != DETECTOR_FIELDS:
            raise ValueError('Only aligned detector key, eligibility and prediction are permitted')
        eligible = int(row['eligible'])
        if eligible not in (0, 1) or (eligible and str(row['predicted_attack']) not in ('0', '1')):
            raise ValueError('Invalid detector eligibility/prediction')
        previous = self.active
        if eligible:
            if int(row['predicted_attack']):
                self.active, self.clean_count = True, 0
            elif self.active:
                self.clean_count += 1
                if self.clean_count >= self.required_clean:
                    self.active, self.clean_count = False, 0
        return {'time_s': float(row['time_s']), 'vehicle_id': row['vehicle_id'],
                'eligible': eligible, 'detector_alert': int(row['predicted_attack']) if eligible else '',
                'was_active': int(previous), 'active': int(self.active), 'clean_count': self.clean_count,
                'activation': int(self.active and not previous), 'resume': int(previous and not self.active)}


@dataclass
class Controller:
    """Reuse Phase 5 scoring unchanged; protection gates proposals, not truth."""
    road_map: dict
    model: dict
    settings: dict
    family: str
    required_clean: int
    fired: set[str] = field(default_factory=set)

    def __post_init__(self):
        if self.family not in ('fixed_shortest', 'unprotected_energy', 'protected_M5', 'protected_M8'):
            raise ValueError('Unknown controller family')
        self.observer = Observer(self.road_map)
        self.protection = Protection(self.required_clean)
        self.committed_route = self.road_map['fixed_shortest_route']

    def step(self, fix: dict, detector: dict | None, feed_provider: Callable[[float], dict]) -> tuple[dict, list[dict], dict | None]:
        protected = self.family.startswith('protected_')
        if protected:
            if detector is None or set(detector) != DETECTOR_FIELDS:
                raise ValueError('Protected controller requires a minimal detector observation')
            if (float(detector['time_s']), detector['vehicle_id']) != (float(fix['time_s']), fix['vehicle_id']):
                raise ValueError('Detector/controller sample misalignment')
            response = self.protection.update(detector)
        else:
            if detector is not None:
                raise ValueError('Unprotected/fixed policies do not consume detector data')
            response = None
        # Continue the same GPS estimator during a hold. No attack-boundary reset.
        state = self.observer.update(fix)
        node = decision_node(self.observer, self.settings)
        row = {'time_s': float(fix['time_s']), 'vehicle_id': fix['vehicle_id'], **state,
               'estimated_prefix': '|'.join(self.observer.history), 'node': node or '',
               'committed_route_before': self.committed_route, 'protection_active': int(self.protection.active),
               'map_gate_failed': int(state['map_distance_m'] > self.settings['max_map_distance_m']),
               'selected_route': '', 'reason': '', 'suppressed_decision': 0}
        if self.family == 'fixed_shortest':
            row['reason'] = 'fixed_initial_shortest_commitment'
        elif node is None:
            row['reason'] = 'outside_decision_zone_or_map_gate'
        elif node in self.fired:
            row['reason'] = 'already_considered_node'
        elif self.protection.active:
            row['reason'], row['suppressed_decision'] = 'protected_hold_last_legal_route', 1
            # A suppressed opportunity does not consume the node: release may
            # permit a later causal decision if still inside its GPS zone.
        else:
            self.fired.add(node)
            try:
                selected, costs = choose(self.observer, feed_provider(float(fix['time_s'])), self.model, self.settings, 'energy_aware')
            except ValueError as exc:
                row['reason'] = f'no_proposal:{exc}'
            else:
                row['selected_route'], row['reason'] = selected, 'gps_energy_proposal'
                return row, costs, response
        return row, [], response

    def acknowledge(self, selected: str, accepted: bool) -> None:
        """Only explicit actuator acceptance updates commitment; no oracle repair."""
        if accepted:
            if selected not in {r['route_id'] for r in self.road_map['routes']}:
                raise ValueError('Unknown selected route')
            self.committed_route = selected
