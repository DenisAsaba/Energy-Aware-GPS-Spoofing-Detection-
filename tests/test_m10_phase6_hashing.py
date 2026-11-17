"""Ensure faster preservation scans retain exact historical hash semantics."""
from pathlib import Path
import tempfile
import unittest

from src.experiments.m10_phase1 import snapshot as serial_snapshot
from src.experiments.m10_phase6_fast_session import snapshot


class HashParityTests(unittest.TestCase):
    def test_exact_snapshot_parity_and_git_output_exclusions(self):
        with tempfile.TemporaryDirectory(prefix='phase6_hash_') as tmp:
            root = Path(tmp)
            for name in ('a.bin', 'nested/b.bin', '.git/index', 'output/c.bin', '.git-checkpoint/retained.bin'):
                path = root/name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(bytes(range(256))*100)
            expected = serial_snapshot(root, root/'output')
            self.assertEqual(snapshot(root, root/'output'), expected)
            self.assertEqual(set(expected), {'a.bin', 'nested/b.bin', '.git-checkpoint/retained.bin'})
