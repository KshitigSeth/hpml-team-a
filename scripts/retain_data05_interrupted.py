#!/usr/bin/env python3
"""Retain named incomplete attempts after their execution handles are confirmed gone."""
import argparse
import json
import re
from pathlib import Path
import shutil
from run_data01 import sha256
from run_data05_match import ROOT, require, save


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('replay_ids', nargs='+')
    parser.add_argument('--confirmed-stopped', action='store_true', required=True,
                        help='Caller must verify the old process/session is absent first.')
    args = parser.parse_args()
    directory = ROOT / 'evidence/data-05/completion'
    snapshots = []
    for path in directory.glob('interrupted-attempts*.json'):
        match = re.fullmatch(r'interrupted-attempts(?:-v(\d+))?\.json', path.name)
        if match:
            snapshots.append((int(match.group(1) or 1), path))
    version, previous = max(snapshots, default=(0, None))
    evidence = directory / f'interrupted-attempts-v{version + 1}.json'
    result = json.loads(previous.read_text()) if previous else {'attempts': [], 'selection_unchanged': True}
    # Published snapshots are immutable; each invocation creates a new version.
    for rid in args.replay_ids:
        run = ROOT / 'output/data-05/runs' / rid
        require(run.exists(), 'named run does not exist')
        status = json.loads((run / 'status.json').read_text())
        require(not status.get('complete'), 'validated runs must never be moved')
        events = 0
        for line in (run / 'data/bar_state_command_widget.jsonl').open():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            events += row.get('kind') in ('completion', 'game_over')
        require(events == 0, 'termination evidence exists: investigate/resume validation before replaying')
        attempt = 1 + sum(a['replay_id'] == rid for a in result['attempts'])
        retained = ROOT / 'output/data-05/interrupted' / f'{rid}-attempt-{attempt}'
        require(not retained.exists(), 'retained attempt already exists')
        retained.parent.mkdir(parents=True, exist_ok=True)
        states = run / 'data/bar_state_frames.jsonl'
        record = {'replay_id': rid, 'observed_status': 'interrupted_incomplete_capture',
                  'source_status': status, 'retained_path': retained.relative_to(ROOT).as_posix(),
                  'completion_events': events, 'partial_states_bytes': states.stat().st_size,
                  'partial_states_sha256': sha256(states),
                  'handle_observation': 'Old execution handles confirmed missing; no completion evidence. Upstream interruption cause is not established.',
                  'observed_boot_id': Path('/proc/sys/kernel/random/boot_id').read_text().strip()}
        shutil.move(str(run), str(retained))
        result['attempts'].append(record)
        save(evidence, result)
        print(f'Retained incomplete attempt {rid}; validated captures unchanged.', flush=True)


if __name__ == '__main__':
    main()
