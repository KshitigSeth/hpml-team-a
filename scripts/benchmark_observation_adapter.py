#!/usr/bin/env python3
"""Time the DATA-03 adapter on a validated probe and hash every output record."""

import argparse
import cProfile
import hashlib
import json
from pathlib import Path
import platform
import pstats
import resource
import time

from restricted_view_adapter import RestrictedViewAdapter
from validate_visibility_probe import validate


def measure(path, meta, mode, allied_teams):
    adapter = RestrictedViewAdapter('benchmark', int(meta['viewTeam']), int(meta['expectedAllyTeam']),
                                    allied_teams, perspective_mode=mode)
    kind = 'player_probe' if mode == 'active_player' else 'restricted_probe'
    decode = adapt = encode = 0
    frames = units = output_bytes = 0
    digest = hashlib.sha256()
    wall, cpu = time.perf_counter_ns(), time.process_time_ns()
    with path.open('rb') as source:
        for line in source:
            start = time.perf_counter_ns()
            row = json.loads(line)
            decoded = time.perf_counter_ns()
            decode += decoded - start
            if row['kind'] != kind:
                continue
            result = adapter.step(row)
            adapted = time.perf_counter_ns()
            adapt += adapted - decoded
            payload = (json.dumps(result, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode()
            digest.update(payload)
            encode += time.perf_counter_ns() - adapted
            frames += 1
            units += len(row['units'])
            output_bytes += len(payload)
    return {
        'frames': frames, 'input_unit_occurrences': units, 'output_bytes': output_bytes,
        'output_sha256': digest.hexdigest(), 'wall_seconds': (time.perf_counter_ns() - wall) / 1e9,
        'cpu_seconds': (time.process_time_ns() - cpu) / 1e9,
        'json_decode_seconds': decode / 1e9, 'adapter_seconds': adapt / 1e9,
        'json_encode_and_hash_seconds': encode / 1e9,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('probe', type=Path)
    parser.add_argument('--allied-team', type=int, action='append', required=True)
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--profile', action='store_true')
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error('--repeats must be positive')
    with args.probe.open('rb') as source:
        meta = json.loads(next(source))
    mode = meta.get('perspectiveMode', 'restricted_spectator')
    validation = validate(args.probe, mode)
    inputs = args.probe, meta, mode, sorted(set(args.allied_team))
    trials = [measure(*inputs) for _ in range(args.repeats)]
    if any(row['frames'] != validation['frame_rows'] or row['output_sha256'] != trials[0]['output_sha256'] for row in trials):
        raise ValueError('Different frame coverage or outputs across repeated trials')
    result = {
        'probe_sha256': validation['source_sha256'], 'probe_bytes': args.probe.stat().st_size,
        'mode': mode, 'allied_teams': inputs[-1], 'python': platform.python_version(),
        'host': platform.platform(), 'process_peak_rss_kib': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        'cache': 'Validated and read the full trace once before timing. No output file writes.', 'trials': trials,
    }
    if args.profile:
        profiler = cProfile.Profile()
        profiled = profiler.runcall(measure, *inputs)
        if profiled['output_sha256'] != trials[0]['output_sha256']:
            raise ValueError('Profiled output differs')
        stats = pstats.Stats(profiler)
        stats.strip_dirs().sort_stats('cumulative').print_stats(25)
        return
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
