"""Bounded final Phase 6 matrix after a validated, unchanged passing smoke."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.experiments import m10_phase6
from src.experiments.m10_phase1 import ROOT, write_json
from src.experiments.m10_phase6_fast_session import snapshot
from src.experiments.m10_phase6_session import verify, tests, report
from src.experiments.m10_phase6_battery_audit import audit


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--session-id', required=True)
    parser.add_argument('--smoke-run', type=Path, required=True)
    args = parser.parse_args()
    name = args.session_id
    if not name or any(not (c.isalnum() or c in '-_') for c in name):
        raise ValueError('Invalid session ID')
    smoke = args.smoke_run.resolve()
    validation = json.loads((smoke/'validation.json').read_text())
    if validation['failures'] or not validation['smoke_gate_passed']:
        raise ValueError('Smoke validation failed')
    session = ROOT.parent/'reports/m10_phase6'/name
    session.mkdir(parents=True, exist_ok=False)
    baseline = snapshot(ROOT.parent, session)
    write_json(session/'protected_before.json', baseline)
    m10_phase6.snapshot = snapshot
    out = None
    try:
        out = m10_phase6.run(ROOT/'config/m10_phase6.yaml', name+'_final', 'final', smoke)
        checks = verify(out)
        checks['battery_sampling'] = audit(out)
        write_json(session/'battery_sampling.json', checks.pop('battery_sampling'))
        test_results = tests(session, out)
        after = snapshot(ROOT.parent, session)
        preservation = {'protected_files': len(baseline),
                        'changed_or_missing': [p for p, digest in baseline.items() if after.get(p) != digest],
                        'scope': 'All pre-existing non-Git outer-workspace files, including completed smoke; no baseline exemptions'}
        write_json(session/'preservation_check.json', preservation)
        if preservation['changed_or_missing']:
            raise RuntimeError('Historical files changed')
        write_json(session/'evidence.json', {'results': str(out), 'smoke': str(smoke), 'verification': checks, 'tests': test_results})
        report(session, out, checks, test_results, preservation)
        print('SESSION_REPORT:', session/'SESSION_REPORT.md', flush=True)
    except Exception as exc:
        write_json(session/'blocker.json', {'type': type(exc).__name__, 'message': str(exc), 'output': str(out)})
        if not (session/'SESSION_REPORT.md').exists():
            with (session/'SESSION_REPORT.md').open('x', encoding='utf-8') as stream:
                stream.write(f'# Phase 6 final stopped\n\n{type(exc).__name__}: {exc}\n\nRetained without overwrite; no unsupported mitigation claim.\n')
        raise


if __name__ == '__main__':
    main()
