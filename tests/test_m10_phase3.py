"""Observation-only Phase 3 scientific and preservation acceptance tests."""
import copy
import csv
import json
import io
import math
import os
from pathlib import Path
import tempfile
import unittest

import yaml

from src.experiments.m10_phase1 import ROOT
from src.experiments.m10_phase2 import create_run_directory, csv_new
from src.experiments.m10_phase3 import (Corridor, GPS_FIELDS, load_truth, normal_gps,
    observations, seed_for, sha, vector, read_csv)


class Phase3Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg=yaml.safe_load((ROOT/'config/m10_phase3.yaml').read_text())
        cls.source=ROOT/cls.cfg['source_phase2_run']/'no_traffic/m10_route_01'
        cls.truth=load_truth(cls.source,1.)
        cls.corridor=Corridor(ROOT/'sumo/m10/m10.net.xml',cls.cfg['map_corridor_lanes'])

    def test_compass_directions_and_meter_scale(self):
        self.assertAlmostEqual(vector(60,0)[0],0);self.assertAlmostEqual(vector(60,0)[1],60)
        self.assertAlmostEqual(vector(60,90)[0],60);self.assertAlmostEqual(vector(60,90)[1],0)
        zero=normal_gps(self.truth,0,7)
        self.assertAlmostEqual(float(zero[0]['gps_x_m']),self.truth[0]['x_m'])
        self.assertAlmostEqual(float(zero[0]['gps_y_m']),self.truth[0]['y_m'])
        self.assertEqual(set(zero[0]),set(GPS_FIELDS))

    def test_normal_matches_historical_m2_and_reproduces(self):
        from src.sensors.gps_normal import generate_observations
        with tempfile.TemporaryDirectory(prefix='m10_phase3_test_') as tmp:
            truth=Path(tmp)/'truth.csv';csv_new(truth,self.truth)
            output=Path(tmp)/'normal.csv'
            expected=generate_observations(truth,output,noise_std_m=3.,seed=12345)
            actual=normal_gps(self.truth,3.,12345)
            self.assertEqual(actual,expected)
            self.assertEqual(actual,normal_gps(self.truth,3.,12345))
            self.assertNotEqual(actual,normal_gps(self.truth,3.,12346))

    def test_clock_alignment_and_terminal_gap_preserved(self):
        self.assertTrue(all(t['telemetry_time_s']==t['time_s']+1 for t in self.truth))
        summary=json.loads((self.source/'summary.json').read_text())
        self.assertEqual(summary['arrival_s']-self.truth[-1]['time_s'],1)

    def test_attack_timing_drift_and_observation_only_isolation(self):
        truth=copy.deepcopy(self.truth);normal=normal_gps(truth,3.,123);before=copy.deepcopy((truth,normal))
        for name,settings in self.cfg['conditions'].items():
            delivered,labels,_,maps,summary=observations(truth,normal,name,settings,456,self.corridor,self.cfg)
            expected=0 if name=='normal' else int(settings['duration_s'])
            self.assertEqual(summary['affected_samples'],expected)
            for i,(ob,label) in enumerate(zip(delivered,labels)):
                active=name!='normal' and settings['onset_s']<=truth[i]['time_s']<settings['onset_s']+settings['duration_s']
                self.assertEqual(bool(label['attack_active']),active)
                if not active:self.assertEqual(ob,normal[i])
            if name=='drift':
                magnitudes=[x['applied_displacement_m'] for x in labels if x['attack_active']]
                self.assertAlmostEqual(magnitudes[0],1);self.assertAlmostEqual(magnitudes[-1],60)
            if maps:self.assertTrue(all(x['valid'] for x in maps))
        self.assertEqual((truth,normal),before)

    def test_corridor_map_validity_reproduction_and_visible_boundaries(self):
        normal=normal_gps(self.truth,3.,123)
        settings=self.cfg['conditions']['map_valid']
        a=observations(self.truth,normal,'map_valid',settings,456,self.corridor,self.cfg)
        b=observations(self.truth,normal,'map_valid',settings,456,self.corridor,self.cfg)
        self.assertEqual(a,b);self.assertEqual(a[-1]['map_active_validated'],60)
        self.assertEqual(a[-1]['map_failures'],0);self.assertEqual(a[-1]['boundary_transitions'],2)
        self.assertGreaterEqual(a[-1]['teleport_like_boundary_steps'],1)
        self.assertTrue(all(x['corridor_distance_m']<=1e-6 for x in a[3]))
        x,y,_,_=self.corridor.position(60)
        self.assertGreater(self.corridor.distance(x,y+10),9)

    def test_seed_streams_and_exclusive_creation(self):
        seed=seed_for(10300,'case');self.assertEqual(seed,seed_for(10300,'case'))
        self.assertNotEqual(seed,seed_for(10400,'case'))
        with tempfile.TemporaryDirectory(prefix='m10_phase3_test_') as tmp:
            path=create_run_directory(Path(tmp),'one')
            with self.assertRaises(FileExistsError):create_run_directory(Path(tmp),'one')
            with self.assertRaises(ValueError):create_run_directory(Path(tmp),'../escape')
            csv_new(path/'gps.csv',normal_gps(self.truth,0.,3))
            with self.assertRaises(FileExistsError):csv_new(path/'gps.csv',normal_gps(self.truth,0.,3))

    @unittest.skipUnless(os.environ.get('M10_PHASE3_RESULTS'),'Set M10_PHASE3_RESULTS for measured dataset acceptance')
    def test_all_150_observation_cases_and_source_isolation(self):
        out=Path(os.environ['M10_PHASE3_RESULTS'])
        rows=read_csv(out/'observation_summary.csv')
        self.assertEqual(len(rows),150)
        self.assertEqual(len({(r['route_id'],r['traffic_profile'],r['condition']) for r in rows}),150)
        for identity in {r['case'] for r in rows}:
            group=[r for r in rows if r['case']==identity]
            self.assertEqual(len({r['truth_sha256'] for r in group}),1)
            self.assertEqual(len({r['physical_metrics_sha256'] for r in group}),1)
            truth=read_csv(out/identity/'truth.csv')
            normal=read_csv(out/identity/'gps_normal.csv')
            source_truth=load_truth(ROOT/self.cfg['source_phase2_run']/group[0]['traffic_profile']/group[0]['route_id'],1.)
            regenerated_normal=normal_gps(source_truth,3.,int(group[0]['gps_seed']))
            self.assertEqual(normal,regenerated_normal)
            for row in group:
                expected={'normal':0,'offset':60,'jump':5,'drift':60,'map_valid':60}[row['condition']]
                self.assertEqual(int(row['affected_samples']),expected)
                self.assertEqual(sha(out/identity/'truth.csv'),row['truth_sha256'])
                delivered=read_csv(out/identity/row['condition']/'gps_delivered.csv')
                labels=read_csv(out/identity/row['condition']/'attack_labels.csv')
                self.assertEqual(len(delivered),len(truth));self.assertEqual(set(delivered[0]),set(GPS_FIELDS))
                for a,b,label in zip(normal,delivered,labels):
                    if label['attack_active']=='0':self.assertEqual(a,b)
                self.assertEqual(row['coordinate_units'],'meters')
                replay=observations(source_truth,regenerated_normal,row['condition'],self.cfg['conditions'][row['condition']],int(row['attack_seed']),self.corridor,self.cfg)[0]
                buffer=io.StringIO(newline='');writer=csv.DictWriter(buffer,fieldnames=GPS_FIELDS);writer.writeheader();writer.writerows(replay)
                self.assertEqual((out/identity/row['condition']/'gps_delivered.csv').read_bytes(),buffer.getvalue().encode('utf-8'))
                if row['condition']=='map_valid':
                    maps=read_csv(out/identity/'map_valid/map_validity.csv')
                    self.assertEqual(len(maps),60)
                    self.assertTrue(all(float(x['corridor_distance_m'])<=1e-6 for x in maps))
        for source in json.loads((out/'source_provenance.json').read_text()):
            for path,digest in source['source_hashes'].items():self.assertEqual(sha(ROOT/path),digest)
        self.assertEqual(json.loads((out/'preservation_check.json').read_text())['changed_or_missing'],[])


if __name__=='__main__':unittest.main()
