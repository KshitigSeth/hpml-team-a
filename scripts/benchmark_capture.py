#!/usr/bin/env python3
"""Serial, resource-limited control/legacy/compact replay-section benchmark."""
import argparse
from collections import defaultdict
import csv
import fcntl
from itertools import groupby, zip_longest
import json
from pathlib import Path
import statistics
import shutil
import os
import subprocess
import sys
import time

from audit_engine_log import audit
from data05_resource_guard import require_capture_budget
from join_state_commands import player_teams_from_script, read_jsonl
from package_data05 import archive_file
from restore_data05 import restore_file, safe_path
from run_data01 import measure, sha256
from run_data05_match import ROOT, require, save
from state_stream import iter_states

RID = 'cb99b26a95bd6b6b221a22b458cbd856'


def compare_states(left, right, first, last):
    rows, coverage = 0, defaultdict(list)
    for a, b in zip_longest(iter_states(left), iter_states(right)):
        require(a is not None and a == b, f'Observation mismatch at row {rows}')
        coverage[a['viewTeam']].append(a['frame'])
        rows += 1
    require(bool(coverage), 'Empty observation comparison')
    for frames in coverage.values():
        require(frames == list(range(first, last + 1)), 'Missing, repeated or reordered section frames')
    return {'passed': True, 'rows': rows, 'teams': sorted(coverage), 'first_frame': first,
            'last_frame': last, 'comparison': 'Exact parsed observations, including field presence, values and unit-array order; no float tolerance.'}


def audit_references(embedded, references, states, canonical=lambda value: value):
    result = {}
    for name in ('state_command_pairs.jsonl', 'state_action_groups.jsonl'):
        frames = iter(groupby(iter_states(states), key=lambda row: row['frame']))
        current_frame, views, count = -1, {}, 0
        for original, reference in zip_longest(read_jsonl(embedded / name), read_jsonl(references / name)):
            require(original is not None and reference is not None, 'Reference row count differs')
            team, frame = reference['state_ref']
            require(frame == reference['action_frame'] - 1 and team == reference['view_team'], 'Noncausal reference')
            while current_frame < frame:
                current_frame, group = next(frames)
                views = {row['viewTeam']: row for row in group}
            require(current_frame == frame and canonical(original['state']) == canonical(views[team]['state']), 'Reference resolved to a changed observation')
            require({k: v for k, v in original.items() if k != 'state'} ==
                    {k: v for k, v in reference.items() if k != 'state_ref'}, 'Reference changed action or metadata')
            count += 1
        result[name] = count
    require(result['state_command_pairs.jsonl'] > 0, 'Benchmark section contains no paired actions')
    return {'passed': True, 'counts': result}



