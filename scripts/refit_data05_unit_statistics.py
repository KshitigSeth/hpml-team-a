#!/usr/bin/env python3
"""Refit train-only unit moments using the frozen match-scoped unit vocabulary."""
import argparse
import csv
import json
import math
import resource
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from analyse_data05 import Moments, OWN_FIELDS
from build_match_unit_tables import fingerprint
from restore_data05 import restore_file, safe_path
from run_data01 import sha256
from state_stream import iter_states

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'evidence/data-05/native-v1'
TABLES = ROOT / 'evidence/data-02/observation-contract-v1/match-unit-tables-v1.json'
VOCAB = ROOT / 'evidence/version-adapt/unit_vocabulary.json'
OUT = ROOT / 'evidence/data-05/unit-keyed-v1'


def resolve(table, raw):
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw) or int(raw) != raw:
        raise ValueError(f'Invalid unit definition ID {raw!r}')
    index = int(raw) - 1
    if not 0 <= index < len(table['vocabulary_ids']):
        raise ValueError(f'Unresolved unit definition ID {raw}')
    stable = table['vocabulary_ids'][index]
    if stable <= 0:
        raise ValueError(f'Unresolved stable unit ID for {raw}')
    return str(stable)


def add_units(rows, teams, terminal, table):
    moments, occurrences = {}, {'own': 0, 'non_own_los': 0}
    cache = {}
    started, cpu_started = time.monotonic(), time.process_time()
    for number, row in enumerate(rows):
        if number and number % 1024 == 0:
            # Bound this serial offline job on hosts without the Linux service runner.
            if resource.getrusage(resource.RUSAGE_SELF).ru_maxrss > 1024 ** 3 * (1 if sys.platform == 'darwin' else 1 / 1024):
                raise RuntimeError('Unit fit exceeded the 1 GiB peak RSS budget')
            delay = (time.process_time() - cpu_started) / 0.8 - (time.monotonic() - started)
            if delay > 0:
                time.sleep(min(delay, 1.0))
        if row['viewTeam'] not in teams or not 0 <= row['frame'] < terminal:
            continue
        units = row['state'].get('units') or []
        if not isinstance(units, list):
            raise ValueError('Invalid unit collection')
        for unit in units:
            relation = 'own' if unit.get('teamID') == row['viewTeam'] else 'non_own_los'
            raw = unit.get('defID')
            if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                raise ValueError(f'Invalid unit definition ID {raw!r}')
            lookup = (relation, raw)
            fields = cache.get(lookup)
            if fields is None:
                key = relation + ':' + resolve(table, raw)
                names = ['position_x', 'position_y', 'position_z']
                if relation == 'own':
                    names.extend(OWN_FIELDS)
                    names.append('queue_length')
                fields = {name: Moments() for name in names}
                moments[key] = fields
                cache[lookup] = fields
            occurrences[relation] += 1
            position = unit.get('position')
            valid_position = isinstance(position, list) and len(position) == 3
            for index, axis in enumerate(('x', 'y', 'z')):
                fields['position_' + axis].add(position[index] if valid_position else None)
            if relation == 'own':
                for name in OWN_FIELDS:
                    fields[name].add(unit.get(name))
                queue = unit.get('queue')
                fields['queue_length'].add(0 if queue == {} else len(queue) if isinstance(queue, list) else None)
    return {key: {name: value.record() for name, value in sorted(fields.items())}
            for key, fields in sorted(moments.items())}, occurrences


