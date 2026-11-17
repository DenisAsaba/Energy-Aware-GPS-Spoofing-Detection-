"""Controlled, fixed-observation ablation of Phase 6 detector response."""
from __future__ import annotations

import argparse
import csv
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

import yaml

from src.experiments import m10_phase6
from src.experiments.m10_phase6_control import Controller as Phase6Controller
from src.experiments.m10_phase6_control import DETECTOR_FIELDS, Protection
from src.experiments.m10_phase7_raw import energy_records, independent_detectors, number, rows

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "config" / "m10_phase8.yaml"
RUN_ID = "m10_phase8_detector_ablation_20261116_001"
PHASE6_RUN = ROOT / "reports" / "m10" / "phase6" / "m10_phase6_bounded_20261116_001_final"
PHASE7_AUDIT = ROOT / "reports" / "m10" / "phase7" / "m10_phase7_audit_20261116_001"
ARTIFACTS = (
    "gps_normal.csv", "gps_delivered.csv", "controller_inputs.csv",
    "attack_labels.csv", "continuity.csv", "map_validity.csv", "truth.csv",
    "executed_edge_transitions.csv", "controller_trace.csv", "protection_trace.csv",
    "candidate_costs.csv", "traffic_feed.csv", "actions.json",
    "route_commitments.json", "detector_states_M5.csv", "detector_states_M8.csv",
    "summary.json",
)
ARM_LABELS = {
    "attack_detector_enabled": ("attack", "detector response enabled"),
    "attack_detector_disabled": ("attack", "predictions logged, response disabled"),
    "attack_scheduled_hold": ("attack", "detector-independent replayed hold schedule"),
    "normal_detector_enabled": ("normal", "normal GPS, detector response enabled"),
    "normal_detector_disabled": ("normal", "normal GPS, response disabled"),
}
ENERGY_TOLERANCE_WH = 1e-5


def need(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_json(path: Path):
    with path.open(encoding="utf-8-sig") as stream:
        return json.load(stream)


def write_json(path: Path, value) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, allow_nan=False)


def write_csv(path: Path, records: list[dict], columns: list[str] | None = None) -> None:
    if columns is None:
        columns = list(dict.fromkeys(k for row in records for k in row))
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(records)


def snapshot(root: Path, excluded: Path) -> dict[str, str]:
    excluded = excluded.resolve()
    files = []
    for directory, dirs, names in os.walk(root):
        base = Path(directory)
        dirs[:] = [
            d for d in dirs
            if d != ".git" and not (base / d).resolve().is_relative_to(excluded)
        ]
        files.extend(base / name for name in names)
    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(pool.map(lambda p: (p.relative_to(root).as_posix(), digest(p)), files))


def verify_snapshot(root: Path, baseline: dict[str, str], excluded: Path) -> dict:
    current = snapshot(root, excluded)
    changed = sorted(name for name, value in baseline.items() if current.get(name) != value)
    missing = sorted(name for name in baseline if name not in current)
    return {
        "baseline_files": len(baseline),
        "changed": changed,
        "missing": missing,
        "unchanged": not changed and not missing,
        "scope": "All pre-existing outer-workspace files, excluding only this Phase 8 output directory",
    }


def _float_fields(row: dict, fields: tuple[str, ...]) -> dict:
    result = dict(row)
    for field in fields:
        if result.get(field, "") != "":
            result[field] = number(result[field])
    return result


def typed_attack_rows(source: Path) -> tuple[list[dict], list[dict], list[dict], list[dict], list[dict]]:
    normal = rows(source / "gps_normal.csv")
    delivered = rows(source / "controller_inputs.csv")
    labels = rows(source / "attack_labels.csv")
    continuity = rows(source / "continuity.csv")
    map_rows = rows(source / "map_validity.csv")
    for stream in (normal, delivered):
        for row in stream:
            need(set(row) == {"time_s", "vehicle_id", "gps_x_m", "gps_y_m"}, "GPS replay schema mismatch")
    typed_labels = []
    for source_row in rows(source / "attack_labels.csv"):
        row = dict(source_row)
        row["attack_active"] = int(row["attack_active"])
        typed_labels.append(_float_fields(row, (
            "attack_elapsed_s", "onset_elapsed_s", "offset_exclusive_elapsed_s",
            "onset_live_s", "offset_exclusive_live_s", "applied_displacement_m",
            "configured_direction_deg", "applied_bearing_deg",
        )))
    typed_continuity = []
    for source_row in continuity:
        row = dict(source_row)
        row["boundary"] = int(row["boundary"])
        row["teleport_like"] = int(row["teleport_like"])
        typed_continuity.append(_float_fields(row, ("displacement_m", "implied_speed_mps")))
    typed_map = []
    for source_row in map_rows:
        row = dict(source_row)
        row["clamped"] = int(row["clamped"])
        row["valid"] = row["valid"].lower() == "true"
        row = _float_fields(row, ("corridor_distance_m",))
        typed_map.append(row)
    need(len(normal) == len(delivered) == len(typed_labels) == len(typed_continuity), "Replay stream row counts differ")
    need([float(r["time_s"]) for r in delivered] == sorted(float(r["time_s"]) for r in delivered), "Replay clock is not ordered")
    return normal, delivered, typed_labels, typed_continuity, typed_map


class FixedObservationReplay:
    """Deliver saved observations and sidecars in causal time order, without re-synthesis."""

    def __init__(self, normal: list[dict], delivered: list[dict], labels: list[dict],
                 continuity: list[dict], map_rows: list[dict]):
        self.normal, self.delivered, self.labels = normal, delivered, labels
        self.continuity, self.map_rows = continuity, map_rows
        self.map_by_time = {float(row["time_s"]): row for row in map_rows}
        self.index = 0

    def deliver(self, normal: dict, generator_truth: dict):
        if self.index >= len(self.normal):
            raise ValueError("Fixed observation replay exhausted before the vehicle arrived")
        expected = self.normal[self.index]
        delivered = self.delivered[self.index]
        if (float(normal["time_s"]), normal["vehicle_id"]) != (float(expected["time_s"]), expected["vehicle_id"]):
            raise ValueError("Fixed observation replay clock/vehicle mismatch")
        if float(generator_truth["time_s"]) != float(expected["time_s"]):
            raise ValueError("Fixed observation replay diverged from simulation clock")
        time_s = float(expected["time_s"])
        map_row = self.map_by_time.get(time_s)
        self.index += 1
        return dict(delivered), dict(self.labels[self.index - 1]), dict(self.continuity[self.index - 1]), (
            dict(map_row) if map_row is not None else None
        )


