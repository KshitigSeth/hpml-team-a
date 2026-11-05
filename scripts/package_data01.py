#!/usr/bin/env python3
"""Package reviewed numeric evidence from two validated DATA-01 runs."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from compare_captures import compare

ROOT = Path(__file__).resolve().parents[1]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('first', type=Path)
    p.add_argument('second', type=Path)
    p.add_argument('--baseline', type=Path, required=True)
    p.add_argument('--out', type=Path, default=ROOT/'evidence/data-01')
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    for name, run in (('baseline', a.baseline), ('full-a', a.first), ('full-b', a.second)):
        validation = json.loads((run/'validation.json').read_text())
        engine = json.loads((run/'engine-audit.json').read_text())
        if not validation['valid'] or not engine['compatible']:
            raise ValueError(f'{run} did not pass validation')
        dest = a.out/name
        dest.mkdir(exist_ok=True)
        for file in ('manifest.json', 'metrics.json', 'artifacts.json', 'validation.json', 'engine-audit.json'):
            shutil.copy2(run/file, dest/file)
    comparison = {}
    for kind, file in (('states', 'data/bar_state_frames.jsonl'),
                       ('pairs', 'paired/state_command_pairs.jsonl'),
                       ('groups', 'paired/state_action_groups.jsonl'),
                       ('commands', 'decoded/commands.jsonl')):
        comparison[kind] = compare(a.first/file, a.second/file)
    (a.out/'repeat-comparison.json').write_text(json.dumps(comparison, indent=2)+'\n')
    if not all(x['equivalent'] for x in comparison.values()):
        raise ValueError('Independent captures differ: inspect repeat-comparison.json')
    subprocess.run([sys.executable, str(ROOT/'scripts/inspect_transitions.py'), str(a.first),
                    '--out', str(a.out/'transitions')], check=True)
    source_files = sorted([*ROOT.glob('scripts/*.py'), *ROOT.glob('lua/*.lua'), *ROOT.glob('tests/*.py'), ROOT/'scripts/run_replay.sh'])
    (a.out/'analysis-source-sha256.json').write_text(json.dumps({str(f.relative_to(ROOT)): hashlib.sha256(f.read_bytes()).hexdigest() for f in source_files}, indent=2)+'\n')
    print(f'Packaged evidence in {a.out}')


if __name__ == '__main__':
    main()
