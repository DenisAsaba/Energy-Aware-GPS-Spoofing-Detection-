"""Conservative offline audit: exclude recovery-only alarms from mitigation."""
from __future__ import annotations

import argparse
from pathlib import Path

from src.experiments.m10_phase3 import read_csv
from src.experiments.m10_phase4 import csv_new


def in_attack_before_commit(time_s: float, onset_s: float, offset_s: float, commit_s: float | None) -> bool:
    """The attack interval is half open; same-fix protection precedes scoring."""
    return commit_s is not None and onset_s <= time_s < offset_s and time_s <= commit_s


def suppressed_before_commit(time_s: float, onset_s: float, commit_s: float | None) -> bool:
    """Persistent protection may prevent a delayed post-attack route consequence."""
    return commit_s is not None and onset_s <= time_s <= commit_s


def audit(out: Path) -> list[dict]:
    rows = read_csv(out/'mitigation_outcomes.csv')
    result = []
    for row in rows:
        case = out/'cases'/f"{row['seed']}_{row['profile']}_{row['condition']}_{row['family']}"
        label = read_csv(case/'attack_labels.csv')[0]
        onset, offset = float(label['onset_live_s']), float(label['offset_exclusive_live_s'])
        commit = float(row['first_diverging_unprotected_commit_s']) if row['first_diverging_unprotected_commit_s'] else None
        alert = any(r['eligible'] == '1' and r['detector_alert'] == '1' and
                    in_attack_before_commit(float(r['time_s']), onset, offset, commit)
                    for r in read_csv(case/'protection_trace.csv'))
        suppressed = any(r['suppressed_decision'] == '1' and
                         suppressed_before_commit(float(r['time_s']), onset, commit)
                         for r in read_csv(case/'controller_trace.csv'))
        successful = row['successful_mitigation_conservative'] == 'True' and alert and suppressed
        result.append({**row, 'strict_attack_interval_alert': alert,
                       'suppression_before_diverging_commit': suppressed,
                       'successful_mitigation_strict_window': successful})
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    csv_new(args.output, audit(args.results))
