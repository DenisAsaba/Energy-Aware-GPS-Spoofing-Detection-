"""Recovery alarms cannot qualify as attack-interval protection evidence."""
import unittest

from src.experiments.m10_phase6_window_audit import in_attack_before_commit, suppressed_before_commit


class AttackWindowTests(unittest.TestCase):
    def test_attack_onset_and_same_fix_commit_are_included(self):
        self.assertTrue(in_attack_before_commit(181, 181, 241, 181))

    def test_recovery_alarm_is_excluded_even_before_commit(self):
        self.assertFalse(in_attack_before_commit(241, 181, 241, 250))
        self.assertFalse(in_attack_before_commit(245, 181, 241, 250))

    def test_late_preexisting_and_no_commit_alarms_are_excluded(self):
        self.assertFalse(in_attack_before_commit(180, 181, 241, 230))
        self.assertFalse(in_attack_before_commit(231, 181, 241, 230))
        self.assertFalse(in_attack_before_commit(200, 181, 241, None))

    def test_persistent_hold_can_prevent_a_post_attack_consequence(self):
        self.assertTrue(in_attack_before_commit(212, 211, 216, 234))
        self.assertTrue(suppressed_before_commit(234, 211, 234))
        self.assertFalse(suppressed_before_commit(235, 211, 234))
