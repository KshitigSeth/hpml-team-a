#!/usr/bin/env python3
"""Run an isolated, resumable batch of pinned native replay extractions."""
import argparse
import csv
import errno
import fcntl
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from data05_resource_guard import resource_profile
from run_data01 import StageFailure, sha256
from run_data05_match import ROOT, matching_map_assets, require, run_match, save
from split_replays import assign_split

VERSIONS = ROOT / 'evidence/version-adapt/versions.json'
OUTPUT_FILES = (
    'data/bar_state_frames.native.bin', 'data/bar_state_command_widget.jsonl',
    'data/bar_unit_table.json', 'decoded/command_packets.jsonl', 'decoded/commands.jsonl',
    'paired/state_command_pairs.jsonl', 'paired/state_action_groups.jsonl',
    'paired/command_outcomes.jsonl', 'paired/pairing_summary.json',
    'player_teams.txt', 'unit-table-check.json', 'unit-ids.json', 'validation.json',
    'independent-audit.json', 'status.json', 'manifest.json', 'engine-audit.json',
    'metrics.json', 'data/capture_profile.json', 'data/springsettings.cfg',
    'decoded/summary.json', 'decode-metrics.json',
    'playback-metrics.json', 'join-metrics.json',
)
# These artifacts carry stable capture results rather than machine-specific timings.
PARITY_FILES = OUTPUT_FILES[:12] + ('validation.json',)
TRANSIENT_CODES = {124, 137, 143, -9, -15}
TRANSIENT_IO = {errno.EAGAIN, errno.EBUSY, errno.ESTALE}


def read_json(path):
    return json.loads(path.read_text())


def load_jobs(path):
    with path.open(newline='') as stream:
        jobs = list(csv.DictReader(stream))
    versions = read_json(VERSIONS)['versions']
    require(bool(jobs), 'Empty jobs manifest')
    seen = set()
    for job in jobs:
        rid = job['replay_id']
        require(bool(re.fullmatch('[0-9a-f]{32}', rid)) and rid not in seen, 'Duplicate or invalid replay ID')
        require(bool(re.fullmatch('[0-9a-f]{64}', job['compressed_sha256'])), f'Missing pinned replay hash: {rid}')
        require(job['split'] == assign_split(rid), f'Unexpected match split: {rid}')
        version = job['game_version'].removeprefix('Beyond All Reason ')
        require(version in versions and versions[version]['engine'] == job['engine_version'],
                f'Unsupported pinned game/engine version: {rid}')
        seen.add(rid)
    return jobs, versions


def capture_budget():
    require(platform.system() == 'Linux' and platform.machine() == 'x86_64',
            'Native extraction requires x86-64 Linux and the pinned engine')
    profile = resource_profile()
    require(profile['memory_max'] != 'max' and profile['cpu_max'].split()[0] != 'max'
            and profile['swap_max'] == '0', 'Use a scoped service with explicit CPU and memory limits and no swap')
    require(profile['nice'] >= 10 and profile['io_priority'].startswith('idle')
            and profile['oom_score_adj'] >= 500, 'Use the documented capture service scheduling controls')
    cpu_stat = Path('/sys/fs/cgroup') / profile['group'].lstrip('/') / 'cpu.stat'
    profile['cpu_usage_usec'] = int(dict(line.split() for line in cpu_stat.read_text().splitlines())['usage_usec'])
    return profile


def file_records(run):
    return {name: {'bytes': (run / name).stat().st_size, 'sha256': sha256(run / name)}
            for name in OUTPUT_FILES}


def accepted(run, replay_id):
    status = read_json(run / 'status.json')
    return (status['complete'] and status['replay_id'] == replay_id
            and read_json(run / 'validation.json')['valid']
            and read_json(run / 'independent-audit.json')['passed']
            and read_json(run / 'engine-audit.json')['compatible']
            and read_json(run / 'unit-table-check.json')['passed'])


