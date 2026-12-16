#!/usr/bin/env python3
"""Select replay jobs, download/verify their demos, and freeze the job manifest."""
import argparse
import csv
import hashlib
import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from download_replays import fetch_one
from restore_data05 import restore_file
from run_data05_match import ROOT, require, save
from split_replays import assign_split

PILOT = '0053bf6abeeb63fae1b5df090612a1e6'
PILOT_SHA256 = '28e3a9bb200f0ec3abdfc67e793358eaff53d935c6b42cd5bd21fefe09b9ccaa'
SECOND = 'test-31479-433a460'
VERSION_FILES = ROOT / 'evidence/version-adapt'
BASE_RELEASE = ROOT / 'evidence/data-05/native-v1/release'
COLS = ('replay_id', 'split', 'duration_s', 'map_name', 'map_file', 'engine_version',
        'game_version', 'compressed_sha256', 'demo_url')


def read_csv(path):
    with path.open(newline='') as stream:
        return list(csv.DictReader(stream))


def select(selection, limit, offset):
    frozen = read_csv(ROOT / 'evidence/data-05/v0_matches.csv')
    if selection == 'benchmark':
        rows = sorted(frozen, key=lambda row: (float(row['duration_s']), row['replay_id']))
        limit = 8 if limit is None else limit
    else:
        rows = read_csv(VERSION_FILES / f'census-manifest-{SECOND}.csv')
        if selection == 'pilot':
            require(offset == 0 and limit in (None, 1), 'The pilot is exactly one pinned replay')
            return [{**row, 'compressed_sha256': PILOT_SHA256, 'split': assign_split(PILOT)}
                    for row in rows if row['replay_id'] == PILOT]
        eligible = json.loads((VERSION_FILES / f'validation-{SECOND}.json').read_text())['matches']
        standard = {m['replay'] for m in eligible if m['flags']['exact']
                    and not any(m['flags'][key] for key in ('legion', 'scavengers', 'raptors', 'scav_copies'))}
        frozen_ids = {row['replay_id'] for row in frozen}
        rows = [row for row in rows if row['replay_id'] in standard - frozen_ids and
                row['stage_metadata_candidate'] == 'True' and row['ended_normally'] == 'True']
        # Select independently of map ordering, preserving whole-match split hashing.
        rows.sort(key=lambda row: hashlib.sha256(('data08-expansion-v1:' + row['replay_id']).encode()).digest())
        limit = 1000 - len(frozen) if limit is None else limit
    return [{**row, 'split': assign_split(row['replay_id'])} for row in rows[offset:offset + limit]]


def verify_download(row, demos, selection):
    rid = row['replay_id']
    if selection == 'benchmark':
        manifest = json.loads((BASE_RELEASE / 'manifests' / (rid + '.json')).read_text())
        restored = demos / (rid + '.sdfz')
        restore_file(BASE_RELEASE, restored, manifest['files']['replay.sdfz'])
    result = fetch_one(row, demos, pause=0)
    actual = result['compressed_sha256']
    expected = row.get('compressed_sha256')
    if not (result['downloaded'] and result['structurally_complete']
            and result['header_matches_archive_id'] and result['header_engine_version'] == row['engine_version']
            and (not expected or actual == expected)):
        return {**result, 'accepted': False}
    return {**result, 'accepted': True}


def prepare(selection, limit, offset, demos, jobs):
    selected = select(selection, limit, offset)
    require(bool(selected), 'No eligible matches selected at this offset')
    demos.mkdir(parents=True, exist_ok=True)
    jobs.parent.mkdir(parents=True, exist_ok=True)
    require(not jobs.exists(), 'Use a fresh job manifest path')
    with ThreadPoolExecutor(max_workers=4) as pool:
        observations = list(pool.map(lambda row: verify_download(row, demos, selection), selected))
    content_seen = set()
    accepted = []
    for row, obs in zip(selected, observations):
        if obs['accepted'] and obs['content_sha256'] not in content_seen:
            accepted.append({**row, 'compressed_sha256': obs['compressed_sha256']})
            content_seen.add(obs['content_sha256'])
        elif obs['accepted']:
            obs.update(accepted=False, error='Duplicate decompressed replay')
    save(jobs.with_suffix('.downloads.json'), {'selection': selection, 'offset': offset,
                                              'selected': len(selected), 'accepted': len(accepted),
                                              'replays': observations})
    if accepted:
        with tempfile.NamedTemporaryFile(mode='w', newline='', dir=jobs.parent, delete=False) as stream:
            writer = csv.DictWriter(stream, fieldnames=COLS, extrasaction='ignore', lineterminator='\n')
            writer.writeheader()
            writer.writerows(accepted)
        Path(stream.name).replace(jobs)
    return len(selected), len(accepted)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('selection', choices=('pilot', 'benchmark', 'expansion'))
    parser.add_argument('--demos', type=Path, required=True)
    parser.add_argument('--jobs', type=Path, required=True)
    parser.add_argument('--limit', type=int)
    parser.add_argument('--offset', type=int, default=0)
    args = parser.parse_args()
    require(args.offset >= 0 and (args.limit is None or args.limit > 0), 'Invalid selection range')
    selected, accepted = prepare(args.selection, args.limit, args.offset, args.demos, args.jobs)
    print(json.dumps({'selected': selected, 'accepted': accepted, 'jobs': str(args.jobs)}))
    return accepted != selected


if __name__ == '__main__':
    raise SystemExit(main())
