#!/usr/bin/env python3
"""Recheck saved DATA-01 deliverables against raw files, not summary booleans.

Does not run the engine or replace original stage measurements. Raises on a
mismatch and writes a compact report only after all checks have passed.
"""
import argparse
import collections
import hashlib
import json
from pathlib import Path
from join_state_commands import player_teams_from_script, read_jsonl


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    value = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''):
            value.update(block)
    return value.hexdigest()


def identity(command):
    return command['packet_index'], command['command_index']


def audit_run(run, transitions=None):
    artifacts = json.loads((run/'artifacts.json').read_text())
    # Publication adds gzip copies beside the original measured outputs.
    # Only those named distribution copies are outside the historical stage size.
    publication_copies = {run/(name+'.gz') for name in artifacts if name.endswith('.jsonl')}
    for name, record in artifacts.items():
        path = run/name
        require(path.stat().st_size == record['bytes'], f'{run}: wrong size {name}')
        require(digest(path) == record['sha256'], f'{run}: wrong SHA-256 {name}')
    decoder = json.loads((run/'decoded/summary.json').read_text())
    manifest = json.loads((run/'manifest.json').read_text())
    end = manifest['expected_end_frame']
    players = player_teams_from_script(run/'decoded/startscript.txt')
    commands = list(read_jsonl(run/'decoded/commands.jsonl'))
    expected = [c for c in commands if 0 < c['frame'] <= end and c['player_id'] in players]
    predecessors = {(players[c['player_id']], c['frame']-1) for c in expected}
    scenes = {}
    if transitions is not None:
        kinds = ('construction', 'group_movement', 'combat', 'death', 'visibility')
        scenes = {kind: json.loads((transitions/(kind+'.json')).read_text()) for kind in kinds}
    scene_keys = {(row['viewTeam'], row['frame']) for scene in scenes.values() for row in scene['records']}
    needed = predecessors | scene_keys
    snapshots = {}
    frames = collections.defaultdict(set)
    rows = collections.Counter()
    for row in read_jsonl(run/'data/bar_state_frames.jsonl'):
        key = row['viewTeam'], row['frame']
        require(key[1] not in frames[key[0]], f'{run}: duplicate frame {key}')
        require(row['phase'] == 'GameFrame', f'{run}: wrong phase')
        frames[key[0]].add(key[1]); rows[key[0]] += 1
        if key in needed:
            snapshots[key] = row
    for team in set(players.values()):
        require(frames[team] == set(range(end+1)), f'{run}: incomplete team {team}')
    require(len(snapshots) == len(needed), f'{run}: missing predecessor observation')
    pairs = list(read_jsonl(run/'paired/state_command_pairs.jsonl'))
    require(len(pairs) == len(expected), f'{run}: wrong pair count')
    for pair, command in zip(pairs, expected):
        team = players[command['player_id']]
        before = snapshots[(team, command['frame']-1)]
        require(pair['action'] == command, f'{run}: changed/reordered source command')
        require(pair['state_frame'] == command['frame']-1 and pair['action_frame'] == command['frame'], f'{run}: wrong causal frames')
        require(pair['player_id'] == command['player_id'] and pair['view_team'] == team, f'{run}: wrong player/team')
        require(pair['state_phase'] == before['phase'] and pair['state'] == before['state'], f'{run}: changed source observation')
    grouped = []
    group_count = 0
    group_keys = set()
    for group in read_jsonl(run/'paired/state_action_groups.jsonl'):
        group_count += 1
        key = group['player_id'], group['action_frame']
        require(key not in group_keys, f'{run}: duplicate action group')
        group_keys.add(key)
        before = snapshots[(players[key[0]], key[1]-1)]
        require(group['state_frame'] == key[1]-1 and group['state'] == before['state'], f'{run}: wrong group observation')
        require([identity(c) for c in group['actions']] == sorted(identity(c) for c in group['actions']), f'{run}: reordered within-frame commands')
        for command in group['actions']:
            require((command['player_id'], command['frame']) == key, f'{run}: wrong grouped command')
            grouped.append(command)
    require(sorted(grouped, key=identity) == expected, f'{run}: grouped commands lost or duplicated')
    outcomes = list(read_jsonl(run/'paired/command_outcomes.jsonl'))
    require([r['action'] for r in outcomes] == commands, f'{run}: outcomes do not conserve source commands')
    require([r['action'] for r in outcomes if r['outcome'] == 'paired'] == expected, f'{run}: incorrect outcome classification')
    events = list(read_jsonl(run/'data/bar_state_command_widget.jsonl'))
    completion = [e for e in events if e['kind'] == 'completion']
    require(len(completion) == 1, f'{run}: completion count')
    require(completion[0]['sampledFrames'] == end+1 and completion[0]['lastFrame'] == end, f'{run}: wrong completion count/endpoint')
    callbacks = [e for e in events if e['kind'] == 'command']
    require(len(callbacks) == completion[0]['diagnosticEvents'], f'{run}: callback accounting')
    if manifest['mode'] == 'complete_match':
        require(end == decoder['gameover_messages'][0]['frame'], f'{run}: wrong independently decoded endpoint')
        game_over = [e for e in events if e['kind'] == 'game_over']
        require(len(game_over) == 1 and game_over[0]['frame'] == completion[0]['gameOverFrame'], f'{run}: absent/inconsistent game-over evidence')
    packets = {packet['packet_index']: packet for packet in read_jsonl(run/'decoded/command_packets.jsonl')}
    originals = {identity(command): command for command in commands}
    for kind, scene in scenes.items():
        command = scene.get('command')
        require(command is not None, f'{kind}: missing contextual original order')
        require(originals[identity(command)] == command, f'{kind}: changed original order')
        require(scene['original_packet'] == packets[command['packet_index']], f'{kind}: changed original packet')
        pair_team = players[command['player_id']]
        require(scene['paired_state_frame'] == command['frame']-1 and scene['paired_view_team'] == pair_team, f'{kind}: wrong earlier player view')
        require(any(row['viewTeam'] == pair_team and row['frame'] == command['frame']-1 for row in scene['records']), f'{kind}: missing earlier observation excerpt')
        for excerpt in scene['records']:
            source = snapshots[(excerpt['viewTeam'], excerpt['frame'])]
            source_units = source['state']['units']
            source_units = source_units if isinstance(source_units, list) else []
            selected = [u for u in source_units if u['id'] in excerpt['selectedUnitIDs']]
            require(excerpt['units'] == selected, f'{kind}: changed unit excerpt')
            require(excerpt['resources'] == source['state']['resources'] and excerpt['phase'] == source['phase'], f'{kind}: changed resources/phase')
            require(excerpt['omitted_units'] == len(source_units)-len(selected), f'{kind}: wrong omitted-unit count')
            require(excerpt['auditOnly'] == (excerpt['viewTeam'] != scene['team']), f'{kind}: incorrect privileged-view label')
        for event in scene.get('audit_events', []):
            require(event in events, f'{kind}: missing original audit event')
    metrics = json.loads((run/'metrics.json').read_text())
    for stage, folder in (('decode', 'decoded'), ('playback', 'data'), ('join', 'paired')):
        measured = json.loads((run/(stage+'-metrics.json')).read_text())
        for field in ('wall_seconds', 'user_seconds', 'system_seconds', 'peak_rss_kib', 'exit_status', 'process_returncode'):
            require(metrics[stage][field] == measured[field], f'{run}: changed original measurement {stage}/{field}')
        require(measured['exit_status'] == measured['process_returncode'] == 0, f'{run}: failed stage')
        size = sum(p.stat().st_size for p in (run/folder).rglob('*')
                   if p.is_file() and not p.is_symlink() and p not in publication_copies)
        require(size == metrics[stage]['output_bytes'], f'{run}: output byte count differs for {stage}')
    return {'artifact_files_verified': len(artifacts), 'frames_by_team': dict(rows),
            'source_commands': len(commands), 'pairs_checked_against_originals': len(pairs),
            'groups_checked': group_count, 'distinct_predecessor_snapshots_checked': len(predecessors),
            'transition_examples_checked_against_raw_files': len(scenes),
            'transition_source_snapshots_checked': len(scene_keys),
            'stage_measurements_match_original_files': True, 'output_byte_counts_recomputed': True}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--runs', type=Path, default=Path('output/data-01'))
    p.add_argument('--out', type=Path, default=Path('evidence/data-01/final-audit.json'))
    a = p.parse_args()
    report = {'passed': True, 'method': 'Rehash artifacts, recompute raw frame sets, compare every pair/group to original commands and source observations, and reconcile original measurements.',
              'runs': {name: audit_run(a.runs/name, a.out.parent/'transitions' if name == 'full-a' else None)
                       for name in ('baseline', 'full-a', 'full-b')}}
    a.out.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