def replay_job(job, root, capture, retries):
    rid = job['replay_id']
    folder = root / rid
    folder.mkdir(parents=True, exist_ok=True)
    checkpoint = folder / 'complete.json'
    attempts = sorted(folder.glob('attempt-*'))
    if checkpoint.exists():
        record = read_json(checkpoint)
        attempt_name = record['attempt']
        require(record['job'] == job and bool(re.fullmatch(r'attempt-[0-9]{6}', attempt_name)),
                f'Checkpoint identity mismatch: {rid}')
        run = folder / attempt_name / 'run'
        require(accepted(run, rid) and file_records(run) == record['files'],
                f'Completed checkpoint failed verification: {rid}')
        return {**record, 'state': 'reused'}

    for attempt in attempts:
        result_path = attempt / 'result.json'
        if not result_path.exists():
            # There is no live worker under this batch lock. Preserve the
            # interrupted directory and restart this match in a fresh one.
            save(result_path, {'attempt': attempt.name, 'state': 'interrupted', 'seconds': None})
    if attempts:
        result = read_json(attempts[-1] / 'result.json')
        if result['state'] == 'incompatible':
            return {'job': job, **result}
    if len(attempts) >= 1 + retries:
        return {'job': job, 'state': 'retry_limit', 'attempts': len(attempts)}

    for number in range(len(attempts) + 1, 2 + retries):
        attempt = folder / f'attempt-{number:06d}'
        attempt.mkdir()
        run = attempt / 'run'
        timer = time.monotonic()
        try:
            capture(run)
            require(accepted(run, rid), 'Capture finished without passing all validation gates')
            record = {'job': job, 'attempt': attempt.name, 'files': file_records(run),
                      'seconds': time.monotonic() - timer}
            save(checkpoint, record)
            return {**record, 'state': 'validated'}
        except (ValueError, StageFailure, OSError, subprocess.SubprocessError) as error:
            elapsed = time.monotonic() - timer
            transient = (isinstance(error, StageFailure) and error.returncode in TRANSIENT_CODES
                         or isinstance(error, subprocess.TimeoutExpired)
                         or isinstance(error, OSError) and error.errno in TRANSIENT_IO)
            state = 'transient_failure' if transient else 'incompatible'
            report = {'attempt': attempt.name, 'state': state, 'seconds': elapsed,
                      'error': f'{type(error).__name__}: {error}'}
            save(attempt / 'result.json', report)
            if not transient:
                return {'job': job, **report}
            if number <= retries:
                time.sleep(min(2 ** (number - 1), 8))
    return {'job': job, **report, 'state': 'retry_limit'}


def verify_assets(jobs, versions, engine, assets, demos, out):
    engine_version = subprocess.check_output([engine / 'spring-headless', '--sync-version'], text=True).strip()
    require(sha256(engine / 'spring-headless') ==
            read_json(ROOT / 'evidence/data-01/full-a/manifest.json')['engine_executable_sha256'],
            'Engine executable differs from the pinned capture')
    checked = set()
    maps = list((assets / 'maps').iterdir())
    for job in jobs:
        require(job['engine_version'] == engine_version, 'Incompatible engine selected for batch')
        version = job['game_version'].removeprefix('Beyond All Reason ')
        pin = versions[version]
        require(len(matching_map_assets(maps, job['map_file'])) == 1,
                f'Expected one map asset: {job["map_name"]}')
        replay = demos / (job['replay_id'] + '.sdfz')
        require(sha256(replay) == job['compressed_sha256'], f'Missing or changed replay: {replay.name}')
        if version not in checked:
            package = assets / 'packages' / pin['rapid_package']
            require(sha256(package) == pin['rapid_package_sha256'], 'Incorrect Rapid package')
            with (out / f'{version}-pool.stdout').open('w') as log:
                subprocess.run([sys.executable, ROOT / 'scripts/verify_pool.py', package, assets / 'pool',
                                '--output', out / f'{version}-pool.json'], check=True, stdout=log)
            checked.add(version)


