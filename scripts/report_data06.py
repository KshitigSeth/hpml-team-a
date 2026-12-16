#!/usr/bin/env python3
"""Verify restarts and benchmark parity, or package validated raw corpus shards."""
import argparse
import json
from pathlib import Path

from package_data05 import archive_file
from run_data01 import sha256
from run_data05_match import ROOT, require, save
from run_data06 import PARITY_FILES, accepted, file_records, read_json

BASE = ROOT / 'evidence/data-05/native-v1/release/index.json'


def matches(report):
    result = {m['job']['replay_id']: m for m in report['matches']}
    require(len(result) == len(report['matches']), 'Duplicate report matches')
    return result


def parity(left, right):
    lhs, rhs = matches(left), matches(right)
    require(lhs.keys() == rhs.keys(), 'Different replay subsets')
    for rid, original in lhs.items():
        other = rhs[rid]
        require('files' in original and 'files' in other, f'Missing validated capture: {rid}')
        require(original['job'] == other['job'], f'Different input: {rid}')
        changed = [f for f in PARITY_FILES if original['files'][f] != other['files'][f]]
        require(not changed, f'Different capture outputs for {rid}: {changed}')
    return len(lhs)


def comparable_batch(path):
    config = read_json(path.parent / 'config.json')
    report = read_json(path)
    profile = report['resource_profile_start']
    profile_end = report['resource_profile_end']
    limits = {key: profile[key] for key in ('cpu_max', 'memory_max', 'swap_max')}
    require(config.pop('workers') == report['workers'], 'Worker count differs from configuration')
    require(not report['reused'] and not report['interrupted_attempts'], 'Use a fresh directory per scaling run')
    require(report['fresh_validated'] == report['validated'], 'Throughput must count only new captures')
    require(profile['group'] == profile_end['group'], 'Resource scope changed during measurement')
    machine = {key: report['storage'][key] for key in ('cpu_model', 'affinity_cpu_count', 'platform', 'mount')}
    return report, (config, limits, machine, report['cache_policy'])


def benchmark(paths):
    observations = [comparable_batch(path) for path in paths]
    reports = {r['workers']: r for r, _ in observations}
    require(set(reports) == {1, 2, 4}, 'Expected one report each for 1, 2, and 4 workers')
    require(all(metadata == observations[0][1] for _, metadata in observations), 'Different workloads, host, or limits')
    reference = reports[1]
    complete = not any(r['failed_matches'] for r in reports.values())
    compared = 0
    if complete:
        compared = min(parity(reference, reports[2]), parity(reference, reports[4]))
    throughput = reference['validated_games_per_hour']
    terms = {}
    for count, report in sorted(reports.items()):
        speedup = report['validated_games_per_hour'] / throughput if throughput else None
        terms[count] = {'validated_games_per_hour': report['validated_games_per_hour'], 'speedup': speedup,
                        'parallel_efficiency': speedup / count if speedup is not None else None,
                        'failed_matches': report['failed_matches'],
                        'peak_cgroup_bytes': report['resource_profile_end'].get('memory.peak'),
                        'cgroup_memory_events': report['resource_profile_end'].get('memory.events')}
    best = max(reports.values(), key=lambda r: r['validated_games_per_hour'])
    rate = best['validated_games_per_hour']
    return {'all_runs_complete': complete, 'byte_equivalent_matches': compared,
            'worker_results': terms, 'highest_throughput_workers': best['workers'],
            'projected_wall_hours_for_980_additional_games_at_measured_rate': 980 / rate if rate else None,
            'projection_scope': 'Same workload and asset conditions. Measure the second-version workload separately.',
            'reports': {r['workers']: r for r in reports.values()}}


def restart(clean, resumed):
    require(not clean['reused'] and not clean['interrupted_attempts'], 'Clean comparison run contains resumed work')
    require(resumed['interrupted_attempts'] > 0, 'No recorded interrupted attempt')
    return {'passed': True, 'byte_equivalent_matches': parity(clean, resumed),
            'interrupted_attempts': resumed['interrupted_attempts'], 'reused_verified_matches': resumed['reused']}


