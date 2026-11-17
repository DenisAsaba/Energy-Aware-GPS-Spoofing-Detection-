"""Regression checks that independent replay rejects corrupted measured evidence."""
import csv
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from src.experiments.m10_phase6_session import verify


@unittest.skipUnless(os.environ.get('M10_PHASE6_RESULTS'), 'Requires completed Phase 6 smoke')
class EvidenceTests(unittest.TestCase):
    def fixture(self, directory: Path) -> Path:
        source = Path(os.environ['M10_PHASE6_RESULTS'])
        results = json.loads((source/'trip_results.json').read_text())
        case = next(r for r in results if r['family'] == 'protected_M5' and r['actions_requested'])
        for name in ('phase5_settings_snapshot.json', 'config_snapshot.json',
                     'frozen_model_snapshot.json', 'map_inventory.json'):
            shutil.copyfile(source/name, directory/name)
        (directory/'trip_results.json').write_text(json.dumps([case]), encoding='utf-8')
        target = directory/case['relative_directory']
        target.mkdir(parents=True)
        for path in (source/case['relative_directory']).glob('*'):
            if path.suffix == '.csv' or path.name == 'actions.json':
                shutil.copyfile(path, target/path.name)
        return target

    def test_replay_rejects_corrupted_paired_noise(self):
        with tempfile.TemporaryDirectory(prefix='phase6_noise_') as tmp:
            root = Path(tmp)
            target = self.fixture(root)
            path = target/'gps_normal.csv'
            with path.open(newline='', encoding='utf-8') as stream:
                reader = csv.DictReader(stream)
                fields, rows = reader.fieldnames, list(reader)
            rows[0]['gps_x_m'] = str(float(rows[0]['gps_x_m'])+1.)
            with path.open('w', newline='', encoding='utf-8') as stream:
                writer = csv.DictWriter(stream, fieldnames=fields)
                writer.writeheader(); writer.writerows(rows)
            with self.assertRaises(AssertionError):
                verify(root)

    def test_replay_rejects_corrupted_route_cost(self):
        with tempfile.TemporaryDirectory(prefix='phase6_cost_') as tmp:
            root = Path(tmp)
            target = self.fixture(root)
            path = target/'candidate_costs.csv'
            with path.open(newline='', encoding='utf-8') as stream:
                reader = csv.DictReader(stream)
                fields, rows = reader.fieldnames, list(reader)
            rows[0]['predicted_remaining_wh'] = str(float(rows[0]['predicted_remaining_wh'])+1.)
            with path.open('w', newline='', encoding='utf-8') as stream:
                writer = csv.DictWriter(stream, fieldnames=fields)
                writer.writeheader(); writer.writerows(rows)
            with self.assertRaises(AssertionError):
                verify(root)
