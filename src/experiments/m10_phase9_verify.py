"""Recalculate the canonical M10 Phase 1-8 results without running SUMO."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import statistics
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
RUN_ID = "m10_phase9_consolidated_20261116_001"
OUT = ROOT / "reports" / "m10" / "phase9" / RUN_ID
P1 = ROOT / "reports" / "m10" / "m10_phase1_20261114_002"
P2 = ROOT / "reports" / "m10" / "phase2" / "m10_phase2_smoke_20261114_002"
P3 = ROOT / "reports" / "m10" / "phase3" / "m10_phase3_validation_20261115_001"
P4 = ROOT / "reports" / "m10" / "phase4" / "m10_phase4_frozen_20261115_001"
P5 = ROOT / "reports" / "m10" / "phase5" / "m10_phase5_normal_20261115_001"
P6 = ROOT / "reports" / "m10" / "phase6" / "m10_phase6_bounded_20261116_001_final"
P6_SMOKE = ROOT / "reports" / "m10" / "phase6" / "m10_phase6_completion_20261116_002_smoke"
P7 = ROOT / "reports" / "m10" / "phase7" / "m10_phase7_audit_20261116_001"
P8 = ROOT / "reports" / "m10" / "phase8" / "m10_phase8_detector_ablation_20261116_004"
PHASE_DOCS = [
    "docs/M10_PHASE1_MULTIROAD.md", "docs/M10_PHASE1_VALIDATION.md",
    "docs/M10_PHASE2_TRAFFIC.md", "docs/M10_PHASE2_VALIDATION.md",
    "docs/M10_PHASE3_OBSERVATIONS.md", "docs/M10_PHASE4_METHODS.md",
    "docs/M10_PHASE5_METHODS.md", "docs/M10_PHASE6_METHODS.md",
    "docs/M10_PHASE7_SCIENTIFIC_AUDIT.md",
]
MASTER_FILES = [
    "docs/SOUTHERN_UNIVERSITY_MASTERS_REPORT.docx",
    "docs/SOUTHERN_UNIVERSITY_MASTERS_REPORT.pdf",
]
ENERGY_TOL = 1e-5


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        require(reader.fieldnames is not None, f"CSV missing header: {path}")
        require(len(reader.fieldnames) == len(set(reader.fieldnames)), f"Duplicate CSV header: {path}")
        result = list(reader)
    require(all(None not in row and None not in row.values() for row in result),
            f"Malformed CSV row: {path}")
    return result


def read_json(path: Path):
    with path.open(encoding="utf-8-sig") as stream:
        return json.load(stream)


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def n(row: dict, key: str) -> float:
    value = float(row[key])
    require(math.isfinite(value), f"Nonfinite {key}: {row}")
    return value


def truth(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("true", "1", "yes")


def mean(rows: list[dict], key: str) -> float:
    return statistics.fmean(n(row, key) for row in rows)


def verify_phase1() -> dict:
    routes = read_csv(P1 / "route_metrics.csv")
    inventory = read_json(P1 / "route_inventory.json")
    validation = read_json(P1 / "network_validation.json")
    require(len(routes) == 10 and validation["validated_routes"] == 10, "Phase 1 route count mismatch")
    require(len({row["route_id"] for row in routes}) == 10, "Phase 1 route IDs are not unique")
    require(all(truth(row["arrived"]) and int(row["teleports"]) == 0
                and truth(row["executed_sequence_matches"]) for row in routes),
            "Phase 1 has a failed or illegal trip")
    for row in routes:
        require(math.isclose(n(row, "net_wh"), n(row, "consumed_wh") - n(row, "regenerated_wh"),
                             abs_tol=ENERGY_TOL), f"Phase 1 signed energy mismatch: {row['route_id']}")
    require(len(inventory) == 10, "Phase 1 inventory route count mismatch")
    return {
        "routes": len(routes), "arrived": sum(truth(r["arrived"]) for r in routes),
        "legal_executions": sum(truth(r["executed_sequence_matches"]) for r in routes),
        "seed": 10001, "distance_m_min": min(n(r, "route_distance_m") for r in routes),
        "distance_m_max": max(n(r, "route_distance_m") for r in routes),
        "net_wh_min": min(n(r, "net_wh") for r in routes),
        "net_wh_max": max(n(r, "net_wh") for r in routes),
        "route_table": [{k: r[k] for k in ("route_id", "category", "grid_edge_count",
                                            "route_distance_m", "travel_time_s", "consumed_wh",
                                            "regenerated_wh", "net_wh")} for r in routes],
        "battery_endpoint_note": "Phase 1 summary records a global battery-output endpoint; Phase 2 identified that it does not prove a final EV sample.",
    }


def verify_phase2() -> dict:
    rows = read_csv(P2 / "route_metrics.csv")
    comparisons = read_csv(P2 / "comparison_summary.csv")
    require(len(rows) == 30 and len(comparisons) == 30, "Phase 2 expected 30 trips and comparisons")
    require(all(truth(r["arrived"]) and truth(r["executed_sequence_matches"])
                and int(r["teleports"]) == 0 for r in rows), "Phase 2 trip validation failed")
    require(all(int(r["background_scheduled"]) == int(r["background_admitted"]) ==
                int(r["background_arrived"]) for r in rows), "Phase 2 traffic did not drain")
    profiles = []
    for profile in ("no_traffic", "light", "heavy"):
        group = [r for r in rows if r["traffic_profile"] == profile]
        require(len(group) == 10, f"Phase 2 profile denominator mismatch: {profile}")
        hashes = {r["schedule_sha256"] for r in group}
        require(len(hashes) == 1, f"Phase 2 schedule differs among routes: {profile}")
        profiles.append({
            "profile": profile, "trips": len(group), "arrived": sum(truth(r["arrived"]) for r in group),
            "traffic_seed": int(group[0]["traffic_seed"]),
            "scheduled_per_trip": int(group[0]["background_scheduled"]),
            "mean_travel_time_s": mean(group, "travel_time_s"),
            "mean_net_wh": mean(group, "net_wh"),
            "mean_ev_wait_s": mean(group, "ev_waiting_time_s"),
            "battery_gap_s": sorted({n(r, "battery_terminal_gap_s") for r in group}),
        })
    by_route = {r["route_id"]: r for r in rows if r["traffic_profile"] == "no_traffic"}
    deltas = []
    for profile in ("light", "heavy"):
        group = [r for r in rows if r["traffic_profile"] == profile]
        for row in group:
            baseline = by_route[row["route_id"]]
            deltas.append({
                "profile": profile, "route_id": row["route_id"],
                "delta_travel_time_s": n(row, "travel_time_s") - n(baseline, "travel_time_s"),
                "delta_net_wh": n(row, "net_wh") - n(baseline, "net_wh"),
            })
    comparison_lookup = {(r["route_id"], r["traffic_profile"]): r for r in comparisons}
    require(len(comparison_lookup) == 30, "Phase 2 saved comparison keys are not unique")
    for row in rows:
        saved = comparison_lookup[(row["route_id"], row["traffic_profile"])]
        baseline = by_route[row["route_id"]]
        require(math.isclose(n(saved, "net_wh"), n(row, "net_wh"), abs_tol=ENERGY_TOL)
                and math.isclose(n(saved, "travel_time_s"), n(row, "travel_time_s"), abs_tol=1e-9),
                f"Phase 2 comparison source row mismatch: {row['route_id']} {row['traffic_profile']}")
        require(math.isclose(n(saved, "net_energy_delta_vs_no_traffic_wh"),
                             n(row, "net_wh") - n(baseline, "net_wh"), abs_tol=ENERGY_TOL)
                and math.isclose(n(saved, "travel_time_delta_vs_no_traffic_s"),
                                 n(row, "travel_time_s") - n(baseline, "travel_time_s"), abs_tol=1e-9),
                f"Phase 2 saved paired delta mismatch: {row['route_id']} {row['traffic_profile']}")
    require(all(abs(x["delta_travel_time_s"]) < 1e-9 and abs(x["delta_net_wh"]) < 1e-8
                for x in deltas if x["profile"] == "light"),
            "Phase 2 light/no-traffic results no longer match")
    return {"trips": len(rows), "profiles": profiles, "paired_route_deltas": deltas,
            "seeds": {"simulation": 10001, "traffic": [10200, 10201, 10202]}}


def verify_phase3() -> dict:
    observations = read_csv(P3 / "observation_summary.csv")
    physical = read_csv(P3 / "physical_outcomes.csv")
    require(len(observations) == 150 and len(physical) == 30, "Phase 3 case denominator mismatch")
    expected = {"normal": 0, "offset": 60, "jump": 5, "drift": 60, "map_valid": 60}
    conditions = []
    for condition, duration in expected.items():
        group = [r for r in observations if r["condition"] == condition]
        require(len(group) == 30, f"Phase 3 case count mismatch: {condition}")
        require(all(int(r["affected_samples"]) == duration for r in group),
                f"Phase 3 active-sample count mismatch: {condition}")
        conditions.append({
            "condition": condition, "observation_cases": len(group),
            "case_samples": sum(int(r["samples"]) for r in group),
            "affected_samples": sum(int(r["affected_samples"]) for r in group),
            "boundary_transitions": sum(int(r["boundary_transitions"]) for r in group),
            "map_failures": sum(int(r["map_failures"]) for r in group),
        })
    by_physical = {}
    for row in observations:
        key = (row["traffic_profile"], row["route_id"])
        by_physical.setdefault(key, set()).add((row["truth_sha256"], row["physical_metrics_sha256"]))
    require(len(by_physical) == 30 and all(len(values) == 1 for values in by_physical.values()),
            "Phase 3 conditions do not share identical physical truth and metrics")
    return {"physical_trips": len(physical), "observation_cases": len(observations),
            "conditions": conditions, "coordinate_units": "SUMO local X/Y meters",
            "gps_noise_std_m_per_axis": 3.0, "terminal_battery_gap_s": 1.0,
            "common_truth_groups": len(by_physical)}


def verify_phase4() -> dict:
    summaries = read_csv(P4 / "condition_summary.csv")
    computed: dict[tuple[str, str], dict] = {}
    predictions_seen = 0
    for prediction_file in sorted((P4 / "cases").rglob("predictions.csv")):
        detector = prediction_file.parent.name
        if detector not in ("M5", "M8"):
            continue
        condition_dir = prediction_file.parent.parent
        labels = read_csv(condition_dir / "evaluation_labels.csv")
        predictions = read_csv(prediction_file)
        require(len(predictions) == len(labels), f"Phase 4 prediction/label row mismatch: {prediction_file}")
        predictions_seen += len(predictions)
        keys_l = [(float(r["time_s"]), r["vehicle_id"]) for r in labels]
        keys_p = [(float(r["time_s"]), r["vehicle_id"]) for r in predictions]
        require(keys_l == keys_p, f"Phase 4 keyed alignment mismatch: {prediction_file}")
        condition = labels[0]["condition"]
        counts = computed.setdefault((detector, condition),
                                     {"cases": 0, "tp": 0, "fp": 0, "tn": 0, "fn": 0,
                                      "eligible_samples": 0, "eligible_attack": 0,
                                      "eligible_normal": 0, "event_count": 0,
                                      "detected_events": 0, "delays": []})
        counts["cases"] += 1
        active_event_alert_times = []
        onset = n(labels[0], "onset_s") if condition != "normal" else None
        offset = n(labels[0], "offset_exclusive_s") if condition != "normal" else None
        for pred, label in zip(predictions, labels):
            eligible = pred["predicted_attack"] != ""
            if not eligible:
                continue
            y = int(label["attack_active"])
            yhat = int(pred["predicted_attack"])
            counts["eligible_samples"] += 1
            counts["eligible_attack" if y else "eligible_normal"] += 1
            if y and yhat:
                counts["tp"] += 1
            elif y:
                counts["fn"] += 1
            elif yhat:
                counts["fp"] += 1
            else:
                counts["tn"] += 1
            if condition != "normal" and onset <= float(label["time_s"]) < offset and yhat:
                active_event_alert_times.append(float(label["time_s"]))
        if condition != "normal":
            counts["event_count"] += 1
            if active_event_alert_times:
                counts["detected_events"] += 1
                counts["delays"].append(min(active_event_alert_times) - onset)
    require(len(computed) == 10 and predictions_seen == 107470,
            "Phase 4 raw prediction denominator mismatch")
    summary_lookup = {(r["detector"], r["condition"]): r for r in summaries}
    require(set(summary_lookup) == set(computed), "Phase 4 condition summary keys differ")
    result = []
    for key, counts in sorted(computed.items()):
        saved = summary_lookup[key]
        for field in ("cases", "tp", "fp", "tn", "fn", "eligible_samples",
                      "eligible_attack", "eligible_normal", "event_count", "detected_events"):
            require(int(saved[field]) == counts[field], f"Phase 4 aggregate mismatch {key} {field}")
        fpr = counts["fp"] / (counts["fp"] + counts["tn"]) if counts["fp"] + counts["tn"] else None
        recall = counts["tp"] / (counts["tp"] + counts["fn"]) if counts["tp"] + counts["fn"] else None
        delay = statistics.fmean(counts["delays"]) if counts["delays"] else None
        result.append({
            "detector": key[0], "condition": key[1], **{k: counts[k] for k in
             ("cases", "tp", "fp", "tn", "fn", "eligible_samples", "event_count", "detected_events")},
            "fpr": fpr, "sample_recall": recall, "event_rate": (
                counts["detected_events"] / counts["event_count"] if counts["event_count"] else None),
            "mean_detected_event_delay_s": delay,
        })
    return {"detector_case_evaluations": len(computed) * 30,
            "prediction_rows": predictions_seen, "condition_results": result,
            "frozen_settings_source": "config/m8_stage2b.yaml via M10 Phase 4 threshold provenance"}


def verify_phase5() -> dict:
    comparisons = read_csv(P5 / "matched_policy_comparisons.csv")
    trips = read_json(P5 / "trip_results.json")
    require(len(comparisons) == 9, "Phase 5 matched comparison count mismatch")
    require(len(trips) == 59, "Phase 5 saved trip-result count mismatch")
    require(all(truth(r["arrived"]) and truth(r["execution_matches"]) and
                int(r["teleports"]) == 0 for r in trips), "Phase 5 trip execution failure")
    split_counts = {split: sum(r["split"] == split for r in trips)
                    for split in ("training", "validation", "test")}
    require(split_counts == {"training": 30, "validation": 6, "test": 12},
            "Phase 5 formal split counts differ")
    for row in comparisons:
        require(math.isclose(n(row, "delta_net_wh"),
                             n(row, "energy_net_wh") - n(row, "shortest_net_wh"),
                             abs_tol=ENERGY_TOL), "Phase 5 published paired energy delta mismatch")
    val = [r for r in comparisons if r["split"] == "validation"]
    test = [r for r in comparisons if r["split"] == "test"]
    require(len(val) == 3 and len(test) == 6, "Phase 5 split denominators differ")
    actuator = read_json(P5 / "actuator_validation.json")
    require(actuator["accepted"] == actuator["legal_probes"] == 10
            and actuator["negative_probe_rejections"] == 1
            and actuator["all_executions_match"], "Phase 5 live actuator validation mismatch")
    return {
        "saved_trip_result_rows": len(trips),
        "formal_training_validation_test_trips": sum(split_counts.values()),
        "training": 30, "validation": 6, "test": 12,
        "additional_live_probes_repeats": 14, "total_complete_simulations": 62,
        "validation_pairs": len(val), "test_pairs": len(test),
        "validation_deltas": [{"profile": r["profile"], "delta_net_wh": n(r, "delta_net_wh"),
                               "delta_distance_m": n(r, "delta_distance_m"),
                               "delta_time_s": n(r, "delta_time_s")} for r in val],
        "test_deltas": [{"seed": int(r["simulation_seed"]), "profile": r["profile"],
                         "delta_net_wh": n(r, "delta_net_wh")} for r in test],
        "test_lower_energy_pairs": sum(n(r, "delta_net_wh") < -1e-8 for r in test),
        "test_higher_energy_pairs": sum(n(r, "delta_net_wh") > 1e-8 for r in test),
        "test_neutral_pairs": sum(abs(n(r, "delta_net_wh")) <= 1e-8 for r in test),
        "legal_route_actuator_probes": int(actuator["accepted"]),
        "rejected_invalid_route_probes": int(actuator["negative_probe_rejections"]),
    }


def verify_phase6_7() -> dict:
    trip_results = read_json(P6 / "trip_results.json")
    final = [r for r in trip_results if r["stage"] == "final"]
    require(len(final) == 120, "Phase 6 final simulation count mismatch")
    require(all(truth(r["arrived"]) and truth(r["valid_completed_trip"]) and
                truth(r["execution_matches"]) for r in final), "Phase 6 final trip incomplete/illegal")
    by_case = {(int(r["seed"]), r["profile"], r["condition"], r["family"]): r for r in final}
    attack_keys = sorted({(int(r["seed"]), r["profile"], r["condition"]) for r in final
                          if r["condition"] != "normal" and r["family"] == "unprotected_energy"})
    require(len(attack_keys) == 24, "Phase 6 unprotected pair denominator mismatch")
    changed = harmful = 0
    pair_rows = []
    for seed, profile, condition in attack_keys:
        attack = by_case[(seed, profile, condition, "unprotected_energy")]
        normal = by_case[(seed, profile, "normal", "unprotected_energy")]
        route_diff = attack["executed_edges"] != normal["executed_edges"]
        delta = n(attack, "net_wh") - n(normal, "net_wh")
        harmful_flag = route_diff and delta > 1e-8
        changed += route_diff
        harmful += harmful_flag
        pair_rows.append({"seed": seed, "profile": profile, "condition": condition,
                          "route_changed": route_diff, "delta_net_wh_attack_minus_normal": delta,
                          "harmful_route_energy_change": harmful_flag})
    mitigation = read_csv(P6 / "mitigation_outcomes.csv")
    require(len(mitigation) == 48, "Phase 6 protected comparison denominator mismatch")
    successful = [r for r in mitigation if r["stage"] == "final"
                  and truth(r["successful_mitigation_conservative"])]
    require(len(successful) == 4, "Phase 6 strict composite matches mismatch")
    costs = read_csv(P6 / "normal_false_alarm_costs.csv")
    require(len(costs) == 12, "Phase 6 final normal comparison denominator mismatch")
    nonzero_costs = [r for r in costs if abs(n(r, "cost_net_wh")) > 1e-8]
    normal_activations = sum(int(r["false_alarm_protection_activations"]) for r in costs)
    normal_route_changes = sum(truth(r["executed_route_difference"]) for r in costs)
    require(normal_activations == 79 and normal_route_changes == 0
            and not nonzero_costs, "Phase 6 final normal false-alarm totals mismatch")
    audit = read_json(P7 / "audit_summary.json")
    matches = read_csv(P7 / "mitigation_matches.csv")
    specificity = read_csv(P7 / "detector_specificity_audit.csv")
    require(len(matches) == 4 and len(specificity) == 4, "Phase 7 match/audit row mismatch")
    require(audit["final_executed_changes"] == changed and audit["final_harmful_changes"] == harmful,
            "Phase 7 raw audit disagrees with Phase 9 recomputation")
    require(audit["final_strict_matches"] == len(successful), "Phase 7 mitigation count mismatch")
    smoke_costs = read_csv(P6_SMOKE / "normal_false_alarm_costs.csv")
    smoke_nonzero = [r for r in smoke_costs if abs(n(r, "cost_net_wh")) > 1e-8]
    require(len(smoke_costs) == 6 and len(smoke_nonzero) == 2
            and all(math.isclose(n(r, "cost_net_wh"), 73.8569689488, abs_tol=ENERGY_TOL)
                    for r in smoke_nonzero), "Phase 6 smoke normal-cost controls mismatch")
    return {
        "phase6_final_simulations": len(final), "phase6_final_attack_pairs": len(attack_keys),
        "phase6_route_changes": changed, "phase6_harmful_route_changes": harmful,
        "phase6_protected_comparisons": len(mitigation), "phase6_strict_matches": len(successful),
        "phase6_pairs": pair_rows, "phase6_final_normal_controls": len(costs),
        "phase6_final_false_alarm_protection_activations": normal_activations,
        "phase6_final_normal_route_changes": normal_route_changes,
        "phase6_final_normal_nonzero_energy_costs": len(nonzero_costs),
        "phase6_smoke_normal_controls": len(smoke_costs),
        "phase6_smoke_nonzero_normal_energy_costs": [
            {"profile": r["profile"], "condition": r["condition"], "family": r["family"],
             "cost_net_wh": n(r, "cost_net_wh")} for r in smoke_nonzero],
        "phase7_audited_original_trips": audit["audited_matrix_trips"],
        "phase7_independent_repeats": audit["independent_repeated_trips"],
        "phase7_raw_battery_samples": audit["raw_battery_samples"],
        "phase7_attack_only_alert_samples": [
            {"case_id": r["protected_case_id"],
             "samples": int(r["attack_only_alert_samples_in_interval_before_commit"]),
             "normal_active_at_commit": truth(r["normal_protection_active_at_commit"]),
             "attack_active_at_commit": truth(r["attack_protection_active_at_commit"]),
             "specificity_supported": truth(r["attack_specific_recognition_supported"]),
             "interpretation": r["interpretation"]} for r in specificity],
        "phase7_crosscheck": {
            "final_executed_changes": audit["final_executed_changes"],
            "final_harmful_changes": audit["final_harmful_changes"],
            "final_strict_matches": audit["final_strict_matches"],
            "full_trip_energy_sign_unconditionally_certified":
                audit["full_trip_energy_sign_unconditionally_certified"],
        },
    }


def battery_net(path: Path, vehicle: str) -> tuple[float, int, float]:
    samples = []
    for timestep in ET.parse(path).getroot():
        time_s = float(timestep.attrib["time"])
        for item in timestep:
            if item.attrib.get("id") == vehicle:
                samples.append((time_s, float(item.attrib["energyConsumed"])))
    require(bool(samples), f"No battery samples for {vehicle}: {path}")
    return math.fsum(value for _, value in samples), len(samples), samples[-1][0]


def verify_phase8() -> dict:
    summary = read_json(P8 / "audit_summary.json")
    cases = read_csv(P8 / "case_results.csv")
    effects = read_csv(P8 / "paired_effects.csv")
    require(len(cases) == 18 and len(effects) == 10, "Phase 8 matrix dimensions mismatch")
    require(summary["simulation_count"] == 19 and summary["all_arrived"]
            and summary["all_battery_gaps_one_second"], "Phase 8 matrix acceptance mismatch")
    run_root = P8 / "runs"
    case_lookup = {(r["case_id"], r["arm"]): r for r in cases}
    for case_id in sorted({r["case_id"] for r in cases}):
        enabled = run_root / case_id / "attack_detector_enabled"
        disabled = run_root / case_id / "attack_detector_disabled"
        in_a, in_b = read_csv(enabled / "controller_inputs.csv"), read_csv(disabled / "controller_inputs.csv")
        det_a = read_csv(enabled / f"detector_states_{case_lookup[(case_id, 'attack_detector_enabled')]['detector']}.csv")
        det_b = read_csv(disabled / f"detector_states_{case_lookup[(case_id, 'attack_detector_disabled')]['detector']}.csv")
        common = min(len(in_a), len(in_b))
        require(common > 0 and in_a[:common] == in_b[:common],
                f"Phase 8 attack observations differ over shared prefix: {case_id}")
        require(det_a[:common] == det_b[:common],
                f"Phase 8 detector predictions differ over shared prefix: {case_id}")
        states = read_csv(disabled / "protection_trace.csv")
        require(all(r["active"] == "0" and r["activation"] == "0" and r["resume"] == "0"
                    for r in states), f"Phase 8 disabled protection activated: {case_id}")
    for row in cases:
        directory = run_root / row["case_id"] / row["arm"]
        truth_rows = read_csv(directory / "truth.csv")
        vehicle = truth_rows[0]["vehicle_id"]
        net, samples, last_time = battery_net(directory / "battery.xml", vehicle)
        require(samples == int(row["battery_samples"]), f"Phase 8 battery sample mismatch: {row['case_id']} {row['arm']}")
        require(math.isclose(net, n(row, "net_wh"), abs_tol=ENERGY_TOL),
                f"Phase 8 independent battery sum mismatch: {row['case_id']} {row['arm']}")
        require(math.isclose(n(row, "arrival_s") - last_time, 1., abs_tol=1e-9),
                f"Phase 8 terminal gap mismatch: {row['case_id']} {row['arm']}")
    computed_effects = []
    for effect in effects:
        left = case_lookup[(effect["case_id"], effect["left_arm"])]
        right = case_lookup[(effect["case_id"], effect["right_arm"])]
        delta = n(left, "net_wh") - n(right, "net_wh")
        require(math.isclose(delta, n(effect, "delta_left_minus_right_net_wh"), abs_tol=ENERGY_TOL),
                f"Phase 8 paired energy delta mismatch: {effect['case_id']} {effect['comparison']}")
        route_diff = left["executed_route"] != right["executed_route"]
        require(route_diff == truth(effect["executed_route_difference"]),
                f"Phase 8 paired route outcome mismatch: {effect['case_id']} {effect['comparison']}")
        computed_effects.append({"case_id": effect["case_id"], "comparison": effect["comparison"],
                                 "route_changed": route_diff, "delta_net_wh": delta,
                                 "arrival_left_s": n(left, "arrival_s"), "arrival_right_s": n(right, "arrival_s")})
    schedule_effects = [r for r in computed_effects if r["comparison"] == "attack_enabled_vs_schedule"]
    require(len(schedule_effects) == summary["scheduled_hold_controls_included"] == 2,
            "Phase 8 scheduled-hold comparison count mismatch")
    require(all(not r["route_changed"] and abs(r["delta_net_wh"]) <= ENERGY_TOL
                for r in schedule_effects), "Phase 8 schedule controls do not reproduce the enabled outcome")
    return {
        "simulations": summary["simulation_count"], "case_arm_results": len(cases),
        "paired_effects": computed_effects, "smoke": read_json(P8 / "smoke_check.json"),
        "fixed_observation": True, "terminal_gap_s": 1.0,
        "normal_gps_false_alarm_cost_wh": [
            {"case_id": r["case_id"], "delta_net_wh": n(r, "delta_left_minus_right_net_wh"),
             "route_changed": truth(r["executed_route_difference"])}
            for r in effects if r["comparison"] == "normal_enabled_vs_disabled_false_alarm_cost"],
        "scheduled_hold_count": summary["scheduled_hold_controls_included"],
    }


def verify_hash_lineage() -> dict:
    manifest = read_json(P8 / "phase6_input_hashes.json")
    mismatches = []
    for relative, expected in manifest.items():
        path = ROOT / Path(relative)
        if not path.is_file() or sha256(path) != expected:
            mismatches.append(relative)
    require(not mismatches, f"Phase 8 recorded Phase 6 source hashes differ: {mismatches[:5]}")
    p8_source_manifest = read_json(P8 / "phase6_source_hashes.json")
    source_mismatches = []
    for relative, expected in p8_source_manifest.items():
        path = ROOT / Path(relative)
        if not path.is_file() or sha256(path) != expected:
            source_mismatches.append(relative)
    require(not source_mismatches, f"Phase 8 recorded source-code hashes differ: {source_mismatches[:5]}")
    return {"phase6_input_hashes_checked": len(manifest),
            "phase6_source_hashes_checked": len(p8_source_manifest),
            "mismatches": []}


ALLOWED_NEW_FILES = {
    "docs/M10_PHASE9_CONSOLIDATED_RESULTS.md",
    "docs/M10_PHASE9_THESIS_READINESS.md",
    "docs/M10_PHASE9_CLAIM_EVIDENCE_MATRIX.md",
    "src/experiments/m10_phase9_verify.py",
    "tests/test_m10_phase9.py",
}
PRESERVATION_MANIFEST = OUT / "pre_phase9_hashes.json"
MASTER_REPORTS = (
    "docs/SOUTHERN_UNIVERSITY_MASTERS_REPORT.docx",
    "docs/SOUTHERN_UNIVERSITY_MASTERS_REPORT.pdf",
    "docs/SOUTHERN_UNIVERSITY_MASTERS_REPORT_DRAFT.md",
    "docs/SOUTHERN_UNIVERSITY_MASTERS_REPORT_TEMPLATE_CORRECTED.docx",
    "docs/SOUTHERN_UNIVERSITY_MASTERS_REPORT_TEMPLATE_CORRECTED.pdf",
)

def is_temporary_cache(relative: str) -> bool:
    parts = Path(relative).parts
    return (
        "__pycache__" in parts
        or ".pytest_cache" in parts
        or relative.endswith(".pyc")
    )
def verify_preservation() -> dict:
    baseline = read_json(PRESERVATION_MANIFEST)
    original = {
    Path(relative).as_posix(): expected
    for relative, expected in baseline["sha256"].items()
    if not is_temporary_cache(relative)
}
    changed = []
    missing = []
    for relative, expected in original.items():
        path = ROOT / Path(relative)
        if not path.is_file():
            missing.append(relative)
        elif sha256(path) != expected:
            changed.append(relative)
        current = set()
    phase9_root = ROOT / "reports" / "m10" / "phase9"

    for path in ROOT.rglob("*"):
        if not path.is_file() or ".git" in path.parts or phase9_root in path.parents:
            continue

        relative = path.relative_to(ROOT).as_posix()

        if is_temporary_cache(relative):
            continue

        current.add(relative)
    added = current - set(original)
    unexpected_added = added - ALLOWED_NEW_FILES
    missing_allowed = ALLOWED_NEW_FILES - current
    require(not missing and not changed, f"Pre-Phase 9 files changed or missing: {changed[:5]} {missing[:5]}")
    require(not unexpected_added, f"Unexpected new project files: {sorted(unexpected_added)}")
    require(not missing_allowed, f"Expected Phase 9 files missing: {sorted(missing_allowed)}")
    report_hashes = {}
    for relative in MASTER_REPORTS:
            path = ROOT / Path(relative)
            require(path.is_file() and relative in original, f"Master's report artifact not in baseline: {relative}")
            require(sha256(path) == original[relative], f"Master's report artifact changed: {relative}")
            report_hashes[relative] = original[relative]
    return {
            "baseline_file_count": baseline["file_count"],
            "baseline_sha256_entries": len(original),
            "changed_existing_files": changed,
            "missing_existing_files": missing,
            "unexpected_added_files": sorted(unexpected_added),
            "allowed_phase9_files": sorted(added),
            "master_report_hashes": report_hashes,
            "unchanged": True,
        }


def verify_all(run_id: str = RUN_ID) -> dict:
    return {
        "run_id": run_id,
        "no_simulation_or_installation": True,
        "phase1": verify_phase1(),
        "phase2": verify_phase2(),
        "phase3": verify_phase3(),
        "phase4": verify_phase4(),
        "phase5": verify_phase5(),
        "phase6_7": verify_phase6_7(),
        "phase8": verify_phase8(),
        "provenance": verify_hash_lineage(),
        "preservation": verify_preservation(),
    }


def write_json_exclusive(path: Path, value) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, allow_nan=False)


def write_csv_exclusive(path: Path, rows: list[dict]) -> None:
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def svg_lineage(path: Path) -> None:
    labels = [
        ("P1", "10 legal routes"), ("P2", "traffic profiles"),
        ("P3", "GPS observations"), ("P4", "GPS-only M5/M8"),
        ("P5", "normal-GPS routing"), ("P6", "live protection"),
        ("P7", "independent audit"), ("P8", "response ablation"),
    ]
    x0, width, box_w, y = 55, 190, 145, 95
    blocks = []
    for i, (phase, subtitle) in enumerate(labels):
        x = x0 + i * width
        blocks.append(
            f'<rect x="{x}" y="{y}" width="{box_w}" height="68" rx="8" fill="#e8f1f5" stroke="#154c66"/>'
            f'<text x="{x+box_w/2}" y="{y+27}" text-anchor="middle" class="phase">{phase}</text>'
            f'<text x="{x+box_w/2}" y="{y+49}" text-anchor="middle" class="small">{subtitle}</text>'
        )
        if i:
            blocks.append(f'<path d="M{x-42} {y+34} H{x-5}" stroke="#47616b" stroke-width="2" marker-end="url(#arrow)"/>')
    text = f'''<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="250" viewBox="0 0 1600 250">
<title>M10 evidence lineage</title><desc>Data lineage across M10 phases 1 through 8. Sources: phase-specific configs, reports and raw outputs under reports/m10.</desc>
<defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="6" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="#47616b"/></marker></defs>
<style>text{{font-family:Arial,sans-serif;fill:#172b35}}.phase{{font-size:20px;font-weight:bold}}.small{{font-size:14px}}</style>
<text x="55" y="45" class="phase">M10 scientific evidence lineage (simulation-only)</text>{''.join(blocks)}
<text x="55" y="205" class="small">P3-P4 are offline observation/detector evaluations; P5-P8 add distinct routing/response interventions.</text></svg>'''
    with path.open("x", encoding="utf-8") as stream:
        stream.write(text)


def svg_bars(path: Path, title: str, description: str, labels: list[str], values: list[float],
             unit: str, color: str, zero_line: bool = False) -> None:
    width, height, left, right, top, bottom = 920, 430, 90, 40, 70, 95
    plot_h, plot_w = height - top - bottom, width - left - right
    low = min([0.0] + values) if zero_line else 0.0
    high = max([0.0] + values)
    if math.isclose(high, low):
        high = low + 1
    pad = (high - low) * 0.12
    low, high = low - pad, high + pad
    y = lambda v: top + (high - v) / (high - low) * plot_h
    base = y(0)
    bar_w = min(90, plot_w / max(1, len(values)) * 0.55)
    pieces = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        f'<title>{title}</title><desc>{description}</desc>',
        '<style>text{font-family:Arial,sans-serif;fill:#172b35}.title{font-size:21px;font-weight:bold}.axis{font-size:13px}.value{font-size:12px}</style>',
        f'<text x="{left}" y="35" class="title">{title}</text>',
        f'<line x1="{left}" y1="{base:.1f}" x2="{width-right}" y2="{base:.1f}" stroke="#455a64"/>',
        f'<line x1="{left}" y1="{top}" x2="{left}" y2="{height-bottom}" stroke="#455a64"/>',
        f'<text x="20" y="{top+plot_h/2}" class="axis" transform="rotate(-90 20 {top+plot_h/2})">{unit}</text>',
    ]
    slot = plot_w / len(values)
    for i, (label, value) in enumerate(zip(labels, values)):
        x = left + slot * (i + 0.5)
        yy = y(value)
        rect_y, rect_h = min(base, yy), max(1, abs(base - yy))
        pieces.append(f'<rect x="{x-bar_w/2:.1f}" y="{rect_y:.1f}" width="{bar_w:.1f}" height="{rect_h:.1f}" fill="{color}"/>')
        pieces.append(f'<text x="{x:.1f}" y="{(yy-8 if value>=0 else yy+18):.1f}" text-anchor="middle" class="value">{value:.2f}</text>')
        pieces.append(f'<text x="{x:.1f}" y="{height-bottom+24}" text-anchor="middle" class="axis">{label}</text>')
    pieces.append(f'<text x="{left}" y="{height-18}" class="axis">Source: {description}</text></svg>')
    with path.open("x", encoding="utf-8") as stream:
        stream.write("".join(pieces))


def source_manifest_rows() -> list[dict]:
    directories = (P1, P2, P3, P4, P5, P6, P6_SMOKE, P7, P8)
    selected = set()
    for directory in directories:
        selected.update(p for p in directory.rglob("*") if p.is_file())
    for relative in (
        "config/m10_phase1.yaml", "config/m10_phase2.yaml", "config/m10_phase3.yaml",
        "config/m10_phase4.yaml", "config/m10_phase5.yaml", "config/m10_phase6.yaml",
        "config/m10_phase8.yaml", "config/m10_phase8_retry.yaml",
        "src/experiments/m10_phase1.py", "src/experiments/m10_phase2.py",
        "src/experiments/m10_phase3.py", "src/experiments/m10_phase4.py",
        "src/experiments/m10_phase5.py", "src/experiments/m10_phase6.py",
        "src/experiments/m10_phase7.py", "src/experiments/m10_phase7_attribution.py",
        "src/experiments/m10_phase7_raw.py", "src/experiments/m10_phase8.py",
        "tests/test_m10_phase1.py", "tests/test_m10_phase2.py", "tests/test_m10_phase3.py",
        "tests/test_m10_phase4.py", "tests/test_m10_phase5.py", "tests/test_m10_phase6.py",
        "tests/test_m10_phase7.py", "tests/test_m10_phase8.py",
        *PHASE_DOCS, "docs/M10_PHASE8_METHODS.md",
    ):
        path = ROOT / Path(relative)
        if path.is_file():
            selected.add(path)
    return [{"path": p.relative_to(ROOT).as_posix(), "sha256": sha256(p),
             "bytes": p.stat().st_size} for p in sorted(selected)]


def write_outputs(run_id: str = RUN_ID) -> Path:
    require(run_id and all(c.isalnum() or c in "_-" for c in run_id),
            "Run ID must contain only letters, digits, underscores, and hyphens")
    output = ROOT / "reports" / "m10" / "phase9" / run_id
    output.mkdir(parents=True, exist_ok=True)
    results = verify_all(run_id)
    write_json_exclusive(output / "independent_verification.json", results)
    write_csv_exclusive(output / "evidence_manifest.csv", source_manifest_rows())
    p1_rows = results["phase1"]["route_table"]
    write_csv_exclusive(output / "phase1_route_results.csv", p1_rows)
    write_csv_exclusive(output / "phase2_paired_route_deltas.csv", results["phase2"]["paired_route_deltas"])
    write_csv_exclusive(output / "phase3_condition_counts.csv", results["phase3"]["conditions"])
    write_csv_exclusive(output / "phase4_detector_results.csv", results["phase4"]["condition_results"])
    write_csv_exclusive(output / "phase5_pair_results.csv",
                        results["phase5"]["validation_deltas"] + results["phase5"]["test_deltas"])
    write_csv_exclusive(output / "phase6_attack_pair_results.csv", results["phase6_7"]["phase6_pairs"])
    write_csv_exclusive(output / "phase8_paired_effects.csv", results["phase8"]["paired_effects"])
    svg_lineage(output / "figure_evidence_lineage.svg")
    p8_attack = [r for r in results["phase8"]["paired_effects"]
                 if r["comparison"] == "attack_enabled_vs_disabled"]
    svg_bars(
        output / "figure_phase8_energy_delta.svg", "Phase 8: enabled minus disabled response",
        "Phase 8 paired_effects.csv; negative emitted-state net Wh favors enabled response. Fixed observations; one-second battery terminal gap.",
        ["jump M8", "drift M8", "map M5", "map M8"],
        [r["delta_net_wh"] for r in p8_attack], "Delta emitted net energy (Wh)",
        "#247a78", True,
    )
    fpr = [r for r in results["phase4"]["condition_results"] if r["condition"] == "normal"]
    svg_bars(
        output / "figure_phase4_normal_fpr.svg", "Frozen GPS-only detector false-positive rate",
        "Phase 4 raw predictions and evaluation_labels.csv; normal GPS, 30 trips per detector, 10,717 eligible samples per detector.",
        ["M5", "M8"], [100 * r["fpr"] for r in sorted(fpr, key=lambda x: x["detector"])],
        "False-positive rate (%)", "#a05a2c",
    )
    event_rows = [r for r in results["phase4"]["condition_results"] if r["condition"] != "normal"]
    ordered_event_rows = sorted(event_rows, key=lambda r: (r["condition"], r["detector"]))
    svg_bars(
        output / "figure_phase4_event_detection.svg", "Frozen detectors: attack-event detection",
        "Phase 4 raw predictions and event labels; 30 event instances per condition/detector; event detection is at least one alert during the active interval.",
        [f"{r['condition']} {r['detector']}" for r in ordered_event_rows],
        [100 * r["event_rate"] for r in ordered_event_rows],
        "Detected attack events (%)", "#247a78",
    )
    heavy_deltas = [r for r in results["phase2"]["paired_route_deltas"] if r["profile"] == "heavy"]
    svg_bars(
        output / "figure_phase2_heavy_energy_delta.svg", "Heavy traffic paired route energy differences",
        "Phase 2 route_metrics.csv; heavy minus no-traffic net emitted battery energy, paired by route (10 routes, one traffic schedule/seed).",
        [r["route_id"].replace("m10_route_", "R") for r in heavy_deltas],
        [r["delta_net_wh"] for r in heavy_deltas], "Delta emitted net energy (Wh)",
        "#4c6f9c", True,
    )
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default=RUN_ID,
                        help="exclusive output folder name under reports/m10/phase9")
    args = parser.parse_args()
    path = write_outputs(args.run_id)
    print(path)


if __name__ == "__main__":
    main()