def package(batches, demos, release, target):
    base = read_json(BASE)
    require(target >= base['match_count'], 'Target must include the original frozen release')
    base_ids = {m['replay_id'] for m in base['matches']}
    release.mkdir(parents=True, exist_ok=True)
    index_path = release / 'index.json'
    require(not index_path.exists(), 'Use a new release directory for each published corpus version')
    entries, failures = {}, {}
    for batch in batches:
        for rid, match in matches(read_json(batch / 'batch-report.json')).items():
            if rid in base_ids:
                continue
            if 'files' not in match:
                failures[rid] = {'replay_id': rid, 'state': match['state']}
                continue
            attempt = match['attempt']
            attempt_folder = batch / 'matches' / rid / attempt
            run = attempt_folder / 'run'
            require(accepted(run, rid) and file_records(run) == match['files'], f'Invalid checkpoint: {rid}')
            job = match['job']
            stats = read_json(run / 'independent-audit.json')
            replay = demos / (rid + '.sdfz')
            require(sha256(replay) == job['compressed_sha256'], f'Replay hash differs: {rid}')
            files = {name: archive_file(run / name, release) for name in match['files']}
            require(all(files[name]['sha256'] == match['files'][name]['sha256'] for name in files),
                    f'Capture bytes changed during packaging: {rid}')
            files['replay.sdfz'] = archive_file(replay, release)
            path = release / 'manifests' / (rid + '.json')
            path.parent.mkdir(parents=True, exist_ok=True)
            manifest = {'format': 'data05-native-xz-parts-v1', 'complete': True, 'replay_id': rid,
                        'split': job['split'], 'metadata': job, 'files': files,
                        'observation_schema': 'legacy-audit', 'player_policy_approved': False,
                        'source_commands': stats['source_commands'], 'requests_joined': stats['pairs_verified'],
                        'simulation_seconds': stats['recorded_endpoint_frame'] / 30}
            if path.exists():
                require(read_json(path) == manifest, f'Existing match release differs: {rid}')
            else:
                save(path, manifest)
            entries[rid] = {'replay_id': rid, 'split': job['split'], 'sha256': sha256(path),
                            'manifest': path.relative_to(release).as_posix(),
                            'simulation_seconds': manifest['simulation_seconds']}
    novel = len(entries)
    index = {'format': 'data08-raw-corpus-expansion-v1', 'match_count': novel,
             'baseline_release': {'match_count': base['match_count'], 'sha256': sha256(BASE),
                                  'index': BASE.relative_to(ROOT).as_posix()},
             'novel_validated_matches': novel, 'total_validated_matches_including_baseline': base['match_count'] + novel,
             'target': target, 'shortfall': max(0, target - base['match_count'] - novel),
             'novel_match_hours': sum(entry['simulation_seconds'] for entry in entries.values()) / 3600,
             'novel_player_hours': sum(entry['simulation_seconds'] for entry in entries.values()) / 1800,
             'observation_schema': 'legacy-audit', 'player_policy_approved': False,
             'failed_matches': [failures[rid] for rid in sorted(failures.keys() - entries.keys())],
             'matches': [entries[rid] for rid in sorted(entries)]}
    save(index_path, index)
    return index


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    scale = commands.add_parser('benchmark')
    scale.add_argument('reports', type=Path, nargs=3)
    scale.add_argument('--out', type=Path, required=True)
    recovery = commands.add_parser('restart')
    recovery.add_argument('clean', type=Path)
    recovery.add_argument('resumed', type=Path)
    recovery.add_argument('--out', type=Path, required=True)
    publish = commands.add_parser('package')
    publish.add_argument('batches', type=Path, nargs='+')
    publish.add_argument('--demos', type=Path, required=True)
    publish.add_argument('--release', type=Path, required=True)
    publish.add_argument('--target', type=int, default=1000)
    args = parser.parse_args()
    if args.command == 'package':
        result = package(args.batches, args.demos, args.release, args.target)
    else:
        require(not args.out.exists(), 'Comparison report must have a fresh path')
        result = (benchmark(args.reports) if args.command == 'benchmark'
                  else restart(read_json(args.clean), read_json(args.resumed)))
        args.out.parent.mkdir(parents=True, exist_ok=True)
        save(args.out, result)
    print(json.dumps({k: v for k, v in result.items() if k not in ('matches', 'reports')}, indent=2))


if __name__ == '__main__':
    main()