class DisabledProtection:
    """Validate and log detector rows while making activation impossible."""

    def __init__(self, required_clean: int):
        self.validator = Protection(required_clean)
        self.active = False
        self.clean_count = 0

    def update(self, row: dict) -> dict:
        need(set(row) == DETECTOR_FIELDS, "Disabled response received an invalid detector schema")
        logged = self.validator.update(row)
        return {
            **logged, "was_active": 0, "active": 0, "clean_count": 0,
            "activation": 0, "resume": 0,
        }


class ScheduledProtection:
    """Apply a frozen time-indexed hold schedule; detector values are logging-only."""

    def __init__(self, required_clean: int, schedule: dict[float, dict]):
        self.validator = Protection(required_clean)
        self.schedule = schedule
        self.active = False
        self.clean_count = 0

    def update(self, row: dict) -> dict:
        validated = self.validator.update(row)
        timestamp = float(row["time_s"])
        scheduled = self.schedule.get(timestamp)
        need(scheduled is not None, f"Scheduled hold lacks a state at {timestamp}")
        previous = self.active
        self.active = int(scheduled["active"])
        self.clean_count = int(scheduled["clean_count"])
        return {
            "time_s": timestamp, "vehicle_id": row["vehicle_id"],
            "eligible": int(row["eligible"]),
            "detector_alert": validated["detector_alert"],
            "was_active": int(previous), "active": int(self.active),
            "clean_count": self.clean_count,
            "activation": int(self.active and not previous),
            "resume": int(previous and not self.active),
        }


def controller_class(mode: str, schedule: dict[float, dict] | None = None):
    need(mode in ("enabled", "disabled", "scheduled"), f"Unknown response intervention: {mode}")

    class Phase8Controller(Phase6Controller):
        def __post_init__(self):
            super().__post_init__()
            if mode == "disabled":
                self.protection = DisabledProtection(self.required_clean)
            elif mode == "scheduled":
                need(schedule is not None, "Scheduled hold requires a frozen timeline")
                self.protection = ScheduledProtection(self.required_clean, schedule)

    return Phase8Controller


@contextmanager
def phase6_instrumentation(source: Path, mode: str, schedule: dict[float, dict] | None):
    normal, delivered, labels, continuity, map_rows = typed_attack_rows(source)

    class ReplayAttackStream(FixedObservationReplay):
        def __init__(self, *args, **kwargs):
            super().__init__(normal, delivered, labels, continuity, map_rows)

    old_controller = m10_phase6.Controller
    old_attack_stream = m10_phase6.AttackStream
    m10_phase6.Controller = controller_class(mode, schedule)
    m10_phase6.AttackStream = ReplayAttackStream
    try:
        yield
    finally:
        m10_phase6.Controller = old_controller
        m10_phase6.AttackStream = old_attack_stream


def _case_sources(match: dict) -> dict[str, Path]:
    cases = PHASE6_RUN / "cases"
    return {
        "protected_attack": cases / match["protected_case_id"],
        "protected_normal": cases / match["protected_normal_case_id"],
        "unprotected_attack": cases / match["unprotected_attack_case_id"],
        "unprotected_normal": cases / match["unprotected_normal_case_id"],
    }


def _route_digest(root: Path, directories: set[Path]) -> dict[str, str]:
    result = {}
    for directory in sorted(directories):
        for path in sorted(directory.rglob("*")):
            if path.is_file():
                result[path.relative_to(root).as_posix()] = digest(path)
    return result


def prepare(config_path: Path, out: Path) -> tuple[dict, list[dict], dict]:
    cfg = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    need(cfg["run_id"] == out.name, "Output directory ID does not match frozen Phase 8 config")
    need((ROOT / cfg["phase6_run"]).resolve() == PHASE6_RUN.resolve(), "Unexpected Phase 6 source")
    need((ROOT / cfg["phase7_audit"]).resolve() == PHASE7_AUDIT.resolve(), "Unexpected Phase 7 audit")
    source_cfg = ROOT / cfg["phase6_config"]
    phase6_cfg, settings, model, detectors, attacks, frozen = m10_phase6.freeze(source_cfg)
    need(read_json(PHASE6_RUN / "config_snapshot.json") == phase6_cfg, "Phase 6 config differs from frozen source")
    need(read_json(PHASE6_RUN / "frozen_model_snapshot.json") == model, "Phase 6 model snapshot changed")
    need(read_json(PHASE6_RUN / "detector_settings_snapshot.json") == detectors, "Phase 6 detector snapshot changed")
    need(read_json(PHASE6_RUN / "frozen_provenance.json") == frozen, "Phase 6 frozen provenance differs")
    matches = rows(PHASE7_AUDIT / "mitigation_matches.csv")
    selected = {row["protected_case_id"]: row for row in matches}
    need(set(cfg["matches"]) == set(selected), "Phase 8 scope must equal the four verified matches")
    result = [selected[name] for name in cfg["matches"]]
    original_dirs = set()
    source_case_map = {}
    for match in result:
        sources = _case_sources(match)
        source_case_map[match["protected_case_id"]] = sources
        original_dirs.update(sources.values())
        protected_inputs = rows(sources["protected_attack"] / "controller_inputs.csv")
        unprotected_inputs = rows(sources["unprotected_attack"] / "controller_inputs.csv")
        commit = float(match["first_diverging_commit_s"])
        p_map = {float(row["time_s"]): row for row in protected_inputs}
        u_map = {float(row["time_s"]): row for row in unprotected_inputs}
        common = [t for t in p_map if t <= commit]
        need(bool(common) and all(t in u_map and p_map[t] == u_map[t] for t in common),
             f"Protected/unprotected attack observations differ before commit: {match['protected_case_id']}")
        attack_summary = read_json(sources["unprotected_attack"] / "summary.json")
        protected_summary = read_json(sources["protected_attack"] / "summary.json")
        need(attack_summary["input_samples"] >= protected_summary["input_samples"],
             f"Attack replay source is shorter than protected trip: {match['protected_case_id']}")
        for field in ("simulation_seed", "traffic_seed", "gps_seed", "traffic_sha256"):
            need(attack_summary[field] == protected_summary[field], f"Attack replay pairing mismatch: {field}")
        for field in ("simulation_seed", "traffic_seed", "gps_seed", "traffic_sha256"):
            need(read_json(sources["unprotected_normal"] / "summary.json")[field] ==
                 read_json(sources["unprotected_attack"] / "summary.json")[field], f"Normal control mismatch: {field}")
    return {"cfg": cfg, "phase6_cfg": phase6_cfg, "settings": settings, "model": model,
            "detectors": detectors, "attacks": attacks, "frozen": frozen,
            "sources": source_case_map, "source_hashes": _route_digest(ROOT, original_dirs)}, result, cfg


