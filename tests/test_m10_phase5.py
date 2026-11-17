"""Causal policy and actuator boundary acceptance; SUMO matrix is opt-in measured."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest

import yaml

from src.experiments.m10_phase1 import ROOT
from src.experiments.m10_phase3 import sha, read_csv
from src.experiments.m10_phase4 import csv_new
from src.experiments.m10_phase5 import load_map, sensitivity, apply_action, run
from src.experiments.m10_phase5_policy import Observer, choose, decision_node, features, fit_model, FEATURES


class VehicleStub:
    def __init__(self, edge, reject=False):
        self.edge, self.reject = edge, reject
        self.route = ['origin_approach', 'n0_2__n1_2', 'n1_2__n2_2', 'n2_2__n3_2', 'n3_2__n4_2', 'destination_exit']
        self.calls = []

    def getRoadID(self, vehicle):
        return self.edge

    def getRoute(self, vehicle):
        return self.route

    def setRoute(self, vehicle, edges):
        self.calls.append(edges)
        if self.reject:
            raise RuntimeError('actuator refusal')
        self.route = self.route[:self.route.index(self.edge)] + list(edges)


class Phase5Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = yaml.safe_load((ROOT/'config/m10_phase5.yaml').read_text())
        cls.road_map = load_map()
        cls.model = {'coefficients': dict(zip(FEATURES, [60., 5., 1., 100.]))}

    def observer(self):
        observer = Observer(self.road_map)
        for time, name in enumerate(['origin_approach', 'n0_2__n1_2', 'n1_2__n2_2'], 1):
            shape = self.road_map['edges'][name]['shape']
            observer.update({'time_s': time, 'vehicle_id': 'ev', 'gps_x_m': (shape[0][0]+shape[-1][0])/2,
                             'gps_y_m': (shape[0][1]+shape[-1][1])/2})
        return observer

    def feed(self, time=3):
        return {name: {'observed_at_s': time, 'mean_speed_mps': edge['speed_mps'], 'vehicle_count': 0, 'halted_count': 0}
                for name, edge in self.road_map['edges'].items()}

    def test_network_legal_choices_and_gps_changes_selection(self):
        self.assertEqual(len(self.road_map['routes']), 10)
        self.assertEqual(len(self.road_map['branches']), 5)
        result = sensitivity(self.road_map, self.cfg, self.model)
        self.assertTrue(result['changed_selection'])
        first, second = result['fixtures']
        self.assertEqual(first['selected_route'], 'm10_route_01')
        self.assertEqual(second['selected_route'], 'm10_route_04')
        self.assertTrue(all(abs(z) <= 3 for z in second['normal_noise_z_per_axis_from_incoming_endpoint']))

    def test_causal_prefix_reproducibility_and_no_input_mutation(self):
        observer = self.observer()
        route = next(r for r in self.road_map['routes'] if r['route_id'] == 'm10_route_01')
        start, end = self.road_map['edges']['n1_2__n2_2']['shape'][0], self.road_map['edges']['n1_2__n2_2']['shape'][-1]
        fixes = [{'time_s': 4+i, 'vehicle_id': 'ev', 'gps_x_m': start[0]+(end[0]-start[0])*(.55+i*.02), 'gps_y_m': start[1]} for i in range(10)]
        original = copy.deepcopy(fixes)
        def process(selected):
            current = self.observer()
            outputs = []
            for fix in selected:
                current.update(fix)
                outputs.append((dict(current.state), choose(current, self.feed(fix['time_s']), self.model, self.cfg, 'energy_aware')))
            return outputs
        complete = process(fixes)
        self.assertEqual(complete, process(fixes))
        for length in (1, 5, 9):
            self.assertEqual(process(fixes[:length]), complete[:length])
        self.assertEqual(fixes, original)
        before = features(route, observer, self.feed(), self.cfg)
        observer.update({'time_s': 4, 'vehicle_id': 'ev', 'gps_x_m': end[0]-10, 'gps_y_m': end[1]})
        after = features(route, observer, self.feed(4), self.cfg)
        self.assertLess(after['remaining_km'], before['remaining_km'])

    def test_truth_labels_future_feed_and_time_leakage_rejected(self):
        observer = self.observer()
        valid = {'time_s': 4, 'vehicle_id': 'ev', 'gps_x_m': 1100, 'gps_y_m': 798.4}
        for field in ('x_m', 'road_id', 'attack_active', 'future_energy_wh', 'detector_alert'):
            with self.assertRaises(ValueError):
                observer.update({**valid, field: 1})
        with self.assertRaises(ValueError):
            observer.update({**valid, 'time_s': 3})
        with self.assertRaises(ValueError):
            choose(observer, self.feed(4), self.model, self.cfg, 'energy_aware')
        contaminated = self.feed()
        for value in contaminated.values():
            value['realized_future_speed'] = 5
        with self.assertRaises(ValueError):
            choose(observer, contaminated, self.model, self.cfg, 'energy_aware')

    def test_model_fits_training_only_nonnegative_and_is_deterministic(self):
        rows = []
        for i, name in enumerate(FEATURES):
            rows.append({'split': 'training', **dict.fromkeys(FEATURES, 0.), name: 1., 'target_remaining_net_wh': i+1.})
        model = fit_model(rows)
        self.assertEqual(model, fit_model(rows))
        self.assertEqual(list(model['coefficients'].values()), [1., 2., 3., 4.])
        self.assertTrue(all(v >= 0 for v in model['coefficients'].values()))
        with self.assertRaises(ValueError):
            fit_model([{**r, 'split': 'test'} for r in rows])

    def test_actuator_accepts_exact_suffix_and_rejects_without_oracle_repair(self):
        current = 'n1_2__n2_2'
        prefix = ['origin_approach', 'n0_2__n1_2', current]
        class Connection:
            pass
        connection = Connection()
        for route in self.road_map['routes']:
            connection.vehicle = VehicleStub(current)
            action = apply_action(connection, self.road_map, route['route_id'], prefix)
            self.assertTrue(action['accepted'])
            self.assertEqual(action['requested_suffix'], route['edges'][2:])
            self.assertEqual(action['route_after'], route['edges'])
        for edge, passed, reason in [(':junction', prefix, 'rejected_internal_junction'),
                                     ('n2_2__n2_3', prefix, 'rejected_current_edge_absent'),
                                     (current, ['wrong'], 'rejected_incompatible_executed_prefix')]:
            connection.vehicle = VehicleStub(edge)
            action = apply_action(connection, self.road_map, 'm10_route_01', passed)
            self.assertFalse(action['accepted'])
            self.assertEqual(action['reason'], reason)
            self.assertEqual(connection.vehicle.calls, [])
        connection.vehicle = VehicleStub(current, reject=True)
        before = list(connection.vehicle.route)
        action = apply_action(connection, self.road_map, 'm10_route_04', prefix)
        self.assertFalse(action['accepted'])
        self.assertEqual(connection.vehicle.route, before)
        self.assertEqual(len(connection.vehicle.calls), 1)

    def test_exclusive_outputs_and_invalid_run_ids(self):
        with tempfile.TemporaryDirectory(prefix='m10_p5_') as tmp:
            path = Path(tmp)/'one.csv'
            csv_new(path, [{'a': 1}])
            digest = sha(path)
            with self.assertRaises(FileExistsError):
                csv_new(path, [{'a': 2}])
            self.assertEqual(sha(path), digest)
        with self.assertRaises(ValueError):
            run(ROOT/'config/m10_phase5.yaml', '../escape')

    @unittest.skipUnless(os.environ.get('M10_PHASE5_RESULTS'), 'Set measured Phase 5 directory')
    def test_completed_matrix_frozen_model_live_actions_pairs_and_preservation(self):
        out = Path(os.environ['M10_PHASE5_RESULTS'])
        validation = json.loads((out/'validation.json').read_text())
        self.assertEqual(validation['training_trips'], 30)
        self.assertEqual(validation['validation_trips'], 6)
        self.assertEqual(validation['test_trips'], 12)
        self.assertEqual(validation['matched_test_pairs'], 6)
        self.assertEqual(validation['failures'], [])
        self.assertTrue(validation['all_arrived'] and validation['all_executions_match'])
        freeze = json.loads((out/'freeze_record.json').read_text())
        self.assertFalse(freeze['test_evaluated_at_freeze'])
        self.assertEqual(sha(out/'frozen_model.json'), freeze['model_sha256'])
        rows = read_csv(out/'training_examples.csv')
        rebuilt = fit_model(rows)
        self.assertEqual(rebuilt, json.loads((out/'frozen_model.json').read_text()))
        self.assertEqual({int(r['simulation_seed']) for r in rows}, set(self.cfg['splits']['training']))
        actuator = json.loads((out/'actuator_validation.json').read_text())
        self.assertEqual(actuator['accepted'], 10)
        self.assertTrue(actuator['all_executions_match'])
        self.assertEqual(actuator['negative_probe_rejections'], 1)
        for repeat in json.loads((out/'reproduction_check.json').read_text()):
            self.assertEqual(repeat['mismatches'], [])
        for pair in read_csv(out/'matched_policy_comparisons.csv'):
            self.assertEqual(pair['shortest_arrived'], 'True')
            self.assertEqual(pair['energy_arrived'], 'True')
            self.assertEqual(pair['model_sha256'], freeze['model_sha256'])
            self.assertAlmostEqual(float(pair['delta_net_wh']), float(pair['energy_net_wh'])-float(pair['shortest_net_wh']))
        self.assertEqual(json.loads((out/'preservation_check.json').read_text())['changed_or_missing'], [])
        baseline = json.loads((out/'protected_before.json').read_text())
        for name in ('src/experiments/m7_routing_controller.py', 'src/experiments/m10_phase4.py',
                     'src/detection/gps_only.py', 'sumo/m10/m10.net.xml', 'config/m10_phase1.yaml'):
            self.assertEqual(sha(ROOT/name), baseline[name])
        with self.assertRaises(FileExistsError):
            run(ROOT/'config/m10_phase5.yaml', out.name)


if __name__ == '__main__':
    unittest.main()
