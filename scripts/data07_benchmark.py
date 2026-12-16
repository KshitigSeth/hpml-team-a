#!/usr/bin/env python3
"""DATA-07 measurements on a sample of the frozen twenty matches.

Every measurement runs in a fresh Python process, so its peak resident memory
is its own. All reads happen after the files were just written or read, so
the operating system's page cache is warm: the timings compare decode and
assembly cost, not disk speed. `compressed bytes read` is reported beside each
timing as the storage-dependent part that a cold cache would add.

  python3 scripts/data07_benchmark.py run --restored runtime/data07/restored \
      --derived runtime/data07/derived --out evidence/data-07/sample-v1
"""
import argparse
import hashlib
import json
import os
import platform
import resource
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ['b2b2b16ae0eaaba8b65de4a93a044d40', 'e680b26a14e52b68c49dcb3a3abce6e8', '0826b26a1a437409a7511c93f6d6e253',
          'beb5b16aa654fd087da54b7ebcb973f7', '326cb16ab00eda55152b7a10a7e5433b']
SEED, BATCH, BATCHES, REPEATS = 7, 32, 32, 3
STRATEGY = 'match_phase_balanced'


def peak_bytes(children=False):
    usage = resource.getrusage(resource.RUSAGE_CHILDREN if children else resource.RUSAGE_SELF).ru_maxrss
    return usage if sys.platform == 'darwin' else usage * 1024


def tree_hash(path):
    from data07_store import sha256
    path = Path(path)
    files = [path] if path.is_file() else sorted(p for p in path.rglob('*') if p.is_file())
    return {str(p.relative_to(path)) if p != path else p.name: {'bytes': p.stat().st_size, 'sha256': sha256(p)} for p in files}


# ---------------------------------------------------------------------- tasks

def task_baseline(spec):
    import numpy  # noqa: F401
    import data07_sampler  # noqa: F401
    return {}


def task_convert(spec):
    import data07_store as store
    source = store.layout_path(spec['derived'], spec['match'], 'native', spec['restored'])
    target = store.layout_path(spec['derived'], spec['match'], spec['layout'])
    seconds = store.convert(source, target, spec['layout'])
    return {'seconds': seconds, 'bytes': store.tree_bytes(target), 'files': tree_hash(target)}


def task_verify(spec):
    import data07_store as store
    source = store.layout_path(spec['derived'], spec['match'], 'native', spec['restored'])
    target = store.layout_path(spec['derived'], spec['match'], spec['layout'])
    return {'snapshots_identical': store.verify_lossless(source, spec['layout'], target)}


def task_sequential(spec):
    import data07_store as store
    snapshots = units = 0
    started = time.perf_counter()
    for match in spec['matches']:
        reader = store.open_reader(spec['layout'], store.layout_path(spec['derived'], match, spec['layout'], spec['restored']))
        for _, _, frame in reader.iterate():
            snapshots += 1
            units += len(frame.mask)
        reader.close()
    seconds = time.perf_counter() - started
    return {'seconds': seconds, 'snapshots': snapshots, 'unit_rows': units,
            'snapshots_per_second': snapshots / seconds, 'unit_rows_per_second': units / seconds}


def _loader(spec):
    import data07_sampler as sampler
    matches = sampler.load_manifest(replay_ids=spec['matches'])
    index = sampler.WindowIndex(matches, spec['history'])
    normalizer = sampler.Normalizer() if spec.get('normalize', True) else None
    loader = sampler.Loader(index, spec['layout'], spec['derived'], spec['restored'], normalizer, block=spec.get('block', False))
    plan = sampler.schedule(index, SEED, 0, spec.get('batch', BATCH), STRATEGY, batches=spec.get('batches', BATCHES))
    return sampler, index, loader, plan


def task_random(spec):
    sampler, index, loader, plan = _loader(spec)
    digest, first = hashlib.sha256(), None
    cells = 0
    started = time.perf_counter()
    for batch in plan:
        arrays = loader.batch(batch)
        if first is None:
            first = time.perf_counter() - started
        cells += arrays['unit_valid'].size
        digest.update(sampler.batch_hash(arrays).encode())
    seconds = time.perf_counter() - started
    result = {'seconds': seconds, 'first_batch_seconds': first, 'windows': int(plan.size),
              'windows_per_second': plan.size / seconds, 'observations_per_second': plan.size * spec['history'] / seconds,
              'bytes_read': loader.bytes_read(), 'bytes_read_per_window': loader.bytes_read() / plan.size,
              'schedule_sha256': sampler.schedule_hash(index, plan), 'batches_sha256': digest.hexdigest(),
              'padded_unit_slots': cells}
    loader.close()
    return result


