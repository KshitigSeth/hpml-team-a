#!/usr/bin/env python3
"""Extract one frozen DATA-05 match with independent runtime and raw-data checks."""
import argparse
from collections import Counter
from itertools import zip_longest
import json
import re
import shutil
from pathlib import Path
import subprocess
import sys
import time

from join_state_commands import index_states, player_teams_from_script, read_jsonl
from run_data01 import measure, sha256
from validate_match import validate
from audit_engine_log import audit as audit_engine
from data05_resource_guard import require_capture_budget

ROOT = Path(__file__).resolve().parents[1]
STAGES = ('download', 'engine', 'game', 'map', 'decode', 'playback', 'extraction', 'validation')


def save(path, value):
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2) + '\n')
    temporary.replace(path)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def matching_map_assets(files, map_file):
    archives = [path for path in files if path.is_file() and path.suffix.lower() in ('.sd7', '.sdz')]
    stem = map_file.casefold()
    exact = [path for path in archives if path.stem.casefold() == stem]
    if exact:
        return exact
    # Some replay metadata uses the map's display name where BAR publishes an
    # underscore-separated archive name. Keep exact matches first.
    alias = stem.replace(' ', '_')
    return [path for path in archives if path.stem.casefold().replace(' ', '_') == alias]


def capture_state_path(run):
    paths = [run / 'data' / name for name in ('bar_state_frames.jsonl', 'bar_state_frames.native.bin')]
    found = [p for p in paths if p.exists()]
    require(len(found) == 1, 'Expected exactly one unambiguous capture state source')
    return found[0]


def audit_capture(run, mapping_path=None):
    """Check actual saved commands, pairs, groups, diagnostics and earlier states."""
    if capture_state_path(run).suffix == '.bin':
        from audit_native_match import audit_native_capture
        return audit_native_capture(run, mapping_path)
    decoded = json.loads((run / 'decoded/summary.json').read_text())
    mapping = player_teams_from_script(mapping_path or run / 'decoded/startscript.txt')
    end = decoded['gameover_messages'][0]['frame']
    commands = list(read_jsonl(run / 'decoded/commands.jsonl'))
    expected = [c for c in commands if 0 < c['frame'] <= end and c['player_id'] in mapping]
    needed = {(mapping[c['player_id']], c['frame'] - 1) for c in expected}
    offsets, by_team = index_states(run / 'data/bar_state_frames.jsonl')
    del by_team
    require(needed.issubset(offsets), 'absent source predecessor')
    identity = lambda c: (c['packet_index'], c['command_index'])
    originals = {identity(command): command for command in expected}
    group_keys, grouped_ids = set(), set()
    # Retain byte offsets and at most one decoded snapshot, never the full
    # predecessor payload corpus. Long matches otherwise consume many GiB.
    with (run / 'data/bar_state_frames.jsonl').open('rb') as source:
        cached_key, cached_row = None, None
        def snapshot(key):
            nonlocal cached_key, cached_row
            if key != cached_key:
                require(key in offsets, f'absent source predecessor {key}')
                source.seek(offsets[key])
                cached_row = json.loads(source.readline())
                cached_key = key
            return cached_row
        pairs = iter(read_jsonl(run / 'paired/state_command_pairs.jsonl'))
        for command in expected:
            pair = next(pairs, None)
            require(pair is not None, 'missing pair')
            team = mapping[command['player_id']]
            earlier = snapshot((team, command['frame'] - 1))
            require(pair['action'] == command, 'changed or reordered original command')
            require(pair['state_frame'] == command['frame'] - 1 and pair['action_frame'] == command['frame'], 'noncausal pair')
            require(pair['player_id'] == command['player_id'] and pair['view_team'] == team, 'wrong pair perspective')
            require(pair['state_phase'] == earlier['phase'] and pair['state'] == earlier['state'], 'changed pair observation')
        require(next(pairs, None) is None, 'extra pair')
        for group in read_jsonl(run / 'paired/state_action_groups.jsonl'):
            key = group['player_id'], group['action_frame']
            require(key not in group_keys, 'duplicate action group')
            group_keys.add(key)
            require(group['state_frame'] == key[1] - 1, 'wrong group predecessor')
            earlier = snapshot((mapping[key[0]], key[1] - 1))
            require(group['state'] == earlier['state'], 'changed group observation')
            require(group['view_team'] == mapping[key[0]] and group['state_phase'] == earlier['phase'], 'wrong group perspective/phase')
            require([identity(c) for c in group['actions']] == sorted(identity(c) for c in group['actions']), 'reordered group')
            for command in group['actions']:
                command_id = identity(command)
                require((command['player_id'], command['frame']) == key, 'wrong grouped action')
                require(command_id not in grouped_ids and originals.get(command_id) == command, 'group conservation failed')
                grouped_ids.add(command_id)
    require(grouped_ids == set(originals), 'group conservation failed')
    paired_outcomes = iter(expected)
    outcome_counts = Counter()
    for outcome, command in zip_longest(read_jsonl(run / 'paired/command_outcomes.jsonl'), commands):
        require(outcome is not None and command is not None and outcome['action'] == command, 'outcome conservation failed')
        outcome_counts[outcome['outcome']] += 1
        if outcome['outcome'] == 'paired':
            require(next(paired_outcomes, None) == command, 'incorrect pair classifications')
    require(next(paired_outcomes, None) is None, 'incorrect pair classifications')
    completions, gameovers, callback_count = [], [], 0
    for event in read_jsonl(run / 'data/bar_state_command_widget.jsonl'):
        if event['kind'] == 'completion':
            completions.append(event)
            require(len(completions) == 1, 'duplicate completion')
        elif event['kind'] == 'game_over':
            gameovers.append(event)
            require(len(gameovers) == 1, 'duplicate GameOver')
        elif event['kind'] == 'command':
            callback_count += 1
    require(len(completions) == len(gameovers) == 1, 'missing/duplicate completion or actual GameOver')
    complete = completions[0]
    require(complete['complete'] and complete['reason'] == 'game_over', 'incomplete game')
    require(complete['gameOverFrame'] == gameovers[0]['frame'], 'GameOver evidence mismatch')
    require(complete['sampledFrames'] == end + 1 and complete['lastFrame'] == end, 'wrong capture endpoint/count')
    require(complete['diagnosticEventsDropped'] == 0, 'dropped diagnostic callbacks')
    require(complete['diagnosticEvents'] == callback_count, 'callback accounting mismatch')
    return {'passed': True, 'source_commands': len(commands), 'pairs_verified': len(expected),
            'groups_verified': len(group_keys), 'predecessors_verified': len(needed),
            'original_packet_order_preserved': True, 'player_to_team': mapping,
            'actual_gameover_frame': gameovers[0]['frame'], 'recorded_endpoint_frame': end,
            'outcomes': dict(outcome_counts)}


