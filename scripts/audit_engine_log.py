#!/usr/bin/env python3
"""Extract engine compatibility evidence without player names or chat text."""
import argparse
import collections
import json
from pathlib import Path
import re


def audit(path):
    text = path.read_text(errors='replace')
    checksum_text = text.replace(r'\n', '\n').replace(r'\t', '\t')
    pairs = [{'kind': kind, 'server': server, 'client': client, 'match': server == client}
             for kind, server, client in re.findall(r'\[(map|mod)-checksums\]\s*\n\s*server=([0-9a-f]+)\s*\n\s*client=([0-9a-f]+)', checksum_text)]
    desyncs = len(re.findall(r'\[DESYNC WARNING\]', text))
    # Persist only numeric frame IDs, not names embedded in engine desync messages.
    desync_frames = sorted({int(x) for x in re.findall(r'our checksum [0-9a-f]+ for frame-number (\d+)', text)})
    messages = []
    for line in text.splitlines():
        # Game-generated chat/log broadcasts can repeat old messages. Only inspect
        # direct engine warning/error records and strip time/frame prefixes.
        message = re.sub(r'^\[t=[^]]+\](?:\[f=[^]]+\])?\s*', '', line)
        if message.startswith(('Error:', 'Warning:')) and '[DESYNC WARNING]' not in message:
            messages.append(message)
    counts = collections.Counter(messages)
    kinds = {x['kind'] for x in pairs}
    errors = []
    if kinds != {'map', 'mod'} or not all(x['match'] for x in pairs):
        errors.append('missing or mismatched map/game checksums')
    if desyncs:
        errors.append('engine reports replay desync')
    return {'compatible': not errors, 'errors': errors, 'checksum_records': pairs,
            'desync_warning_count': desyncs, 'desync_frames': desync_frames,
            'direct_warning_error_messages': dict(counts),
            'interpretation': 'Matching content checksums plus no reported desync are compatibility evidence, not a proof of exhaustive state/visibility semantics.'}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('log', type=Path); p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    report = audit(a.log)
    a.out.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'compatible': report['compatible'], 'errors': report['errors']}))
    raise SystemExit(not report['compatible'])