_WORKER = {}


def _worker_start(spec):
    _WORKER['state'] = _loader(spec)
    _WORKER['return_arrays'] = spec.get('return_arrays', True)


def _worker_batch(number):
    sampler, _, loader, plan = _WORKER['state']
    arrays = loader.batch(plan[number])
    return number, sampler.batch_hash(arrays), arrays if _WORKER['return_arrays'] else None


def task_loader(spec):
    """Batches per second through worker processes, including returning arrays to the parent."""
    import multiprocessing
    sampler, index, loader, plan = _loader(spec)
    hashes = {}
    started = time.perf_counter()
    if spec['workers'] == 0:
        for number, batch in enumerate(plan):
            hashes[number] = sampler.batch_hash(loader.batch(batch))
    else:
        context = multiprocessing.get_context('spawn')
        with context.Pool(spec['workers'], _worker_start, (spec,)) as pool:
            for number, digest, _ in pool.imap(_worker_batch, range(len(plan)), chunksize=1):
                hashes[number] = digest
    seconds = time.perf_counter() - started
    digest = hashlib.sha256(''.join(hashes[n] for n in range(len(plan))).encode()).hexdigest()
    return {'seconds': seconds, 'windows': int(plan.size), 'windows_per_second': plan.size / seconds,
            'batches_sha256': digest, 'peak_child_bytes': peak_bytes(children=True)}


def task_schedule(spec):
    """Index-only analysis over the full frozen training split; needs no observation files."""
    import data07_sampler as sampler
    matches = sampler.load_manifest()
    rows = []
    for history in sampler.HISTORIES:
        index = sampler.WindowIndex(matches, history, split='train')
        overlap = sampler.overlap_summary(index)
        for strategy in sampler.STRATEGIES:
            plan = sampler.schedule(index, SEED, 0, 64, strategy, batches=200)
            row = {'history': history, 'strategy': strategy, 'batch_size': 64}
            row.update(sampler.schedule_statistics(index, plan))
            row['schedule_sha256'] = sampler.schedule_hash(index, plan)
            rows.append(row)
        rows.append({'history': history, 'strategy': 'every_window_once', **overlap})
    frames = [m['frames'] for m in matches if m['split'] == 'train']
    return {'rows': rows, 'training_matches': len(frames), 'shortest_frames': min(frames), 'longest_frames': max(frames)}


def task_redundancy(spec):
    """How often a unit row is unchanged from the previous 30 Hz frame, by stride."""
    import numpy as np
    import data07_store as store
    result = {}
    for stride in (1, 15):
        same = total = whole = pairs = 0
        for match in spec['matches']:
            reader = store.open_reader('npy', store.layout_path(spec['derived'], match, 'npy'))
            a, count = reader.a, reader.count
            for vi, view in enumerate(reader.meta['views']):
                if view not in spec['views'].get(match, []):
                    continue
                starts = np.asarray(a['offsets'][vi * count:(vi + 1) * count + 1])
                f32, i32, u8 = (np.asarray(a[k][starts[0]:starts[-1]]) for k in ('f32', 'i32', 'u8'))
                starts = starts - starts[0]
                for t in range(stride, count, stride):
                    lo, hi, plo, phi = starts[t], starts[t + 1], starts[t - stride], starts[t - stride + 1]
                    total += hi - lo
                    pairs += 1
                    if hi - lo != phi - plo or not np.array_equal(i32[lo:hi, 0], i32[plo:phi, 0]):
                        previous = {int(u): j for j, u in enumerate(i32[plo:phi, 0])}
                        rows = [(j, previous[int(u)]) for j, u in enumerate(i32[lo:hi, 0]) if int(u) in previous]
                        if not rows:
                            continue
                        now, then = np.array(rows).T
                        equal = ((f32[lo:hi][now] == f32[plo:phi][then]).all(axis=1) &
                                 (u8[lo:hi][now] == u8[plo:phi][then]).all(axis=1))
                        same += int(equal.sum())
                        continue
                    equal = (f32[lo:hi] == f32[plo:phi]).all(axis=1) & (u8[lo:hi] == u8[plo:phi]).all(axis=1)
                    same += int(equal.sum())
                    whole += int(equal.all())
            reader.close()
        result[f'stride_{stride}'] = {'unit_rows': int(total), 'unchanged_unit_rows': same,
                                      'unchanged_share': same / total if total else None,
                                      'frame_pairs': pairs, 'fully_unchanged_frames_share': whole / pairs}
    return result


TASKS = {name[5:]: function for name, function in globals().items() if name.startswith('task_')}