def run_match(row, engine, assets, demos, run, timeout=7200, speed=20,
              capture_format='legacy', cpu_limit=1.5, *, capture_budget=None, version_pin=None):
    require(capture_format in ('legacy', 'native-field'), 'Unsupported full-match capture format')
    require(cpu_limit == 1.5 or capture_format == 'native-field', 'Higher CPU policy is limited to explicit native captures')
    resource_profile = (require_capture_budget(max_cpu=cpu_limit)
                        if capture_budget is None else capture_budget())
    run.mkdir(parents=True, exist_ok=False)
    status = {'replay_id': row['replay_id'], 'split': row['split'], 'started_unix': time.time(),
              'stages': {stage: 'not_attempted' for stage in STAGES}, 'complete': False}
    stage = 'download'
    metrics = {}
    try:
        replay = demos / (row['replay_id'] + '.sdfz')
        require(sha256(replay) == row['compressed_sha256'], 'frozen replay SHA-256 mismatch')
        status['stages']['download'] = 'passed'
        stage = 'engine'
        pins = json.loads((ROOT / 'evidence/provenance.json').read_text())
        version = subprocess.check_output([str(engine / 'spring-headless'), '--sync-version'], text=True).strip()
        require(version == row['engine_version'] == pins['engineVersion'], 'engine version mismatch')
        engine_hash = sha256(engine / 'spring-headless')
        require(engine_hash == json.loads((ROOT / 'evidence/data-01/full-a/manifest.json').read_text())['engine_executable_sha256'], 'pinned engine executable mismatch')
        status['stages']['engine'] = 'passed'
        stage = 'game'
        if version_pin is None:
            require(row['game_version'] == 'Beyond All Reason test-31368-8379d65', 'unaudited game version')
            package = assets / 'packages/94e5ffea31d0f07f69e196472aeba83a.sdp'
            package_hash = pins['files']['game_package.sdp']['sha256']
        else:
            require(version == version_pin['engine'], 'version pin requires a different engine')
            package = assets / 'packages' / version_pin['rapid_package']
            package_hash = version_pin['rapid_package_sha256']
        require(sha256(package) == package_hash, 'pinned game package mismatch')
        status['stages']['game'] = 'asset_verified'
        stage = 'map'
        maps = matching_map_assets((assets / 'maps').iterdir(), row['map_file'])
        require(len(maps) == 1, f'expected one map asset for {row["map_file"]}')
        map_path = maps[0]
        status['stages']['map'] = 'asset_present'
        stage = 'decode'
        metrics['decode'] = measure('decode', [sys.executable, ROOT / 'scripts/parse_bar_demo.py', replay, '--out', run / 'decoded'], run, timeout)
        decoded = json.loads((run / 'decoded/summary.json').read_text())
        require(bool(decoded['gameover_messages']), 'no independently decoded GAMEOVER endpoint')
        end = int(decoded['gameover_messages'][0]['frame'])
        status['stages']['decode'] = 'passed'
        decoded_script = run / 'decoded/startscript.txt'
        if version_pin is not None:
            from download_replays import inspect
            from unit_registry import match_setup, table_for
            text = decoded_script.read_text()
            setup_metadata = match_setup(text)
            require(setup_metadata['game_version'] == row['game_version'], 'demo game version differs from job')
            recorded_map = re.search(r'\bMapName\s*=\s*([^;]+);', text, re.I)
            require(recorded_map is not None and recorded_map[1].strip() == row['map_name'], 'demo map differs from job')
            require(inspect(replay.read_bytes())['header_game_id'] == row['replay_id'], 'demo game ID differs from job')
            expected_table = table_for(json.loads((ROOT / version_pin['unit_manifest']).read_text()), setup_metadata)
            require(expected_table['flags']['exact'], 'unsupported custom unit definitions')
        mapping = player_teams_from_script(decoded_script)
        require(len(mapping) == 2 and len(set(mapping.values())) == 2, 'selected match is not a two-player duel')
        safe_script = '[game]\n{\n' + ''.join(f'  [player{player}] {{ team={team}; spectator=0; }}\n' for player, team in sorted(mapping.items())) + '}\n'
        (run / 'player_teams.txt').write_text(safe_script)
        setup = [sys.executable, ROOT / 'scripts/prepare_runtime.py', engine, run / 'data', '--max-frame', str(end), '--max-events', '10000000', '--speed', str(speed), '--auto-quit', '--full-match', '--capture-format', capture_format]
        if capture_format == 'native-field':setup += ['--profile']
        subprocess.run(list(map(str, setup)), check=True, stdout=subprocess.DEVNULL)
        if version_pin is not None:
            widget = ROOT / 'lua/bar_unit_table_widget.lua'
            shutil.copyfile(widget, run / 'data/LuaUI/Widgets' / widget.name)
            config = run / 'data/LuaUI/Config/BYAR.lua'
            config.write_text(config.read_text().replace("order={", "order={['BAR Unit Table Export']=2,"))
        for name in ('maps', 'pool', 'packages'):
            target = run / 'data' / name
            if target.exists():
                target.rmdir()
            target.symlink_to(assets / name, target_is_directory=True)
        files = ['scripts/run_data05_match.py', 'scripts/run_data01.py', 'scripts/run_replay.sh', 'scripts/prepare_runtime.py', 'scripts/join_state_commands.py', 'scripts/validate_match.py', 'scripts/audit_engine_log.py', 'scripts/data05_resource_guard.py', 'lua/bar_proof_common.lua', 'lua/bar_state_command_proof_widget.lua']
        if capture_format == 'native-field':
            files += ['lua/bar_capture_compact.lua', 'lua/bar_capture_native.lua', 'scripts/state_stream.py', 'scripts/native_state_stream.py', 'scripts/audit_native_match.py']
        if version_pin is not None:
            files += ['lua/bar_unit_table_widget.lua', 'scripts/unit_registry.py',
                      version_pin['unit_manifest'], 'evidence/version-adapt/unit_vocabulary.json']
        manifest = {'replay_id': row['replay_id'], 'split': row['split'], 'replay_sha256': row['compressed_sha256'],
                    'engine': version, 'engine_executable_sha256': engine_hash, 'game_version': row['game_version'],
                    'game_package_sha256': sha256(package), 'map_name': row['map_name'], 'map_file': map_path.name,
                    'map_sha256': sha256(map_path), 'expected_end_frame': end, 'player_to_team': mapping,
                    'observation_hz': 30, 'alignment': 'GameFrame F-1 for command F', 'requested_speed': speed,
                    'base_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                    'source_sha256': {name: sha256(ROOT / name) for name in files}, 'reuse': False,
                    'capture_format': capture_format,
                    'resource_profile': resource_profile}
        save(run / 'manifest.json', manifest)
        stage = 'playback'
        status['stages']['playback'] = 'running'
        save(run / 'status.json', status)
        metrics['playback'] = measure('playback', ['bash', ROOT / 'scripts/run_replay.sh', engine, run / 'data', replay], run, timeout)
        status['stages']['playback'] = 'passed'
        stage = 'extraction'
        engine_audit = audit_engine(run / 'data/infolog.txt')
        save(run / 'engine-audit.json', engine_audit)
        require(engine_audit['compatible'], 'engine content checksum/desync audit failed')
        status['stages']['engine'] = status['stages']['game'] = status['stages']['map'] = 'runtime_verified'
        if version_pin is not None:
            from unit_registry import canonical_ids, check_export
            exported_table = json.loads((run / 'data/bar_unit_table.json').read_text())
            table_check = check_export(expected_table, exported_table)
            save(run / 'unit-table-check.json', table_check)
            require(table_check['passed'], 'engine unit table differs from predicted table')
            vocabulary = ROOT / 'evidence/version-adapt/unit_vocabulary.json'
            stable_ids = canonical_ids(expected_table, json.loads(vocabulary.read_text())['names'])
            save(run / 'unit-ids.json', {'format': 'bar-match-stable-unit-ids-v1',
                                        'vocabulary_sha256': sha256(vocabulary),
                                        'raw_to_stable_id': stable_ids})
        states = capture_state_path(run)
        join = [sys.executable, ROOT / 'scripts/join_state_commands.py', '--states', states, '--commands', run / 'decoded/commands.jsonl', '--startscript', run / 'decoded/startscript.txt', '--end-frame', str(end), '--out', run / 'paired']
        if capture_format == 'native-field':join += ['--state-mode', 'reference']
        metrics['join'] = measure('join', join, run, timeout)
        status['stages']['extraction'] = 'passed'
        stage = 'validation'
        validation = validate(states, run / 'data/bar_state_command_widget.jsonl', run / 'decoded/summary.json', run / 'decoded/startscript.txt', run / 'paired/pairing_summary.json')
        save(run / 'validation.json', validation)
        require(validation['valid'], f'capture validation failed: {validation["errors"]}')
        independent = audit_capture(run)
        save(run / 'independent-audit.json', independent)
        save(run / 'metrics.json', metrics)
        status['stages']['validation'] = 'passed'
        status['complete'] = True
    except Exception as error:
        status['stages'][stage] = 'failed'
        status['failure_stage'] = stage
        status['error'] = f'{type(error).__name__}: {error}'
        raise
    finally:
        status['finished_unix'] = time.time()
        save(run / 'status.json', status)
    print(json.dumps({'replay_id': row['replay_id'], 'complete': True, 'run': str(run)}), flush=True)
    return status


def main():
    import csv
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('replay_id')
    parser.add_argument('--engine', type=Path, default=ROOT / 'runtime/engine')
    parser.add_argument('--assets', type=Path, default=ROOT / 'runtime/data')
    parser.add_argument('--demos', type=Path, default=ROOT / 'runtime/data05/demos')
    parser.add_argument('--out', type=Path)
    parser.add_argument('--capture-format', choices=('legacy', 'native-field'), default='legacy')
    parser.add_argument('--timeout', type=int, default=14400,
                        help='Per-stage wall-clock limit; four hours accommodates unit-heavy matches at the workstation CPU quota.')
    args = parser.parse_args()
    require(args.timeout > 0, 'stage timeout must be positive')
    rows = list(csv.DictReader((ROOT / 'evidence/data-05/v0_matches.csv').open()))
    row = next((row for row in rows if row['replay_id'] == args.replay_id), None)
    require(row is not None, 'replay is not in the frozen first 20')
    run_match(row, args.engine.resolve(), args.assets.resolve(), args.demos.resolve(), (args.out or ROOT / 'output/data-05/runs' / args.replay_id).resolve(), args.timeout, capture_format=args.capture_format)


if __name__ == '__main__':
    main()
