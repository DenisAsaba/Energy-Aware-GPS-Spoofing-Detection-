"""Scientific-accounting regressions and measured Phase 7 audit acceptance."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest

from src.experiments.m10_phase7_raw import (energy_records, independent_detectors, protection,
                                          mitigation, pair, aligned, rows, load)
from src.experiments.m10_phase7 import aggregations, run
from src.experiments.m10_phase7_attribution import compare_responses


class Phase7Tests(unittest.TestCase):
    def battery(self, times, expected, energies=None, final=25000.):
        energies = energies or [0.]*len(times)
        with tempfile.TemporaryDirectory(prefix='phase7_energy_') as tmp:
            path = Path(tmp)/'battery.xml'
            path.write_text('<battery-export>'+''.join(
                f'<timestep time="{t}"><vehicle id="ev" energyConsumed="{energy}" actualBatteryCapacity="{final}" speed="0" acceleration="0"/></timestep>'
                for t, energy in zip(times, energies))+'</battery-export>', encoding='utf-8')
            return energy_records(path, 'ev', expected, 25000.)

    def fixture(self):
        base = dict(stage='final', seed=1, profile='light', family='unprotected_energy', condition='normal',
                    simulation_seed=1, traffic_seed=2, gps_seed=3, attack_seed=4, traffic_sha256='abc', depart_s=120.,
                    valid=True, route_id='r1', executed_edges=['a','b'], net_wh=100., distance_m=1000.,
                    travel_time_s=100., waiting_time_s=10., time_loss_s=10., source_run_id='test', case_id='normal',
                    case_directory='test/normal', onset_s=10., offset_s=15., protection_activations=1,
                    _actions=[], _commits=[{'time_s': 1., 'route_id': 'r1'}], _responses=[], _trace=[])
        normal = copy.deepcopy(base)
        attack = {**copy.deepcopy(base), 'condition': 'jump', 'case_id': 'attack', 'route_id': 'r2',
                  'executed_edges': ['a','c','b'], 'net_wh': 160., '_actions': [dict(time_s=12.,accepted=True,selected_route='r2')]}
        pnormal = {**copy.deepcopy(base), 'family': 'protected_M8', 'case_id': 'pnormal'}
        protected = {**copy.deepcopy(pnormal), 'condition': 'jump', 'case_id': 'protected',
                     '_responses': [dict(time_s='11',eligible='1',detector_alert='1')],
                     '_trace': [dict(time_s='12',suppressed_decision='1')]}
        return protected, pnormal, attack, normal

    def test_complete_battery_and_missing_zero_energy_sample(self):
        self.assertEqual(self.battery([1,2,3],[1,2,3])['net_wh'], 0.)
        with self.assertRaisesRegex(ValueError, 'battery sample'):
            self.battery([1,3],[1,2,3])

    def test_duplicate_battery_sample_and_charge_mismatch(self):
        with self.assertRaises(ValueError):
            self.battery([1,2,2],[1,2])
        with self.assertRaisesRegex(ValueError, 'charge-drop'):
            self.battery([1,2],[1,2],[0.,1.], final=25000.)

    def test_independent_detector_prefix_and_leakage(self):
        settings = dict(rolling_speed_window=4,
                        m5_thresholds=dict(max_speed_mps=20.,max_speed_change_mps=15.,max_heading_change_deg=170.),
                        m8_thresholds=dict(max_speed_mps=20.,max_speed_change_mps=15.,max_heading_change_deg=170.,
                                           max_abs_acceleration_mps2=15.,max_speed_consistency_mps=6.),
                        m8_persistence=dict(trigger_count=2,trigger_window=5,clear_after_clean_fixes=3))
        fixes = [dict(time_s=i, vehicle_id='ev', gps_x_m=i*10+(100 if 10<=i<15 else 0), gps_y_m=0.) for i in range(30)]
        full = independent_detectors(fixes, settings)
        for size in (1,10,11,15,16,25):
            prefix = independent_detectors(fixes[:size], settings)
            for detector in full:
                self.assertEqual(prefix[detector], full[detector][:size])
        with self.assertRaises(ValueError):
            independent_detectors([{**fixes[0], 'attack_active': 1}], settings)
        with self.assertRaises(ValueError):
            independent_detectors([fixes[0],fixes[0]], settings)

    def test_protection_preserves_state_through_ineligible_fixes(self):
        predictions = [dict(time_s=i,eligible=eligible,predicted_attack=alert) for i,(eligible,alert) in
                       enumerate([(1,1),(1,0),(0,''),(1,0),(1,0)])]
        result = protection(predictions,3)
        self.assertEqual([r['active'] for r in result], [1,1,1,1,0])
        self.assertEqual(result[-1]['resume'],1)

    def test_valid_mitigation_requires_all_four_counterfactuals(self):
        protected, pnormal, attack, normal = self.fixture()
        result = mitigation(protected,pnormal,attack,normal)
        self.assertTrue(result['strict_criterion_match'])
        self.assertEqual(result['protected_benefit_wh'],60.)
        pnormal['executed_edges'] = ['a','c','b']
        self.assertFalse(mitigation(protected,pnormal,attack,normal)['strict_criterion_match'])

    def test_recovery_only_alert_not_strict_match(self):
        protected, pnormal, attack, normal = self.fixture()
        protected['_responses'][0]['time_s']='16'
        protected['_trace'][0]['time_s']='17'
        attack['_actions'][0]['time_s']=17.
        result = mitigation(protected,pnormal,attack,normal)
        self.assertTrue(result['published_criterion_match'])
        self.assertFalse(result['strict_criterion_match'])

    def test_post_attack_hold_can_prevent_delayed_consequence(self):
        protected, pnormal, attack, normal = self.fixture()
        attack['_actions'][0]['time_s']=17.
        protected['_trace'][0]['time_s']='17'
        self.assertTrue(mitigation(protected,pnormal,attack,normal)['strict_criterion_match'])

    def test_rejected_request_and_incomplete_trip_not_mitigation(self):
        protected,pnormal,attack,normal = self.fixture()
        attack['_actions'][0]['accepted']=False
        attack['executed_edges'] = normal['executed_edges']
        self.assertFalse(mitigation(protected,pnormal,attack,normal)['strict_criterion_match'])
        attack['valid']=False
        with self.assertRaisesRegex(ValueError, 'Incomplete'):
            pair(attack,normal)

    def test_bad_pairing_and_alignment_are_rejected(self):
        protected,pnormal,attack,normal = self.fixture()
        attack['gps_seed']=99
        with self.assertRaisesRegex(ValueError, 'gps_seed'):
            pair(attack,normal)
        with self.assertRaises(ValueError):
            aligned([dict(time_s=1,vehicle_id='ev')], [dict(time_s=2,vehicle_id='ev')])

    def test_aggregate_includes_neutral_and_failed_denominators(self):
        records = [dict(detector='M8',matched=x) for x in (True,False,False,False)]
        result = aggregations(records,['matched'],['detector'])[0]
        self.assertEqual(result['evaluated_comparisons'],4)
        self.assertEqual(result['matched'],1)

    def test_preexisting_normal_alarm_not_attack_specific_detection(self):
        records = [dict(time_s=t,detector_alert='1',active='1') for t in (10,11,12)]
        result = compare_responses(records,copy.deepcopy(records),10,12,12)
        self.assertFalse(result['attack_specific_recognition_supported'])
        self.assertEqual(result['additional_protected_samples_before_commit'],0)
        self.assertEqual(result['normal_protection_active_at_commit'],1)

    def test_attack_specific_alert_does_not_require_an_additional_commit_hold(self):
        normal = [dict(time_s=t,detector_alert='0',active='1') for t in (10,11,12)]
        attacked = copy.deepcopy(normal); attacked[1]['detector_alert']='1'
        result = compare_responses(attacked,normal,10,12,12)
        self.assertTrue(result['attack_specific_recognition_supported'])
        self.assertEqual(result['additional_protected_samples_before_commit'],0)

    def test_occupied_run_refused_without_changes(self):
        with tempfile.TemporaryDirectory(prefix='phase7_refusal_') as tmp:
            out=Path(tmp); path=out/'sentinel.txt'; path.write_text('preserve',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'Occupied'):
                run(out)
            self.assertEqual(path.read_text(),'preserve')
            self.assertEqual(len(list(out.iterdir())),1)

    @unittest.skipUnless(os.environ.get('M10_PHASE7_RESULTS'),'Set completed independent Phase7 audit')
    def test_measured_audit_denominators_matches_and_reproducibility(self):
        out = Path(os.environ['M10_PHASE7_RESULTS'])
        summary = load(out/'audit_summary.json')
        self.assertEqual(summary['audited_matrix_trips'],148)
        self.assertEqual(summary['final_unprotected_pairs'],24)
        self.assertEqual(summary['final_executed_changes'],6)
        self.assertEqual(summary['final_harmful_changes'],4)
        self.assertEqual(summary['final_protected_comparisons'],48)
        self.assertEqual(summary['final_strict_matches'],4)
        self.assertEqual(summary['nonzero_normal_cost_cases'],2)
        matches=rows(out/'all_protected_comparisons.csv')
        self.assertEqual(len(matches),56)
        self.assertEqual(len(rows(out/'mitigation_matches.csv')),4)
        self.assertEqual(len(rows(out/'all_attack_normal_pairs.csv')),112)
        specificity = rows(out/'detector_specificity_audit.csv')
        drift = next(r for r in specificity if r['condition'] == 'drift')
        self.assertEqual(int(drift['attack_only_alert_samples_in_interval_before_commit']),0)
        self.assertEqual(int(drift['additional_protected_samples_before_commit']),0)
        self.assertEqual(drift['normal_protection_active_at_commit'],'1')
        self.assertEqual(sum(r['attack_specific_recognition_supported']=='True' for r in specificity),3)
        repeated=load(out/'reproduction_check.json')
        if repeated:
            self.assertEqual(len(repeated),15)
            self.assertTrue(all(r['compared_files']==17 and not r['mismatches'] for r in repeated))
        with self.assertRaisesRegex(ValueError,'Occupied'):
            run(out)