def run_task(spec):
    started = time.perf_counter()
    result = TASKS[spec['task']](spec)
    result.update(wall_seconds=time.perf_counter() - started, peak_rss_bytes=peak_bytes())
    return result


CACHE = None


def child(spec):
    """Run one task in a fresh interpreter and return its JSON result.

    Finished results are kept beside the derived files, so an interrupted
    run resumes without repeating or overwriting completed measurements."""
    text = json.dumps(spec, sort_keys=True)
    saved = CACHE / (hashlib.sha256(text.encode()).hexdigest() + '.json') if CACHE else None
    if saved is not None and saved.exists():
        return json.loads(saved.read_text())
    output = subprocess.run([sys.executable, __file__, 'task', text], capture_output=True, text=True, cwd=Path(__file__).parent)
    if output.returncode:
        raise RuntimeError(f'Task failed: {text}\n{output.stderr[-2000:]}')
    result = json.loads(output.stdout.strip().splitlines()[-1])
    if saved is not None:
        saved.write_text(json.dumps(result))
    return result


def repeated(spec, keys, repeats=REPEATS):
    runs = [child(dict(spec, repeat=number)) for number in range(repeats)]
    for stable in ('batches_sha256', 'schedule_sha256', 'snapshots', 'bytes_read'):
        if len({run.get(stable) for run in runs}) != 1:
            raise ValueError(f'{stable} changed between repeats of {spec}')
    summary = dict(runs[0])
    for key in keys:
        values = [run[key] for run in runs]
        summary[key] = statistics.median(values)
        summary[key + '_min'], summary[key + '_max'] = min(values), max(values)
    summary['peak_rss_bytes'] = max(run['peak_rss_bytes'] for run in runs)
    summary['repeats'] = repeats
    return summary


def environment():
    import numpy
    versions = {'python': platform.python_version(), 'numpy': numpy.__version__}
    for name in ('pyarrow', 'zstandard'):
        try:
            versions[name] = __import__(name).__version__
        except ImportError:
            versions[name] = None
    try:
        cpu = subprocess.run(['sysctl', '-n', 'machdep.cpu.brand_string'], capture_output=True, text=True).stdout.strip()
    except OSError:
        cpu = ''
    commit = subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    return {'versions': versions, 'platform': platform.platform(), 'machine': platform.machine(),
            'cpu': cpu or platform.processor(), 'logical_cpus': os.cpu_count(),
            'memory_bytes': os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES'), 'code_commit': commit,
            'page_cache': 'warm; cold-cache reads were not measured because dropping the cache needs root on this host'}


