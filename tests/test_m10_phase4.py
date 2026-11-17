"""Focused M10 frozen-evaluation acceptance tests; no simulator is started."""
import csv
import io
import json
import os
from pathlib import Path
import tempfile
import unittest

import yaml

from src.experiments.m10_phase1 import ROOT
from src.experiments.m10_phase3 import read_csv, sha
from src.experiments.m10_phase4 import (align, confusion, csv_new, event_metrics,
                                        frozen_settings, preflight, run)
from src.experiments.m10_phase4_adapters import GPS_FIELDS, predict, read_gps


def serialized(rows, fields):
    buffer = io.StringIO(newline='')
    writer = csv.DictWriter(buffer, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode('utf-8')


class Phase4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = yaml.safe_load((ROOT/'config/m10_phase4.yaml').read_text())
        cls.settings, cls.provenance = frozen_settings(cls.cfg)

    def make_gps(self, directory, name='gps.csv', count=35):
        path = directory/name
        rows = [{'time_s': i, 'vehicle_id': 'ev', 'gps_x_m': i*10 + (120 if 15 <= i < 20 else 0),
                 'gps_y_m': 0} for i in range(count)]
        csv_new(path, rows)
        return path, rows

    def test_causal_prefix_invariance(self):
        with tempfile.TemporaryDirectory(prefix='m10_p4_') as tmp:
            directory = Path(tmp)
            path, rows = self.make_gps(directory)
            for detector in ('M5', 'M8'):
                full = predict(path, detector, self.settings)
                for length in (1, 2, 5, 16, 19, 22, 30):
                    prefix = directory/f'{detector}_{length}.csv'
                    csv_new(prefix, rows[:length])
                    self.assertEqual(predict(prefix, detector, self.settings), full[:length])

    def test_label_truth_route_leakage_rejected(self):
        with tempfile.TemporaryDirectory(prefix='m10_p4_') as tmp:
            directory = Path(tmp)
            path, rows = self.make_gps(directory)
            for field in ('attack_active', 'route_id', 'x_m', 'speed_mps', 'future_position'):
                enriched = directory/f'{field}.csv'
                csv_new(enriched, [{**r, field: 123} for r in rows])
                for detector in ('M5', 'M8'):
                    with self.assertRaisesRegex(ValueError, 'four GPS columns'):
                        predict(enriched, detector, self.settings)
            before = sha(path)
            self.assertEqual(predict(path, 'M8', self.settings), predict(path, 'M8', self.settings))
            self.assertEqual(sha(path), before)

    def test_units_sampling_and_warmup(self):
        with tempfile.TemporaryDirectory(prefix='m10_p4_') as tmp:
            directory = Path(tmp)
            path, rows = self.make_gps(directory)
            for detector in ('M5', 'M8'):
                predictions = predict(path, detector, self.settings)
                self.assertEqual(predictions[0]['eligible'], 0)
                self.assertEqual(predictions[0]['predicted_attack'], '')
                self.assertEqual(predictions[0]['exclusion_reason'], 'first_observation')
                self.assertEqual(predictions[1]['estimated_speed_mps'], 10.)
                self.assertEqual(predictions[1]['estimated_heading_deg'], 90.)
                self.assertIsNone(predictions[1]['speed_change_mps'])
                self.assertEqual(sum(p['eligible'] for p in predictions), len(rows)-1)
                if detector == 'M8':
                    self.assertIsNone(predictions[1]['abs_acceleration_mps2'])
                    self.assertEqual(predictions[2]['abs_acceleration_mps2'], 0.)
                    self.assertEqual([i for i, p in enumerate(predictions) if p['rolling_feature_available']][0], 5)
            broken = directory/'bad_clock.csv'
            csv_new(broken, [{**r, 'time_s': float(r['time_s'])*2} for r in rows])
            with self.assertRaisesRegex(ValueError, 'one-step'):
                read_gps(broken)

    def test_alignment_and_binary_label_failures(self):
        predictions = [{'time_s': t, 'vehicle_id': 'ev'} for t in range(3)]
        labels = [{**p, 'attack_active': 0} for p in predictions]
        align(predictions, labels)
        for bad in (labels[:-1], list(reversed(labels)), [labels[0], labels[0], labels[2]]):
            with self.assertRaises(ValueError):
                align(predictions, bad)
        with self.assertRaises(ValueError):
            align(predictions, [{**r, 'attack_active': 2} for r in labels])

    def test_confusion_denominators_and_undefined_ratios(self):
        predictions = [{'time_s': i, 'vehicle_id': 'ev', 'eligible': int(i != 0), 'predicted_attack': a}
                       for i, a in enumerate(('', 1, 0, 1, 0))]
        labels = [{'time_s': i, 'vehicle_id': 'ev', 'attack_active': a} for i, a in enumerate((0, 1, 1, 0, 0))]
        result = confusion(predictions, labels)
        self.assertEqual([result[k] for k in ('tp', 'fp', 'tn', 'fn')], [1, 1, 1, 1])
        self.assertEqual(result['eligible_samples'], 4)
        self.assertEqual(result['excluded_samples'], 1)
        for metric in ('precision', 'recall', 'f1', 'false_positive_rate'):
            self.assertEqual(result[metric], .5)
        undefined = confusion(predictions[:1], labels[:1])
        self.assertIsNone(undefined['false_positive_rate'])
        self.assertIsNone(undefined['recall'])

    def test_event_delay_before_during_after_and_map_stable(self):
        predictions = [{'time_s': i, 'vehicle_id': 'ev', 'eligible': 1,
                        'predicted_attack': int(i in (1, 4, 9)), 'alarm_onset': int(i in (1, 4, 9))} for i in range(12)]
        labels = [{'time_s': i, 'vehicle_id': 'ev', 'attack_active': int(3 <= i < 8),
                   'onset_s': 3, 'offset_exclusive_s': 8} for i in range(12)]
        result = event_metrics(predictions, labels, 1)
        self.assertEqual(result['detection_delay_s'], 1)
        self.assertEqual(result['new_alarm_delay_s'], 1)
        self.assertEqual(result['stable_alert_samples'], 1)
        self.assertEqual([result[f'{p}_alert_samples'] for p in ('before', 'during', 'after')], [1, 1, 1])
        predictions[4]['predicted_attack'] = 0
        predictions[4]['alarm_onset'] = 0
        missed = event_metrics(predictions, labels, 1)
        self.assertEqual(missed['missed_events'], 1)
        self.assertIsNone(missed['detection_delay_s'])
        predictions[3].update(predicted_attack=1, alarm_onset=0)
        carried = event_metrics(predictions, labels, 1)
        self.assertEqual(carried['onset_alarm_carried_from_before'], 1)

    def test_frozen_provenance_and_overwrite_refusal(self):
        self.assertFalse(self.provenance['tuning_on_m10'])
        self.assertEqual(self.settings['m8_persistence'], {'trigger_count': 2, 'trigger_window': 5, 'clear_after_clean_fixes': 3})
        for path, digest in self.provenance['source_hashes'].items():
            self.assertEqual(sha(ROOT/path), digest)
        with tempfile.TemporaryDirectory(prefix='m10_p4_') as tmp:
            path, rows = self.make_gps(Path(tmp))
            before = sha(path)
            with self.assertRaises(FileExistsError):
                csv_new(path, rows)
            self.assertEqual(sha(path), before)
        with self.assertRaises(ValueError):
            run(ROOT/'config/m10_phase4.yaml', '../escape')

    @unittest.skipUnless(os.environ.get('M10_PHASE4_RESULTS'), 'Set completed Phase 4 path')
    def test_measured_300_cases_reproduction_alignment_preservation(self):
        out = Path(os.environ['M10_PHASE4_RESULTS'])
        source = ROOT/self.cfg['source_phase3_run']
        cases, checked = preflight(source, 1.)
        self.assertEqual(checked['observation_rows'], 53735)
        metrics = read_csv(out/'case_metrics.csv')
        self.assertEqual(len(metrics), 300)
        self.assertEqual(len({(r['case'], r['condition'], r['detector']) for r in metrics}), 300)
        for case in cases:
            for detector in ('M5', 'M8'):
                predictions = predict(source/case['case']/case['condition']/'gps_delivered.csv', detector, self.settings)
                target = out/'cases'/case['case']/case['condition']/detector
                fields = ['time_s', 'vehicle_id', 'predicted_attack']
                self.assertEqual((target/'predictions.csv').read_bytes(), serialized([{k: p[k] for k in fields} for p in predictions], fields))
                states = [{k: v for k, v in p.items() if not k.startswith('_')} for p in predictions]
                columns = list(dict.fromkeys(k for r in states for k in r))
                self.assertEqual((target/'detector_states.csv').read_bytes(), serialized(states, columns))
                labels = read_csv(out/'cases'/case['case']/case['condition']/'evaluation_labels.csv')
                expected = confusion(predictions, labels)
                measured = next(r for r in metrics if r['case'] == case['case'] and r['condition'] == case['condition'] and r['detector'] == detector)
                for name in ('tp', 'fp', 'tn', 'fn', 'eligible_samples', 'excluded_samples'):
                    self.assertEqual(expected[name], int(measured[name]))
        for path, digest in json.loads((out/'source_manifest.json').read_text()).items():
            self.assertEqual(sha(ROOT/path), digest)
        self.assertEqual(json.loads((out/'preservation_check.json').read_text())['changed_or_missing'], [])
        before = {p.relative_to(out).as_posix(): sha(p) for p in out.rglob('*') if p.is_file()}
        with self.assertRaises(FileExistsError):
            run(ROOT/'config/m10_phase4.yaml', out.name)
        self.assertEqual(before, {p.relative_to(out).as_posix(): sha(p) for p in out.rglob('*') if p.is_file()})


if __name__ == '__main__':
    unittest.main()
