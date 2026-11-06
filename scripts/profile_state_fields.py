#!/usr/bin/env python3
"""Stream a state export into field coverage and gameplay diagnostics.

Presence is not visibility correctness. Never infer hidden values from absence.
"""
import argparse
from collections import Counter
import gzip
import hashlib
import json
import math
from pathlib import Path
import time


def values_at(value, parts):
    if not parts:
        yield 'null' if value is None else 'empty' if value in ({}, []) else 'present'
        return
    key = parts[0]
    repeated = key.endswith('[]')
    key = key[:-2] if repeated else key
    if not isinstance(value, dict) or key not in value:
        yield 'missing'
        return
    child = value[key]
    if repeated:
        if child == {}:
            return
        if not isinstance(child, list):
            yield 'invalid_container'
            return
        for item in child:
            yield from values_at(item, parts[1:])
    else:
        yield from values_at(child, parts[1:])


def add_range(ranges, path, value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        if path not in ranges:
            ranges[path] = {'count': 0, 'min': value, 'max': value}
        stat = ranges[path]
        stat['count'] += 1
        stat['min'] = min(stat['min'], value)
        stat['max'] = max(stat['max'], value)


def unit_diagnostics(units, view_team):
    counts = Counter()
    ranges = {}
    if not isinstance(units, list):
        return counts, ranges
    for unit in units:
        own = unit.get('teamID') == view_team
        counts['unit_occurrences'] += 1
        counts['own_unit_occurrences' if own else 'non_own_unit_occurrences'] += 1
        queue = unit.get('queue', 'missing')
        if own:
            if queue == 'missing': counts['own_queue_missing'] += 1
            elif queue is None: counts['own_queue_null'] += 1
            elif queue == {} or queue == []: counts['own_queue_empty'] += 1
            elif isinstance(queue, list): counts['own_queue_nonempty'] += 1
            else: counts['own_queue_invalid'] += 1
        elif 'queue' in unit:
            counts['non_own_queue_exposed'] += 1
        else:
            counts['non_own_queue_intentionally_omitted'] += 1
        if isinstance(queue, list):
            counts['queue_entries'] += len(queue)
            if len(queue) == 16: counts['queues_at_cap_possible_truncation'] += 1
            if len(queue) > 16: counts['queues_over_cap'] += 1
            add_range(ranges, 'queue_length', len(queue))
        for key in ('health', 'maxHealth', 'paralyze', 'capture', 'buildProgress'):
            add_range(ranges, key, unit.get(key))
        hp = unit.get('health')
        if isinstance(hp, (int, float)) and hp <= 0:
            counts['nonpositive_health_occurrences'] += 1
        build = unit.get('buildProgress')
        if isinstance(build, (int, float)) and 0 <= build < 1:
            counts['under_construction_occurrences'] += 1
    return counts, ranges


def merge_ranges(target, source):
    for path, value in source.items():
        if path not in target:
            target[path] = dict(value)
        else:
            target[path]['count'] += value['count']
            target[path]['min'] = min(target[path]['min'], value['min'])
            target[path]['max'] = max(target[path]['max'], value['max'])


def profile(states, inventory, human_teams=(), terminal_start=None):
    started = time.perf_counter()
    fields = {f['path']: f['path'].split('.') for f in inventory['fields'] if f['status'] == 'captured'}
    scopes = {}
    teams = {}
    shape_keys = {key: set() for key in ('row', 'state', 'unit', 'los', 'queue', 'options')}
    digest = hashlib.sha256()
    byte_count = 0
    opener = gzip.open if states.suffix == '.gz' else open
    with opener(states, 'rb') as stream:
        for line_number, raw in enumerate(stream, 1):
            digest.update(raw)
            byte_count += len(raw)
            if not raw.strip(): continue
            try:
                row = json.loads(raw)
                if not isinstance(row, dict): raise ValueError('expected object')
                if row.get('kind') != 'state': continue
                frame, team = row['frame'], row['viewTeam']
                if not isinstance(frame, (int, float)) or isinstance(frame, bool) or not math.isfinite(frame) or frame < 0 or int(frame) != frame:
                    raise ValueError('frame must be a finite nonnegative integer')
                if not isinstance(row.get('state'), dict): raise ValueError('state must be an object')
                units = row['state'].get('units', {})
                if not isinstance(units, list) and units != {}: raise ValueError('units must be an array or empty object')
                if isinstance(units, list) and any(not isinstance(u, dict) for u in units): raise ValueError('unit must be an object')
            except (ValueError, KeyError, TypeError) as error:
                raise ValueError(f'{states}:{line_number}: {error}') from error
            labels = ['all_perspectives']
            if human_teams:
                labels.append('human' if team in human_teams else 'nonhuman')
                if team in human_teams and terminal_start is not None:
                    labels.append('human_preterminal' if frame < terminal_start else 'human_terminal_context')
            team_key = str(int(team))
            info = teams.setdefault(team_key, {'rows': 0, 'first_frame': frame, 'last_frame': frame, 'adjacent_duplicates': 0, 'out_of_order': 0, 'forward_missing_frames': 0})
            if info['rows']:
                diff = frame - info['last_frame']
                if diff == 0: info['adjacent_duplicates'] += 1
                elif diff < 0: info['out_of_order'] += 1
                elif diff > 1: info['forward_missing_frames'] += int(diff - 1)
            info['last_frame'] = frame
            info['rows'] += 1
            observations = {path: Counter(values_at(row, parts)) for path, parts in fields.items()}
            diagnostics, ranges = unit_diagnostics(units, team)
            resource_ranges = {}
            for resource, values in row['state'].get('resources', {}).items():
                if isinstance(values, dict):
                    for key, value in values.items(): add_range(resource_ranges, f'{resource}.{key}', value)
            shape_keys['row'].update(row)
            shape_keys['state'].update(row['state'])
            for unit in units:
                shape_keys['unit'].update(unit)
                if isinstance(unit.get('los'), dict): shape_keys['los'].update(unit['los'])
                if isinstance(unit.get('queue'), list):
                    for entry in unit['queue']:
                        shape_keys['queue'].update(entry)
                        if isinstance(entry.get('options'), dict): shape_keys['options'].update(entry['options'])
            for label in labels:
                scope = scopes.setdefault(label, {'state_rows': 0, 'fields': {p: Counter() for p in fields}, 'diagnostics': Counter(), 'unit_numeric_ranges': {}, 'resource_numeric_ranges': {}})
                scope['state_rows'] += 1
                for path, count in observations.items(): scope['fields'][path].update(count)
                scope['diagnostics'].update(diagnostics)
                merge_ranges(scope['unit_numeric_ranges'], ranges)
                merge_ranges(scope['resource_numeric_ranges'], resource_ranges)
    return {'inventory_version': inventory['inventory_version'], 'source': str(states),
            'source_sha256': digest.hexdigest(), 'uncompressed_bytes': byte_count,
            'human_teams': list(human_teams), 'terminal_start_frame': terminal_start,
            'scope_rule': 'Terminal scope begins at frame >= terminal_start, conservatively excluding the GameOver frame. Human team IDs and terminal boundary are explicit inputs, not inferred.',
            'limits': 'Presence is not player visibility. Unknown hidden/unavailable reasons remain unresolved. Repeated paths count existing entities; empty collections create no child opportunities. Missing ancestors count once per parent opportunity. Cadence checks use row order, not a full duplicate index. Numeric ranges are observed, not API guarantees.',
            'teams': teams, 'scopes': scopes, 'observed_keys': {k: sorted(v) for k,v in shape_keys.items()},
            'profiling_wall_seconds': time.perf_counter() - started}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('states', type=Path)
    parser.add_argument('--inventory', type=Path, default=Path(__file__).resolve().parents[1] / 'schemas/observation_field_inventory.json')
    parser.add_argument('--human-team', type=int, action='append', default=[])
    parser.add_argument('--terminal-start-frame', type=int)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    result = profile(args.states, json.loads(args.inventory.read_text()), args.human_team, args.terminal_start_frame)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + '\n')
    print(f"Profiled {result['scopes']['all_perspectives']['state_rows']} state rows -> {args.out}")


if __name__ == '__main__': main()
