"""Separate composite protection benefit from attack-specific detector evidence."""
from __future__ import annotations

import argparse
from pathlib import Path

from src.experiments.m10_phase7_raw import rows, number, need, digest


def compare_responses(attacked: list[dict], normal: list[dict], onset: float, offset: float, commit: float) -> dict:
    a = {number(r['time_s']): r for r in attacked}
    n = {number(r['time_s']): r for r in normal}
    times = sorted(t for t in a if onset <= t <= commit)
    need(bool(times) and all(t in n for t in times), 'Specificity counterfactual clock mismatch')
    unique_alerts = [t for t in times if t < offset and a[t]['detector_alert'] == '1' and n[t]['detector_alert'] == '0']
    extra_active = [t for t in times if a[t]['active'] == '1' and n[t]['active'] == '0']
    differing = [t for t in times if a[t]['detector_alert'] != n[t]['detector_alert']]
    return {'attack_only_alert_samples_in_interval_before_commit': len(unique_alerts),
            'first_attack_only_alert_s': min(unique_alerts) if unique_alerts else None,
            'additional_protected_samples_before_commit': len(extra_active),
            'first_additional_protected_sample_s': min(extra_active) if extra_active else None,
            'differing_alert_samples_before_commit': len(differing),
            'normal_protection_active_at_commit': int(n[commit]['active']),
            'attack_protection_active_at_commit': int(a[commit]['active']),
            'normal_alert_at_attack_onset': n[onset]['detector_alert'],
            'attack_alert_at_onset': a[onset]['detector_alert'],
            'attack_specific_recognition_supported': bool(unique_alerts),
            'interpretation': 'Composite protection benefit does not require attack-specific recognition; unique alerts alone do not prove they caused the decisive hold.'}


def audit(out: Path) -> list[dict]:
    results = []
    for match in rows(out/'mitigation_matches.csv'):
        case = Path(match['protected_case_directory'])
        normal = case.parent/match['protected_normal_case_id']
        label = rows(case/'attack_labels.csv')[0]
        result = compare_responses(rows(case/'protection_trace.csv'), rows(normal/'protection_trace.csv'),
                                   number(label['onset_live_s']), number(label['offset_exclusive_live_s']),
                                   number(match['first_diverging_commit_s']))
        results.append({k: match[k] for k in ('source_run_id','protected_case_id','detector','condition','profile','seed')} |
                       result | {'protected_normal_physical_truth_identical': digest(case/'truth.csv') == digest(normal/'truth.csv')})
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audit-run', type=Path, required=True)
    args = parser.parse_args()
    from src.experiments.m10_phase7 import csv_new
    csv_new(args.audit_run/'detector_specificity_audit.csv', audit(args.audit_run))