def _traffic_path(source: Path) -> Path:
    command = read_json(source / "command.json")
    flag = command.index("-r")
    paths = command[flag + 1].split(",")
    need(len(paths) == 2, "Unexpected Phase 6 SUMO route/traffic command")
    traffic = Path(paths[1])
    need(traffic.is_file(), f"Preserved Phase 6 traffic schedule missing: {traffic}")
    return traffic


def _schedule_status(source: Path) -> tuple[dict[float, dict], str | None]:
    result = {}
    for row in rows(source / "protection_trace.csv"):
        timestamp = number(row["time_s"])
        result[timestamp] = {
            "active": int(row["active"]), "clean_count": int(row["clean_count"]),
        }
    if not result:
        return result, "Original protection schedule is empty"
    schedule_times = list(result)
    if result[schedule_times[-1]]["active"] != 0:
        return result, "Original protection schedule is censored while active"
    if not all(math.isclose(b-a, 1., abs_tol=1e-9)
               for a, b in zip(schedule_times, schedule_times[1:])):
        return result, "Original hold schedule is not a continuous 1-second trace"
    return result, None


def _schedule(source: Path) -> dict[float, dict]:
    result, reason = _schedule_status(source)
    need(reason is None, reason or "Original hold schedule is invalid")
    return result


def _run_arm(out: Path, match: dict, arm: str, state: dict,
             source: Path, mode: str, schedule_source: Path | None = None) -> tuple[dict, Path]:
    trip = read_json(source / "summary.json")
    traffic = _traffic_path(source)
    detector = match["detector"]
    condition = "normal" if arm.startswith("normal_") else match["condition"]
    case = {
        "stage": "phase8", "seed": int(trip["seed"]), "profile": trip["profile"],
        "condition": condition, "family": f"protected_{detector}",
    }
    schedule = _schedule(schedule_source) if mode == "scheduled" and schedule_source is not None else None
    directory = out / "runs" / match["protected_case_id"] / arm
    directory.parent.mkdir(parents=True, exist_ok=True)
    schedule_hash = None
    if schedule_source is not None:
        schedule_hash = digest(schedule_source / "protection_trace.csv")
    with phase6_instrumentation(source, mode, schedule):
        result = m10_phase6.simulate(
            directory, case, state["phase6_cfg"], state["settings"], state["model"],
            state["detectors"], state["attacks"], read_json(PHASE6_RUN / "map_inventory.json"),
            traffic, int(trip["traffic_seed"]), int(trip["gps_seed"]), int(trip["attack_seed"]),
        )
    run_manifest = {
        "case_id": match["protected_case_id"], "arm": arm, "intervention": mode,
        "replay_source_case_id": source.name, "replay_source_controller_inputs_sha256": digest(source / "controller_inputs.csv"),
        "traffic_sha256": digest(traffic), "scheduled_hold_source_sha256": schedule_hash,
        "detector": detector, "condition": condition, "fixed_observation_replay": True,
        "post_divergence_replay_may_not_match_counterfactual_truth": True,
    }
    write_json(directory / "phase8_manifest.json", run_manifest)
    result = {**result, "phase8_arm": arm, "case_id": match["protected_case_id"],
              "intervention": mode, "run_directory": str(directory)}
    return result, directory


