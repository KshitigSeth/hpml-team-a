#!/usr/bin/env python3
"""Restore the committed gzip deliverables and verify original artifact hashes."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parents[1] / 'output/data-01'


def verify(path, expected):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    if path.stat().st_size != expected['bytes'] or digest.hexdigest() != expected['sha256']:
        raise ValueError(f'Original size/SHA-256 mismatch: {path}')


def restore(archive, target, expected):
    if target.exists():
        verify(target, expected)
        return
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix='.data01-', delete=False) as output:
            temporary = Path(output.name)
            with gzip.open(archive, 'rb') as source:
                for block in iter(lambda: source.read(1024 * 1024), b''):
                    output.write(block)
        verify(temporary, expected)
        # Publish only complete verified data, without overwriting an existing file.
        os.link(temporary, target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', choices=('baseline', 'full-a', 'full-b'),
                        help='Restore one run; by default restore all three.')
    args = parser.parse_args()
    count = 0
    for name in (args.run,) if args.run else ('baseline', 'full-a', 'full-b'):
        run = ROOT / name
        manifest = json.loads((run / 'artifacts.json').read_text())
        for relative, expected in manifest.items():
            if not relative.endswith('.jsonl'):
                continue
            target = run / relative
            restore(Path(str(target) + '.gz'), target, expected)
            print(f'Verified {name}/{relative}')
            count += 1
    print(f'{count} JSONL deliverables restored or already verified.')


if __name__ == '__main__':
    main()
