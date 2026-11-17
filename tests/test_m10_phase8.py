"""Tests for Phase 8 response isolation, replay, energy, and preservation."""
from __future__ import annotations

import csv
import json
import os
from pathlib import Path
import tempfile
import unittest

from src.experiments.m10_phase7_raw import energy_records
from src.experiments.m10_phase8 import (
    DisabledProtection,
    FixedObservationReplay,
    ScheduledProtection,
    _comparable,
    _same_causal_prefix,
    _schedule_status,
    _validate_replay_rows,
    verify_snapshot,
)


class Phase8Tests(unittest.TestCase):
    def test_detector_predictions_remain_logged_when_response_is_disabled(self):
        protection = DisabledProtection(5)
        outputs = [protection.update({
            "time_s": time_s, "vehicle_id": "ev", "eligible": 1,
            "predicted_attack": prediction,
        }) for time_s, prediction in ((1, 0), (2, 1), (3, 0))]
        self.assertEqual([row["detector_alert"] for row in outputs], [0, 1, 0])
        self.assertTrue(all(row["active"] == row["activation"] == row["resume"] == 0 for row in outputs))

    def test_disabled_intervention_rejects_misaligned_or_leaky_detector_rows(self):
        protection = DisabledProtection(3)
        with self.assertRaises(ValueError):
            protection.update({"time_s": 1, "vehicle_id": "ev", "eligible": 1,
                               "predicted_attack": 1, "attack_active": 1})
        with self.assertRaises(ValueError):
            protection.update({"time_s": 1, "vehicle_id": "ev", "eligible": 1,
                               "predicted_attack": 2})

    def test_scheduled_hold_ignores_alert_for_activation(self):
        schedule = {1.: {"active": 0, "clean_count": 0}, 2.: {"active": 1, "clean_count": 0},
                    3.: {"active": 1, "clean_count": 1}, 4.: {"active": 0, "clean_count": 0}}
        hold = ScheduledProtection(5, schedule)
        states = [hold.update({"time_s": t, "vehicle_id": "ev", "eligible": 1,
                               "predicted_attack": 0}) for t in (1, 2, 3, 4)]
        self.assertEqual([row["active"] for row in states], [0, 1, 1, 0])
        self.assertEqual([row["detector_alert"] for row in states], [0, 0, 0, 0])

    def test_schedule_control_rejects_censored_or_incomplete_timeline(self):
        with tempfile.TemporaryDirectory(prefix="phase8_schedule_") as tmp:
            source = Path(tmp)
            trace = source / "protection_trace.csv"
            trace.write_text(
                "time_s,active,clean_count\n1,0,0\n2,1,0\n",
                encoding="utf-8",
            )
            _, reason = _schedule_status(source)
            self.assertEqual(reason, "Original protection schedule is censored while active")
            trace.write_text(
                "time_s,active,clean_count\n1,0,0\n3,0,0\n",
                encoding="utf-8",
            )
            _, reason = _schedule_status(source)
            self.assertEqual(reason, "Original hold schedule is not a continuous 1-second trace")

    def test_fixed_replay_is_causal_prefix_ordered_and_deterministic(self):
        normal = [{"time_s": str(t), "vehicle_id": "ev", "gps_x_m": str(t), "gps_y_m": "0"} for t in (1, 2, 3)]
        delivered = [dict(row) for row in normal]
        labels = [{"time_s": str(t), "vehicle_id": "ev", "attack_active": 0} for t in (1, 2, 3)]
        continuity = [{"time_s": str(t), "vehicle_id": "ev"} for t in (1, 2, 3)]
        first = FixedObservationReplay(normal, delivered, labels, continuity, [])
        second = FixedObservationReplay(normal, delivered, labels, continuity, [])
        prefix_first, prefix_second = [], []
        for _ in range(2):
            row = normal[len(prefix_first)]
            prefix_first.append(first.deliver(row, {"time_s": float(row["time_s"])}))
            prefix_second.append(second.deliver(row, {"time_s": float(row["time_s"])}))
        self.assertEqual(prefix_first, prefix_second)
        with self.assertRaisesRegex(ValueError, "clock/vehicle"):
            FixedObservationReplay(normal, delivered, labels, continuity, []).deliver(
                {"time_s": "2", "vehicle_id": "ev"}, {"time_s": 2.}
            )

    def test_replay_validation_allows_regenerated_normal_coordinates(self):
        replayed = [{"time_s": "1", "vehicle_id": "ev", "gps_x_m": "12", "gps_y_m": "3"}]
        generated_normal = [{"time_s": "1", "vehicle_id": "ev", "gps_x_m": "40", "gps_y_m": "6"}]
        _validate_replay_rows(replayed, [dict(replayed[0])], replayed * 2, generated_normal)
        generated_normal[0]["time_s"] = "2"
        with self.assertRaisesRegex(ValueError, "clock/vehicle"):
            _validate_replay_rows(replayed, [dict(replayed[0])], replayed, generated_normal)

    def test_intervention_streams_match_through_shared_causal_prefix(self):
        baseline = [{"time_s": str(t), "prediction": str(t % 2)} for t in range(3)]
        early_arrival = [dict(row) for row in baseline[:2]]
        self.assertTrue(_same_causal_prefix([baseline, early_arrival]))
        altered = [dict(row) for row in early_arrival]
        altered[-1]["prediction"] = "different"
        self.assertFalse(_same_causal_prefix([baseline, altered]))
        self.assertFalse(_same_causal_prefix([[], []]))

    def test_battery_energy_is_recomputed_without_terminal_fill(self):
        with tempfile.TemporaryDirectory(prefix="phase8_energy_") as tmp:
            path = Path(tmp) / "battery.xml"
            path.write_text(
                '<battery-export><timestep time="1"><vehicle id="ev" energyConsumed="2" '
                'actualBatteryCapacity="24998" speed="1" acceleration="0"/></timestep>'
                '<timestep time="2"><vehicle id="ev" energyConsumed="-0.5" '
                'actualBatteryCapacity="24998.5" speed="0" acceleration="0"/></timestep></battery-export>',
                encoding="utf-8",
            )
            result = energy_records(path, "ev", [1., 2.], 25000.)
            self.assertEqual(result["net_wh"], 1.5)
            self.assertEqual(result["consumed_wh"], 2.)
            self.assertEqual(result["regenerated_wh"], 0.5)
            self.assertEqual(result["battery_last_s"], 2.)

    def test_reproduction_comparison_and_preservation_hashes(self):
        with tempfile.TemporaryDirectory(prefix="phase8_preserve_") as tmp:
            root = Path(tmp)
            prior = root / "phase6.txt"
            prior.write_text("unchanged", encoding="utf-8")
            baseline = {prior.name: __import__("hashlib").sha256(prior.read_bytes()).hexdigest()}
            output = root / "phase8"
            output.mkdir()
            check = verify_snapshot(root, baseline, output)
            self.assertTrue(check["unchanged"])
            prior.write_text("changed", encoding="utf-8")
            self.assertFalse(verify_snapshot(root, baseline, output)["unchanged"])
        with tempfile.TemporaryDirectory(prefix="phase8_repeat_") as tmp:
            root = Path(tmp)
            left, right = root / "left", root / "right"
            left.mkdir(); right.mkdir()
            for name in (
                "gps_normal.csv", "gps_delivered.csv", "controller_inputs.csv",
                "attack_labels.csv", "continuity.csv", "map_validity.csv", "truth.csv",
                "executed_edge_transitions.csv", "controller_trace.csv", "protection_trace.csv",
                "candidate_costs.csv", "traffic_feed.csv", "actions.json",
                "route_commitments.json", "detector_states_M5.csv", "detector_states_M8.csv",
                "summary.json",
            ):
                (left / name).write_text("a,b\n1,2\n", encoding="utf-8")
                (right / name).write_text("a,b\n1,2\n", encoding="utf-8")
            self.assertEqual(_comparable(left, right), [])
            (right / "gps_normal.csv").write_text("a,b\n1,3\n", encoding="utf-8")
            self.assertEqual(_comparable(left, right), ["gps_normal.csv"])

    @unittest.skipUnless(os.environ.get("M10_PHASE8_RESULTS"), "Set completed Phase 8 output")
    def test_measured_ablation_matrix_and_isolation(self):
        out = Path(os.environ["M10_PHASE8_RESULTS"])
        summary = json.loads((out / "audit_summary.json").read_text(encoding="utf-8"))
        with (out / "case_results.csv").open(encoding="utf-8-sig", newline="") as stream:
            results = list(csv.DictReader(stream))
        with (out / "paired_effects.csv").open(encoding="utf-8-sig", newline="") as stream:
            effects = list(csv.DictReader(stream))
        self.assertEqual(summary["cases"], 4)
        expected_arms = 4 * summary["cases"] + summary["scheduled_hold_controls_included"]
        expected_effects = 2 * summary["cases"] + summary["scheduled_hold_controls_included"]
        self.assertEqual(summary["case_arm_results"], expected_arms)
        self.assertEqual(summary["simulation_count"], expected_arms + 1)
        self.assertEqual(len(results), expected_arms)
        self.assertEqual(len(effects), expected_effects)
        self.assertTrue(summary["all_arrived"])
        self.assertTrue(summary["all_battery_gaps_one_second"])
        self.assertEqual(summary["thresholds_or_parameters_tuned"], False)
        self.assertTrue(json.loads((out / "preservation_check.json").read_text())["unchanged"])


if __name__ == "__main__":
    unittest.main()
