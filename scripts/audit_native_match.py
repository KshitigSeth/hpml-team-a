"""Independently audit full native states and original requested-action references."""
from collections import Counter, defaultdict
from itertools import zip_longest
import json

from join_state_commands import player_teams_from_script, read_jsonl
from run_data01 import sha256
from run_data05_match import capture_state_path, require
from state_stream import iter_states


def audit_native_capture(run, mapping_path=None):
    states = capture_state_path(run)
    decoded = json.loads((run / 'decoded/summary.json').read_text())
    mapping = player_teams_from_script(mapping_path or run / 'decoded/startscript.txt')
    end = int(decoded['gameover_messages'][0]['frame'])
    commands = list(read_jsonl(run / 'decoded/commands.jsonl'))
    expected = [c for c in commands if 0 < c['frame'] <= end and c['player_id'] in mapping]
    needed = {(mapping[c['player_id']], c['frame']-1) for c in expected}
    phases = {}
    for row in iter_states(states):
        key = row['viewTeam'], row['frame']
        if key in needed:
            require(key not in phases, 'duplicate source predecessor')
            phases[key] = row['phase']
    require(needed.issubset(phases), 'absent source predecessor')
    summary = json.loads((run / 'paired/pairing_summary.json').read_text())
    storage = summary['state_storage']
    require(storage['format'] == 'state-reference-v1' and storage['key'] == ['view_team', 'state_frame'] and
            (run / 'paired' / storage['source']).resolve() == states.resolve() and
            storage['source_sha256'] == sha256(states), 'wrong reference source path/hash')
    groups = defaultdict(list)
    for pair, command in zip_longest(read_jsonl(run / 'paired/state_command_pairs.jsonl'), expected):
        require(pair is not None and command is not None, 'missing or extra pair')
        require(pair['action'] == command, 'changed or reordered original command')
        key = mapping[command['player_id']], command['frame']-1
        require(pair['state_ref'] == list(key) and pair['state_frame'] == key[1] and
                pair['action_frame'] == command['frame'] and pair['view_team'] == key[0] and
                pair['player_id'] == command['player_id'] and pair['state_phase'] == phases[key] == 'GameFrame',
                'wrong pair perspective/frame/phase')
        require('state' not in pair, 'ambiguous embedded/reference observation')
        groups[(command['player_id'], command['frame'])].append(command)
    seen = set()
    for group in read_jsonl(run / 'paired/state_action_groups.jsonl'):
        key = group['player_id'], group['action_frame']
        require(key not in seen and key in groups, 'duplicate or extra action group')
        seen.add(key)
        require(group['actions'] == groups[key], 'changed or reordered group')
        source = mapping[key[0]], key[1]-1
        require(group['state_ref'] == list(source) and group['state_frame'] == source[1] and
                group['view_team'] == source[0] and group['state_phase'] == phases[source] == 'GameFrame',
                'wrong group perspective/frame/phase')
    require(seen == set(groups), 'missing action group')
    outcomes = Counter()
    for row, command in zip_longest(read_jsonl(run / 'paired/command_outcomes.jsonl'), commands):
        require(row is not None and command is not None and row['action'] == command, 'outcome conservation failed')
        reason = ('pregame_or_frame_zero' if command['frame'] <= 0 else
                  'after_match_endpoint' if command['frame'] > end else
                  'unmapped_player' if command['player_id'] not in mapping else 'paired')
        require(row['outcome'] == reason, 'incorrect command outcome')
        outcomes[reason] += 1
    completion, gameover, callbacks = [], [], 0
    for event in read_jsonl(run / 'data/bar_state_command_widget.jsonl'):
        if event['kind'] == 'completion':completion.append(event)
        elif event['kind'] == 'game_over':gameover.append(event)
        elif event['kind'] == 'command':callbacks += 1
    require(len(completion) == len(gameover) == 1, 'missing/duplicate completion or actual GameOver')
    complete = completion[0]
    require(complete['complete'] and complete['reason'] == 'game_over' and complete['fullMatch'], 'incomplete game')
    require(complete['firstFrame'] == 0 and complete['sampledFrames'] == end+1 and complete['lastFrame'] == end,
            'wrong capture endpoint/count')
    require(complete['gameOverFrame'] == gameover[0]['frame'], 'GameOver evidence mismatch')
    require(complete['diagnosticEventsDropped'] == 0 and complete['diagnosticEvents'] == callbacks and
            complete['gapCount'] == complete['skippedVisibilityFrames'] == 0, 'dropped callbacks or skipped frames')
    return {'passed': True, 'source_commands': len(commands), 'pairs_verified': len(expected),
            'groups_verified': len(groups), 'predecessors_verified': len(needed),
            'original_packet_order_preserved': True, 'player_to_team': mapping,
            'actual_gameover_frame': gameover[0]['frame'], 'recorded_endpoint_frame': end,
            'state_source_sha256': storage['source_sha256'], 'outcomes': dict(outcomes)}