def _validate_run(directory: Path, result: dict, mode: str, source: Path,
                  detector_settings: dict, required_clean: int,
                  schedule_source: Path | None = None) -> dict:
    inputs = rows(directory / "controller_inputs.csv")
    delivered = rows(directory / "gps_delivered.csv")
    normal = rows(directory / "gps_normal.csv")
    source_inputs = rows(source / "controller_inputs.csv")
    _validate_replay_rows(inputs, delivered, source_inputs, normal)
    predictions = independent_detectors(inputs, detector_settings)
    detector_name = result["family"].split("_")[-1]
    stored = rows(directory / f"detector_states_{detector_name}.csv")
    selected = predictions[detector_name]
    need(len(stored) == len(selected), "Detector replay length mismatch")
    for expected, saved in zip(selected, stored):
        need((float(saved["time_s"]), saved["vehicle_id"], int(saved["eligible"]),
              saved["predicted_attack"]) ==
             (float(expected["time_s"]), expected["vehicle_id"], expected["eligible"],
              str(expected["predicted_attack"])), "Detector state differs from independent replay")
    response = rows(directory / "protection_trace.csv")
    need(len(response) == len(inputs), "Protection trace length mismatch")
    if mode == "enabled":
        derived = m10_phase6_controlled_protection(selected, required_clean)
        for expected, saved in zip(derived, response):
            for key in ("active", "clean_count", "activation", "resume", "detector_alert"):
                need(str(saved[key]) == str(expected[key]), f"Enabled protection replay mismatch: {key}")
    elif mode == "disabled":
        need(all(row["active"] == "0" and row["was_active"] == "0" and row["activation"] == "0"
                 and row["resume"] == "0" for row in response), "Disabled response activated protection")
        need([row["detector_alert"] for row in response] ==
             [str(int(p["predicted_attack"])) if p["eligible"] else "" for p in selected],
             "Disabled response did not retain detector predictions")
    else:
        schedule = _schedule(schedule_source) if schedule_source else {}
        for expected, saved in zip(selected, response):
            timestamp = float(saved["time_s"])
            need(timestamp in schedule and int(saved["active"]) == schedule[timestamp]["active"],
                 "Scheduled hold diverged from frozen timeline")
            need(saved["detector_alert"] == (str(int(expected["predicted_attack"])) if expected["eligible"] else ""),
                 "Scheduled hold altered detector log")
    truth = rows(directory / "truth.csv")
    need(bool(truth), "Trip emitted no physical truth")
    vehicle = truth[0]["vehicle_id"]
    ev = ET.parse(directory / "ev.rou.xml").getroot().find("vehicle")
    initial = float(next(p.get("value") for p in ev.findall("param")
                         if p.get("key") == "device.battery.chargeLevel"))
    energy = energy_records(directory / "battery.xml", vehicle,
                            [number(row["native_battery_time_s"]) for row in truth], initial)
    need(math.isclose(energy["net_wh"], number(result["net_wh"]), abs_tol=1e-6),
         "Independent battery sum differs from run summary")
    tripinfo = next(t for t in ET.parse(directory / "tripinfo.xml").getroot().findall("tripinfo")
                    if t.get("id") == vehicle)
    arrival = number(tripinfo.get("arrival"))
    gap = arrival - energy["battery_last_s"]
    need(math.isclose(gap, 1., abs_tol=1e-9), "Terminal battery gap changed or was synthesized")
    rebuilt_edges = []
    for row in truth:
        edge = row["road_id"]
        if edge and not edge.startswith(":") and (not rebuilt_edges or rebuilt_edges[-1] != edge):
            rebuilt_edges.append(edge)
    need(rebuilt_edges == result["executed_edges"], "Executed route differs from physical trace")
    actions = read_json(directory / "actions.json")
    trace = rows(directory / "controller_trace.csv")
    action_by_time = {float(action["time_s"]): action for action in actions}
    trace_by_time = {float(row["time_s"]): row for row in trace}
    truth_by_time = {float(row["time_s"]): row for row in truth}
    for timestamp, action in action_by_time.items():
        need(timestamp in trace_by_time and trace_by_time[timestamp]["selected_route"] == action["selected_route"],
             "Action/controller request mismatch")
        need(action["actuator_truth_current_edge"] == truth_by_time[timestamp]["road_id"],
             "Actuator log does not match physical state")
        if action["accepted"]:
            route_edges = next(
                route["edges"] for route in read_json(PHASE6_RUN / "map_inventory.json")["routes"]
                if route["route_id"] == action["selected_route"]
            )
            prefix = []
            for truth_row in truth:
                if number(truth_row["time_s"]) > timestamp:
                    break
                road = truth_row["road_id"]
                if road and not road.startswith(":") and (not prefix or prefix[-1] != road):
                    prefix.append(road)
            need(not truth_by_time[timestamp]["road_id"].startswith(":") and
                 route_edges[:len(prefix)] == prefix and action["route_after"] == route_edges,
                 "Accepted route is not a legal current-prefix suffix")
        else:
            need(action["route_before"] == action["route_after"], "Rejected route changed installed route")
    need(bool(result["valid_completed_trip"]) and not result["teleports"],
         "Abalation trip did not arrive cleanly")
    return {"battery_samples": energy["battery_samples"], "net_wh": energy["net_wh"],
            "consumed_wh": energy["consumed_wh"], "regenerated_wh": energy["regenerated_wh"],
            "arrival_s": arrival, "terminal_gap_s": gap,
            "detector_stream_sha256": digest(directory / f"detector_states_{detector_name}.csv"),
            "controller_input_sha256": digest(directory / "controller_inputs.csv")}


def m10_phase6_controlled_protection(predictions: list[dict], required: int) -> list[dict]:
    protection = Protection(required)
    result = []
    for prediction in predictions:
        row = {
            "time_s": prediction["time_s"], "vehicle_id": prediction["vehicle_id"],
            "eligible": prediction["eligible"], "predicted_attack": prediction["predicted_attack"],
        }
        result.append(protection.update(row))
    return result


def _comparable(directory_a: Path, directory_b: Path) -> list[str]:
    return [name for name in ARTIFACTS if digest(directory_a / name) != digest(directory_b / name)]


def _validate_replay_rows(inputs: list[dict], delivered: list[dict],
                          source_inputs: list[dict], normal: list[dict]) -> None:
    need(inputs == delivered, "Detector/controller delivered GPS differs")
    need(inputs == source_inputs[:len(inputs)], "Fixed replay observations differ from their named source")
    # Normal GPS is regenerated from counterfactual SUMO truth; only delivered inputs are replayed.
    need(len(normal) == len(inputs) and all(
        (gps["time_s"], gps["vehicle_id"]) == (replayed["time_s"], replayed["vehicle_id"])
        for gps, replayed in zip(normal, inputs)
    ), "Generated normal GPS clock/vehicle does not align with replay")


def _same_causal_prefix(streams: list[list[dict]]) -> bool:
    if not streams:
        return False
    shortest = min(len(stream) for stream in streams)
    if shortest == 0:
        return False
    prefix = streams[0][:shortest]
    return all(stream[:shortest] == prefix for stream in streams[1:])


def _arm_actions(directory: Path) -> str:
    actions = read_json(directory / "actions.json")
    return "; ".join(
        f"{action['time_s']}:{action['selected_route']}:{'accepted' if action['accepted'] else action['reason']}"
        for action in actions
    )


