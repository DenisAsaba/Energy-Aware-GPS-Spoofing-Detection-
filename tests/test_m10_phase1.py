"""Normal-network acceptance and failure tests; no historical inputs required."""
import copy
from pathlib import Path
import tempfile
import unittest

import yaml
from src.experiments.m10_phase1 import ROOT, build_inputs, route_inventory, validate_network


class M10RouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(prefix="m10_network_tests_")
        cls.directory=Path(cls.temp.name)/"inputs"
        cls.cfg=yaml.safe_load((ROOT/"config/m10_phase1.yaml").read_text())
        cls.routes=build_inputs(cls.cfg,cls.directory)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_ten_simple_distinct_routes(self):
        routes=route_inventory()
        self.assertEqual(len(routes),10)
        self.assertEqual(len({tuple(r['edges']) for r in routes}),10)
        for r in routes:self.assertEqual(len(r['nodes']),len(set(r['nodes'])))
        self.assertEqual({r['category'] for r in routes},{'short','medium','long'})

    def test_compiled_connections_passenger_permissions_endpoints_and_signals(self):
        result=validate_network(self.directory/'m10.net.xml',self.routes)
        self.assertEqual(result['validated_routes'],10)
        self.assertEqual(result['grid_intersections'],25)
        self.assertEqual(result['signal_programs'],5)
        self.assertEqual(result['shared_edges'],['origin_approach','destination_exit'])

    def test_duplicate_route_rejected(self):
        routes=copy.deepcopy(self.routes);routes[-1]=copy.deepcopy(routes[0])
        with self.assertRaises(ValueError):validate_network(self.directory/'m10.net.xml',routes)

    def test_different_destination_rejected(self):
        routes=copy.deepcopy(self.routes);routes[0]['edges'][-1]='n3_2__n4_2'
        with self.assertRaises(ValueError):validate_network(self.directory/'m10.net.xml',routes)

    def test_disconnected_sequence_rejected(self):
        routes=copy.deepcopy(self.routes);routes[0]['edges'][1]='n4_4__n4_3'
        with self.assertRaises(ValueError):validate_network(self.directory/'m10.net.xml',routes)

    def test_existing_build_refused(self):
        with self.assertRaises(FileExistsError):build_inputs(self.cfg,self.directory)


if __name__=='__main__':unittest.main()