def run(args):
    global CACHE
    import data07_sampler as sampler
    import data07_store as store
    CACHE = args.derived / 'measurements'
    CACHE.mkdir(parents=True, exist_ok=True)
    base = {'restored': str(args.restored.resolve()), 'derived': str(args.derived.resolve()), 'matches': SAMPLE}
    manifest = {m['replay_id']: m for m in sampler.load_manifest(replay_ids=SAMPLE)}
    results = {'version': 'data07-sample-v1', 'environment': environment(), 'sample': [], 'conversion': [],
               'sequential': [], 'random_windows': [], 'loader': []}
    log = lambda text: print(text, file=sys.stderr, flush=True)
    results['baseline_process'] = child({'task': 'baseline'})

    release = json.loads((ROOT / 'evidence/data-05/native-v1/release/index.json').read_text())
    published = {}
    for entry in release['matches']:
        if entry['replay_id'] in manifest:
            files = json.loads((ROOT / 'evidence/data-05/native-v1/release' / entry['manifest']).read_text())['files']
            record = files['data/bar_state_frames.native.bin']
            published[entry['replay_id']] = {'raw_bytes': record['bytes'], 'xz_bytes': sum(p['bytes'] for p in record['parts']),
                                             'sha256': record['sha256']}
    for match in SAMPLE:
        source = store.layout_path(args.derived, match, 'native', args.restored)
        if store.sha256(source) != published[match]['sha256']:
            raise ValueError(f'Restored capture for {match} is not the published file')
        results['sample'].append({'replay_id': match, 'split': manifest[match]['split'],
                                  'preterminal_frames': manifest[match]['frames'], 'views': manifest[match]['views'],
                                  'native_bytes': published[match]['raw_bytes'],
                                  'published_xz_bytes': published[match]['xz_bytes'], 'native_sha256': published[match]['sha256']})
        for layout in store.FORMATS[1:]:
            target = store.layout_path(args.derived, match, layout)
            spec = dict(base, task='convert', match=match, layout=layout)
            done = CACHE / (hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest() + '.json')
            if target.exists() and not done.exists():
                raise ValueError(f'{target} exists without a recorded conversion; remove it so it is measured from scratch')
            row = child(spec)
            row.update(replay_id=match, layout=layout)
            if layout not in ('jsonl', 'jsonl-zst'):
                row.update(child(dict(base, task='verify', match=match, layout=layout)) | {'seconds': row['seconds'],
                                                                                           'peak_rss_bytes': row['peak_rss_bytes']})
            results['conversion'].append(row)
            log(f"convert {match[:8]} {layout}: {row['seconds']:.1f}s {row['bytes']} bytes")

    for layout in store.FORMATS:
        row = repeated(dict(base, task='sequential', layout=layout), ['seconds', 'snapshots_per_second', 'unit_rows_per_second'])
        row['layout'] = layout
        results['sequential'].append(row)
        log(f"sequential {layout}: {row['snapshots_per_second']:.0f} snapshots/s")

    keys = ['seconds', 'windows_per_second', 'observations_per_second', 'first_batch_seconds']
    for history in sampler.HISTORIES:
        reference = None
        for layout in store.RANDOM_ACCESS:
            for block in (False, True):
                if block and layout not in ('npy', 'czst', 'czst-shuf'):
                    continue
                row = repeated(dict(base, task='random', layout=layout, history=history, block=block), keys)
                row.update(layout=layout, history=history, read_path='slice' if block else 'per_frame')
                reference = reference or row['batches_sha256']
                if row['batches_sha256'] != reference:
                    raise ValueError(f'{layout} returned different batches at history {history}')
                results['random_windows'].append(row)
                log(f"random H={history} {layout} {row['read_path']}: {row['windows_per_second']:.0f} windows/s")
    # Layouts without an index decode from the start of the match for every window.
    for layout in ('native', 'jsonl-zst'):
        row = repeated(dict(base, task='random', layout=layout, history=8, batch=4, batches=4), keys, repeats=1)
        row.update(layout=layout, history=8, read_path='scan_from_start', note='16 windows, one run')
        results['random_windows'].append(row)
        log(f"random H=8 {layout} scan: {row['windows_per_second']:.2f} windows/s")

    loader_keys = ['seconds', 'windows_per_second']
    for layout in ('npy', 'czst'):
        for workers in (0, 1, 2, 4, 8):
            row = repeated(dict(base, task='loader', layout=layout, history=32, block=True, workers=workers, batch=64,
                                batches=64), loader_keys)
            row.update(layout=layout, history=32, workers=workers, batch_size=64, varied='workers')
            results['loader'].append(row)
            log(f"loader {layout} workers={workers}: {row['windows_per_second']:.0f} windows/s")
    for batch in (16, 32, 128, 256):
        row = repeated(dict(base, task='loader', layout='npy', history=32, block=True, workers=4, batch=batch,
                            batches=4096 // batch), loader_keys)
        row.update(layout='npy', history=32, workers=4, batch_size=batch, varied='batch_size')
        results['loader'].append(row)
        log(f"loader npy batch={batch}: {row['windows_per_second']:.0f} windows/s")
    # A longer schedule dilutes process start-up; with and without sending the arrays back to the parent.
    for returned in (True, False):
        for workers in (0, 1, 2, 4, 8):
            if workers == 0 and not returned:
                continue
            row = repeated(dict(base, task='loader', layout='npy', history=32, block=True, workers=workers, batch=64,
                                batches=256, return_arrays=returned), loader_keys)
            row.update(layout='npy', history=32, workers=workers, batch_size=64,
                       varied='workers_long' if returned else 'workers_long_hash_only')
            results['loader'].append(row)
            log(f"loader npy long workers={workers} arrays_returned={returned}: {row['windows_per_second']:.0f} windows/s")
    if len({row['batches_sha256'] for row in results['loader'] if row['varied'] == 'workers'}) != 1:
        raise ValueError('Worker count changed the batches')

    results['schedule'] = child({'task': 'schedule'})
    results['redundancy'] = child(dict(base, task='redundancy', views={m: manifest[m]['views'] for m in SAMPLE}))
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / 'results.json').write_text(json.dumps(results, indent=1, sort_keys=True) + '\n')
    log(f'wrote {args.out / "results.json"}')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    task = commands.add_parser('task')
    task.add_argument('spec')
    runner = commands.add_parser('run')
    runner.add_argument('--restored', type=Path, required=True)
    runner.add_argument('--derived', type=Path, required=True)
    runner.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if args.command == 'task':
        print(json.dumps(run_task(json.loads(args.spec))))
    else:
        run(args)


if __name__ == '__main__':
    main()