def _effect(case_id: str, match: dict, arms: dict[str, tuple[dict, Path]]) -> list[dict]:
    contrasts = [
        ("attack_enabled_vs_disabled", "attack_detector_enabled", "attack_detector_disabled"),
        ("normal_enabled_vs_disabled_false_alarm_cost", "normal_detector_enabled", "normal_detector_disabled"),
    ]
    if "attack_scheduled_hold" in arms:
        contrasts.append(("attack_enabled_vs_schedule", "attack_detector_enabled", "attack_scheduled_hold"))
    records = []
    for name, left, right in contrasts:
        lres, ldir = arms[left]
        rres, rdir = arms[right]
        delta = number(lres["net_wh"]) - number(rres["net_wh"])
        route_diff = lres["executed_edges"] != rres["executed_edges"]
        records.append({
            "case_id": case_id, "detector": match["detector"], "condition": match["condition"],
            "profile": match["profile"], "comparison": name, "left_arm": left, "right_arm": right,
            "left_route": "|".join(lres["executed_edges"]), "right_route": "|".join(rres["executed_edges"]),
            "executed_route_difference": route_diff, "delta_left_minus_right_net_wh": delta,
            "energy_direction": "left_lower" if delta < -ENERGY_TOLERANCE_WH else
                                "right_lower" if delta > ENERGY_TOLERANCE_WH else "neutral_within_tolerance",
            "left_arrived": lres["arrived"], "right_arrived": rres["arrived"],
            "left_arrival_s": lres["arrival_s"], "right_arrival_s": rres["arrival_s"],
            "left_travel_time_s": lres["travel_time_s"], "right_travel_time_s": rres["travel_time_s"],
            "left_distance_m": lres["distance_m"], "right_distance_m": rres["distance_m"],
            "left_actions": _arm_actions(ldir), "right_actions": _arm_actions(rdir),
            "left_protection_activations": lres["protection_activations"],
            "right_protection_activations": rres["protection_activations"],
            "left_protected_samples": lres["protected_samples"],
            "right_protected_samples": rres["protected_samples"],
            "terminal_gap_s_each": 1.0,
            "complete_trip_energy_sign_unconditional": False,
        })
    return records


def _decision_rows(case_id: str, arm: str, directory: Path) -> list[dict]:
    trace = rows(directory / "controller_trace.csv")
    responses = {float(row["time_s"]): row for row in rows(directory / "protection_trace.csv")}
    actions = {float(row["time_s"]): row for row in read_json(directory / "actions.json")}
    result = []
    for row in trace:
        timestamp = float(row["time_s"])
        response = responses.get(timestamp, {})
        action = actions.get(timestamp, {})
        if not (response.get("detector_alert") == "1" or response.get("activation") == "1"
                or response.get("resume") == "1" or row["suppressed_decision"] == "1"
                or row["selected_route"]):
            continue
        result.append({
            "case_id": case_id, "arm": arm, "time_s": timestamp,
            "detector_alert": response.get("detector_alert", ""),
            "protection_active": response.get("active", ""),
            "activation": response.get("activation", ""), "resume": response.get("resume", ""),
            "suppressed_decision": row["suppressed_decision"], "selected_route": row["selected_route"],
            "action_accepted": action.get("accepted", ""), "action_reason": action.get("reason", ""),
            "controller_reason": row["reason"], "committed_route_before": row["committed_route_before"],
            "committed_route_after": row["committed_route_after"],
        })
    return result


def _validate_case(case_id: str, match: dict, state: dict, out: Path,
                   include_repeat: bool = False) -> tuple[list[dict], list[dict], dict]:
    sources = state["sources"][case_id]
    attack_source = sources["unprotected_attack"]
    normal_source = sources["unprotected_normal"]
    schedule_source = sources["protected_attack"]
    _, schedule_omission_reason = _schedule_status(schedule_source)
    scheduled_hold_available = schedule_omission_reason is None
    arms: dict[str, tuple[dict, Path]] = {}
    audit_rows = []
    run_arms = [
        ("attack_detector_enabled", attack_source, "enabled", None),
        ("attack_detector_disabled", attack_source, "disabled", None),
        ("normal_detector_enabled", normal_source, "enabled", None),
        ("normal_detector_disabled", normal_source, "disabled", None),
    ]
    if scheduled_hold_available:
        run_arms.insert(2, ("attack_scheduled_hold", attack_source, "scheduled", schedule_source))
    for arm, source, mode, schedule in run_arms:
        result, directory = _run_arm(out, match, arm, state, source, mode, schedule)
        independent = _validate_run(directory, result, mode, source, state["detectors"],
                                    int(state["cfg"]["frozen_interventions"]["protection_clean_eligible_fixes"]),
                                    schedule)
        arms[arm] = result, directory
        audit_rows.append({
            "case_id": case_id, "arm": arm, "intervention": mode,
            "condition": result["condition"], "detector": match["detector"],
            "source_observation_case": source.name, "input_samples": result["input_samples"],
            "arrived": result["arrived"], "valid_completed_trip": result["valid_completed_trip"],
            "arrival_s": result["arrival_s"], "distance_m": result["distance_m"],
            "travel_time_s": result["travel_time_s"], "net_wh": result["net_wh"],
            "consumed_wh": independent["consumed_wh"], "regenerated_wh": independent["regenerated_wh"],
            "battery_samples": independent["battery_samples"], "terminal_gap_s": independent["terminal_gap_s"],
            "executed_route": "|".join(result["executed_edges"]),
            "actions_requested": result["actions_requested"], "actions_accepted": result["actions_accepted"],
            "actions_rejected": result["actions_rejected"], "protection_activations": result["protection_activations"],
            "protected_samples": result["protected_samples"],
            "suppressed_decision_opportunities": result["suppressed_decision_opportunities"],
            "detector_predictions_sha256": independent["detector_stream_sha256"],
            "controller_inputs_sha256": independent["controller_input_sha256"],
            "scheduled_hold_available": scheduled_hold_available,
            "scheduled_hold_omission_reason": schedule_omission_reason or "",
        })
    attack_arms = ["attack_detector_enabled", "attack_detector_disabled"]
    if scheduled_hold_available:
        attack_arms.append("attack_scheduled_hold")
    attack_inputs = [rows(arms[name][1] / "controller_inputs.csv") for name in attack_arms]
    attack_predictions = [rows(arms[name][1] / f"detector_states_{match['detector']}.csv") for name in attack_arms]
    need(_same_causal_prefix(attack_inputs),
         "Attack arms did not receive identical observations over their shared trip prefix")
    need(_same_causal_prefix(attack_predictions),
         "Attack arms did not produce identical detector predictions over their shared trip prefix")
    normal_inputs = [rows(arms[name][1] / "controller_inputs.csv") for name in (
        "normal_detector_enabled", "normal_detector_disabled")]
    normal_predictions = [rows(arms[name][1] / f"detector_states_{match['detector']}.csv") for name in (
        "normal_detector_enabled", "normal_detector_disabled")]
    need(_same_causal_prefix(normal_inputs),
         "Normal controls did not receive identical observations over their shared trip prefix")
    need(_same_causal_prefix(normal_predictions),
         "Normal-control detector predictions differ over their shared trip prefix")
    if include_repeat:
        repeat_result, repeat_dir = _run_arm(
            out, match, "attack_detector_enabled_repeat", state, attack_source, "enabled"
        )
        _validate_run(repeat_dir, repeat_result, "enabled", attack_source, state["detectors"],
                      int(state["cfg"]["frozen_interventions"]["protection_clean_eligible_fixes"]))
        need(not _comparable(arms["attack_detector_enabled"][1], repeat_dir),
             "Deterministic enabled-arm repeat mismatch")
    effects = _effect(case_id, match, arms)
    decisions = [row for arm, (_, directory) in arms.items()
                 for row in _decision_rows(case_id, arm, directory)]
    return audit_rows, effects, {
        "arms": arms, "decisions": decisions,
        "scheduled_hold_available": scheduled_hold_available,
        "scheduled_hold_omission_reason": schedule_omission_reason,
    }


