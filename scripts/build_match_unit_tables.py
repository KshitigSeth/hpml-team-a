#!/usr/bin/env python3
"""Build the unit-definition lookup for a published native DATA-05 release."""

import argparse
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from restore_data05 import restore_file, safe_path
from run_data01 import sha256
from unit_registry import canonical_ids, match_setup, start_script, table_for


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RELEASE = ROOT / 'evidence/data-05/native-v1/release'
VERSION_EVIDENCE = ROOT / 'evidence/version-adapt'


def fingerprint(table):
    raw = json.dumps(table, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(raw).hexdigest()


def build(release, unit_manifests, vocabulary_path):
    index_path = release / 'index.json'
    index = json.loads(index_path.read_text())
    if index['format'] != 'data05-native-xz-parts-v1' or not index['matches']:
        raise ValueError('Expected a nonempty native DATA-05 release')
    vocabulary = json.loads(vocabulary_path.read_text())['names']
    if len(set(vocabulary)) != len(vocabulary):
        raise ValueError('Duplicate names in stable vocabulary')
    manifests = {}
    for path in unit_manifests:
        manifest = json.loads(path.read_text())
        version = 'Beyond All Reason ' + manifest['game_version']
        if version in manifests:
            raise ValueError(f'Duplicate unit manifest for {version}')
        manifests[version] = (manifest, sha256(path))

    tables, matches = {}, {}
    with TemporaryDirectory(prefix='hpml-unit-tables-') as temp:
        for entry in index['matches']:
            replay_id = entry['replay_id']
            if not re.fullmatch('[0-9a-f]{32}', replay_id) or replay_id in matches:
                raise ValueError(f'Invalid or duplicate replay ID: {replay_id}')
            path = safe_path(release, entry['manifest'])
            if sha256(path) != entry['sha256']:
                raise ValueError(f'Release manifest hash mismatch: {replay_id}')
            record = json.loads(path.read_text())
            if (record['replay_id'], record['split']) != (replay_id, entry['split']) or not record['complete']:
                raise ValueError(f'Release manifest identity or completion mismatch: {replay_id}')
            demo = record['files']['replay.sdfz']
            if demo['sha256'] != record['metadata']['compressed_sha256']:
                raise ValueError(f'Replay source hash mismatch: {replay_id}')
            restored = Path(temp) / f'{replay_id}.sdfz'
            restore_file(release, restored, demo)
            setup = match_setup(start_script(restored))
            version = setup['game_version']
            if version != record['metadata']['game_version'] or version not in manifests:
                raise ValueError(f'Unexpected or unsupported replay game version: {replay_id}: {version}')
            unit_manifest, unit_manifest_sha256 = manifests[version]
            table = table_for(unit_manifest, setup)
            match = {
                'split': entry['split'], 'game_version': version, 'replay_sha256': demo['sha256'],
                'release_manifest_sha256': entry['sha256'], 'flags': table['flags'],
                'table_sha256': None, 'status': 'engine_table_required',
            }
            if table['flags']['exact']:
                ids = list(canonical_ids(table, vocabulary).values())
                if 0 in ids:
                    raise ValueError(f'Unit missing from stable vocabulary: {replay_id}')
                lookup = {
                    'game_version': version, 'unit_manifest_sha256': unit_manifest_sha256,
                    'unit_names': table['names'], 'vocabulary_ids': ids,
                }
                table_sha256 = fingerprint(lookup)
                tables.setdefault(table_sha256, lookup)
                match.update(table_sha256=table_sha256, status='predicted_from_replay_options')
            matches[replay_id] = match

    return {
        'format': 'data05-match-unit-tables-v1', 'release_index_sha256': sha256(index_path),
        'vocabulary_sha256': sha256(vocabulary_path), 'engine_and_vocabulary_index_base': 1,
        'tables': tables, 'matches': matches,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release', type=Path, default=DEFAULT_RELEASE)
    parser.add_argument('--unit-manifest', type=Path, action='append')
    parser.add_argument('--vocabulary', type=Path, default=VERSION_EVIDENCE / 'unit_vocabulary.json')
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    manifests = args.unit_manifest or sorted(VERSION_EVIDENCE.glob('units-test-*.json'))
    report = build(args.release, manifests, args.vocabulary)
    with args.out.open('x') as output:
        json.dump(report, output, indent=2, sort_keys=True)
        output.write('\n')
    print(f"Wrote {len(report['matches'])} match records and {len(report['tables'])} unique tables to {args.out}")


if __name__ == '__main__':
    main()
