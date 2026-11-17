#!/usr/bin/env python3
"""Measure release phases and fit a declared numeric recipe on training matches only."""
import argparse
from collections import Counter
import csv
import hashlib
import json
import math
from pathlib import Path
from parse_bar_demo import NAMES
from run_data05_match import ROOT, capture_state_path, require, save
from state_stream import iter_states
from run_data01 import sha256
from join_state_commands import read_jsonl

PHASES = ('opening_third', 'middle_third', 'late_third')
RESOURCE_FIELDS = ('current', 'storage', 'pull', 'income', 'expense', 'share', 'sent', 'received', 'excess')
OWN_FIELDS = ('health', 'maxHealth', 'paralyze', 'capture', 'buildProgress')
RECIPE = {'version': 'data05-raw-numeric-v1',
          'observations': 'Every human-team 30 Hz snapshot with 0 <= frame < actual engine GameOver; Gaia and terminal context excluded.',
          'features': 'Elapsed seconds; own metal/energy fields; own unit positions, health/maxHealth/paralyze/capture/buildProgress and capped queue length; current non-own LOS unit positions only.',
          'transforms': 'Raw finite numeric values, z=(x-mean)/scale; population std; scale=1 for constant or absent features. Unknown/hidden/missing values never enter moments and must remain masked by consumers.',
          'information_boundary': 'Non-own health/maxHealth/paralyze and other properties are excluded from fitting. This legacy LOS-only release is not certification of the unfinished DATA-03 contract.',
          'weighting': 'Each eligible observation once; each eligible unit occurrence once for unit fields. Temporal/entity correlation remains; these are not independent examples.',
          'phase_definition': 'Equal temporal thirds of each actual engine preterminal match, not inferred economic or combat milestones.',
          'action_units': 'Original requested packets and expanded command rows counted separately. Unsupported packet families are not idle labels.'}


class Moments:
    def __init__(self):
        self.count = self.missing = 0
        self.mean = self.m2 = 0.0
        self.minimum = self.maximum = None

    def add(self, value):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            self.missing += 1
            return
        self.count += 1
        delta = value - self.mean
        self.mean += delta / self.count
        self.m2 += delta * (value - self.mean)
        self.minimum = value if self.minimum is None else min(self.minimum, value)
        self.maximum = value if self.maximum is None else max(self.maximum, value)

    def merge(self, record):
        self.missing += record['missing']
        n = record['count']
        if not n:
            return
        total = self.count + n
        delta = record['mean'] - self.mean
        self.m2 += record['m2'] + delta * delta * self.count * n / total
        self.mean += delta * n / total
        self.count = total
        self.minimum = record['min'] if self.minimum is None else min(self.minimum, record['min'])
        self.maximum = record['max'] if self.maximum is None else max(self.maximum, record['max'])

    def record(self):
        std = math.sqrt(max(0, self.m2 / self.count)) if self.count else None
        return {'count': self.count, 'missing': self.missing, 'mean': self.mean if self.count else None,
                'm2': self.m2, 'population_std': std, 'scale': std if std else 1.0,
                'min': self.minimum, 'max': self.maximum}


def phase(frame, terminal):
    require(terminal > 0 and 0 <= frame < terminal, 'phase requires a preterminal frame')
    return PHASES[min(2, int(3 * frame / terminal))]


