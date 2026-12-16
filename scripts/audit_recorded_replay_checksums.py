#!/usr/bin/env python3
"""Inspect recorded checksum broadcasts before scheduling native replay playback."""
import argparse
from collections import Counter
import csv
import gzip
import hashlib
import json
from pathlib import Path
import re
import struct
import tarfile
import time

DEMO_HEADER = struct.Struct('<16sii')
SIZES = struct.Struct('<ii')
CHUNK = struct.Struct('<fI')
PACKET_START = struct.Struct('<BH')
RECOIL_ENGINE = b'2026.07.04'
LOG_MESSAGE = 49
GAME_OVER = 30
CHECKSUM = re.compile(
    rb'\[PreGame::GameDataReceived\]\[(map|mod)-checksums\]\s*'
    rb'\n\s*server=([0-9a-f]{128})\s*\n\s*client=([0-9a-f]{128})'
)


def scan_replay(raw, expected):
    digest = hashlib.sha256(raw).hexdigest()
    if digest != expected['compressed_sha256']:
        raise ValueError(f"Replay hash differs for {expected['replay_id']}")
    demo = gzip.decompress(raw) if raw[:2] == b'\x1f\x8b' else raw
    magic, version, header_size = DEMO_HEADER.unpack_from(demo)
    script_size, stream_size = SIZES.unpack_from(demo, 304)
    engine = demo[24:280].split(b'\0', 1)[0]
    start = header_size + script_size
    end = start + stream_size
    if (magic, version, header_size, engine) != (b'spring demofile\0', 5, 352, RECOIL_ENGINE):
        raise ValueError(f"Unexpected header for {expected['replay_id']}")
    if stream_size <= 0 or end > len(demo) or demo[280:296].hex() != expected['replay_id']:
        raise ValueError(f"Invalid replay length or identity for {expected['replay_id']}")

    records = Counter()
    mismatches = []
    seen_game_over = False
    cursor = start
    while cursor < end:
        _, length = CHUNK.unpack_from(demo, cursor)
        cursor += CHUNK.size
        stop = cursor + length
        if not (length and stop <= end):
            raise ValueError(f"Invalid packet bounds for {expected['replay_id']}")
        packet_type = demo[cursor]
        if packet_type == GAME_OVER:
            seen_game_over = True
            break
        if packet_type == LOG_MESSAGE:
            _, inner_length = PACKET_START.unpack_from(demo, cursor)
            if inner_length != length or length < 6 or demo[stop - 1] != 0:
                raise ValueError(f"Invalid log packet length for {expected['replay_id']}")
            body = demo[cursor + 5:stop - 1].replace(b'\\n', b'\n').replace(b'\\t', b'\t')
            for kind, server, client in CHECKSUM.findall(body):
                kind = kind.decode()
                records[kind] += 1
                if server != client:
                    mismatches.append({'kind': kind, 'server': server.decode(), 'client': client.decode()})
        cursor = stop

    if not seen_game_over:
        raise ValueError(f"Missing GAMEOVER for {expected['replay_id']}")
    status = 'consistent' if set(records) == {'map', 'mod'} else 'incomplete'
    if mismatches:
        status = 'conflicting'
    return {key: expected[key] for key in ('replay_id', 'split', 'map_name')} | {
        'status': status, 'checksum_counts': dict(records), 'mismatches': mismatches,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('jobs', type=Path)
    parser.add_argument('archive', type=Path)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    with args.jobs.open(newline='') as handle:
        jobs = {job['replay_id']: job for job in csv.DictReader(handle)}

    start = time.monotonic()
    observed = {}
    with tarfile.open(args.archive, 'r') as archive:
        for item in archive:
            rid = Path(item.name).stem
            if not item.isfile() or rid not in jobs or rid in observed:
                raise ValueError(f'Unexpected tar member: {item.name}')
            with archive.extractfile(item) as replay:
                observed[rid] = scan_replay(replay.read(), jobs[rid])
    if observed.keys() != jobs.keys():
        raise ValueError('Replay archive and frozen jobs do not match')

    result = {
        'scope': 'Original client checksum broadcasts before first GAMEOVER. Runtime playback and capture audits remain required.',
        'source_job_manifest_sha256': hashlib.sha256(args.jobs.read_bytes()).hexdigest(),
        'replays': len(observed),
        'elapsed_seconds': time.monotonic() - start,
        'status_counts': dict(Counter(row['status'] for row in observed.values())),
        'replays_requiring_review': sorted(
            (row for row in observed.values() if row['status'] != 'consistent'),
            key=lambda row: row['replay_id'],
        ),
    }
    args.out.write_text(json.dumps(result, indent=2) + '\n')
    print({key: val for key, val in result.items() if key != 'replays_requiring_review'})


if __name__ == '__main__':
    main()