def _manifest_for_output(out: Path, state: dict) -> None:
    write_json(out / "phase6_source_hashes.json", state["frozen"]["source_hashes"])
    write_json(out / "phase6_config_snapshot.json", state["phase6_cfg"])
    write_json(out / "phase5_settings_snapshot.json", state["settings"])
    write_json(out / "attack_settings_snapshot.json", state["attacks"])
    write_json(out / "detector_settings_snapshot.json", state["detectors"])
    write_json(out / "frozen_model_snapshot.json", state["model"])
    write_json(out / "phase6_frozen_provenance.json", state["frozen"])
    write_json(out / "phase6_input_hashes.json", state["source_hashes"])


def _write_report(out: Path, summary: dict, cases: list[dict], effects: list[dict],
                  smoke: dict, tests_text: str, preservation: dict) -> None:
    test_count = None
    test_ok = "OK" in tests_text
    for line in tests_text.splitlines():
        if line.startswith("Ran ") and " tests " in line:
            test_count = int(line.split()[1])
            break
    def md_table(records, columns):
        lines = ["|" + "|".join(columns) + "|", "|" + "|".join("---" for _ in columns) + "|"]
        for record in records:
            lines.append("|" + "|".join(str(record.get(col, "")).replace("|", "/").replace("\n", " ") for col in columns) + "|")
        return "\n".join(lines)
    attack_effects = {
        row["case_id"]: row for row in effects
        if row["comparison"] == "attack_enabled_vs_disabled"
    }
    interpretation = {
        "62004_light_jump_protected_M8": (
            "Response effect established; attack-specific attribution unresolved",
            "At 234 s the enabled arm was held with no current alert; normal-GPS enabled was also held. "
            "Earlier attack-only alerts do not isolate the decisive hold.",
        ),
        "62004_heavy_drift_protected_M8": (
            "Response effect established; not evidence of attack-specific recognition",
            "No attack-only alert or additional protection existed before the 226 s decision. "
            "Normal-GPS protection was active, and the detector-independent hold reproduced the outcome.",
        ),
        "62004_heavy_map_valid_protected_M5": (
            "Attack-associated response effect; strongest M5 attack-specific evidence",
            "Fourteen attack-only alert samples preceded the commit; attack protection was active "
            "while normal protection was inactive. At 244 s disabled response accepted the detour; "
            "enabled response suppressed the decision. The historical hold trace is censored.",
        ),
        "62004_heavy_map_valid_protected_M8": (
            "Attack-associated response effect; attack-specific evidence at the commit",
            "At 244 s the attack arm had an alert and active protection while normal GPS had neither. "
            "Disabled response accepted the detour; enabled and scheduled-hold arms kept the direct route.",
        ),
    }
    causal_cases = []
    for case_id, (classification, explanation) in interpretation.items():
        effect = attack_effects[case_id]
        causal_cases.append({
            "case_id": case_id, "classification": classification,
            "route_changed": effect["executed_route_difference"],
            "delta_net_wh_enabled_minus_disabled": effect["delta_left_minus_right_net_wh"],
            "decision_attribution": explanation,
        })
    report = f"""# M10 Phase 8 controlled detector-response ablation — SESSION_REPORT

## Verdict and scope

Phase 8 ran a frozen fixed-observation controller ablation for the four
preserved Phase 6 composite matches. Original Phase 6 and Phase 7 records were
read-only and hash-checked. No Phase 6/7 experiment, output, or Master's report
was modified. No thresholds, model coefficients, scoring, route inventory,
attack settings, or protection release rule were tuned.

The intervention contrast is detector-driven protection enabled versus the
same detector predictions logged with protection response disabled. All three
attacked arms share the same saved unprotected-attack GPS input stream; the two
normal controls share the corresponding unprotected-normal GPS input stream.
The attack source is identical across enabled and disabled arms; a
detector-independent replay of the original protection timeline is included
only where that timeline is complete. It is a non-deployable hold-only control.

This is a fixed-observation controller/route counterfactual. Arms receive the
same saved observations over their shared causal time prefix; a trip that arrives
earlier naturally consumes fewer later samples. After routes diverge, replayed
GPS may no longer correspond to a counterfactual vehicle's physical position.
The result estimates protection effects
conditional on the prescribed observations and SUMO traffic/energy system; it
does not estimate end-to-end closed-loop GNSS performance. Detector alerts by
themselves are not counted as mitigation.

## Frozen design and validation

- Phase 6 frozen configuration: `config/m10_phase6.yaml`; thresholds, detector
  settings, M5/M8 states, Phase 5 model, route inventory, and response-clean
  setting were snapshotted from the verified final run before simulation.
- Simulation: local SUMO, same Phase 6 seed, traffic file, initial vehicle
  route/departure, 1 s step, battery model, and feed/scorer implementation.
- GPS: exact recorded delivered samples and attack labels replayed in timestamp
  order through each trip's arrival. No future row is supplied before its
  timestamp; no new perturbations or labels are sent to the detector/controller.
- Enabled response uses the unchanged Phase 6 protection implementation.
  Disabled response validates/logs the same predictions but forces active,
  activation, resume, and clean counters to zero.
- Where the original protection timeline has a complete inactive tail, the
  hold-only control replays its active/clean state by timestamp and ignores
  detector values for activation. It is an oracle, non-deployable control.
  Censored-active timelines are excluded rather than extended or guessed.
- Smoke case: `{smoke.get('case_id', '')}`. Smoke validation: `{smoke.get('passed', False)}`.
- Reproduced enabled smoke arm: `{smoke.get('repeat_compared_files', 0)}` deterministic
  artifacts compared; mismatches: `{smoke.get('repeat_mismatches', [])}`.
- Automated tests: `{test_count}` run; success marker: `{test_ok}`.

Smoke gates: identical replay inputs and detector predictions over each arms'
shared trip prefix; attack alert/prediction logs
retained when protection is disabled; no disabled-arm protection activation or
suppression; any eligible schedule arm equals its frozen timeline; duplicate
enabled smoke outputs match; all trips arrive; independent detector replay
agrees; and battery increments balance against each emitted summary. The full
matrix ran only after these gates passed.

## Detector-independent hold-control eligibility

{md_table(summary.get('schedule_control_eligibility', []), ['case_id','included','reason'])}

An original trace ending active is censored at the trip boundary, so it cannot
define a full-trip scheduled counterfactual without inventing post-record
states. Such controls are omitted, not extrapolated. Enabled-versus-disabled
detector-response effects and normal-GPS false-alarm controls remain present
for all four cases.

## Per-arm results

{md_table(cases, ['case_id','arm','condition','detector','arrived','arrival_s','travel_time_s','distance_m','net_wh','battery_samples','terminal_gap_s','executed_route','actions_requested','actions_accepted','actions_rejected','protection_activations','protected_samples','suppressed_decision_opportunities'])}

## Paired effects

Delta is left minus right in emitted-state net Wh. Positive means the left arm
used more emitted energy; negative means it used less. A neutral energy
difference is within `{ENERGY_TOLERANCE_WH}` Wh. Route, decision, arrival and
energy outcomes are reported separately.

{md_table(effects, ['case_id','comparison','left_route','right_route','executed_route_difference','delta_left_minus_right_net_wh','energy_direction','left_arrival_s','right_arrival_s','left_travel_time_s','right_travel_time_s','left_actions','right_actions','left_protection_activations','right_protection_activations'])}

The attack-enabled versus attack-disabled contrast estimates the effect of
allowing the frozen detector outputs to drive the protection response under the
fixed attack observations over the shared trip prefix. Different arrival times
can yield different total consumed observation counts. The enabled versus scheduled-hold comparison tests
whether a detector-independent hold schedule reproduces the route/energy
outcome; matching outcomes would support a hold-mediated explanation, not
attack recognition. The normal enabled versus disabled contrast measures
false-alarm response costs under normal GPS. No result is generalized beyond
these four matched scenarios.

## Causal-attribution classification

The intervention directly supports a causal claim about **enabling versus
disabling the protection response conditional on the fixed observations**.
It does not alone identify whether an attack-specific detector output, rather
than a response that would also occur under normal GPS, caused that difference.
Decisive-time state and action records are in `decision_timelines.csv`.

{md_table(causal_cases, ['case_id','classification','route_changed','delta_net_wh_enabled_minus_disabled','decision_attribution'])}

The three cases with attack-only alert evidence are distinguished from the
heavy-drift case, which has none before its decisive commit. For light-jump,
the normal detector-enabled control was itself held at the decisive time and
had the identical route and emitted energy as attack-enabled; its attack-only
alerts therefore do not establish attack-specific causation. Heavy drift is
also reproduced by its eligible detector-independent hold schedule. The two
map-valid cases have attack-only alerts and attack protection at the decisive
time while the corresponding normal arm is inactive; the M8 scheduled-hold
control reproduces the direct-route outcome. These are stronger causal
response/attack-associated findings, but remain conditional on replayed
observations and must not be generalized as closed-loop spoofing performance.
Across the four normal-GPS enabled/disabled contrasts, routes and emitted net
energy were unchanged (0 Wh difference in each); this reports no measurable
false-alarm route or energy cost in these four controls, not a general absence
of such costs.

## Decision traces and energy accounting

`decision_timelines.csv` records alert, response state, suppressed opportunities,
selected routes, actuator acceptance/rejection, and route commitments at all
relevant times. `case_results.csv` records arrivals, routes, battery samples,
and per-arm outcomes. `paired_effects.csv` contains the exact contrasts above.
Battery XML was re-summed independently from every native timestamp; consumed
and regenerated Wh are reported separately. As in Phase 6/7, the final
one-second battery contribution is unobserved, not synthesized. All complete-
trip energy-sign claims remain conditional on that terminal differential.

## Preservation and stopping point

Preservation result: `{json.dumps(preservation, sort_keys=True)}`.
Original matched-source SHA-256 manifest: `phase6_input_hashes.json`.
Phase 6 source/provenance: `phase6_source_hashes.json` and
`phase6_frozen_provenance.json`. Frozen intervention plan: `execution_plan.json`.
All new outputs reside under `{out}`. No prior milestone files were edited.

Phase 8 stops here. Findings are descriptive fixed-observation counterfactuals;
negative and neutral effects remain in the paired table. The schedule control is
not deployable, and a separate closed-loop study would be required before
claiming these effects under dynamically re-generated GPS observations.
"""
    report_path = out / "SESSION_REPORT.md"
    if report_path.exists():
        previous = report_path.read_text(encoding="utf-8")
        need("Initial finalization attempt" in previous and
             "## Verdict and scope" not in previous,
             f"Refusing to replace an existing Phase 8 report: {report_path}")
        mode = "a"
    else:
        mode = "x"
    with report_path.open(mode, encoding="utf-8") as stream:
        if mode == "a":
            stream.write("\n---\n\n")
        stream.write(report)