def write_new(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x') as stream:
        json.dump(data, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write('\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--match', help='Process one training match')
    parser.add_argument('--aggregate', action='store_true', help='Combine all completed training checkpoints')
    args = parser.parse_args()
    if not args.match and not args.aggregate:
        parser.error('choose --match or --aggregate')
    tables = json.loads(TABLES.read_text())
    vocab = json.loads(VOCAB.read_text())['names']
    index = json.loads((BASE / 'release/index.json').read_text())
    if tables['release_index_sha256'] != sha256(BASE / 'release/index.json') or tables['vocabulary_sha256'] != sha256(VOCAB):
        raise ValueError('Unit table provenance mismatch')
    entries = {entry['replay_id']: entry for entry in index['matches']}
    if len(entries) != 20 or set(entries) != set(tables['matches']):
        raise ValueError('Unit table match coverage mismatch')
    with (BASE / 'validated_manifest.csv').open() as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 20 or {r['replay_id'] for r in rows} != set(entries):
        raise ValueError('Validated manifest mismatch')
    train = {r['replay_id']: r for r in rows if r['split'] == 'train'}
    if len(train) != 14 or any(entries[rid]['split'] != 'train' for rid in train):
        raise ValueError('Frozen training split mismatch')
    if args.match:
        soft, hard = resource.getrlimit(resource.RLIMIT_CPU)
        if soft == resource.RLIM_INFINITY or soft > 900:
            resource.setrlimit(resource.RLIMIT_CPU, (900, hard))
        rid = args.match
        if rid not in train:
            raise ValueError('Only frozen training matches may be fitted')
        entry = entries[rid]
        manifest_path = safe_path(BASE / 'release', entry['manifest'])
        if sha256(manifest_path) != entry['sha256']:
            raise ValueError('Release manifest hash mismatch')
        manifest = json.loads(manifest_path.read_text())
        mapping = tables['matches'][rid]
        table = tables['tables'][mapping['table_sha256']]
        if (mapping['status'] != 'predicted_from_replay_options' or not mapping['flags']['exact']
                or fingerprint(table) != mapping['table_sha256'] or mapping['split'] != 'train'
                or mapping['release_manifest_sha256'] != entry['sha256']
                or table['game_version'] != train[rid]['game_version']):
            raise ValueError('Unverified unit mapping')
        if len(table['vocabulary_ids']) != len(table['unit_names']) or any(not 1 <= i <= len(vocab) or vocab[i-1] != name
               for i, name in zip(table['vocabulary_ids'], table['unit_names'])):
            raise ValueError('Stable vocabulary mismatch')
        analysis = json.loads((BASE / 'matches' / (rid + '.analysis.json')).read_text())
        source = manifest['files']['data/bar_state_frames.native.bin']
        if source['sha256'] != analysis['states_sha256'] or source['sha256'] != train[rid]['states_sha256']:
            raise ValueError('State source mismatch')
        with TemporaryDirectory(prefix='data05-unit-fit-') as temp:
            path = Path(temp) / 'states.bin'
            restore_file(BASE / 'release', path, source)
            moments, counts = add_units(iter_states(path), set(json.loads(train[rid]['player_to_team']).values()),
                                        int(train[rid]['frames']), table)
        if any(counts[k] != analysis['counts'][k + '_unit_occurrences'] for k in counts):
            raise ValueError('Unit occurrence count differs from published analysis')
        result = {'replay_id': rid, 'split': 'train', 'states_sha256': source['sha256'],
                  'table_sha256': mapping['table_sha256'], 'occurrences': counts, 'moments': moments}
        write_new(OUT / 'matches' / (rid + '.json'), result)
        print(json.dumps({'completed': rid, 'unit_keys': len(moments)}), flush=True)
    if args.aggregate:
        combined = {}
        sources = []
        for rid in sorted(train):
            record = json.loads((OUT / 'matches' / (rid + '.json')).read_text())
            if (record['replay_id'] != rid or record['split'] != 'train'
                    or record['states_sha256'] != train[rid]['states_sha256']
                    or record['table_sha256'] != tables['matches'][rid]['table_sha256']):
                raise ValueError('Checkpoint provenance mismatch')
            sources.append({k: record[k] for k in ('replay_id', 'states_sha256', 'table_sha256')})
            for key, fields in record['moments'].items():
                target = combined.setdefault(key, {})
                for name, moment in fields.items():
                    target.setdefault(name, Moments()).merge(moment)
        result = {'format': 'data05-unit-keyed-v1', 'fit_split': 'train', 'training_matches': len(train),
                  'table_manifest_sha256': sha256(TABLES), 'vocabulary_sha256': sha256(VOCAB),
                  'release_index_sha256': sha256(BASE / 'release/index.json'), 'sources': sources,
                  'key_format': 'relation:stable_vocabulary_id (one-based)',
                  'scope': 'Legacy own and non-own LOS fields only. Missing values excluded; population std, scale 1 for constants.',
                  'normalization': {key: {name: value.record() for name, value in sorted(fields.items())}
                                    for key, fields in sorted(combined.items())}}
        write_new(OUT / 'training-statistics.json', result)
        print(json.dumps({'aggregated': len(train), 'unit_keys': len(combined)}), flush=True)


if __name__ == '__main__':
    main()
