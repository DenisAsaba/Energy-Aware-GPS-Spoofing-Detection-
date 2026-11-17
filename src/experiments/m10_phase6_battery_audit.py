"""Verify complete emitted battery sampling, independently of charge balance."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET

from src.experiments.m10_phase1 import write_json
from src.experiments.m10_phase3 import read_csv


def check_samples(path: Path, vehicle: str, expected_times: list[float], step_s: float) -> int:
    """Reject even missing zero-energy samples that a charge-balance check misses."""
    records = [(float(t.get('time')), v) for t in ET.parse(path).getroot().findall('timestep')
               for v in t.findall('vehicle') if v.get('id') == vehicle]
    times = [t for t, _ in records]
    if not times or times != expected_times:
        raise ValueError('Battery timestamps do not match all emitted active truth states')
    if any(not math.isclose(b-a, step_s, rel_tol=0, abs_tol=1e-9) for a, b in zip(times, times[1:])):
        raise ValueError('Nonuniform battery sample clock')
    for _, vehicle_row in records:
        if not all(math.isfinite(float(vehicle_row.get(k))) for k in ('energyConsumed', 'actualBatteryCapacity')):
            raise ValueError('Nonfinite battery sample')
    return len(records)


def audit(out: Path) -> dict:
    settings = json.loads((out/'phase5_settings_snapshot.json').read_text())
    results = json.loads((out/'trip_results.json').read_text())
    counts = []
    for result in results:
        case = out/result['relative_directory']
        truth = read_csv(case/'truth.csv')
        count = check_samples(case/'battery.xml', truth[0]['vehicle_id'],
                              [float(r['native_battery_time_s']) for r in truth], settings['step_s'])
        if result['arrived'] and result['battery_terminal_gap_s'] != settings['step_s']:
            raise ValueError('Unexpected terminal battery gap')
        counts.append({'case': result['relative_directory'], 'battery_samples': count,
                       'terminal_gap_s': result['battery_terminal_gap_s']})
    return {'trips': len(counts), 'samples': sum(c['battery_samples'] for c in counts),
            'all_emitted_samples_present': True, 'cases': counts,
            'terminal_energy_synthesized': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    write_json(args.output, audit(args.results))
