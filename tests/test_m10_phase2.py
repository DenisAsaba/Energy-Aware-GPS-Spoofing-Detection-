"""Phase 2 deterministic inputs, accounting, safety and measured acceptance."""
import csv
import json
import os
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

from src.experiments.m10_phase1 import ROOT
from src.experiments.m10_phase2 import (make_schedule, traffic_routes, validate_traffic,
    write_traffic, create_run_directory, battery_metrics, completion_valid)


class Phase2Tests(unittest.TestCase):
    def test_schedule_reproducibility_and_independent_seed(self):
        self.assertEqual(make_schedule(2400,600,10202),make_schedule(2400,600,10202))
        self.assertNotEqual(make_schedule(2400,600,10202),make_schedule(2400,600,10203))
        self.assertEqual(make_schedule(0,600,10200),[])

    def test_legal_schedules_and_network_connections(self):
        validate_traffic(ROOT/'sumo/m10/m10.net.xml')
        schedule=make_schedule(2400,600,10202)
        self.assertEqual(len({x['vehicle_id'] for x in schedule}),len(schedule))
        self.assertEqual(schedule,sorted(schedule,key=lambda r:r['scheduled_depart_s']))
        self.assertTrue(all(0<=x['scheduled_depart_s']<600 and x['route_id'] in traffic_routes() and .85<=x['speed_factor']<=1.15 for x in schedule))

    def test_traffic_xml_byte_reproducibility(self):
        with tempfile.TemporaryDirectory(prefix='m10_phase2_tests_') as tmp:
            a=write_traffic(Path(tmp)/'a',make_schedule(480,600,10201))
            b=write_traffic(Path(tmp)/'b',make_schedule(480,600,10201))
            self.assertEqual(a.read_bytes(),b.read_bytes())

    def test_overwrite_refusal(self):
        with tempfile.TemporaryDirectory(prefix='m10_phase2_tests_') as tmp:
            create_run_directory(Path(tmp),'one')
            with self.assertRaises(FileExistsError):create_run_directory(Path(tmp),'one')
            with self.assertRaises(ValueError):create_run_directory(Path(tmp),'../escape')
            write_traffic(Path(tmp)/'traffic',[])
            with self.assertRaises(FileExistsError):write_traffic(Path(tmp)/'traffic',[])

    def test_signed_energy_and_balance(self):
        with tempfile.TemporaryDirectory(prefix='m10_phase2_tests_') as tmp:
            path=Path(tmp)/'battery.xml'
            path.write_text('<battery-export><timestep time="0"><vehicle id="ev" energyConsumed="3" actualBatteryCapacity="24997"/></timestep><timestep time="1"><vehicle id="ev" energyConsumed="-1" actualBatteryCapacity="24998"/></timestep></battery-export>')
            result=battery_metrics(path,'ev');self.assertEqual((result['consumed_wh'],result['regenerated_wh'],result['net_wh']),(3,1,2))
            with self.assertRaises(ValueError):battery_metrics(path,'ev',25001)

    def test_arrival_alone_is_not_acceptance(self):
        row={'arrived':True,'executed_sequence_matches':True,'teleports':0,'background_admitted':4,'background_scheduled':4,'background_arrived':4}
        self.assertTrue(completion_valid(row))
        row['background_arrived']=3;self.assertFalse(completion_valid(row))
        row['background_arrived']=4;row['teleports']=1;self.assertFalse(completion_valid(row))

    @unittest.skipUnless(os.environ.get('M10_PHASE2_RESULTS'),'Set M10_PHASE2_RESULTS for measured integration acceptance')
    def test_all_thirty_measured_trips(self):
        directory=Path(os.environ['M10_PHASE2_RESULTS'])
        rows=list(csv.DictReader((directory/'route_metrics.csv').open()))
        self.assertEqual(len(rows),30);self.assertEqual(len({(r['route_id'],r['traffic_profile']) for r in rows}),30)
        for row in rows:
            self.assertEqual(row['arrived'],'True');self.assertEqual(row['executed_sequence_matches'],'True');self.assertEqual(int(row['teleports']),0)
            self.assertEqual(row['background_scheduled'],row['background_admitted']);self.assertEqual(row['background_scheduled'],row['background_arrived'])
            self.assertAlmostEqual(float(row['consumed_wh'])-float(row['regenerated_wh']),float(row['net_wh']),places=6)
            self.assertLess(abs(float(row['energy_balance_error_wh'])),1e-5)
            self.assertGreaterEqual(float(row['battery_terminal_gap_s']),0)
            self.assertLessEqual(float(row['battery_terminal_gap_s']),float(row['step_s']))
        for profile in ['no_traffic','light','heavy']:
            self.assertEqual(len({r['schedule_sha256'] for r in rows if r['traffic_profile']==profile}),1)
        self.assertEqual(json.loads((directory/'preservation_check.json').read_text())['changed_or_missing'],[])


if __name__=='__main__':unittest.main()
