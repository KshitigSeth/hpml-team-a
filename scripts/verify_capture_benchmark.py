#!/usr/bin/env python3
"""Verify a retrieved benchmark's original bytes, observations and references."""
import argparse
import json
from pathlib import Path
import statistics
import subprocess

from benchmark_capture import audit_references, compare_states
from data05_resource_guard import require_capture_budget
from restore_data05 import restore_file, safe_path
from run_data01 import sha256
from run_data05_match import ROOT, require, save


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', type=Path, default=ROOT / 'evidence/capture-benchmark/v3')
    parser.add_argument('--restored', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    profile = require_capture_budget()
    require(not args.out.exists(), 'Verification reports are immutable; use a fresh path')
    manifest = json.loads((args.evidence / 'manifest.json').read_text())
    results = json.loads((args.evidence / 'results.json').read_text())
    runs = json.loads((args.evidence / 'runs.json').read_text())
    release = args.evidence / 'release'
    index = json.loads((release / 'index.json').read_text())
    require(results['passed'] and sha256(release / 'index.json') == results['publication_index_sha256'], 'Benchmark acceptance/index mismatch')
    require(len(index['files']) == results['published_original_files'], 'Missing published files')
    for name, record in index['files'].items():
        restore_file(release, safe_path(args.restored, name), record)
    checks = []
    for i in range(1, manifest['repetitions'] + 1):
        checks.append(compare_states(args.restored / f'legacy-{i}/data/bar_state_frames.jsonl',
            args.restored / f'compact-{i}/data/bar_state_frames.compact.jsonl', manifest['first_frame'], manifest['last_frame']))
    references = audit_references(args.restored / 'paired-embedded', args.restored / 'paired-reference',
                                 args.restored / 'compact-1/data/bar_state_frames.compact.jsonl')
    for run in runs:
        actual = json.loads((args.restored / run['name'] / 'data/capture_profile.json').read_text())
        require(actual == run['profile'], 'Profile report differs from original file')
    for path, expected in manifest['source_sha256'].items():
        source = subprocess.check_output(['git', 'show', manifest['source_commit'] + ':' + path], cwd=ROOT)
        import hashlib
        require(hashlib.sha256(source).hexdigest() == expected, 'Recorded source revision/hash mismatch')
    summary = {'passed': True, 'git_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
               'git_origin': subprocess.check_output(['git', 'remote', 'get-url', 'origin'], cwd=ROOT, text=True).strip(),
               'publication_index_sha256': sha256(release / 'index.json'),
               'files_restored_and_sha256_verified': len(index['files']),
               'original_bytes_verified': sum(f['bytes'] for f in index['files'].values()),
               'section_checks': checks, 'reference_check': references,
               'capture_source_hashes_verified': len(manifest['source_sha256']),
               'resource_profile': profile,
               'scope': 'Fresh retrieval and lossless byte restoration, exact section observation comparisons and source reference resolution. Does not rerun engine timing.'}
    save(args.out, summary)
    print(json.dumps({k: v for k, v in summary.items() if k not in ('resource_profile', 'section_checks')}), flush=True)


if __name__ == '__main__':
    main()
