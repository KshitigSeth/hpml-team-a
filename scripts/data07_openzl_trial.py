#!/usr/bin/env python3
"""DATA-07 trial: OpenZL in place of zstd inside the chunked layout.

Rewrites existing czst shards with the same 128-frame chunks and index, but compresses each chunk
with OpenZL. A chunk is handed to OpenZL as eight typed numeric inputs (one per column group), and
every input goes to a brute-force selector that keeps the smallest of several typed graphs.
Decompression uses only standard OpenZL codecs.

Checks that every chunk decodes to the same arrays as the czst shard, then compares size,
sequential decode and random 32-frame window reads on the same machine.

    python3 scripts/data07_openzl_trial.py --derived runtime/data07/derived --work runtime/data07/openzl \
        --match <replay_id> --out <result.json>

Needs the openzl package (tested with 0.3.0).
"""
import argparse
import json
from pathlib import Path
import platform
import shutil
import statistics
import time

import numpy as np
from openzl import ext
from openzl.ext import graphs, nodes

import data07_store as store

FLOAT, INT = 0, 1
ORDER = [FLOAT if dtype == np.float32 else INT for _, dtype, _ in store.CHUNK_PARTS]


class Router(ext.FunctionGraph):
    """Send each column group to the graph for its number type."""

    def __init__(self, targets):
        super().__init__()
        self.targets = targets

    def function_graph_description(self):
        return ext.FunctionGraphDescription(name='data07_router', input_type_masks=[ext.TypeMask.Numeric],
                                            last_input_is_variable=True, custom_graphs=self.targets)

    def graph(self, state):
        for edge, kind in zip(state.edges, ORDER):
            edge.set_destination(state.custom_graphs[kind])


def compression_context(level, checksums=True):
    compressor = ext.Compressor()
    generic = lambda: graphs.Compress()(compressor)
    fieldlz = lambda: graphs.FieldLz()(compressor)
    serial = lambda: nodes.ConvertNumToSerialLE()(compressor, graphs.Zstd())
    transpose = lambda: nodes.ConvertNumToStructLE()(compressor, nodes.TransposeSplit()(compressor, graphs.Zstd()))
    floats = graphs.BruteForce([generic(), fieldlz(), serial(), transpose(),
                                nodes.Float32Deconstruct()(compressor, graphs.FieldLz(), graphs.Zstd())])(compressor)
    ints = graphs.BruteForce([generic(), fieldlz(), serial(), transpose(),
                              nodes.DeltaInt()(compressor, graphs.FieldLz()),
                              nodes.TokenizeNumeric()(compressor, graphs.FieldLz(), graphs.FieldLz()),
                              nodes.RangePack()(compressor, graphs.FieldLz())])(compressor)
    compressor.select_starting_graph(compressor.register_function_graph(Router([floats, ints])))
    context = ext.CCtx()
    context.ref_compressor(compressor)
    context.set_parameter(ext.CParam.StickyParameters, 1)
    context.set_parameter(ext.CParam.FormatVersion, ext.MAX_FORMAT_VERSION)
    if not checksums:
        context.set_parameter(ext.CParam.ContentChecksum, 2)
        context.set_parameter(ext.CParam.CompressedChecksum, 2)
    if level is not None:
        context.set_parameter(ext.CParam.CompressionLevel, level)
    return context, compressor  # the compressor must outlive the context


class OpenzlReader(store.CzstReader):
    def __init__(self, path, cache=8):
        super().__init__(path, cache)
        self.context = ext.DCtx()
        if not self.meta.get('openzl_checksums', True):
            self.context.set_parameter(ext.DParam.StickyParameters, 1)
            self.context.set_parameter(ext.DParam.CheckContentChecksum, 2)
            self.context.set_parameter(ext.DParam.CheckCompressedChecksum, 2)

    def _chunk(self, index):
        if index in self.cache:
            self.cache.move_to_end(index)
            return self.cache[index]
        position, size, frames, units = (int(v) for v in self.index[index])
        self.stream.seek(position)
        outputs = self.context.decompress(self.stream.read(size)) if size else []
        self.bytes_read += size
        value = {}
        for k, (name, dtype, width) in enumerate(store.CHUNK_PARTS):
            rows = frames if name in ('n', 'time', 'res') else units
            flat = outputs[k].content.as_nparray().view(dtype) if size else np.zeros(0, dtype)
            if len(flat) != rows * width:
                raise ValueError('Chunk length disagrees with its index')
            array = flat.reshape(width, rows).T
            value[name] = np.ascontiguousarray(array) if width > 1 else np.array(array.reshape(rows))
        value['start'] = np.concatenate([[0], np.cumsum(value['n'], dtype=np.int64)])
        self.cache[index] = value
        if len(self.cache) > self.cache_size:
            self.cache.popitem(last=False)
        return value


