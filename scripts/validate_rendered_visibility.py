#!/usr/bin/env python3
"""Check rendered screenshot coverage and pair it with the active-player API trace."""

import argparse
import json
from pathlib import Path
import re
import struct

from controlled_visibility_spec import CHECKPOINTS
from run_data01 import sha256
from validate_visibility_probe import validate


def evaluate(run):
    manifest = json.loads((run / 'manifest.json').read_text())
    if manifest.get('rendered_review') is not True or manifest['perspective_mode'] != 'active_player':
        raise ValueError('Expected a rendered active-player fixture')
    startscript = run / 'startscript.txt'
    if sha256(startscript) != manifest['startscript_sha256'] or 'data03uireview=1;' not in startscript.read_text():
        raise ValueError('Rendered startscript does not match the manifest')
    data = run / 'data'
    overlay = data / 'games/bar-data03-controlled-0.2.sdz'
    if sha256(overlay) != manifest['overlay_sha256']:
        raise ValueError('Rendered overlay differs from the manifest')
    log = data / 'infolog.txt'
    if re.search(r'\bDATA03_(QUEUE|SCENARIO|COMMAND|STARTUP_CONTROL)_JSON ', log.read_text()):
        raise ValueError('Scripted audit messages reached the rendered run')

    expected = {frame: name for name, frame, _ in CHECKPOINTS}
    shots = {}
    for path in sorted((data / 'screenshots').glob('*.png')):
        match = re.fullmatch(r'data03-checkpoint-(\d+)-rendered-(\d+)\.png', path.name)
        if match is None:
            raise ValueError(f'Unexpected screenshot path: {path.name}')
        requested, rendered = map(int, match.groups())
        if requested not in expected or requested in shots or not 0 <= rendered - requested < 30:
            raise ValueError(f'Missing, duplicate, or late rendered checkpoint: {path.name}')
        with path.open('rb') as stream:
            header = stream.read(24)
        if not header.startswith(b'\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR'):
            raise ValueError(f'Invalid PNG header: {path.name}')
        width, height = struct.unpack('>II', header[16:24])
        if not width or not height:
            raise ValueError(f'Invalid screenshot dimensions: {path.name}')
        shots[requested] = {'checkpoint': expected[requested], 'requested_frame': requested,
                            'rendered_frame': rendered, 'file': path.name, 'sha256': sha256(path),
                            'width': width, 'height': height}
    if shots.keys() != expected.keys():
        raise ValueError('Incomplete rendered checkpoint set')

    probe = data / 'data03_restricted_view.jsonl'
    coverage = validate(probe, 'active_player')
    by_frame = {shot['rendered_frame']: shot for shot in shots.values()}
    with probe.open() as stream:
        for line in stream:
            row = json.loads(line)
            if row['kind'] != 'player_probe' or row['frame'] not in by_frame:
                continue
            units = row['units'] if isinstance(row['units'], list) else []
            visible_enemies = sum(u.get('teamID') == 1 and u.get('los', {}).get('los', False) for u in units)
            radar_contacts = sum(flags.get('radar', False) and not flags.get('los', False)
                                 for flags in (u.get('los', {}) for u in units))
            by_frame[row['frame']]['probe_enemy_los_units'] = visible_enemies
            by_frame[row['frame']]['probe_radar_only_units'] = radar_contacts
    if any('probe_radar_only_units' not in shot for shot in shots.values()):
        raise ValueError('Missing player probe at a rendered frame')
    return {'source_probe_sha256': coverage['source_sha256'], 'probe_frames': coverage['frame_rows'],
            'audit_messages_suppressed': True, 'screenshots': list(shots.values()),
            'scope': 'Screenshot and API evidence for the artificial active-player fixture. Property-by-property UI approval requires review.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.run), indent=2))


if __name__ == '__main__':
    main()
