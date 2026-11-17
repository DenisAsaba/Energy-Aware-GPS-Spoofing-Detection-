import unittest

from src.experiments.m10_phase9_verify import verify_all


class Phase9IndependentVerificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = verify_all("phase9_test")

    def test_phase1_routes_and_phase2_pairs_are_recalculated(self):
        phase1 = self.results["phase1"]
        phase2 = self.results["phase2"]
        self.assertEqual((phase1["routes"], phase1["arrived"], phase1["legal_executions"]),
                         (10, 10, 10))
        self.assertEqual(phase2["trips"], 30)
        self.assertEqual(len(phase2["paired_route_deltas"]), 20)
        self.assertEqual(
            sum(row["delta_net_wh"] != 0 for row in phase2["paired_route_deltas"]
                if row["profile"] == "light"),
            0,
        )

    def test_phase3_observations_preserve_shared_physical_truth(self):
        phase3 = self.results["phase3"]
        self.assertEqual((phase3["physical_trips"], phase3["observation_cases"],
                          phase3["common_truth_groups"]), (30, 150, 30))
        affected = {row["condition"]: row["affected_samples"] for row in phase3["conditions"]}
        self.assertEqual(affected, {
            "normal": 0, "offset": 1800, "jump": 150, "drift": 1800, "map_valid": 1800,
        })

    def test_phase4_raw_detector_denominators_and_event_rates(self):
        phase4 = self.results["phase4"]
        self.assertEqual((phase4["detector_case_evaluations"], phase4["prediction_rows"]),
                         (300, 107470))
        lookup = {(row["detector"], row["condition"]): row
                  for row in phase4["condition_results"]}
        self.assertEqual((lookup[("M5", "normal")]["fp"],
                          lookup[("M5", "normal")]["eligible_samples"]), (584, 10717))
        self.assertEqual((lookup[("M8", "normal")]["fp"],
                          lookup[("M8", "normal")]["eligible_samples"]), (943, 10717))
        self.assertEqual((lookup[("M8", "drift")]["detected_events"],
                          lookup[("M8", "drift")]["event_count"]), (27, 30))

    def test_phase5_test_pairs_do_not_show_energy_savings(self):
        phase5 = self.results["phase5"]
        self.assertEqual(phase5["validation_pairs"], 3)
        self.assertEqual(phase5["test_pairs"], 6)
        self.assertEqual(phase5["test_lower_energy_pairs"], 0)
        self.assertEqual(phase5["test_higher_energy_pairs"], 0)
        self.assertEqual(phase5["test_neutral_pairs"], 6)
        self.assertEqual((phase5["legal_route_actuator_probes"],
                          phase5["rejected_invalid_route_probes"]), (10, 1))

    def test_phase6_composite_matches_are_not_four_independent_recognition_events(self):
        phase67 = self.results["phase6_7"]
        self.assertEqual((phase67["phase6_final_attack_pairs"], phase67["phase6_route_changes"],
                          phase67["phase6_harmful_route_changes"],
                          phase67["phase6_strict_matches"]), (24, 6, 4, 4))
        self.assertEqual(phase67["phase6_final_false_alarm_protection_activations"], 79)
        self.assertEqual(phase67["phase6_final_normal_route_changes"], 0)
        rows = phase67["phase7_attack_only_alert_samples"]
        self.assertEqual([row["samples"] for row in rows], [4, 0, 14, 11])
        self.assertEqual([row["normal_active_at_commit"] for row in rows],
                         [True, True, False, False])

    def test_phase8_response_intervention_energy_and_preservation(self):
        phase8 = self.results["phase8"]
        attack = [row for row in phase8["paired_effects"]
                  if row["comparison"] == "attack_enabled_vs_disabled"]
        normal = phase8["normal_gps_false_alarm_cost_wh"]
        holds = [row for row in phase8["paired_effects"]
                 if row["comparison"] == "attack_enabled_vs_schedule"]
        self.assertEqual(len(attack), 4)
        self.assertTrue(all(row["route_changed"] and row["delta_net_wh"] < 0 for row in attack))
        self.assertEqual(len(normal), 4)
        self.assertTrue(all(not row["route_changed"] and row["delta_net_wh"] == 0 for row in normal))
        self.assertEqual(len(holds), 2)
        self.assertTrue(all(not row["route_changed"] and row["delta_net_wh"] == 0 for row in holds))
        preservation = self.results["preservation"]
        self.assertTrue(preservation["unchanged"])
        self.assertEqual(preservation["changed_existing_files"], [])
        self.assertEqual(preservation["missing_existing_files"], [])
        self.assertEqual(len(preservation["master_report_hashes"]), 5)


if __name__ == "__main__":
    unittest.main()
