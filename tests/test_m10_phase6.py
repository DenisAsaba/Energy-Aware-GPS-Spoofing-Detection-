"""Phase 6 causal observation/control contracts and measured smoke acceptance."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest

import yaml

from src.experiments.m10_phase1 import ROOT, write_json
from src.experiments.m10_phase3 import Corridor, normal_gps, observations, read_csv, sha
from src.experiments.m10_phase4 import csv_new
from src.experiments.m10_phase4_adapters import predict
from src.experiments.m10_phase5 import load_map
from src.experiments.m10_phase6 import freeze, run
from src.experiments.m10_phase6_attacks import AttackStream
from src.experiments.m10_phase6_control import Controller, Protection
from src.experiments.m10_phase6_metrics import compare, identity


class Phase6Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg, cls.settings, cls.model, cls.detectors, cls.attacks, cls.frozen = freeze(ROOT/'config/m10_phase6.yaml')
        cls.road_map = load_map()
        cls.corridor = Corridor(ROOT/'sumo/m10/m10.net.xml', cls.attacks['map_corridor_lanes'])

    def feed(self, time):
        return {k: {'observed_at_s': time, 'mean_speed_mps': v['speed_mps'], 'vehicle_count': 0, 'halted_count': 0}
                for k, v in self.road_map['edges'].items()}

    def fix(self, time, edge='n1_2__n2_2', end=True):
        shape = self.road_map['edges'][edge]['shape']
        point = shape[-1] if end else ((shape[0][0]+shape[-1][0])/2, (shape[0][1]+shape[-1][1])/2)
        return {'time_s': time, 'vehicle_id': 'test', 'gps_x_m': point[0], 'gps_y_m': point[1]}

    def initialized(self, family):
        controller = Controller(self.road_map, self.model, self.settings, family, 5)
        for time, edge in ((121, 'origin_approach'), (122, 'n0_2__n1_2')):
            fix = self.fix(time, edge, False)
            detector = {'time_s': time, 'vehicle_id': 'test', 'eligible': int(time != 121), 'predicted_attack': 0 if time != 121 else ''} if family.startswith('protected') else None
            controller.step(fix, detector, self.feed)
        return controller

    def test_live_attack_matches_phase3_and_clock_units_timing(self):
        truth = [{'time_s': i, 'vehicle_id': 'test', 'x_m': 700+i*5., 'y_m': 798.4, 'distance_m': i*5.} for i in range(150)]
        normal = normal_gps(truth, 3., 777)
        before = copy.deepcopy((truth, normal))
        for condition, settings in self.attacks['conditions'].items():
            expected = observations(truth, normal, condition, settings, 888, self.corridor, self.attacks)
            stream = AttackStream(condition, settings, self.attacks, 888, self.corridor, 121.)
            labels, artifacts, maps = [], [], []
            for i, (source, clean) in enumerate(zip(truth, normal)):
                live = {**clean, 'time_s': str(float(clean['time_s'])+121)}
                delivered, label, artifact, map_row = stream.deliver(live, source)
                self.assertEqual((delivered['gps_x_m'], delivered['gps_y_m']), (expected[0][i]['gps_x_m'], expected[0][i]['gps_y_m']))
                self.assertEqual(label['attack_active'], expected[1][i]['attack_active'])
                self.assertAlmostEqual(label['applied_displacement_m'], expected[1][i]['applied_displacement_m'], places=8)
                labels.append(label); artifacts.append(artifact)
                if map_row:
                    maps.append(map_row)
            expected_count = {'normal': 0, 'offset': 60, 'jump': 5, 'drift': 60, 'map_valid': 60}[condition]
            self.assertEqual(sum(r['attack_active'] for r in labels), expected_count)
            if condition == 'jump':
                active = [r for r in labels if r['attack_active']]
                self.assertEqual(float(active[0]['time_s']), 211)
                self.assertEqual(active[0]['offset_exclusive_live_s'], 216)
            if condition == 'map_valid':
                self.assertTrue(all(r['corridor_distance_m'] <= 1e-6 for r in maps))
                self.assertEqual(sum(r['boundary'] for r in artifacts), 2)
        self.assertEqual((truth, normal), before)

    def test_attack_prefix_invariance_and_determinism(self):
        for condition in self.attacks['conditions']:
            def process(count):
                attacker = AttackStream(condition, self.attacks['conditions'][condition], self.attacks, 999, self.corridor, 121.)
                return [attacker.deliver({'time_s': 121+i, 'vehicle_id': 'v', 'gps_x_m': 500+i*5.2, 'gps_y_m': 799.},
                                         {'x_m': 500+i*5., 'distance_m': i*5.}) for i in range(count)]
            full = process(140)
            self.assertEqual(full, process(140))
            for length in (60, 61, 95, 121):
                self.assertEqual(process(length), full[:length])

    def test_hold_resume_eligibility_and_no_attack_boundary_reset(self):
        protector = Protection(5)
        def observation(t, eligible, alert):
            return {'time_s': t, 'vehicle_id': 'v', 'eligible': eligible, 'predicted_attack': alert}
        self.assertFalse(protector.update(observation(0, 0, ''))['active'])
        self.assertEqual(protector.update(observation(1, 1, 1))['activation'], 1)
        for time in range(2, 6):
            self.assertEqual(protector.update(observation(time, 1, 0))['active'], 1)
        self.assertEqual(protector.update(observation(6, 0, ''))['clean_count'], 4)
        self.assertEqual(protector.update(observation(7, 1, 1))['clean_count'], 0)
        for time in range(8, 12):
            self.assertEqual(protector.update(observation(time, 1, 0))['active'], 1)
        self.assertEqual(protector.update(observation(12, 1, 0))['resume'], 1)
        self.assertFalse(protector.active)

    def test_protected_route_commitment_and_release_inside_zone(self):
        controller = self.initialized('protected_M5')
        before = controller.committed_route
        for time in range(123, 129):
            alert = int(time == 123)
            row, costs, response = controller.step(self.fix(time), {'time_s': time, 'vehicle_id': 'test', 'eligible': 1, 'predicted_attack': alert}, self.feed)
            if time < 128:
                self.assertEqual(row['selected_route'], '')
                self.assertEqual(costs, [])
                self.assertEqual(row['suppressed_decision'], 1)
                self.assertNotIn('n2_2', controller.fired)
                self.assertEqual(controller.committed_route, before)
            else:
                self.assertTrue(row['selected_route'])
                controller.acknowledge(row['selected_route'], False)
                self.assertEqual(controller.committed_route, before)
                break

    def test_controller_causal_prefix_and_detector_leakage_alignment(self):
        fixes = [self.fix(123+i) for i in range(10)]
        original = copy.deepcopy(fixes)
        def process(count):
            controller = self.initialized('protected_M8')
            output = []
            for i, fix in enumerate(fixes[:count]):
                observation = {'time_s': fix['time_s'], 'vehicle_id': 'test', 'eligible': 1, 'predicted_attack': int(i == 0)}
                row, costs, response = controller.step(fix, observation, self.feed)
                output.append((row, costs, response))
                if row['selected_route']:
                    controller.acknowledge(row['selected_route'], True)
            return output
        full = process(10)
        self.assertEqual(full, process(10))
        for count in (1, 5, 6, 9):
            self.assertEqual(process(count), full[:count])
        self.assertEqual(fixes, original)
        for field in ('attack_active', 'x_m', 'road_id', 'future_energy_wh'):
            controller = self.initialized('unprotected_energy')
            with self.assertRaises(ValueError):
                controller.step({**fixes[0], field: 1}, None, self.feed)
            controller = self.initialized('protected_M5')
            with self.assertRaises(ValueError):
                controller.step(fixes[0], {'time_s': 123, 'vehicle_id': 'test', 'eligible': 1, 'predicted_attack': 0, field: 1}, self.feed)
        with self.assertRaises(ValueError):
            self.initialized('protected_M5').step(fixes[0], {'time_s': 124, 'vehicle_id': 'test', 'eligible': 1, 'predicted_attack': 0}, self.feed)

    def test_historical_detectors_use_only_causal_delivered_prefix(self):
        with tempfile.TemporaryDirectory(prefix='m10_p6_') as tmp:
            directory = Path(tmp)
            fixes = [{'time_s': 121+i, 'vehicle_id': 'v', 'gps_x_m': i*10+(60 if 10 <= i < 20 else 0), 'gps_y_m': 800} for i in range(35)]
            path = directory/'delivered.csv'; csv_new(path, fixes)
            for detector in ('M5', 'M8'):
                full = predict(path, detector, self.detectors)
                for count in (1, 11, 20, 21):
                    prefix = directory/f'{detector}_{count}.csv'; csv_new(prefix, fixes[:count])
                    self.assertEqual(predict(prefix, detector, self.detectors), full[:count])
            before = sha(path)
            with self.assertRaises(FileExistsError):
                csv_new(path, fixes)
            self.assertEqual(sha(path), before)

    def test_pairing_and_incomplete_energy_not_savings(self):
        normal = dict(stage='smoke', seed=1, profile='light', family='unprotected_energy', condition='normal',
                      traffic_seed=2, gps_seed=3, traffic_sha256='abc', valid_completed_trip=True,
                      net_wh=100., distance_m=2000., travel_time_s=200., executed_edges=['a', 'b'])
        attack = {**normal, 'condition': 'offset', 'net_wh': 120., 'distance_m': 2400., 'travel_time_s': 240., 'executed_edges': ['a', 'c', 'b']}
        result = compare(attack, normal)
        self.assertEqual(result['delta_net_wh'], 20)
        self.assertTrue(result['executed_route_difference'])
        self.assertIsNone(compare({**attack, 'valid_completed_trip': False, 'net_wh': None}, normal)['delta_net_wh'])
        with self.assertRaises(ValueError):
            compare({**attack, 'gps_seed': 4}, normal)

    def test_final_requires_smoke_gate_and_refuses_path_traversal(self):
        with tempfile.TemporaryDirectory(prefix='m10_p6_gate_') as tmp:
            write_json(Path(tmp)/'smoke_gate.json', {'passed': False})
            with self.assertRaisesRegex(ValueError, 'Final matrix blocked'):
                run(ROOT/'config/m10_phase6.yaml', 'unit_gate_no_output', 'final', Path(tmp))
        with self.assertRaises(ValueError):
            run(ROOT/'config/m10_phase6.yaml', '../escape')

    @unittest.skipUnless(os.environ.get('M10_PHASE6_RESULTS'), 'Set completed Phase 6 path')
    def test_measured_pairs_inputs_legality_state_reproduction_and_preservation(self):
        out = Path(os.environ['M10_PHASE6_RESULTS'])
        validation = json.loads((out/'validation.json').read_text())
        self.assertEqual(validation['completed_matrix_trips'], validation['planned_matrix_trips'])
        self.assertEqual(validation['failures'], [])
        self.assertTrue(validation['attack_delivery_verified'] and validation['same_detector_controller_stream'])
        self.assertTrue(validation['all_arrived'] and validation['all_executions_match'])
        results = json.loads((out/'trip_results.json').read_text())
        indexed = {identity(r): r for r in results}
        self.assertEqual(len(results), 28 if validation['stage'] == 'smoke' else 120)
        for row in results:
            directory = out/row['relative_directory']
            self.assertEqual(sha(directory/'gps_delivered.csv'), sha(directory/'controller_inputs.csv'))
            self.assertTrue(row['live_detector_verified'])
            self.assertEqual(row['battery_terminal_gap_s'], 1.)
            if row['condition'] != 'normal':
                self.assertGreater(row['attack_active_samples'], 0)
                normal = indexed[identity(row, condition='normal')]
                compare(row, normal)
                if row['family'] == 'fixed_shortest':
                    self.assertEqual(sha(directory/'truth.csv'), sha(out/normal['relative_directory']/'truth.csv'))
            gps = read_csv(directory/'gps_delivered.csv')
            labels = read_csv(directory/'attack_labels.csv')
            self.assertEqual([(g['time_s'], g['vehicle_id']) for g in gps], [(a['time_s'], a['vehicle_id']) for a in labels])
            if row['family'].startswith('protected_'):
                name = row['family'].split('_')[-1]
                states = read_csv(directory/f'detector_states_{name}.csv')
                responses = read_csv(directory/'protection_trace.csv')
                protector = Protection(self.cfg['response_clean_eligible_fixes'])
                for s, response in zip(states, responses):
                    replayed = protector.update({k: s[k] for k in ('time_s', 'vehicle_id', 'eligible', 'predicted_attack')})
                    for field in ('active', 'activation', 'resume', 'clean_count'):
                        self.assertEqual(replayed[field], int(response[field]))
            for action in json.loads((directory/'actions.json').read_text()):
                if action['accepted']:
                    expected = next(r['edges'] for r in self.road_map['routes'] if r['route_id'] == action['selected_route'])
                    self.assertEqual(action['route_after'], expected)
        if validation['stage'] == 'smoke':
            for repeat in json.loads((out/'reproduction_check.json').read_text()):
                self.assertEqual(repeat['mismatches'], [])
        self.assertEqual(json.loads((out/'preservation_check.json').read_text())['changed_or_missing'], [])
        before = {p.relative_to(out).as_posix(): sha(p) for p in out.rglob('*') if p.is_file()}
        with self.assertRaises(FileExistsError):
            run(ROOT/'config/m10_phase6.yaml', out.name)
        self.assertEqual(before, {p.relative_to(out).as_posix(): sha(p) for p in out.rglob('*') if p.is_file()})


if __name__ == '__main__':
    unittest.main()