def finalize(args, runs):
    manifest = json.loads((args.evidence / 'manifest.json').read_text())
    args.start_frame = manifest['first_frame']
    args.repetitions = manifest['repetitions']
    last = manifest['last_frame']
    replay = ROOT / 'runtime/data05/demos' / (RID + '.sdfz')
    commands, players = args.out / 'commands.jsonl', args.out / 'player_teams.txt'
    require([r['mode'] for r in runs] == manifest['order'], 'Not all benchmark captures are complete')
    for record in runs:
        require(record['measurement']['exit_status'] == 0, 'Failed benchmark capture')
        require(record['profile']['frames'] == last - args.start_frame + 1, 'Incomplete benchmark section')
    legacy = args.out / 'legacy-1/data/bar_state_frames.jsonl'
    compact = args.out / 'compact-1/data/bar_state_frames.compact.jsonl'
    checks = []
    for i in range(1, args.repetitions + 1):
        checks.append(compare_states(args.out / f'legacy-{i}/data/bar_state_frames.jsonl', args.out / f'compact-{i}/data/bar_state_frames.compact.jsonl', args.start_frame, last))
    if args.repetitions == 2:
        checks.append(compare_states(legacy, args.out / 'legacy-2/data/bar_state_frames.jsonl', args.start_frame, last))
    postprocess = {}
    for mode, states, output in [('embedded', legacy, args.out / 'paired-embedded'), ('reference', compact, args.out / 'paired-reference')]:
        postprocess[mode] = measure('join-' + mode, [sys.executable, ROOT / 'scripts/join_state_commands.py', '--states', states,
            '--commands', commands, '--startscript', players, '--out', output, '--end-frame', last, '--state-mode', mode], args.out, args.timeout)
    reference_check = audit_references(args.out / 'paired-embedded', args.out / 'paired-reference', compact)
    release = args.evidence / 'release';files, compression = {}, {}
    for run in runs:
        name = run['name'];source = args.out / name
        names = ['playback-metrics.json', 'engine-audit.json', 'data/capture_profile.json',
                 'data/springsettings.cfg', 'data/bar_state_command_widget.jsonl']
        if run['mode'] != 'control':
            names.append('data/bar_state_frames.compact.jsonl' if run['mode'] == 'compact' else 'data/bar_state_frames.jsonl')
        for item in names:
            started, cpu = time.perf_counter(), time.process_time()
            files[name + '/' + item] = archive_file(source / item, release)
            if 'bar_state_frames' in item:
                compression[name] = {'wall_seconds': time.perf_counter()-started, 'cpu_seconds': time.process_time()-cpu,
                    'raw_bytes': files[name+'/'+item]['bytes'], 'xz_bytes': sum(p['bytes'] for p in files[name+'/'+item]['parts'])}
    extras = [commands, players, args.out / 'decode-metrics.json', args.out / 'join-embedded-metrics.json', args.out / 'join-reference-metrics.json']
    extras += [p for mode in ('embedded', 'reference') for p in (args.out / ('paired-'+mode)).glob('*.json*')]
    for p in extras:files[p.relative_to(args.out).as_posix()] = archive_file(p, release)
    files['replay.sdfz'] = archive_file(replay, release)
    save(release / 'index.json', {'format': 'capture-benchmark-xz-v1', 'files': files})
    medians = {mode: {key: statistics.median(r['profile'][key] for r in runs if r['mode'] == mode)
                     for key in ('window_seconds', 'query_seconds', 'encode_seconds', 'write_seconds', 'flush_seconds', 'gc_seconds', 'state_bytes')}
               for mode in ('legacy', 'compact', 'control')}
    paired_sizes = {mode: sum(p.stat().st_size for p in (args.out / ('paired-'+mode)).glob('*.jsonl')) for mode in ('embedded', 'reference')}
    result = {'passed': True, 'section_checks': checks, 'reference_check': reference_check,
              'median_profiles': medians, 'window_speedup': medians['legacy']['window_seconds']/medians['compact']['window_seconds'],
              'capture_bytes_ratio': medians['legacy']['state_bytes']/medians['compact']['state_bytes'],
              'postprocess_measurements': postprocess, 'paired_bytes': paired_sizes, 'compression': compression,
              'analysis_source_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(),
              'published_original_files': len(files), 'publication_index_sha256': sha256(release / 'index.json'),
              'limits': 'Two short-section repeats when repetitions=2; no claim about full-match speedup, other maps, GPU performance or parallel throughput. Window timing excludes startup and prefix replay. Both variants use identical timing instrumentation.'}
    save(args.evidence / 'results.json', result)
    print(json.dumps({'passed': True, 'speedup': result['window_speedup'], 'bytes_ratio': result['capture_bytes_ratio']}), flush=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT / 'output/capture-benchmark/v3')
    parser.add_argument('--evidence', type=Path, default=ROOT / 'evidence/capture-benchmark/v3')
    parser.add_argument('--start-frame', type=int, default=24000)
    parser.add_argument('--frames', type=int, default=300)
    parser.add_argument('--repetitions', type=int, choices=(1, 2), default=2)
    parser.add_argument('--timeout', type=int, default=1200)
    parser.add_argument('--restore-to', type=Path)
    parser.add_argument('--finalize-only', action='store_true', help='Recheck and package completed captures without replaying the engine.')
    parser.add_argument('--reuse-reference', type=Path, help='Reuse completed baseline/control runs with identical widget/common code and section bounds.')
    parser.add_argument('--native-suite', action='store_true', help='Compare JSON deltas, native unit deltas and native field deltas.')
    args = parser.parse_args()
    if args.restore_to:
        release = args.evidence / 'release'
        index = json.loads((release / 'index.json').read_text())
        for name, record in index['files'].items():
            restore_file(release, safe_path(args.restore_to, name), record)
        print(f"Restored and verified {len(index['files'])} exact benchmark files.")
        return
    require(args.frames > 0 and args.start_frame >= 0 and args.timeout > 0, 'Invalid benchmark bounds')
    resource = require_capture_budget()
    lock = (ROOT / 'output/data-05/capture.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    if args.finalize_only:
        require(not (args.evidence / 'results.json').exists(), 'Accepted benchmark evidence is immutable')
        if args.native_suite:
            from native_capture_benchmark import finalize_native
            finalize_native(args, json.loads((args.evidence / 'runs.json').read_text()))
        else:
            finalize(args, json.loads((args.evidence / 'runs.json').read_text()))
        return
    require(not args.out.exists() and not args.evidence.exists(), 'Use fresh versioned benchmark destinations')
    args.out.mkdir(parents=True);args.evidence.mkdir(parents=True)
    row = next(r for r in csv.DictReader((ROOT / 'evidence/data-05/v0_matches.csv').open()) if r['replay_id'] == RID)
    engine, assets = ROOT / 'runtime/engine', ROOT / 'runtime/data'
    replay = ROOT / 'runtime/data05/demos' / (RID + '.sdfz')
    pins = json.loads((ROOT / 'evidence/data-05/completion/input-provenance.json').read_text())
    require(sha256(engine / 'spring-headless') == pins['engine_executable_sha256'], 'Changed engine executable')
    require(sha256(replay) == row['compressed_sha256'], 'Changed source replay')
    asset_report = json.loads((ROOT / 'evidence/data-05/completion/assets.json').read_text())
    map_record = next(r for r in asset_report['maps'] if r['map_file'] == row['map_file'])
    require(sha256(assets / 'maps' / map_record['archive_name']) == map_record['sha256'], 'Changed map archive')
    package = assets / 'packages/94e5ffea31d0f07f69e196472aeba83a.sdp'
    original_pins = json.loads((ROOT / 'evidence/provenance.json').read_text())
    require(sha256(package) == original_pins['files']['game_package.sdp']['sha256'], 'Changed game package')
    decoded = args.out / 'decoded'
    measure('decode', [sys.executable, ROOT / 'scripts/parse_bar_demo.py', replay, '--out', decoded], args.out, args.timeout)
    last = args.start_frame + args.frames - 1
    source_end = json.loads((decoded / 'summary.json').read_text())['gameover_messages'][0]['frame']
    require(last < source_end, 'Section reaches terminal context')
    commands = args.out / 'commands.jsonl'
    with commands.open('w') as output:
        for command in read_jsonl(decoded / 'commands.jsonl'):
            if args.start_frame < command['frame'] <= last:
                output.write(json.dumps(command, separators=(',', ':')) + '\n')
    mapping = player_teams_from_script(decoded / 'startscript.txt')
    players = args.out / 'player_teams.txt'
    players.write_text('[game]{' + ''.join(f'[player{p}]{{team={t};spectator=0;}}' for p, t in sorted(mapping.items())) + '}\n')
    modes = ['compact', 'native', 'native-field'] if args.native_suite else ['legacy', 'compact', 'control']
    if args.repetitions == 2:
        modes += list(reversed(modes))
    source_files = [ROOT / 'lua/bar_proof_common.lua', ROOT / 'lua/bar_capture_compact.lua',
                    ROOT / 'lua/bar_state_command_proof_widget.lua', ROOT / 'scripts/prepare_runtime.py',
                    ROOT / 'scripts/state_stream.py', ROOT / 'scripts/join_state_commands.py', Path(__file__)]
    if args.native_suite:
        source_files += [ROOT / 'lua/bar_capture_native.lua', ROOT / 'scripts/native_state_stream.py', ROOT / 'scripts/native_capture_benchmark.py']
    manifest = {'replay_id': RID, 'map': row['map_name'], 'first_frame': args.start_frame, 'last_frame': last,
                'split': row['split'], 'usage': 'Lossless transport/performance verification only; no model fitting or normalization statistics.',
                'observation_hz': 30, 'repetitions': args.repetitions, 'order': modes, 'resource_profile': resource,
                'source_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(),
                'source_sha256': {p.relative_to(ROOT).as_posix(): sha256(p) for p in source_files},
                'engine_sha256': sha256(engine / 'spring-headless'), 'replay_sha256': sha256(replay),
                'game_package_sha256': sha256(package), 'map_archive_sha256': map_record['sha256'],
                'game_version': row['game_version'], 'engine_version': row['engine_version'],
                'suite': 'native-ablation-v1' if args.native_suite else 'json-delta-v2',
                'scope': 'Short nonterminal replay section; not a complete validated DATA-05 match. Control disables this exporter only; normal engine/game widgets remain enabled.'}
    reused = {}
    if args.reuse_reference:
        require(not args.native_suite, 'Native suite uses fresh matched captures')
        for p in args.reuse_reference.glob('*/data/capture_profile.json'):
            name = p.parent.parent.name
            if not name.startswith(('legacy-', 'control-')):
                continue
            for filename in ('bar_state_command_proof_widget.lua', 'bar_proof_common.lua'):
                copied = p.parent / ('LuaUI/Widgets/' + filename if 'widget' in filename else filename)
                require(sha256(copied) == sha256(ROOT / 'lua' / filename), 'Reference exporter source changed')
            profile = json.loads(p.read_text())
            require((profile['first_frame'], profile['last_frame'], profile['frames']) == (args.start_frame, last, args.frames), 'Reference section differs')
            metric = json.loads((p.parent.parent / 'playback-metrics.json').read_text())
            require(metric['exit_status'] == 0, 'Failed reference run')
            old_engine = json.loads((p.parent.parent / 'engine-audit.json').read_text())
            require(old_engine['compatible'], 'Reference engine failed')
            reused[name] = {'name': name, 'mode': name.split('-')[0], 'measurement': metric,
                            'profile': profile, 'reused_from': p.parent.parent.relative_to(ROOT).as_posix()}
        require(len(reused) == 2 * args.repetitions, 'Missing reference repetitions')
        manifest['reused_reference_runs'] = {name: r['reused_from'] for name, r in reused.items()}
        manifest['timing_design'] = 'Versioned follow-up: reuse baseline/control recordings from the preceding mirrored-order suite; capture two new compact-format runs. Legacy widget and common sources, bounds and resource caps are unchanged. Not an all-fresh interleaved timing suite.'
    save(args.evidence / 'manifest.json', manifest)
    runs, seen = [], defaultdict(int)
    for mode in modes:
        require_capture_budget()
        seen[mode] += 1; name = f'{mode}-{seen[mode]}'
        run = args.out / name; data = run / 'data';run.mkdir()
        if name in reused:
            run.rmdir()
            shutil.copytree(args.reuse_reference / name, run, copy_function=os.link, symlinks=True)
            runs.append(reused[name]);save(args.evidence / 'runs.json', runs)
            print(json.dumps({'reused_reference': name}), flush=True)
            continue
        setup = [sys.executable, ROOT / 'scripts/prepare_runtime.py', engine, data,
                 '--start-frame', args.start_frame, '--max-frame', last, '--max-events', 10000000,
                 '--speed', 1000, '--auto-quit', '--capture-format', mode, '--profile', '--gc-step-kib', 1024]
        subprocess.run(list(map(str, setup)), check=True)
        for directory in ('maps', 'pool', 'packages'):
            target = data / directory
            if target.exists():target.rmdir()
            target.symlink_to(assets / directory, target_is_directory=True)
        print(json.dumps({'starting': name}), flush=True)
        metric = measure('playback', ['bash', ROOT / 'scripts/run_replay.sh', engine, data, replay], run, args.timeout)
        engine_audit = audit(data / 'infolog.txt')
        require(engine_audit['compatible'], 'Engine compatibility failed')
        save(run / 'engine-audit.json', engine_audit)
        profile = json.loads((data / 'capture_profile.json').read_text())
        require((profile['first_frame'], profile['last_frame'], profile['frames']) == (args.start_frame, last, args.frames), 'Section was not fully captured')
        require(profile['reason'] == 'frame_limit', 'Wrong section termination')
        require(0 < profile['window_seconds'] <= metric['wall_seconds'] + 0.5, 'Invalid window timer units or bounds')
        record = {'name': name, 'mode': mode, 'measurement': metric, 'profile': profile}
        runs.append(record);save(args.evidence / 'runs.json', runs)
        print(json.dumps({'finished': name, 'window_seconds': profile['window_seconds'], 'bytes': profile['state_bytes']}), flush=True)
    if args.native_suite:
        from native_capture_benchmark import finalize_native
        finalize_native(args, runs)
    else:
        finalize(args, runs)


if __name__ == '__main__':
    main()