def rewrite(source, out, level, checksums=True):
    """czst shard -> the same chunks compressed with OpenZL. Returns seconds spent compressing."""
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    reader = store.open_reader('czst', source)
    context, keep = compression_context(level, checksums)
    index, position, seconds = [], 0, 0.0
    with open(out / 'chunks.bin', 'wb') as stream:
        for i in range(len(reader.index)):
            chunk = reader._chunk(i)
            inputs = []
            for name, dtype, width in store.CHUNK_PARTS:
                inputs.append(np.ascontiguousarray(chunk[name].reshape(-1, width).T).reshape(-1).astype(dtype, copy=True))
            start = time.perf_counter()
            payload = context.compress([ext.Input(ext.Type.Numeric, a) for a in inputs])
            seconds += time.perf_counter() - start
            stream.write(payload)
            index.append((position, len(payload), int(reader.index[i][2]), int(reader.index[i][3])))
            position += len(payload)
    np.save(out / 'chunk_index.npy', np.array(index, dtype=np.int64))
    shutil.copy(source / 'queues.json', out / 'queues.json')
    meta = dict(reader.meta, layout='czl', openzl=f'{ext.LIBRARY_VERSION_MAJOR}.{ext.LIBRARY_VERSION_MINOR}.{ext.LIBRARY_VERSION_PATCH}',
                openzl_level=level, openzl_checksums=checksums)
    meta.pop('zstd_level', None)
    (out / 'meta.json').write_text(json.dumps(meta) + '\n')
    reader.close()
    return seconds


def same_chunks(a, b):
    count = 0
    for i in range(len(a.index)):
        x, y = a._chunk(i), b._chunk(i)
        for name, dtype, _ in store.CHUNK_PARTS:
            if x[name].dtype != y[name].dtype or x[name].shape != y[name].shape or x[name].tobytes() != y[name].tobytes():
                raise ValueError(f'chunk {i} column {name} differs')
        count += 1
    return count


def sequential(opener, path):
    reader = opener(path)
    start = time.perf_counter()
    for i in range(len(reader.index)):
        reader._chunk(i)
    seconds = time.perf_counter() - start
    reader.close()
    return seconds


def random_windows(opener, path, history, count, seed):
    reader = opener(path)
    rng = np.random.default_rng(seed)
    views = reader.meta['views']
    picks = [(views[int(rng.integers(len(views)))], reader.first + int(rng.integers(reader.count - history)))
             for _ in range(count)]
    start = time.perf_counter()
    for view, first in picks:
        reader.block(view, first, history)
    seconds = time.perf_counter() - start
    reader.close()
    return seconds


def median(function, repeats=3):
    return statistics.median(function() for _ in range(repeats))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--derived', required=True, type=Path)
    parser.add_argument('--work', required=True, type=Path)
    parser.add_argument('--match', action='append', required=True)
    parser.add_argument('--level', type=int)
    parser.add_argument('--no-checksums', action='store_true', help='write and read OpenZL frames without checksums, like the czst shards')
    parser.add_argument('--windows', type=int, default=2000)
    parser.add_argument('--history', type=int, default=32)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    openers = {'czst': lambda p: store.open_reader('czst', p), 'openzl': OpenzlReader}
    results = []
    for replay_id in args.match:
        paths = {'czst': args.derived / 'czst' / replay_id, 'openzl': args.work / replay_id}
        compress_seconds = rewrite(paths['czst'], paths['openzl'], args.level, not args.no_checksums)
        a, b = openers['czst'](paths['czst']), openers['openzl'](paths['openzl'])
        row = {'replay_id': replay_id, 'chunks': len(a.index), 'snapshots': a.count * len(a.meta['views']),
               'chunks_identical': same_chunks(a, b), 'openzl_compress_seconds': compress_seconds}
        a.close(), b.close()
        for name in ('czst', 'openzl'):
            row[name] = {
                'chunk_bytes': (paths[name] / 'chunks.bin').stat().st_size,
                'sequential_seconds': median(lambda: sequential(openers[name], paths[name])),
                'random_window_seconds': median(lambda: random_windows(openers[name], paths[name], args.history, args.windows, 7)),
            }
        results.append(row)
        print(replay_id, 'done', flush=True)
    total = {name: {key: sum(r[name][key] for r in results) for key in results[0][name]} for name in ('czst', 'openzl')}
    snapshots, windows = sum(r['snapshots'] for r in results), args.windows * len(results)
    for name in total:
        total[name]['sequential_snapshots_per_second'] = snapshots / total[name]['sequential_seconds']
        total[name]['random_windows_per_second'] = windows / total[name]['random_window_seconds']
    text = json.dumps({'trial': 'OpenZL versus zstd level 3 inside 128-frame chunks', 'machine': platform.platform(),
                       'openzl': '0.3.0', 'openzl_level': args.level, 'openzl_checksums': not args.no_checksums, 'history': args.history,
                       'windows_per_match': args.windows, 'repeats': 3, 'total': total, 'matches': results}, indent=2) + '\n'
    if args.out:
        args.out.write_text(text)
    print(json.dumps(total, indent=2))


if __name__ == '__main__':
    main()
