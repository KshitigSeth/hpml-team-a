#!/usr/bin/env python3
"""Verify idle, active, blocked and capped own-factory cases from a DATA-02 run."""

import argparse
import json
from pathlib import Path

from run_data01 import sha256


CHECKPOINTS = {
    'idle': (150, 0), 'active_start': (270, 3), 'active_end': (300, 3),
    'blocked_start': (390, 3), 'blocked_end': (420, 3), 'exact_cap': (480, 16), 'over_cap': (540, 20),
}
MARKER = 'DATA02_PRODUCTION_JSON '
CAP = 16


def commands(value):
    if value == {}:
        return []
    if not isinstance(value, list):
        raise ValueError('Expected a queue array or an empty object')
    return value


def evaluate(log):
    records = {}
    with log.open() as stream:
        for line in stream:
            if MARKER not in line:
                continue
            row = json.JSONDecoder().raw_decode(line.split(MARKER, 1)[1])[0]
            key = row['checkpoint'], row['auditOnly']
            if type(key[1]) is not bool or key in records or row['team'] != 0:
                raise ValueError(f'Invalid or duplicate production record: {key}')
            records[key] = row
    if records.keys() != {(case, audit) for case in CHECKPOINTS for audit in (True, False)}:
        raise ValueError('Expected every paired synchronized and active-player sample')
    if len({row['unitID'] for row in records.values()}) != 1:
        raise ValueError('Samples must track the same own factory')

    result = {}
    for case, (frame, total) in CHECKPOINTS.items():
        audit, player = records[case, True], records[case, False]
        comparable = {k: v for k, v in audit.items() if k not in ('auditOnly', 'fullFactoryCommands', 'fullUnitCommands')}
        if comparable != {k: v for k, v in player.items() if k != 'auditOnly'} or player['frame'] != frame:
            raise ValueError(f'Active-player and synced records differ at {case}')
        full = commands(audit['fullFactoryCommands'])
        capped = commands(player['factoryCommands'])
        if len(full) != total or player['factoryCommandCount'] != total or capped != full[:CAP]:
            raise ValueError(f'Unexpected total or capped command order at {case}')
        if commands(audit['fullUnitCommands']) or commands(player['unitCommands']) or player['unitCommandCount'] != 0:
            raise ValueError(f'Unexpected generic commands at {case}')
        if any(command['id'] >= 0 for command in full):
            raise ValueError(f'Expected only fixture build commands at {case}')
        if player['stunned'] is not (frame >= 390):
            raise ValueError(f'Unexpected factory stun state at {case}')
        result[case] = dict(frame=frame, factory_count=total, capped_factory_count=len(capped),
                            generic_count=0, stunned=player['stunned'], build_progress=player.get('buildProgress'))

    idle = records['idle', False]
    if 'activeBuild' in idle or 'buildProgress' in idle:
        raise ValueError('Idle factory unexpectedly has an active build')
    states = [records[case, False] for case in ('active_start', 'active_end', 'blocked_start', 'blocked_end')]
    if len({row['activeBuild'] for row in states}) != 1:
        raise ValueError('Active and blocked samples must track the same build')
    first, later, blocked, still_blocked = (row['buildProgress'] for row in states)
    if not 0 < first < later <= blocked == still_blocked < 1:
        raise ValueError('Expected progress while active and stationary progress during paralysis')
    return {'passed': True, 'source_log_sha256': sha256(log), 'fixture': 'data02-own-factory-v1', 'checkpoints': result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('infolog', type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.infolog), indent=2))


if __name__ == '__main__':
    main()
