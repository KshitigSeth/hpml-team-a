#!/usr/bin/env python3
"""Publish exact validated DATA-05 files as bounded, content-addressed XZ parts."""
import argparse
import csv
import hashlib
import json
import lzma
from pathlib import Path
from run_data01 import sha256
from run_data05_match import ROOT, require, save

FORMAT = 'data05-xz-parts-v1'
CHUNK_BYTES = 64 * 1024 * 1024
FILES = ('data/bar_state_frames.jsonl', 'data/bar_state_command_widget.jsonl',
         'decoded/command_packets.jsonl', 'decoded/commands.jsonl', 'decoded/summary.json',
         'paired/state_command_pairs.jsonl', 'paired/state_action_groups.jsonl',
         'paired/command_outcomes.jsonl', 'paired/pairing_summary.json',
         'player_teams.txt', 'manifest.json', 'metrics.json', 'validation.json',
         'independent-audit.json', 'engine-audit.json', 'decode-metrics.json',
         'playback-metrics.json', 'join-metrics.json', 'status.json')


def archive_file(source, release, chunk_bytes=CHUNK_BYTES):
    digest, total, parts = hashlib.sha256(), 0, []
    before = source.stat()
    with source.open('rb') as stream:
        while raw := stream.read(chunk_bytes):
            digest.update(raw)
            total += len(raw)
            compressed = lzma.compress(raw, format=lzma.FORMAT_XZ, preset=3)
            checksum = hashlib.sha256(compressed).hexdigest()
            path = release / 'parts' / (checksum + '.xz')
            path.parent.mkdir(parents=True, exist_ok=True)
            require(len(compressed) < 100 * 1024 * 1024, 'archive part exceeds GitHub file limit')
            if path.exists():
                require(sha256(path) == checksum, 'existing archive part is corrupt')
            else:
                temporary = path.with_suffix('.tmp')
                temporary.write_bytes(compressed)
                temporary.replace(path)
            parts.append({'path': path.relative_to(release).as_posix(), 'bytes': len(compressed),
                          'sha256': checksum, 'raw_bytes': len(raw),
                          'raw_sha256': hashlib.sha256(raw).hexdigest()})
    after = source.stat()
    require((before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns), 'source changed during publication')
    return {'bytes': total, 'sha256': digest.hexdigest(), 'parts': parts}


def package_match(row, run, release):
    status = json.loads((run / 'status.json').read_text())
    require(status['complete'], 'cannot publish incomplete match')
    require(status['replay_id'] == row['replay_id'], 'run identity mismatch')
    validation = json.loads((run / 'validation.json').read_text())
    independent = json.loads((run / 'independent-audit.json').read_text())
    engine = json.loads((run / 'engine-audit.json').read_text())
    require(validation['valid'] and independent['passed'] and engine['compatible'], 'all raw/runtime validators must pass')
    manifest_path = release / 'manifests' / (row['replay_id'] + '.json')
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    if manifest_path.exists():
        saved = json.loads(manifest_path.read_text())
        require(saved['split'] == row['split'], 'published split changed')
        require(saved['format'] == FORMAT and len(saved['files']) == len(FILES) + 1, 'unexpected existing publication')
        result = saved
    else:
        files = {name: archive_file(run / name, release) for name in FILES}
        replay = ROOT / 'runtime/data05/demos' / (row['replay_id'] + '.sdfz')
        files['replay.sdfz'] = archive_file(replay, release)
        require(files['replay.sdfz']['sha256'] == row['compressed_sha256'], 'published replay differs from frozen source')
        result = {'format': FORMAT, 'replay_id': row['replay_id'], 'split': row['split'],
                  'metadata': row, 'complete': True, 'files': files,
                  'checks': {'coverage': validation['valid'], 'independent_raw_audit': independent['passed'],
                             'engine_compatible': engine['compatible']}}
        save(manifest_path, result)
    # Plain JSON reports remain directly inspectable on GitHub.
    report = {name.removesuffix('.json'): json.loads((run / name).read_text())
              for name in ('status.json', 'manifest.json', 'validation.json', 'independent-audit.json', 'engine-audit.json', 'metrics.json')}
    report['publication_manifest'] = manifest_path.relative_to(ROOT).as_posix()
    report_root = ROOT / 'evidence/data-05/completion/matches'
    report_root.mkdir(parents=True, exist_ok=True)
    save(report_root / (row['replay_id'] + '.run.json'), report)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--match', dest='replay_id')
    parser.add_argument('--finalize', action='store_true')
    parser.add_argument('--release', type=Path, default=ROOT / 'output/data-05/release')
    args = parser.parse_args()
    rows = list(csv.DictReader((ROOT / 'evidence/data-05/v0_matches.csv').open()))
    if args.replay_id:
        row = next((row for row in rows if row['replay_id'] == args.replay_id), None)
        require(row is not None, 'match not in frozen selection')
        result = package_match(row, ROOT / 'output/data-05/runs' / args.replay_id, args.release)
        print(json.dumps({'replay_id': row['replay_id'], 'published_files': len(result['files']),
                          'raw_bytes': sum(f['bytes'] for f in result['files'].values())}), flush=True)
    if args.finalize:
        matches = []
        for row in rows:
            path = args.release / 'manifests' / (row['replay_id'] + '.json')
            manifest = json.loads(path.read_text())
            require(manifest['complete'] and manifest['split'] == row['split'], 'incomplete/wrong-split publication')
            analysis_path = ROOT / 'evidence/data-05/completion/matches' / (row['replay_id'] + '.analysis.json')
            analysis = json.loads(analysis_path.read_text())
            for source, field in [('data/bar_state_frames.jsonl', 'states_sha256'), ('decoded/commands.jsonl', 'commands_sha256'), ('decoded/command_packets.jsonl', 'packets_sha256')]:
                require(manifest['files'][source]['sha256'] == analysis[field], 'statistics/publication source mismatch')
            matches.append({'replay_id': row['replay_id'], 'split': row['split'],
                            'manifest': path.relative_to(args.release).as_posix(), 'sha256': sha256(path)})
        require(len(matches) == 20, 'exactly 20 matches required')
        index = {'format': FORMAT, 'matches': matches, 'match_count': 20,
                 'source_selection_sha256': sha256(ROOT / 'evidence/data-05/v0_matches.csv'),
                 'source_split_sha256': sha256(ROOT / 'evidence/data-05/split_manifest.csv'),
                 'compression': 'XZ preset 3; ordered byte-exact parts of at most 64 MiB uncompressed',
                 'schema': 'Legacy DATA-01 30 Hz observations and original requested commands; DATA-03 certification remains separate.'}
        save(args.release / 'index.json', index)
        print('Finalized 20 validated matches with statistics/source parity.')
    require(args.replay_id or args.finalize, 'choose --match or --finalize')


if __name__ == '__main__':
    main()
