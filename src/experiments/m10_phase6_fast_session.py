"""Bounded parallel read-only hashing for the unchanged Phase 6 session runner.

Only file hashing is parallelized; simulation, detectors and routing are serial.
The snapshot schema, SHA-256 algorithm and exclusion semantics are unchanged.
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path

from src.experiments import m10_phase6, m10_phase6_session


def snapshot(root: Path, exclude: Path) -> dict[str, str]:
    paths = []
    for directory, dirs, files in os.walk(root):
        base = Path(directory)
        dirs[:] = [name for name in dirs if name != '.git' and not (base/name).is_relative_to(exclude)]
        paths.extend(base/name for name in files)

    def digest(path):
        with path.open('rb') as stream:
            value = hashlib.file_digest(stream, 'sha256').hexdigest()
        return path.relative_to(root).as_posix(), value

    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(pool.map(digest, paths))


if __name__ == '__main__':
    m10_phase6.snapshot = snapshot
    m10_phase6_session.snapshot = snapshot
    m10_phase6_session.main()
