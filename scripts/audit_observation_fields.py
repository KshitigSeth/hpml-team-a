#!/usr/bin/env python3
"""Measure DATA-02 coverage, factory API scope, and economy changes from saved evidence."""

import argparse
from collections import Counter
import json
from pathlib import Path

from run_data01 import sha256
from validate_production_fixture import commands, evaluate
from validate_visibility_probe import validate


RESOURCE_FIELDS = ('current', 'storage', 'pull', 'income', 'expense', 'share', 'sent', 'received', 'excess')
RELATIONS = {'0': 'own', '1': 'enemy', '2': 'allied'}
RELATION_MARKER = 'DATA02_RELATION_JSON '


def audit_factory_scope(log):
    records = {}
    with log.open() as stream:
        for line in stream:
            if RELATION_MARKER not in line:
                continue
            row = json.JSONDecoder().raw_decode(line.split(RELATION_MARKER, 1)[1])[0]
            key = int(row['team']), row['auditOnly']
            if type(key[1]) is not bool or key in records or row['frame'] != 630 or row['lineOfSight'] is not True:
                raise ValueError(f'Invalid or duplicate visible factory evidence {key}')
            records[key] = row
    if records.keys() != {(team, audit) for team in (1, 2) for audit in (True, False)}:
        raise ValueError('Expected paired synced and active-player observations for both non-own factories')

    scope = {}
    for team in (1, 2):
        synced = records[team, True]
        player = records[team, False]
        if synced['unitID'] != player['unitID'] or len(commands(synced['fullFactoryCommands'])) != 3:
            raise ValueError('Unmatched factory or unexpected synced build queue')
        scope[RELATIONS[str(team)]] = {
            'frame': int(player['frame']), 'in_player_line_of_sight': True, 'synced_factory_count': 3,
            'active_player_api': {key: player[key] for key in (
                'unitCommands', 'unitCommandCount', 'factoryCommands', 'factoryCommandCount',
                'stunned', 'paralyze', 'activeBuild', 'buildProgress',
            ) if key in player},
        }
    return scope


def audit_resources(probe):
    accounting = validate(probe, 'active_player')
    previous = {}
    coverage = {relation: {element: {field: Counter() for field in RESOURCE_FIELDS}
                           for element in ('metal', 'energy')} for relation in RELATIONS.values()}
    change_frames = {element: {field: [] for field in RESOURCE_FIELDS} for element in ('metal', 'energy')}
    with probe.open() as stream:
        for line in stream:
            row = json.loads(line)
            if row['kind'] != 'player_probe':
                continue
            for team, relation in RELATIONS.items():
                resources = row['resourcesByTeam'].get(team, {})
                for element, fields in coverage[relation].items():
                    values = resources.get(element, {})
                    for field, counts in fields.items():
                        if field not in values:
                            counts['absent'] += 1
                            continue
                        value = values[field]
                        counts['null' if value is None else 'present'] += 1
                        if relation == 'own':
                            key = element, field
                            if key in previous and value != previous[key]:
                                change_frames[element][field].append(int(row['frame']))
                            previous[key] = value
    return {
        'source_probe_sha256': accounting['source_sha256'], 'frames_per_team_field': accounting['frame_rows'],
        'coverage_by_relation': coverage,
        'observed_change_intervals': {
            element: {name: {
                'changes': len(frames), 'first_change_frames': frames[:10],
                'interval_frames_histogram': Counter(b - a for a, b in zip(frames, frames[1:])),
            } for name, frames in fields.items()} for element, fields in change_frames.items()
        },
    }


def legacy_denominators(path):
    coverage = json.loads(path.read_text())
    domains = {}
    for scope, value in coverage['scopes'].items():
        d = value['diagnostics']
        domains[scope] = {
            'state_rows': value['state_rows'], 'own_unit_occurrences': d.get('own_unit_occurrences', 0),
            'non_own_unit_occurrences': d.get('non_own_unit_occurrences', 0),
            'own_queue_applicable': d.get('own_unit_occurrences', 0),
            'own_queue_empty': d.get('own_queue_empty', 0), 'own_queue_nonempty': d.get('own_queue_nonempty', 0),
            'own_queue_unexpected_missing': d.get('own_queue_missing', 0), 'own_queue_null': d.get('own_queue_null', 0),
            'own_queue_invalid': d.get('own_queue_invalid', 0),
            'non_own_queue_intentionally_omitted': d.get('non_own_queue_intentionally_omitted', 0),
            'queue_entry_opportunities': d.get('queue_entries', 0),
            'queues_at_cap_unknown_total': d.get('queues_at_cap_possible_truncation', 0),
        }
    return {'source_sha256': coverage['source_sha256'], 'catalog_version': coverage['inventory_version'],
            'scopes': domains}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--log', type=Path, required=True)
    parser.add_argument('--probe', type=Path, required=True)
    parser.add_argument('--legacy-coverage', type=Path, default=Path('evidence/data-02/field_coverage.json'))
    args = parser.parse_args()
    result = {
        'source_log_sha256': sha256(args.log), 'own_factory_validation': evaluate(args.log),
        'other_factory_api_scope': audit_factory_scope(args.log), 'resource_api': audit_resources(args.probe),
        'legacy_coverage_denominators': legacy_denominators(args.legacy_coverage),
        'limits': 'This report describes observed payloads and change intervals. Unchanged samples do not prove the source did not refresh. Legacy non-own coverage combines allies and enemies. Schema approval is a separate decision.',
    }
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
