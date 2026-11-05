#!/usr/bin/env python3
"""Select five evidence-backed transitions from an actual DATA-01 capture."""
import argparse
import collections
import json
from pathlib import Path
from join_state_commands import index_states, player_teams_from_script, read_jsonl


def units(row):
    value = row['state']['units']
    return {u['id']: u for u in value} if isinstance(value, list) else {}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('run', type=Path)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    players = player_teams_from_script(a.run/'decoded/startscript.txt')
    commands = list(read_jsonl(a.run/'decoded/commands.jsonl'))
    by_team = collections.defaultdict(list)
    for cmd in commands:
        if cmd['player_id'] in players:
            by_team[players[cmd['player_id']]].append(cmd)
    audit_records = list(read_jsonl(a.run/'data/bar_state_command_widget.jsonl'))
    deaths = {e['unitID']: e['frame'] for e in audit_records if e.get('kind') == 'unit_destroyed'}
    state_path = a.run/'data/bar_state_frames.jsonl'
    offsets, _ = index_states(state_path)
    last_frame = int(max(frame for _, frame in offsets))
    packets = {p['packet_index']: p for p in read_jsonl(a.run/'decoded/command_packets.jsonl')}
    source = state_path.open('rb')

    def fetch(team, frame):
        offset = offsets.get((team, frame))
        if offset is None:
            return None
        source.seek(offset)
        return json.loads(source.readline())

    found = {}
    previous = {}
    # Scan frames to distinguish appearance, completion, damage and disappearance.
    for row in read_jsonl(state_path):
        team, frame = int(row['viewTeam']), int(row['frame'])
        if team not in players.values():
            continue
        now = units(row)
        old = previous.get(team, {})
        for uid, unit in now.items():
            prior = old.get(uid)
            if 'construction' not in found and prior and unit['teamID'] == team and prior.get('buildProgress', 1) < 1 and unit.get('buildProgress') == 1:
                candidates = [c for c in by_team[team] if 0 < c['frame'] < frame and c['command_id'] == -unit['defID'] and len(c['params']) >= 3
                              and abs(c['params'][0]-unit['position'][0]) < 32 and abs(c['params'][2]-unit['position'][2]) < 32]
                if candidates:
                    cmd = candidates[-1]
                    first_seen = next((f for f in range(cmd['frame'], frame+1) if uid in units(fetch(team, f))), None)
                    found['construction'] = {'team': team, 'frame': frame, 'unit_ids': [uid], 'command': cmd, 'first_seen_frame': first_seen,
                        'observation': 'Own-unit buildProgress reaches 1 after an earlier matching build request at this location.',
                        'limitation': 'Location/type association is evidence of the construction sequence, not a general command execution proof.'}
            if 'combat' not in found and prior and frame > 1800 and unit['teamID'] == team and unit.get('health', 0) < prior.get('health', 0) and prior.get('buildProgress') == 1:
                candidates = [c for c in by_team[team] if 0 < c['frame'] < frame and uid in c['unit_ids'] and c['command_id'] in (16, 20)]
                if candidates:
                    found['combat'] = {'team': team, 'frame': frame, 'unit_ids': [uid], 'command': candidates[-1],
                        'observation': 'A completed own unit loses health; its preceding FIGHT/ATTACK request is included for context.',
                        'limitation': 'Health loss corroborates damage; these records alone do not identify the attacker or prove which order caused the encounter.'}
            if 'visibility' not in found and not prior and frame > 1800 and unit['teamID'] != team and unit.get('los', {}).get('los'):
                # Choose an entry followed by a nonfatal exit, not a new or dying enemy.
                owner_before = fetch(unit['teamID'], frame-1)
                owner_before_units = units(owner_before) if owner_before else {}
                if uid in owner_before_units:
                    for future in range(frame+1, min(frame+1800, last_frame)+1):
                        later = fetch(team, future)
                        if later and uid not in units(later):
                            owner = fetch(unit['teamID'], future)
                            if owner and uid in units(owner) and units(owner)[uid].get('health', 0) > 0 and deaths.get(uid, future+1) > future:
                                context = [c for c in by_team[unit['teamID']] if 0 < c['frame'] < frame and uid in c['unit_ids']]
                                found['visibility'] = {'team': team, 'frame': frame, 'exit_frame': future, 'unit_ids': [uid], 'command': context[-1] if context else None,
                                    'command_role': 'Owner request and owner F-1 input are privileged context, not a claim that this order caused visibility change.',
                                    'owner_team': unit['teamID'],
                                    'observation': 'Enemy enters the exported LOS view, then leaves it while still present in its owner view.',
                                    'limitation': 'Owner-view corroboration is privileged audit evidence. Disappearance from this LOS-only schema does not establish what radar or human memory retained.'}
                            break
        if 'death' not in found:
            for uid, unit in now.items():
                if uid in old and unit['teamID'] == team and old[uid].get('health', 0) > 0 and unit.get('health', 1) <= 0 and deaths.get(uid) in (frame-1, frame):
                    candidates = [c for c in by_team[team] if 0 < c['frame'] < frame and uid in c['unit_ids']]
                    removal = None
                    for future in range(frame+1, last_frame+1):
                        later = fetch(team, future)
                        if later and uid not in units(later):
                            removal = future
                            break
                    found['death'] = {'team': team, 'frame': frame, 'unit_ids': [uid], 'audit_death_frame': deaths[uid],
                        'removal_frame': removal, 'command': candidates[-1] if candidates else None,
                        'observation': 'Own-unit health crosses below zero after UnitDestroyed; removal from the unit list occurs later.',
                        'limitation': 'Dying units can persist during their death animation. The preceding order is context, not necessarily the cause of death.'}
                    break
        previous[team] = now
        if all(k in found for k in ('construction', 'combat', 'death', 'visibility')):
            break
    # Find a genuine multi-recipient movement with at least two moving recipients.
    for cmd in commands:
        if cmd['command_id'] not in (10, 16) or len(cmd['unit_ids']) < 2 or cmd['frame'] <= 0:
            continue
        team = players.get(cmd['player_id'])
        before, after = fetch(team, cmd['frame']-1), fetch(team, cmd['frame']+30)
        if not before or not after:
            continue
        aa, bb = units(before), units(after)
        moving = [uid for uid in cmd['unit_ids'] if uid in aa and uid in bb
                  and aa[uid].get('health', 0) > 0 and bb[uid].get('health', 0) > 0 and
                  sum((x-y)**2 for x, y in zip(aa[uid]['position'], bb[uid]['position'])) > 1]
        if len(moving) >= 2:
            found['group_movement'] = {'team': team, 'frame': cmd['frame']+30, 'unit_ids': moving, 'command': cmd,
                'observation': 'At least two requested recipients change position over the next 30 simulation frames.',
                'limitation': 'Position changes are observed outcomes; formation rewriting and complete path semantics are outside this check.'}
            break
    a.out.mkdir(parents=True, exist_ok=True)
    for kind, event in found.items():
        team, frame = event['team'], event['frame']
        cmd = event['command']
        focus = set(event['unit_ids']) | set(cmd['unit_ids'] if cmd else [])
        if cmd and cmd['command_id'] == 20 and len(cmd['params']) == 1:
            focus.add(int(cmd['params'][0]))
        if kind == 'death':
            event['audit_events'] = [e for e in audit_records if e.get('kind') == 'unit_destroyed'
                                     and e['unitID'] in event['unit_ids'] and e['frame'] == event['audit_death_frame']]
        frames = {frame-1, frame, frame+1}
        if cmd:
            frames.update([cmd['frame']-1, cmd['frame'], cmd['frame']+1])
        if kind == 'construction' and event.get('first_seen_frame') is not None:
            frames.update([event['first_seen_frame']-1, event['first_seen_frame']])
        if kind == 'death':
            frames.update([int(event['audit_death_frame'])-1, int(event['audit_death_frame']), int(event['audit_death_frame'])+1])
            if event['removal_frame'] is not None:
                frames.update([event['removal_frame']-1, event['removal_frame']])
        if kind == 'visibility':
            frames.update([event['exit_frame']-1, event['exit_frame'], event['exit_frame']+1])
        records = []
        for t in ([team, event['owner_team']] if kind == 'visibility' else [team]):
            for f in sorted(frames):
                row = fetch(t, f)
                if row:
                    selected = [u for uid, u in units(row).items() if uid in focus]
                    records.append({'kind': 'state_excerpt', 'frame': f, 'phase': row['phase'], 'viewTeam': t,
                                    'auditOnly': t != team, 'selectedUnitIDs': sorted(focus),
                                    'resources': row['state']['resources'], 'units': selected,
                                    'omitted_units': len(units(row))-len(selected)})
        event.update(kind=kind, records=records,
                     original_packet=packets[cmd['packet_index']] if cmd else None,
                     source='data/bar_state_frames.jsonl; decoded/commands.jsonl; data/bar_state_command_widget.jsonl',
                     paired_state_frame=cmd['frame']-1 if cmd else None,
                     paired_view_team=players[cmd['player_id']] if cmd else None)
        (a.out/(kind+'.json')).write_text(json.dumps(event, indent=2)+'\n')
    source.close()
    missing = sorted(set(('construction', 'group_movement', 'combat', 'death', 'visibility'))-set(found))
    summary = {'selected': {k: {x: v for x, v in e.items() if x != 'records'} for k, e in found.items()}, 'missing': missing}
    (a.out/'index.json').write_text(json.dumps(summary, indent=2)+'\n')
    print(json.dumps({'selected': list(found), 'missing': missing}))
    raise SystemExit(bool(missing))


if __name__ == '__main__':
    main()
