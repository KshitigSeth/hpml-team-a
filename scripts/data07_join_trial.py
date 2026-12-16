#!/usr/bin/env python3
"""DATA-07 trial: orders next to chunked observations, compared with embedding the state in every order.

Two ways to give a trainer the snapshot each order was issued from:

  embedded   Team B's data05_join.join_match: replay the native stream and write every order row
             with its full state as gzipped JSONL. Read back by parsing every row.
  chunked    Keep the order rows as released (they already carry state_ref) in one zstd file and
             fetch each snapshot from the DATA-07 czst layout by (view, frame).

Reports build time, size on disk and read time, and checks that both give the same state for
every order. Team B's feature encoding and model are not run.

    python3 scripts/data07_join_trial.py --restored runtime/data07/restored --teamb-join <data05_join.py> \
        --work <dir> --match <replay_id> --out <result.json>
"""
import argparse
import gzip
import importlib.util
import json
from pathlib import Path
import shutil
import statistics
import time

import zstandard

import data07_store as store
from state_stream import iter_states


def clock(function, repeats=1):
    times, value = [], None
    for _ in range(repeats):
        start = time.perf_counter()
        value = function()
        times.append(time.perf_counter() - start)
    return statistics.median(times), value


def read_embedded(path):
    rows = units = 0
    with gzip.open(path, 'rt') as stream:
        for line in stream:
            row = json.loads(line)
            rows += 1
            units += len(row['state']['units'])
    return rows, units


def load_orders(path):
    with open(path, 'rb') as stream:
        text = zstandard.ZstdDecompressor().decompress(stream.read())
    return [json.loads(line) for line in text.splitlines()]


def read_chunked(orders_path, chunks):
    """Every order with its snapshot as arrays. Orders that share a snapshot share one fetch."""
    reader = store.open_reader('czst', chunks)
    rows = units = fetched = 0
    key = frame = None
    for row in load_orders(orders_path):
        if tuple(row['state_ref']) != key:
            key = tuple(row['state_ref'])
            frame = reader.frames(key[0], [key[1]])[0]
            fetched += 1
        rows += 1
        units += len(frame.mask)
    size = reader.bytes_read
    reader.close()
    return rows, units, fetched, int(size)


def same_states(embedded, orders_path, chunks):
    reader = store.open_reader('czst', chunks)
    allies = dict(zip(reader.meta['views'], reader.meta['allies']))
    checked = 0
    with gzip.open(embedded, 'rt') as stream:
        for line, order in zip(stream, load_orders(orders_path)):
            row = json.loads(line)
            view, number = order['state_ref']
            frame = reader.frames(view, [number], with_queues=True)[0]
            mine = store.decode_state(number, view, frame, allies[view], reader.meta['visibility'])['state']
            if mine != row['state'] or order['action'] != row['action']:
                raise ValueError(f'order {checked} differs between the two paths')
            checked += 1
    reader.close()
    return checked


def trial(restored, replay_id, work, join_match):
    source = restored / replay_id / 'data/bar_state_frames.native.bin'
    pairs = restored / replay_id / 'paired/state_command_pairs.jsonl'
    embedded = work / f'{replay_id}.jsonl.gz'
    chunks = work / 'czst' / replay_id
    orders = chunks / 'orders.jsonl.zst'
    shutil.rmtree(chunks, ignore_errors=True)

    join_seconds, (written, missing) = clock(lambda: join_match(restored, replay_id, 'trial', iter_states, embedded))
    convert_seconds, _ = clock(lambda: store.convert(source, chunks, 'czst'))
    orders_seconds, _ = clock(lambda: orders.write_bytes(zstandard.ZstdCompressor(level=3).compress(pairs.read_bytes())))
    chunk_bytes = store.tree_bytes(chunks) - orders.stat().st_size

    embedded_read, (rows, units) = clock(lambda: read_embedded(embedded), 3)
    chunked_read, (rows2, units2, fetched, compressed) = clock(lambda: read_chunked(orders, chunks), 3)
    if (rows, units) != (rows2, units2) or missing:
        raise ValueError('The two paths disagree on order or unit counts')
    return {
        'replay_id': replay_id, 'orders': rows, 'distinct_snapshots': fetched, 'unit_rows_delivered': units,
        'states_identical_for_orders': same_states(embedded, orders, chunks),
        'embedded': {'build_seconds': join_seconds, 'bytes': embedded.stat().st_size, 'read_seconds': embedded_read},
        'chunked': {'build_seconds': convert_seconds + orders_seconds, 'observation_bytes': chunk_bytes,
                    'orders_bytes': orders.stat().st_size, 'bytes': chunk_bytes + orders.stat().st_size,
                    'read_seconds': chunked_read, 'compressed_bytes_read': compressed},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--restored', required=True, type=Path)
    parser.add_argument('--teamb-join', required=True, type=Path, help="Team B's scripts/data05_join.py")
    parser.add_argument('--work', required=True, type=Path)
    parser.add_argument('--match', action='append', required=True)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location('teamb_join', args.teamb_join)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    args.work.mkdir(parents=True, exist_ok=True)
    results = [trial(args.restored, replay_id, args.work, module.join_match) for replay_id in args.match]
    text = json.dumps({'matches': results}, indent=2) + '\n'
    if args.out:
        args.out.write_text(text)
    print(text)


if __name__ == '__main__':
    main()
