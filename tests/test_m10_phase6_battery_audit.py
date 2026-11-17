"""Sampling regressions independent of emitted energy magnitude."""
from pathlib import Path
import tempfile
import unittest

from src.experiments.m10_phase6_battery_audit import check_samples


class BatterySamplingTests(unittest.TestCase):
    def check(self, times, expected):
        with tempfile.TemporaryDirectory(prefix='phase6_battery_') as tmp:
            path = Path(tmp)/'battery.xml'
            path.write_text('<battery-export>'+''.join(
                f'<timestep time="{t}"><vehicle id="ev" energyConsumed="0" actualBatteryCapacity="25000"/></timestep>'
                for t in times)+'</battery-export>', encoding='utf-8')
            return check_samples(path, 'ev', expected, 1.)

    def test_complete_samples(self):
        self.assertEqual(self.check([120, 121, 122], [120, 121, 122]), 3)

    def test_missing_zero_energy_sample_is_rejected(self):
        with self.assertRaises(ValueError):
            self.check([120, 122], [120, 121, 122])

    def test_duplicate_sample_is_rejected(self):
        with self.assertRaises(ValueError):
            self.check([120, 121, 121, 122], [120, 121, 122])

    def test_gap_even_in_matching_reference_is_rejected(self):
        with self.assertRaises(ValueError):
            self.check([120, 122], [120, 122])
