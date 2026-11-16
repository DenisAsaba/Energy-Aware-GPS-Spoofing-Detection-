"""Additional independent serialized-dataset acceptance checks."""
import os
from pathlib import Path
import unittest

from src.experiments.m10_phase3_audit import audit, require


class AuditTests(unittest.TestCase):
    def test_validation_is_not_disabled_by_optimization(self):
        with self.assertRaisesRegex(ValueError, 'bad sample'):
            require(False, 'bad sample')

    @unittest.skipUnless(os.environ.get('M10_PHASE3_RESULTS'), 'Set measured dataset path')
    def test_serialized_matrix(self):
        result = audit(Path(os.environ['M10_PHASE3_RESULTS']))
        self.assertEqual(result['observation_cases'], 150)
        self.assertEqual(result['failures'], [])
        self.assertEqual(result['conditions']['map_valid']['affected_samples'], 1800)
