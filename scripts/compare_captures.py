#!/usr/bin/env python3
"""Compare independent captures exactly; normalize only object/unit ordering."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
from join_state_commands import read_jsonl


def canonical(row):
    # Unit enumeration is a set; queues, positions and action sequences are ordered.
    row = dict(row)
    if 'state' in row:
        row['state'] = dict(row['state'])
        units = row['state'].get('units', {})
        if isinstance(units, list):
            row['state']['units'] = sorted(units, key=lambda x: x['id'])
    return json.dumps(row, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def compare(left, right):
    hashes = [hashlib.sha256(), hashlib.sha256()]
    mismatches = []
    count = differing = 0
    for number, (a, b) in enumerate(itertools.zip_longest(read_jsonl(left), read_jsonl(right)), 1):
        count = number
        aa = canonical(a) if a is not None else b'<missing>'
        bb = canonical(b) if b is not None else b'<missing>'
        hashes[0].update(aa+b'\n'); hashes[1].update(bb+b'\n')
        if aa != bb:
            differing += 1
            if len(mismatches) < 10:
                mismatches.append({'row': number,
                                   'left_frame': a.get('frame', a.get('action_frame')) if a else None,
                                   'right_frame': b.get('frame', b.get('action_frame')) if b else None})
    return {'equivalent': differing == 0, 'rows_compared': count, 'differing_rows': differing,
            'first_mismatches': mismatches, 'left_canonical_sha256': hashes[0].hexdigest(),
            'right_canonical_sha256': hashes[1].hexdigest(),
            'normalization': 'JSON object key ordering and state.units ordering by id only; no numeric tolerance or excluded fields'}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('left', type=Path); p.add_argument('right', type=Path)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    result = compare(a.left, a.right)
    a.out.write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, indent=2))
    raise SystemExit(not result['equivalent'])