def analyse_states(rows, teams, terminal, training):
    moments = {}
    counts = Counter()
    phases = {name: Counter() for name in PHASES}
    definitions = set()
    def add(name, value):
        moments.setdefault(name, Moments()).add(value)
    for row in rows:
        if row['viewTeam'] not in teams:
            counts['nonhuman_rows_excluded'] += 1
            continue
        frame = row['frame']
        if frame >= terminal:
            counts['terminal_rows_excluded'] += 1
            continue
        require(frame >= 0 and row['phase'] == 'GameFrame', 'invalid analysis observation')
        counts['eligible_human_rows'] += 1
        bucket = phases[phase(frame, terminal)]
        bucket['human_rows'] += 1
        state = row['state']
        units = state.get('units') or []
        require(isinstance(units, list), 'invalid unit collection')
        if training:
            add('state.elapsed_seconds', frame / 30)
            for kind in ('metal', 'energy'):
                resource = state.get('resources', {}).get(kind, {})
                for name in RESOURCE_FIELDS:
                    add(f'resource.{kind}.{name}', resource.get(name))
        for unit in units:
            own = unit.get('teamID') == row['viewTeam']
            relation = 'own' if own else 'non_own_los'
            counts[relation + '_unit_occurrences'] += 1
            bucket[relation + '_unit_occurrences'] += 1
            if 'defID' in unit:
                definitions.add(int(unit['defID']))
            if own and isinstance(unit.get('health'), (int, float)) and unit['health'] <= 0:
                counts['nonpositive_own_health_occurrences'] += 1
            queue = unit.get('queue')
            if own and isinstance(queue, list) and len(queue) == 16:
                counts['own_queues_at_cap_possible_truncation'] += 1
            if not training:
                continue
            position = unit.get('position')
            for index, axis in enumerate(('x', 'y', 'z')):
                value = position[index] if isinstance(position, list) and len(position) == 3 else None
                add(f'unit.{relation}.position_{axis}', value)
            if own:
                for name in OWN_FIELDS:
                    add('unit.own.' + name, unit.get(name))
                queue = unit.get('queue')
                add('unit.own.queue_length', 0 if queue == {} else len(queue) if isinstance(queue, list) else None)
    return {'counts': dict(counts), 'phases': {name: dict(value) for name, value in phases.items()},
            'observed_definition_ids': sorted(definitions),
            'training_moments': {name: value.record() for name, value in sorted(moments.items())}}


def command_name(command_id):
    return 'BUILD_UNITDEF_' + str(-command_id) if command_id < 0 else NAMES.get(command_id, 'CUSTOM_' + str(command_id))


def family(command_id):
    return 'BUILD' if command_id < 0 else NAMES.get(command_id, 'CUSTOM_' + str(command_id))


def analyse_actions(run, terminal):
    rows, packets, excluded = Counter(), Counter(), Counter()
    names, families, packet_types, packet_sets = Counter(), Counter(), Counter(), Counter()
    phases = {name: {'expanded_records': 0, 'order_packets': 0} for name in PHASES}
    for command in read_jsonl(run / 'decoded/commands.jsonl'):
        frame = command['frame']
        if not 0 < frame < terminal:
            excluded['expanded_pregame_or_terminal'] += 1
            continue
        rows['expanded_records'] += 1
        rows['requested_unit_applications'] += len(command['unit_ids'])
        names[command['command_name']] += 1
        families[family(command['command_id'])] += 1
        phases[phase(frame, terminal)]['expanded_records'] += 1
    for packet in read_jsonl(run / 'decoded/command_packets.jsonl'):
        frame = packet['frame']
        if not 0 < frame < terminal:
            excluded['packets_pregame_or_terminal'] += 1
            continue
        packets['original_order_packets'] += 1
        packet_types[packet['network_type']] += 1
        # One category per original packet, including all its requested command families.
        key = '|'.join(sorted({family(c['command_id']) for c in packet['commands']})) or 'EMPTY_REQUEST'
        packet_sets[key] += 1
        phases[phase(frame, terminal)]['order_packets'] += 1
    return {**dict(rows), **dict(packets), 'excluded': dict(excluded), 'command_names': dict(names),
            'command_families': dict(families), 'packet_network_types': dict(packet_types),
            'packet_family_sets': dict(packet_sets), 'phases': phases}


