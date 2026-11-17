#!/usr/bin/env python3
"""Audit capture completeness against independently decoded replay bounds."""
import argparse
import collections
import json
import math
from pathlib import Path
from join_state_commands import player_teams_from_script, read_jsonl
from state_stream import iter_states


def ranges(values):
    result = []
    for value in sorted(values):
        if result and value == result[-1][1] + 1:
            result[-1][1] = value
        else:
            result.append([value, value])
    return result


def validation_rows(path):
    try:
        yield from iter_states(path)
    except (ValueError, KeyError, TypeError) as error:
        yield error


def validate(states, diagnostics, decoded, startscript, paired=None, expected_end=None):
    replay = json.loads(decoded.read_text())
    end = expected_end if expected_end is not None else replay['gameover_messages'][0]['frame']
    players = player_teams_from_script(startscript)
    seen = collections.defaultdict(set)
    counts = collections.Counter()
    duplicates = collections.defaultdict(list)
    disorder = collections.Counter()
    previous = {}
    malformed = []
    for number, row in enumerate(validation_rows(states), 1):
        try:
            if isinstance(row, Exception):raise row
            if row.get('kind') != 'state':
                raise ValueError('non-state row in state file')
            team, frame = row['viewTeam'], row['frame']
            if not isinstance(team, (int, float)) or int(team) != team:
                raise ValueError('invalid team')
            if not isinstance(frame, (int, float)) or int(frame) != frame:
                raise ValueError('invalid frame')
            if row['phase'] != 'GameFrame' or not isinstance(row['state'], dict):
                raise ValueError('invalid phase/state')
            # Recoil's Lua numeric configuration exports single-precision seconds.
            # Frames are authoritative; permit only float32-scale timestamp rounding.
            if row['state']['teamID'] != team or not math.isclose(row['timeSeconds'], frame/30, rel_tol=2**-23, abs_tol=1e-12):
                raise ValueError('inconsistent team/time')
            if frame in seen[team]:
                duplicates[team].append(frame)
            if team in previous and frame <= previous[team]:
                disorder[team] += 1
            previous[team] = frame
            seen[team].add(frame)
            counts[team] += 1
        except (ValueError, KeyError, TypeError) as error:
            malformed.append({'line': number, 'error': str(error)})
    reports = {}
    for team in sorted(set(seen) | set(players.values())):
        frames = seen[team]
        missing = set(range(end+1)) - frames
        extra = frames - set(range(end+1))
        reports[team] = {'human_players': [p for p, t in players.items() if t == team],
                         'expected_frames': end+1, 'observed_rows': counts[team],
                         'unique_frames': len(frames), 'first_frame': min(frames, default=None),
                         'last_frame': max(frames, default=None),
                         'missing_frames': len(missing), 'missing_ranges': ranges(missing),
                         'duplicate_frames': duplicates[team], 'out_of_order_rows': disorder[team],
                         'extra_ranges': ranges(extra)}
    events = list(read_jsonl(diagnostics))
    completions = [x for x in events if x.get('kind') == 'completion']
    completion = completions[-1] if completions else None
    errors = []
    for team in set(players.values()):
        rec = reports[team]
        if rec['missing_frames'] or rec['duplicate_frames'] or rec['out_of_order_rows'] or rec['extra_ranges']:
            errors.append(f'invalid human-team frame coverage: {team}')
    if malformed:
        errors.append('malformed state rows')
    if len(completions) != 1 or completion['firstFrame'] != 0 or completion['lastFrame'] != end:
        errors.append('missing, duplicate or wrong-endpoint completion')
    if expected_end is None and (not completion or not completion.get('complete') or completion['reason'] != 'game_over'):
        errors.append('capture did not complete a game')
    if completion and (completion.get('gapCount') or completion.get('skippedVisibilityFrames')):
        errors.append('exporter skipped frames')
    pairing = json.loads(paired.read_text()) if paired else None
    if pairing:
        if pairing['command_records_accounted_for'] != replay['decoded_command_records']:
            errors.append('decoded command accounting mismatch')
        bad = sum(pairing['command_outcomes'].get(k, 0) for k in ('missing_predecessor_state', 'unmapped_player'))
        if bad:
            errors.append('unexplained command joins')
        if not pairing['all_states_strictly_before_actions']:
            errors.append('noncausal join')
    return {'valid': not errors, 'errors': errors, 'expected_first_frame': 0,
            'expected_last_frame': end, 'endpoint_source': 'explicit short-capture endpoint' if expected_end is not None else 'decoded first GAMEOVER packet',
            'decoded_gameover_messages': replay['gameover_messages'],
            'decoded_last_replay_frame': replay['last_sim_frame'],
            'time_seconds_validation': 'Frames authoritative; float32 relative rounding bound 2^-23, absolute floor 1e-12 for Lua serialization. Capture comparison still exact.',
            'player_to_team': players, 'teams': reports, 'malformed_rows': malformed,
            'completion': completion, 'pairing': pairing}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for key in ('states', 'diagnostics', 'decoded', 'startscript', 'out'):
        p.add_argument('--'+key, type=Path, required=True)
    p.add_argument('--paired', type=Path)
    p.add_argument('--expected-end', type=int)
    a = p.parse_args()
    report = validate(a.states, a.diagnostics, a.decoded, a.startscript, a.paired, a.expected_end)
    a.out.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'valid': report['valid'], 'errors': report['errors']}))
    raise SystemExit(not report['valid'])
