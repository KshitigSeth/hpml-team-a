"""Acceptance, packaging and retrieval checks for native capture ablations."""
from collections import defaultdict
from itertools import zip_longest
import json
from pathlib import Path
import statistics
import subprocess
import sys
import time

from benchmark_capture import RID, audit_references
from native_state_stream import canonical_engine
from package_data05 import archive_file
from run_data01 import measure, sha256
from run_data05_match import ROOT, require, save
from state_stream import iter_states

MODES = ('compact', 'native', 'native-field')


def state_path(root, mode, repetition):
    return root / f'{mode}-{repetition}/data' / ('bar_state_frames.compact.jsonl' if mode == 'compact' else 'bar_state_frames.native.bin')


def compare_canonical(left, right, first, last):
    count, frames = 0, defaultdict(list)
    for a, b in zip_longest(iter_states(left), iter_states(right)):
        require(a is not None and b is not None and canonical_engine(a) == canonical_engine(b), f'Canonical observation mismatch at row {count}')
        frames[a['viewTeam']].append(a['frame']);count += 1
    require(bool(frames), 'No observations compared')
    for seq in frames.values():require(seq == list(range(first, last+1)), 'Frame gaps, duplicates or ordering errors')
    return {'passed': True, 'rows': count, 'perspectives': sorted(frames), 'first_frame': first, 'last_frame': last,
            'numeric_contract': 'Exact canonical engine float32 bits; no tolerance; masks, shapes, booleans and order preserved.'}


def action_windows(commands, first):
    actions = list(commands);result = {}
    for hz in (2, 5):
        stride = 30 // hz;groups = defaultdict(list);ages = [];outside = 0
        for command in actions:
            start = command['frame'] // stride * stride
            observation = start - 1
            if observation < first:
                outside += 1;continue
            require(observation < command['frame'], 'Future observation in action interval')
            groups[(command['player_id'], start)].append(command)
            ages.append(command['frame'] - observation)
        for batch in groups.values():
            keys = [(a['packet_index'], a['command_index']) for a in batch]
            require(keys == sorted(keys), 'Changed same-interval order')
        result[str(hz)] = {'ordered_batches': len(groups), 'actions_covered': len(ages),
                          'outside_section_predecessor': outside,
                          'observation_age_frames': {'min': min(ages, default=None), 'max': max(ages, default=None)},
                          'no_wait_labels_invented': True}
    return result


def finalize_native(args, runs):
    from join_state_commands import read_jsonl
    manifest = json.loads((args.evidence / 'manifest.json').read_text())
    first, last, repetitions = manifest['first_frame'], manifest['last_frame'], manifest['repetitions']
    require([r['mode'] for r in runs] == manifest['order'], 'Incomplete native suite')
    require(all(r['measurement']['exit_status'] == 0 and r['profile']['frames'] == last-first+1 for r in runs), 'Failed or truncated native capture')
    checks = [compare_canonical(state_path(args.out, 'compact', i), state_path(args.out, mode, i), first, last)
              for i in range(1, repetitions+1) for mode in MODES[1:]]
    if repetitions == 2:
        checks += [compare_canonical(state_path(args.out, mode, 1), state_path(args.out, mode, 2), first, last) for mode in MODES]
    # The embedded compatibility join requires ordinary JSONL byte offsets.
    # Expand once after capture, separately measured; native joins stay streaming.
    baseline = args.out / 'baseline-expanded.jsonl'
    if baseline.exists():
        expansion = json.loads((args.out / 'expand-baseline-metrics.json').read_text())
        require(expansion['exit_status'] == 0, 'Previous baseline expansion failed')
        compare_canonical(state_path(args.out, 'compact', 1), baseline, first, last)
    else:
        expansion = measure('expand-baseline', [sys.executable, ROOT / 'scripts/state_stream.py',
                            state_path(args.out, 'compact', 1), baseline], args.out, args.timeout)
    commands, players = args.out / 'commands.jsonl', args.out / 'player_teams.txt'
    joins, references = {}, {}
    for mode in MODES:
        out = args.out / ('paired-' + mode)
        joins[mode] = measure('join-' + mode, [sys.executable, ROOT / 'scripts/join_state_commands.py',
            '--states', baseline if mode == 'compact' else state_path(args.out, mode, 1), '--commands', commands, '--startscript', players,
            '--out', out, '--end-frame', last, '--state-mode', 'embedded' if mode == 'compact' else 'reference'], args.out, args.timeout)
        if mode != 'compact':
            references[mode] = audit_references(args.out / 'paired-compact', out, state_path(args.out, mode, 1), canonical_engine)
    medians = {mode: {key: statistics.median(r['profile'][key] for r in runs if r['mode'] == mode)
                     for key in ('window_seconds', 'query_seconds', 'encode_seconds', 'write_seconds', 'gc_seconds')}
               for mode in MODES}
    winner = min(MODES[1:], key=lambda mode: medians[mode]['window_seconds'])
    if last-first+1 >= 300:
        require(medians[winner]['window_seconds'] < medians['compact']['window_seconds'], 'No measured capture improvement')
    release = args.evidence / 'release';files, sizes, compression = {}, {}, {}
    for run in runs:
        name, mode = run['name'], run['mode'];directory = args.out / name
        state = state_path(args.out, mode, int(name.rsplit('-', 1)[1]))
        paths = [directory / 'playback-metrics.json', directory / 'engine-audit.json', directory / 'data/capture_profile.json',
                 directory / 'data/bar_state_command_widget.jsonl', directory / 'data/springsettings.cfg', state]
        sizes[name] = state.stat().st_size
        for source in paths:
            before = time.perf_counter();record = archive_file(source, release)
            files[source.relative_to(args.out).as_posix()] = record
            if source == state:
                compression[name] = {'wall_seconds': time.perf_counter()-before, 'raw_bytes': record['bytes'],
                                     'xz_bytes': sum(p['bytes'] for p in record['parts'])}
    extras = [commands, players, args.out / 'decode-metrics.json', baseline, args.out / 'expand-baseline-metrics.json']
    for mode in MODES:
        extras += [args.out / ('join-'+mode+'-metrics.json'), *(args.out / ('paired-'+mode)).glob('*.json*')]
    for source in extras:files[source.relative_to(args.out).as_posix()] = archive_file(source, release)
    replay = ROOT / 'runtime/data05/demos' / (RID + '.sdfz')
    files['replay.sdfz'] = archive_file(replay, release)
    save(release / 'index.json', {'format': 'capture-native-archive-v1', 'files': files})
    result = {'passed': True, 'checks': checks, 'references': references, 'median_profiles': medians,
              'recommended_mode': winner, 'speedups_over_json_delta': {m: medians['compact']['window_seconds']/medians[m]['window_seconds'] for m in MODES[1:]},
              'exact_state_bytes': sizes, 'compression': compression, 'join_measurements': joins,
              'baseline_expansion_measurement': expansion,
              'action_window_checks': action_windows(read_jsonl(commands), first),
              'files_published': len(files), 'publication_index_sha256': sha256(release / 'index.json'),
              'analysis_source_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
              'scope': 'Transport equivalence and short-section timings. Legacy audit visibility limitations remain; this does not certify DATA03 or complete DATA04/DATA05.'}
    save(args.evidence / 'results.json', result)
    print(json.dumps({'passed': True, 'recommended_mode': winner, 'speedups': result['speedups_over_json_delta']}), flush=True)