def analyse_run(row, run):
    status = json.loads((run / 'status.json').read_text())
    require(status['complete'], 'cannot analyse an unvalidated run')
    independent = json.loads((run / 'independent-audit.json').read_text())
    require(independent['passed'], 'independent raw audit required')
    terminal = int(independent['actual_gameover_frame'])
    teams = {int(t) for t in independent['player_to_team'].values()}
    digest = hashlib.sha256()
    byte_count = 0
    states = capture_state_path(run)
    def records():
        nonlocal byte_count
        with states.open('rb') as source:
            for line in source:
                digest.update(line)
                byte_count += len(line)
                yield json.loads(line)
    result = analyse_states(iter_states(states) if states.suffix == '.bin' else records(), teams, terminal, row['split'] == 'train')
    if states.suffix == '.bin':
        digest = None
        byte_count = states.stat().st_size
    require(result['counts']['eligible_human_rows'] == terminal * len(teams), 'preterminal observation count mismatch')
    result.update(replay_id=row['replay_id'], split=row['split'], recipe_version=RECIPE['version'],
                  actual_gameover_frame=terminal, states_sha256=sha256(states) if digest is None else digest.hexdigest(), states_bytes=byte_count,
                  commands_sha256=sha256(run / 'decoded/commands.jsonl'),
                  packets_sha256=sha256(run / 'decoded/command_packets.jsonl'),
                  actions=analyse_actions(run, terminal))
    return result


def fit_training(analyses):
    selected = sorted((row for row in analyses if row['split'] == 'train'), key=lambda row: row['replay_id'])
    require(bool(selected), 'no training matches')
    require(len({r['replay_id'] for r in selected}) == len(selected), 'duplicate training match')
    moments, frequencies = {}, {}
    totals = Counter()
    for row in selected:
        for name, record in row['training_moments'].items():
            moments.setdefault(name, Moments()).merge(record)
        for key in ('command_names', 'command_families', 'packet_network_types', 'packet_family_sets'):
            frequencies.setdefault(key, Counter()).update(row['actions'][key])
        for key in ('expanded_records', 'original_order_packets', 'requested_unit_applications'):
            totals[key] += row['actions'].get(key, 0)
        totals['eligible_human_rows'] += row['counts']['eligible_human_rows']
    return {'recipe': RECIPE, 'fit_split': 'train', 'training_matches': len(selected),
            'sources': [{key: row[key] for key in ('replay_id', 'states_sha256', 'commands_sha256', 'packets_sha256')} for row in selected],
            'totals': dict(totals), 'normalization': {name: value.record() for name, value in sorted(moments.items())},
            'action_frequencies': {key: dict(sorted(counter.items())) for key, counter in frequencies.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--match', dest='replay_id')
    parser.add_argument('--aggregate', action='store_true')
    args = parser.parse_args()
    rows = list(csv.DictReader((ROOT / 'evidence/data-05/v0_matches.csv').open()))
    output = ROOT / 'evidence/data-05/completion/matches'
    output.mkdir(parents=True, exist_ok=True)
    if args.replay_id:
        row = next((row for row in rows if row['replay_id'] == args.replay_id), None)
        require(row is not None, 'match not in frozen selection')
        result = analyse_run(row, ROOT / 'output/data-05/runs' / args.replay_id)
        save(output / (args.replay_id + '.analysis.json'), result)
        print(json.dumps({'replay_id': args.replay_id, 'analysed': True, 'counts': result['counts']}))
    if args.aggregate:
        analyses = [json.loads((output / (row['replay_id'] + '.analysis.json')).read_text()) for row in rows]
        require(len(analyses) == 20, 'exactly 20 analyses required')
        for row, analysis in zip(rows, analyses):
            require((row['replay_id'], row['split']) == (analysis['replay_id'], analysis['split']), 'analysis/split mismatch')
        fitted = fit_training(analyses)
        require(fitted['training_matches'] == 14, 'expected 14 frozen training matches')
        save(output.parent / 'training-statistics.json', fitted)
        print(json.dumps({'training_matches': fitted['training_matches'], 'totals': fitted['totals']}))
    require(args.replay_id or args.aggregate, 'choose --match or --aggregate')


if __name__ == '__main__':
    main()