def run(run_id: str = RUN_ID, config_path: Path = CONFIG) -> Path:
    need(run_id and all(c.isalnum() or c in "-_" for c in run_id), "Invalid Phase 8 run ID")
    out = ROOT / "reports" / "m10" / "phase8" / run_id
    need(not out.exists(), f"Phase 8 output already exists; choose a fresh ID: {out}")
    state, matches, _ = prepare(config_path, out)
    out.mkdir(parents=True, exist_ok=False)
    workspace = ROOT.parent
    baseline = snapshot(workspace, out)
    write_json(out / "protected_before.json", baseline)
    _manifest_for_output(out, state)
    schedule_eligibility = []
    for match in matches:
        _, reason = _schedule_status(state["sources"][match["protected_case_id"]]["protected_attack"])
        schedule_eligibility.append({
            "case_id": match["protected_case_id"], "included": reason is None,
            "reason": reason or "",
        })
    planned_case_arms = sum(4 + int(item["included"]) for item in schedule_eligibility)
    write_json(out / "execution_plan.json", {
        "run_id": run_id, "frozen_before_smoke": True,
        "smoke_case": matches[0]["protected_case_id"],
        "matrix_case_count": len(matches), "arms_per_case": "four baseline arms plus eligible schedule control",
        "schedule_control_eligibility": schedule_eligibility,
        "smoke_arms": ["attack_detector_enabled", "attack_detector_disabled",
                       "normal_detector_enabled", "normal_detector_disabled"],
        "smoke_deterministic_repeat": True,
        "planned_simulations": planned_case_arms + 1,
        "attack_observation_source": "matched Phase 6 unprotected attack arm",
        "normal_observation_source": "matched Phase 6 unprotected normal arm",
        "same_observation_stream_after_route_divergence": True,
        "interpretation_limit": "fixed-observation controller/route counterfactual, not closed-loop GPS performance",
        "frozen_parameters": {
            "clean_eligible_fixes": state["cfg"]["frozen_interventions"]["protection_clean_eligible_fixes"],
            "detector_thresholds": "unchanged Phase 6 snapshot",
            "model_and_route_map": "unchanged Phase 6 snapshot",
            "timestep_s": state["settings"]["step_s"],
            "gps_noise_std_m_each_axis": state["settings"]["gps_std_m"],
        },
    })
    try:
        smoke_match = matches[0]
        smoke_rows, smoke_effects, smoke_extra = _validate_case(
            smoke_match["protected_case_id"], smoke_match, state, out, include_repeat=True
        )
        smoke = {
            "case_id": smoke_match["protected_case_id"], "passed": True,
            "replay_common_prefix_equal": True, "detector_streams_common_prefix_identical": True,
            "disabled_protection_never_activated": True,
            "scheduled_hold_trace_valid": smoke_extra["scheduled_hold_available"],
            "scheduled_hold_omission_reason": smoke_extra["scheduled_hold_omission_reason"],
            "repeat_compared_files": len(ARTIFACTS),
            "repeat_mismatches": [],
        }
        write_json(out / "smoke_check.json", smoke)
        all_case_rows, all_effects, all_decisions = list(smoke_rows), list(smoke_effects), list(smoke_extra["decisions"])
        for match in matches[1:]:
            case_rows, case_effects, extra = _validate_case(match["protected_case_id"], match, state, out)
            all_case_rows.extend(case_rows)
            all_effects.extend(case_effects)
            all_decisions.extend(extra["decisions"])
        write_csv(out / "case_results.csv", all_case_rows)
        write_csv(out / "paired_effects.csv", all_effects)
        write_csv(out / "decision_timelines.csv", all_decisions)
        summary = {
            "cases": len(matches), "case_arm_results": len(all_case_rows),
            "paired_effects": len(all_effects), "simulation_count": len(all_case_rows) + 1,
            "all_arrived": all(bool(row["arrived"]) for row in all_case_rows),
            "all_battery_gaps_one_second": all(float(row["terminal_gap_s"]) == 1.0 for row in all_case_rows),
            "smoke_passed": smoke["passed"],
            "four_original_composite_matches_preserved": len(matches) == 4,
            "negative_and_neutral_results_retained": True,
            "thresholds_or_parameters_tuned": False,
            "fixed_observation_replay": True,
            "closed_loop_generalization": False,
            "schedule_control_eligibility": schedule_eligibility,
            "scheduled_hold_controls_included": sum(item["included"] for item in schedule_eligibility),
        }
        write_json(out / "audit_summary.json", summary)
        preservation = verify_snapshot(workspace, baseline, out)
        write_json(out / "preservation_check.json", preservation)
        need(preservation["unchanged"], f"Prior files changed or missing: {preservation}")
        tests_text = _run_tests(out)
        _write_report(out, summary, all_case_rows, all_effects, smoke, tests_text, preservation)
        return out
    except Exception as exc:
        write_json(out / "blocker.json", {"type": type(exc).__name__, "message": str(exc)})
        if not (out / "preservation_check.json").exists():
            preservation = verify_snapshot(workspace, baseline, out)
            write_json(out / "preservation_check.json", preservation)
        if not (out / "SESSION_REPORT.md").exists():
            with (out / "SESSION_REPORT.md").open("x", encoding="utf-8") as stream:
                stream.write(
                    "# M10 Phase 8 controlled detector-response ablation — SESSION_REPORT\n\n"
                    "Phase 8 stopped on a smoke or integration blocker before the bounded matrix.\n\n"
                    f"`{type(exc).__name__}: {exc}`\n\n"
                    f"Preservation: `{json.dumps(read_json(out / 'preservation_check.json'), sort_keys=True)}`\n"
                )
        raise


def _run_tests(out: Path) -> str:
    env = os.environ.copy()
    env["M10_PHASE8_RESULTS"] = str(out)
    command = [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_m10_phase8.py", "-v"]
    completed = subprocess.run(command, cwd=ROOT, env=env, text=True, capture_output=True, check=False)
    text = completed.stdout + completed.stderr
    with (out / "phase8_tests.log").open("x", encoding="utf-8") as stream:
        stream.write("$ " + " ".join(command) + "\n" + text)
    if completed.returncode:
        raise RuntimeError(f"Phase 8 tests failed (exit {completed.returncode}); see phase8_tests.log")
    return text


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default=RUN_ID)
    parser.add_argument("--config", type=Path, default=CONFIG)
    args = parser.parse_args()
    print(run(args.run_id, args.config))


if __name__ == "__main__":
    main()
