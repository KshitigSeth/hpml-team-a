#!/usr/bin/env python3
"""Restore published native benchmark bytes and independently check DATA contracts."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import statistics
import subprocess

from benchmark_capture import audit_references
from data05_resource_guard import require_capture_budget
from join_state_commands import player_teams_from_script, read_jsonl
from native_capture_benchmark import MODES, action_windows, compare_canonical, state_path
from native_state_stream import canonical_engine
from restore_data05 import restore_file, safe_path
from run_data01 import sha256
from run_data05_match import ROOT, require, save


def check_actions(root, mode):
    commands = list(read_jsonl(root / 'commands.jsonl'))
    mapping = player_teams_from_script(root / 'player_teams.txt')
    paired = root / ('paired-' + mode)
    pairs = list(read_jsonl(paired / 'state_command_pairs.jsonl'))
    require([p['action'] for p in pairs] == commands, 'Original requested commands changed, dropped or reordered')
    expected = defaultdict(list)
    for pair in pairs:
        command = pair['action']
        require(pair['state_frame'] == command['frame']-1 and pair['state_phase'] == 'GameFrame', 'Noncausal or wrong-phase action')
        require(pair['view_team'] == mapping[command['player_id']], 'Wrong action perspective')
        expected[(command['player_id'], command['frame'])].append(command)
    actual = {}
    for group in read_jsonl(paired / 'state_action_groups.jsonl'):
        key = group['player_id'], group['action_frame']
        require(key not in actual, 'Duplicate requested-action group')
        require(group['state_frame'] == key[1]-1 and group['state_phase'] == 'GameFrame' and
                group['view_team'] == mapping[key[0]], 'Wrong group perspective/frame/phase')
        actual[key] = group['actions']
    require(actual == expected, 'Requested-action groups changed or reordered')
    outcomes = list(read_jsonl(paired / 'command_outcomes.jsonl'))
    require([o['action'] for o in outcomes] == commands and all(o['outcome'] == 'paired' for o in outcomes),
            'Section outcome accounting differs from original commands')
    return {'passed': True, 'original_requests': len(commands), 'ordered_groups': len(actual),
            'original_packet_command_indices_recipients_options_preserved': True,
            'alignment': 'GameFrame F-1; requested commands, no inferred execution or wait labels'}


def verify(evidence, restored, out):
    profile = require_capture_budget()
    require(not out.exists(), 'Verification reports are immutable; use a fresh path')
    manifest = json.loads((evidence / 'manifest.json').read_text())
    results = json.loads((evidence / 'results.json').read_text())
    runs = json.loads((evidence / 'runs.json').read_text())
    release = evidence / 'release'
    index = json.loads((release / 'index.json').read_text())
    require(results['passed'] and sha256(release / 'index.json') == results['publication_index_sha256'], 'Acceptance/index mismatch')
    require(len(index['files']) == results['files_published'], 'Missing published files')
    for name, record in index['files'].items():
        restore_file(release, safe_path(restored, name), record)
    require(sha256(restored / 'replay.sdfz') == manifest['replay_sha256'], 'Frozen replay changed')
    first, last = manifest['first_frame'], manifest['last_frame']
    checks = [compare_canonical(state_path(restored, 'compact', i), state_path(restored, mode, i), first, last)
              for i in range(1, manifest['repetitions']+1) for mode in MODES[1:]]
    if manifest['repetitions'] == 2:
        checks += [compare_canonical(state_path(restored, mode, 1), state_path(restored, mode, 2), first, last) for mode in MODES]
    references = {m: audit_references(restored / 'paired-compact', restored / ('paired-'+m),
                                     state_path(restored, m, 1), canonical_engine) for m in MODES[1:]}
    for mode in MODES[1:]:
        paired = restored / ('paired-'+mode)
        storage = json.loads((paired / 'pairing_summary.json').read_text())['state_storage']
        source = state_path(restored, mode, 1)
        require((paired / storage['source']).resolve() == source.resolve() and
                storage['source_sha256'] == sha256(source) and storage['key'] == ['view_team', 'state_frame'],
                'Reference source identity/path/hash mismatch')
    actions = {m: check_actions(restored, m) for m in MODES}
    windows = action_windows(read_jsonl(restored / 'commands.jsonl'), first)
    require(windows == results['action_window_checks'], 'Action-window report differs')
    callback_baseline = None
    for run in runs:
        directory = restored / run['name']
        actual = json.loads((directory / 'data/capture_profile.json').read_text())
        require(actual == run['profile'], 'Capture profile differs from original')
        require(actual['frames'] == last-first+1 and actual['reason'] == 'frame_limit', 'Incomplete section')
        require(json.loads((directory / 'playback-metrics.json').read_text())['exit_status'] == 0 and
                json.loads((directory / 'engine-audit.json').read_text())['compatible'], 'Capture/runtime audit failed')
        diagnostics = list(read_jsonl(directory / 'data/bar_state_command_widget.jsonl'))
        callbacks = canonical_engine([e for e in diagnostics if e['kind'] in ('command', 'unit_destroyed', 'game_over')])
        if callback_baseline is None:callback_baseline = callbacks
        require(callbacks == callback_baseline, 'Transport changed diagnostic callbacks')
        completions = [e for e in diagnostics if e['kind'] == 'completion']
        require(len(completions) == 1 and completions[0]['reason'] == 'frame_limit' and
                completions[0]['sampledFrames'] == last-first+1 and
                completions[0]['diagnosticEventsDropped'] == completions[0]['skippedVisibilityFrames'] == completions[0]['gapCount'] == 0,
                'Incomplete diagnostic/frame coverage')
        mode = run['mode'];repetition = int(run['name'].rsplit('-', 1)[1])
        require(state_path(restored, mode, repetition).stat().st_size == results['exact_state_bytes'][run['name']], 'State byte count differs')
    for mode in MODES:
        for field, value in results['median_profiles'][mode].items():
            require(value == statistics.median(r['profile'][field] for r in runs if r['mode'] == mode), 'Timing summary differs')
    for path, expected in manifest['source_sha256'].items():
        source = subprocess.check_output(['git', 'show', manifest['source_commit'] + ':' + path], cwd=ROOT)
        require(hashlib.sha256(source).hexdigest() == expected, 'Capture source commit/hash mismatch')
    summary = {'passed': True,
               'git_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
               'git_origin': subprocess.check_output(['git', 'remote', 'get-url', 'origin'], cwd=ROOT, text=True).strip(),
               'publication_index_sha256': sha256(release / 'index.json'),
               'files_restored_and_sha256_verified': len(index['files']),
               'original_bytes_verified': sum(f['bytes'] for f in index['files'].values()),
               'section_checks': checks, 'reference_checks': references, 'original_action_checks': actions,
               'action_window_checks': windows, 'diagnostic_callbacks_equal': True,
               'capture_source_hashes_verified': len(manifest['source_sha256']),
               'resource_profile': profile,
               'scope': 'Restored original bytes, exact engine-float32 observations, all original requested actions and diagnostic callbacks; no full-match or DATA03 certification claim.'}
    save(out, summary)
    print(json.dumps({k:summary[k] for k in ('passed','git_commit','files_restored_and_sha256_verified','original_bytes_verified')}), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--restored', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    verify(args.evidence, args.restored, args.out)