def summarize(out, reports, elapsed, profiles, workers, fs, reused):
    complete = [result for result in reports if 'files' in result]
    fresh = [result for result in complete if result['state'] == 'validated']
    attempts = [read_json(p) for p in sorted((out / 'matches').glob('*/attempt-*/result.json'))]
    metrics = [
        read_json(out / 'matches' / r['job']['replay_id'] / r['attempt'] / 'run/metrics.json')
        for r in fresh
    ]
    stage_totals = {stage: sum(m[stage]['wall_seconds'] for m in metrics) for stage in ('decode', 'playback', 'join')}
    core_hours = sum(sum(v['user_seconds'] + v['system_seconds'] for v in m.values()) for m in metrics) / 3600
    phases = [
        read_json(out / 'matches' / r['job']['replay_id'] / r['attempt'] / 'run/data/capture_profile.json')
        for r in fresh
    ]
    phase_totals = {key: sum(p[key] for p in phases) for key in
                    ('query_seconds', 'encode_seconds', 'write_seconds', 'flush_seconds')}
    player_hours = 0.0
    for result in fresh:
        capture = read_json(out / 'matches' / result['job']['replay_id'] / result['attempt'] / 'run/manifest.json')
        player_hours += capture['expected_end_frame'] / 30 / 3600 * len(capture['player_to_team'])
    cpu_usec = profiles[1]['cpu_usage_usec'] - profiles[0]['cpu_usage_usec']
    return {
        'workers': workers, 'elapsed_seconds': elapsed, 'batch_requested': len(reports),
        'validated': len(complete), 'fresh_validated': len(fresh), 'reused': reused,
        'failed_matches': len(reports) - len(complete),
        'failed_match_fraction': (len(reports) - len(complete)) / len(reports),
        'failure_attempt_seconds_total': sum(a['seconds'] for a in attempts if a['seconds'] is not None),
        'interrupted_attempts': sum(a['state'] == 'interrupted' for a in attempts),
        'validated_games_per_hour': len(fresh) * 3600 / elapsed,
        'validated_player_hours_per_day': player_hours * 86400 / elapsed,
        'batch_cpu_hours_per_validated_game': cpu_usec / 3.6e9 / len(fresh) if fresh else None,
        'measured_stage_cpu_hours_per_validated_game': core_hours / len(fresh) if fresh else None,
        'mean_capture_bytes_per_validated_game': (
            sum(sum(f['bytes'] for f in r['files'].values()) for r in fresh) / len(fresh) if fresh else None
        ),
        'measured_stage_wall_seconds_sum': stage_totals,
        'measured_playback_profile_seconds_sum': phase_totals,
        'resource_profile_start': profiles[0], 'resource_profile_end': profiles[1], 'storage': fs,
        'cache_policy': 'No eviction. Verified Rapid package files are read during preflight for each batch.',
        'matches': reports,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jobs', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--engine', type=Path, default=ROOT / 'runtime/engine')
    parser.add_argument('--assets', type=Path, default=ROOT / 'runtime/data')
    parser.add_argument('--demos', type=Path, default=ROOT / 'runtime/data06/demos')
    parser.add_argument('--workers', type=int, choices=(1, 2, 4), required=True)
    parser.add_argument('--retries', type=int, default=2)
    parser.add_argument('--timeout', type=int, default=14400)
    parser.add_argument('--speed', type=int, default=20)
    args = parser.parse_args()
    require(args.retries >= 1 and args.timeout > 0 and args.speed > 0, 'Invalid retry, timeout, or speed')
    jobs, versions = load_jobs(args.jobs)
    start = capture_budget()
    out, engine, assets, demos = (path.resolve() for path in (args.out, args.engine, args.assets, args.demos))
    out.mkdir(parents=True, exist_ok=True)
    lock = ROOT / 'output/data-05/capture.lock'
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open('a') as guard:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        sources = sorted([*ROOT.glob('scripts/*.py'), *ROOT.glob('lua/*.lua'), ROOT / 'scripts/run_replay.sh'])
        source_lock = hashlib.sha256(''.join(sha256(p) for p in sources).encode()).hexdigest()
        config = {'jobs_sha256': sha256(args.jobs), 'versions_sha256': sha256(VERSIONS),
                  'capture_implementation_sha256': source_lock,
                  'engine': str(engine), 'assets': str(assets), 'demos': str(demos),
                  'workers': args.workers, 'timeout': args.timeout, 'speed': args.speed}
        contract = out / 'config.json'
        if contract.exists():
            require(read_json(contract) == config, 'Batch inputs changed. Use a new output directory.')
        else:
            save(contract, config)
        verify_assets(jobs, versions, engine, assets, demos, out)
        storage = subprocess.check_output(['findmnt', '-n', '-o', 'SOURCE,FSTYPE,TARGET', '-T', out], text=True).strip()
        cpu = next(line.split(':', 1)[1].strip() for line in Path('/proc/cpuinfo').read_text().splitlines()
                   if line.startswith('model name'))
        fs = {'mount': storage, 'free_bytes_start': shutil.disk_usage(out).free,
              'cpu_model': cpu, 'affinity_cpu_count': len(os.sched_getaffinity(0)), 'platform': platform.platform()}

        def extract(job):
            pin = versions[job['game_version'].removeprefix('Beyond All Reason ')]
            def capture(run):
                run_match(job, engine, assets, demos, run, args.timeout, args.speed, 'native-field',
                          capture_budget=capture_budget, version_pin=pin)
            return replay_job(job, out / 'matches', capture, args.retries)

        start = capture_budget()
        timer = time.monotonic()
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            reports = list(pool.map(extract, jobs))
        elapsed = time.monotonic() - timer
        reused = sum(r['state'] == 'reused' for r in reports)
        report = summarize(out, reports, elapsed, [start, capture_budget()], args.workers, fs, reused)
        save(out / 'batch-report.json', report)
        print(json.dumps({k: v for k, v in report.items() if k != 'matches'}, indent=2))
        return bool(report['failed_matches'])


if __name__ == '__main__':
    raise SystemExit(main())
