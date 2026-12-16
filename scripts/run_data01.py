#!/usr/bin/env python3
"""Run one isolated, measured DATA-01 capture. Assets must already be verified."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''):
            digest.update(block)
    return digest.hexdigest()


class StageFailure(RuntimeError):
    def __init__(self, stage, returncode, run):
        super().__init__(f'{stage} failed ({returncode}); inspect {run}')
        self.stage = stage
        self.returncode = returncode


def measure(name, command, run, timeout):
    metric = run / (name+'-metrics.json')
    started = time.time()
    with (run/(name+'.stdout.log')).open('w') as stdout, (run/(name+'.stderr.log')).open('w') as stderr:
        result = subprocess.run(['/usr/bin/time', '-f',
            '{"wall_seconds":%e,"user_seconds":%U,"system_seconds":%S,"peak_rss_kib":%M,"exit_status":%x}',
            '-o', str(metric), 'timeout', '--signal=TERM', '--kill-after=10', str(timeout), *map(str, command)],
            stdout=stdout, stderr=stderr)
    # GNU time prefixes a diagnostic for unsuccessful commands; preserve it separately.
    raw = metric.read_text() if metric.exists() else ''
    if result.returncode and '{' not in raw:
        raise StageFailure(name, result.returncode, run)
    data = json.loads(raw[raw.index('{'):])
    data.update(command=list(map(str, command)), started_unix=started,
                process_returncode=result.returncode)
    metric.write_text(json.dumps(data, indent=2)+'\n')
    if result.returncode:
        raise StageFailure(name, result.returncode, run)
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--engine', type=Path, required=True)
    p.add_argument('--assets', type=Path, required=True, help='Prepared asset data directory with maps, pool and packages')
    p.add_argument('--replay', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--short', action='store_true', help='Reproduce frames 0–1800')
    p.add_argument('--speed', type=int, default=20)
    p.add_argument('--timeout', type=int, default=1800)
    a = p.parse_args()
    engine, assets, replay, run = (x.resolve() for x in (a.engine, a.assets, a.replay, a.out))
    pins = json.loads((ROOT/'evidence/provenance.json').read_text())
    for path, name in ((replay, 'bar_sample.sdfz'),
                       (assets/'maps/great_divide_v1.sd7', 'great_divide_v1.sd7'),
                       (assets/'packages/94e5ffea31d0f07f69e196472aeba83a.sdp', 'game_package.sdp')):
        if sha256(path) != pins['files'][name]['sha256']:
            raise ValueError(f'Pinned input hash mismatch: {path}')
    engine_version = subprocess.check_output([str(engine/'spring-headless'), '--sync-version'], text=True).strip()
    if engine_version != pins['engineVersion']:
        raise ValueError(f'Engine version mismatch: {engine_version}')
    run.mkdir(parents=True, exist_ok=False)
    metrics = {}
    metrics['decode'] = measure('decode', [sys.executable, ROOT/'scripts/parse_bar_demo.py', replay,
                                         '--out', run/'decoded'], run, a.timeout)
    decoded = json.loads((run/'decoded/summary.json').read_text())
    if not decoded['gameover_messages']:
        raise ValueError('Replay has no recorded GAMEOVER endpoint')
    end = 1800 if a.short else decoded['gameover_messages'][0]['frame']
    setup = [sys.executable, ROOT/'scripts/prepare_runtime.py', engine, run/'data',
             '--max-frame', str(end), '--max-events', '100000', '--speed', str(a.speed), '--auto-quit']
    if not a.short:
        setup.append('--full-match')
    subprocess.run(list(map(str, setup)), check=True)
    for name in ('maps', 'pool', 'packages'):
        target = run/'data'/name
        if target.exists():
            target.rmdir()  # prepare_runtime creates an empty maps directory only
        target.symlink_to(assets/name, target_is_directory=True)
    code_files = sorted([*ROOT.glob('scripts/*.py'), *ROOT.glob('lua/*.lua'), ROOT/'scripts/run_replay.sh'])
    manifest = {'replay_id': 'd2b6b16a453a0b1db4c263d5aa0bc683',
                'replay_sha256': sha256(replay), 'engine': engine_version,
                'engine_executable_sha256': sha256(engine/'spring-headless'),
                'map_sha256': sha256(assets/'maps/great_divide_v1.sd7'),
                'game_package_sha256': sha256(assets/'packages/94e5ffea31d0f07f69e196472aeba83a.sdp'),
                'base_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                'branch': subprocess.check_output(['git', 'branch', '--show-current'], cwd=ROOT, text=True).strip(),
                'source_sha256': {str(f.relative_to(ROOT)): sha256(f) for f in code_files},
                'python': sys.version, 'platform': platform.platform(), 'cpu_count': os.cpu_count(),
                'cpu_model': next((line.split(':', 1)[1].strip() for line in Path('/proc/cpuinfo').read_text().splitlines() if line.startswith('model name')), None),
                'memory_total': Path('/proc/meminfo').read_text().splitlines()[0],
                'expected_end_frame': end, 'requested_playback_speed': a.speed,
                'settings': (run/'data/springsettings.cfg').read_text(),
                'mode': 'short' if a.short else 'complete_match',
                'setup_command': list(map(str, setup))}
    (run/'manifest.json').write_text(json.dumps(manifest, indent=2)+'\n')
    metrics['playback'] = measure('playback', ['bash', ROOT/'scripts/run_replay.sh', engine, run/'data', replay], run, a.timeout)
    subprocess.run([sys.executable, str(ROOT/'scripts/audit_engine_log.py'),
                    str(run/'data/infolog.txt'), '--out', str(run/'engine-audit.json')], check=True)
    metrics['join'] = measure('join', [sys.executable, ROOT/'scripts/join_state_commands.py',
        '--states', run/'data/bar_state_frames.jsonl', '--commands', run/'decoded/commands.jsonl',
        '--startscript', run/'decoded/startscript.txt', '--end-frame', str(end), '--out', run/'paired'], run, a.timeout)
    validation = [sys.executable, ROOT/'scripts/validate_match.py', '--states', run/'data/bar_state_frames.jsonl',
        '--diagnostics', run/'data/bar_state_command_widget.jsonl', '--decoded', run/'decoded/summary.json',
        '--startscript', run/'decoded/startscript.txt', '--paired', run/'paired/pairing_summary.json', '--out', run/'validation.json']
    if a.short:
        validation += ['--expected-end', str(end)]
    subprocess.run(list(map(str, validation)), check=True)
    for stage, folder in (('decode', run/'decoded'), ('playback', run/'data'), ('join', run/'paired')):
        metrics[stage]['output_bytes'] = sum(f.stat().st_size for f in folder.rglob('*') if f.is_file() and not f.is_symlink())
    (run/'metrics.json').write_text(json.dumps(metrics, indent=2)+'\n')
    files = [*run.glob('decoded/*.json*'), *run.glob('paired/*.json*'), run/'data/bar_state_frames.jsonl',
             run/'data/bar_state_command_widget.jsonl', run/'data/infolog.txt', run/'manifest.json', run/'metrics.json', run/'validation.json', run/'engine-audit.json']
    (run/'artifacts.json').write_text(json.dumps({str(f.relative_to(run)): {'bytes': f.stat().st_size, 'sha256': sha256(f)} for f in files}, indent=2)+'\n')
    print(f'Completed {run}')


if __name__ == '__main__':
    main()
