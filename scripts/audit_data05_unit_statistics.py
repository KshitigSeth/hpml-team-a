#!/usr/bin/env python3
"""Check the unit-keyed refit against frozen splits and the original pooled fit."""
import csv
from collections import Counter
import json
import math
from pathlib import Path

from analyse_data05 import Moments
from refit_data05_unit_statistics import ROOT, BASE, OUT, TABLES, VOCAB, write_new
from run_data01 import sha256
from split_replays import assign_split, window_index


def main():
    rows = list(csv.DictReader((BASE / 'validated_manifest.csv').open()))
    counts = Counter(r['split'] for r in rows)
    assert len(rows) == len({r['replay_id'] for r in rows}) == 20
    assert counts == {'train': 14, 'validation': 3, 'test': 3}
    assert all(assign_split(r['replay_id']) == r['split'] for r in rows)
    index = json.loads((BASE / 'release/index.json').read_text())
    assert {(r['replay_id'], r['split']) for r in index['matches']} == {(r['replay_id'], r['split']) for r in rows}
    selected = list(csv.DictReader((BASE.parent / 'v0_matches.csv').open()))
    assert {(r['replay_id'], r['split']) for r in selected} == {(r['replay_id'], r['split']) for r in rows}
    tables = json.loads(TABLES.read_text())
    for entry in index['matches']:
        manifest_path = BASE / 'release' / entry['manifest']
        assert sha256(manifest_path) == entry['sha256']
        manifest = json.loads(manifest_path.read_text())
        rid = entry['replay_id']
        assert (manifest['replay_id'], manifest['split']) == (rid, entry['split'])
        mapping = tables['matches'][rid]
        assert mapping['split'] == entry['split'] and mapping['release_manifest_sha256'] == entry['sha256']
        assert mapping['flags']['exact'] and mapping['status'] == 'predicted_from_replay_options'
    for row in rows:
        analysis = json.loads((BASE / 'matches' / (row['replay_id'] + '.analysis.json')).read_text())
        assert analysis['actual_gameover_frame'] == int(row['frames'])
        assert analysis['states_sha256'] == row['states_sha256']
    stats = json.loads((OUT / 'training-statistics.json').read_text())
    assert stats['fit_split'] == 'train'
    assert {r['replay_id'] for r in stats['sources']} == {r['replay_id'] for r in rows if r['split'] == 'train'}
    assert stats['table_manifest_sha256'] == sha256(TABLES)
    assert stats['vocabulary_sha256'] == sha256(VOCAB)
    assert stats['release_index_sha256'] == sha256(BASE / 'release/index.json')
    pooled = {}
    for key, fields in stats['normalization'].items():
        relation, stable = key.split(':')
        assert relation in ('own', 'non_own_los') and int(stable) > 0
        for field, record in fields.items():
            pooled.setdefault('unit.' + relation + '.' + field, Moments()).merge(record)
    legacy = json.loads((BASE / 'training-statistics.json').read_text())['normalization']
    for key, value in pooled.items():
        actual, expected = value.record(), legacy[key]
        for field in ('count', 'missing', 'mean', 'm2', 'population_std', 'min', 'max'):
            a, b = actual[field], expected[field]
            if a is None or b is None:
                assert a is b, (key, field, a, b)
            else:
                assert math.isclose(a, b, rel_tol=1e-7, abs_tol=1e-5), (key, field, a, b)
    assert len(pooled) == len([k for k in legacy if k.startswith('unit.')])
    by_id = {r['replay_id']: r for r in rows}
    windows = 0
    for history in (1, 8, 32, 128):
        for rid, split, first, last in window_index(rows, history, stride=15):
            assert split == by_id[rid]['split'] and 0 <= first <= last < int(by_id[rid]['frames'])
            assert last - first + 1 == history
            windows += 1
    result = {'passed': True, 'split_counts': dict(counts), 'training_sources': len(stats['sources']),
              'unit_keys': len(stats['normalization']), 'pooled_unit_features_verified': len(pooled),
              'history_windows_verified': windows, 'history_lengths': [1, 8, 32, 128],
              'decision_stride_frames': 15, 'statistics_sha256': sha256(OUT / 'training-statistics.json'),
              'validated_manifest_sha256': sha256(BASE / 'validated_manifest.csv'),
              'release_manifests_verified': len(index['matches']),
              'scope': 'Checks frozen membership, history bounds and agreement with the published pooled unit moments. Does not certify DATA-03 visibility or replace reviewer sign-off.'}
    write_new(OUT / 'acceptance-audit.json', result)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
