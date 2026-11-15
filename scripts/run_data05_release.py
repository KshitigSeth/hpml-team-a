#!/usr/bin/env python3
"""Run exactly the frozen first 20, with bounded workers and explicit DATA-01 reuse."""
import argparse
import csv
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from run_data01 import sha256
from run_data05_match import ROOT, audit_capture, require, save
from join_state_commands import player_teams_from_script
from validate_match import validate
from data05_resource_guard import require_capture_budget
from checkpoint_data05 import checkpoint_match

DATA01 = 'd2b6b16a453a0b1db4c263d5aa0bc683'


def reuse_data01(row, destination):
    source = ROOT / 'output/data-01/full-a'
    destination.mkdir(parents=True, exist_ok=False)
    paths = ['data/bar_state_frames.jsonl', 'data/bar_state_command_widget.jsonl',
             'decoded/command_packets.jsonl', 'decoded/commands.jsonl', 'decoded/summary.json',
             'decoded/startscript.txt', 'paired/state_command_pairs.jsonl',
             'paired/state_action_groups.jsonl', 'paired/command_outcomes.jsonl',
             'paired/pairing_summary.json', 'metrics.json', 'engine-audit.json',
             'decode-metrics.json', 'playback-metrics.json', 'join-metrics.json']
    original = json.loads((source / 'artifacts.json').read_text())
    for name in paths:
        path = source / name
        if name in original:
            require(sha256(path) == original[name]['sha256'], f'changed DATA-01 artifact {name}')
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        os.link(path, target)
    mapping = player_teams_from_script(source / 'decoded/startscript.txt')
    (destination / 'player_teams.txt').write_text('[game]\n{\n' + ''.join(f'  [player{p}] {{ team={t}; spectator=0; }}\n' for p, t in sorted(mapping.items())) + '}\n')
    manifest = json.loads((source / 'manifest.json').read_text())
    manifest.update(split=row['split'], reuse=True, reused_capture='output/data-01/full-a',
                    reused_capture_commit='8d6792b9c5b8b482e796d218863a93088865dcc5',
                    reused_manifest_sha256=sha256(source / 'manifest.json'),
                    map_name=row['map_name'], game_version=row['game_version'])
    save(destination / 'manifest.json', manifest)
    validation = validate(destination / 'data/bar_state_frames.jsonl', destination / 'data/bar_state_command_widget.jsonl', destination / 'decoded/summary.json', destination / 'decoded/startscript.txt', destination / 'paired/pairing_summary.json')
    save(destination / 'validation.json', validation)
    require(validation['valid'], 'reused capture failed coverage validation')
    independent = audit_capture(destination)
    save(destination / 'independent-audit.json', independent)
    engine = json.loads((destination / 'engine-audit.json').read_text())
    require(engine['compatible'], 'reused capture failed engine compatibility')
    status = {'replay_id': row['replay_id'], 'split': row['split'], 'complete': True,
              'reuse': True, 'source': 'output/data-01/full-a', 'verified_unix': time.time(),
              'stages': {'download': 'passed', 'engine': 'runtime_verified', 'game': 'runtime_verified',
                         'map': 'runtime_verified', 'decode': 'passed', 'playback': 'reused_verified',
                         'extraction': 'reused_verified', 'validation': 'passed'}}
    save(destination / 'status.json', status)
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, default=1, help='Exactly one worker: foreground WSL/VSCode responsiveness takes priority.')
    parser.add_argument('--runs', type=Path, default=ROOT / 'output/data-05/runs')
    parser.add_argument('--order', choices=('shortest-first', 'longest-first'), default='longest-first',
                        help='After the successful pilot, longest-first reduces the final long-job tail.')
    args = parser.parse_args()
    require(args.workers == 1, 'parallel captures are disabled after WSL/VSCode instability; use --workers 1')
    resource_profile = require_capture_budget()
    lock = (ROOT / 'output/data-05/capture.lock').open('w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as error:
        raise RuntimeError('Another DATA-05 pipeline already holds the single-capture lock') from error
    save(ROOT / 'evidence/data-05/completion/resource-profile.json', resource_profile)
    rows = list(csv.DictReader((ROOT / 'evidence/data-05/v0_matches.csv').open()))
    require(len(rows) == len({r['replay_id'] for r in rows}) == 20, 'frozen selection must contain exactly 20 distinct matches')
    args.runs.mkdir(parents=True, exist_ok=True)
    def process(row):
        run = args.runs / row['replay_id']
        if run.exists():
            status = json.loads((run / 'status.json').read_text()) if (run / 'status.json').exists() else {}
            require(status.get('complete') is True, f'incomplete existing run {run}; investigate instead of overwriting')
            require(status['replay_id'] == row['replay_id'], 'wrong saved run identity')
            return {'replay_id': row['replay_id'], 'status': 'already_validated'}
        if row['replay_id'] == DATA01:
            reuse_data01(row, run)
        else:
            command = [sys.executable, str(ROOT / 'scripts/run_data05_match.py'), row['replay_id'], '--out', str(run)]
            with (args.runs / (row['replay_id'] + '.driver.log')).open('w') as log:
                subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True)
        return {'replay_id': row['replay_id'], 'status': 'validated'}
    # Scheduling changes neither the frozen selection nor any split assignment.
    ordered = sorted(rows, key=lambda r: float(r['duration_s']), reverse=args.order == 'longest-first')
    outcomes = []
    for row in ordered:
        require_capture_budget()
        try:
            result = process(row)
            # Never overlap a live engine with parsing or compression.
            rid = row['replay_id']
            analysis = ROOT / 'evidence/data-05/completion/matches' / (rid + '.analysis.json')
            publication = ROOT / 'output/data-05/release/manifests' / (rid + '.json')
            report = ROOT / 'evidence/data-05/completion/matches' / (rid + '.run.json')
            if not analysis.exists():
                subprocess.run([sys.executable, str(ROOT / 'scripts/analyse_data05.py'), '--match', rid], check=True)
            if not publication.exists() or not report.exists():
                subprocess.run([sys.executable, str(ROOT / 'scripts/package_data05.py'), '--match', rid], check=True)
            checkpoint_match(row)
        except Exception as error:
            result = {'replay_id': row['replay_id'], 'status': 'failed', 'error': f'{type(error).__name__}: {error}'}
        outcomes.append(result)
        save(args.runs / 'batch-status.json', {'workers': 1, 'processing': 'serial engine, validation, analysis, archive', 'completed_tasks': len(outcomes), 'matches': outcomes})
        save(ROOT / 'evidence/data-05/completion/resource-profile.json', require_capture_budget())
        print(json.dumps(result), flush=True)
        # A resource or capture failure needs investigation, not an automatic
        # series of new heavy jobs on the user's workstation.
        require(result['status'] != 'failed', 'stopped after failed match; retained diagnostics require review')
    require(all(row['status'] != 'failed' for row in outcomes), 'some selected matches failed; inspect retained diagnostics')
    for script, flags in [('analyse_data05.py', ['--aggregate']), ('package_data05.py', ['--finalize']), ('report_data05.py', [])]:
        subprocess.run([sys.executable, str(ROOT / 'scripts' / script), *flags], check=True)


if __name__ == '__main__':
    main()
