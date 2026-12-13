#!/usr/bin/env python3
"""Restore a complete DATA-03 suite and reproduce its validation reports."""

import argparse
import json
from pathlib import Path, PurePosixPath
import tarfile

from compare_controlled_perspectives import compare
from controlled_visibility_spec import END_FRAME
from diagnose_controlled_queues import diagnose
from run_data01 import sha256
from validate_controlled_visibility import evaluate


RUNS = {'spectator': 'restricted_spectator', 'player': 'active_player'}
REPORTS = {'suite-validation.json', 'perspective-comparison.json', 'queue-diagnostic.json'}
REQUIRED_RUN_FILES = {
    'manifest.json', 'startscript.txt', 'metrics.json', 'pool-validation.json', 'validation.json',
    'engine-metrics.json', 'engine.stdout.log', 'engine.stderr.log', 'data/infolog.txt',
    'data/data03_restricted_view.jsonl', 'data/games/bar-data03-controlled-0.2.sdz',
    'data/springsettings.cfg', 'data/LuaUI/Config/BYAR.lua',
}


def regular_path(name):
    path = PurePosixPath(name)
    return not path.is_absolute() and '..' not in path.parts and path.as_posix() == name != '.'


def restore(archive, destination):
    if destination.exists():
        raise ValueError('Choose a fresh restore directory')
    indexed = {}
    with tarfile.open(archive, 'r:gz') as bundle:
        members = {}
        for member in bundle:
            if not member.isfile() or not regular_path(member.name) or member.name in members:
                raise ValueError(f'Unsafe or duplicate archive member: {member.name}')
            members[member.name] = member
        indexes = {mode: f'{mode}/artifacts.json' for mode in RUNS}
        for mode, name in indexes.items():
            with bundle.extractfile(members[name]) as source:
                index = json.load(source)
            if not REQUIRED_RUN_FILES.issubset(index):
                raise ValueError(f'Incomplete {mode} artifact index')
            for relative, record in index.items():
                member_name = f'{mode}/{relative}'
                if not regular_path(relative) or member_name in indexes.values():
                    raise ValueError(f'Unsafe indexed path: {relative}')
                if members[member_name].size != record['bytes']:
                    raise ValueError(f'Indexed size differs: {member_name}')
                indexed[member_name] = record
        expected = REPORTS | set(indexes.values()) | set(indexed)
        if members.keys() != expected:
            raise ValueError('Archive members disagree with the two run indexes and suite reports')
        destination.mkdir(parents=True, exist_ok=False)
        bundle.extractall(destination, members=members.values(), filter='data')

    for name, record in indexed.items():
        path = destination / name
        if path.stat().st_size != record['bytes'] or sha256(path) != record['sha256']:
            raise ValueError(f'Restored artifact differs: {name}')
    return len(indexed)


def verify(archive, destination):
    count = restore(archive, destination)
    checkpoints = {}
    for mode, perspective in RUNS.items():
        run = destination / mode
        evaluation = evaluate(run / 'data/data03_restricted_view.jsonl', run / 'data/infolog.txt', perspective)
        saved = json.loads((run / 'validation.json').read_text())
        manifest = json.loads((run / 'manifest.json').read_text())
        evaluation.update(overlay_sha256=manifest['overlay_sha256'], seed=manifest['seed'])
        if not evaluation['controlled_scenarios_passed'] or evaluation != saved:
            raise ValueError(f'Failed to reproduce controlled validation: {mode}')
        checkpoints[mode] = len(evaluation['checkpoints'])

    spectator, player = destination / 'spectator', destination / 'player'
    comparison = compare(spectator, player)
    if not comparison['viewer_api_equivalence_passed'] or comparison['matched_frames'] != END_FRAME + 1:
        raise ValueError('Expected complete matched API comparison')
    if comparison != json.loads((destination / 'perspective-comparison.json').read_text()):
        raise ValueError('Saved API comparison differs from recomputation')
    diagnostic = diagnose(spectator, player)
    if not diagnostic['diagnostic_complete'] or diagnostic != json.loads((destination / 'queue-diagnostic.json').read_text()):
        raise ValueError('Saved queue diagnostic differs from recomputation')
    summary = json.loads((destination / 'suite-validation.json').read_text())
    if (not all(summary[key] is True for key in (
        'controlled_suites_passed', 'viewer_api_equivalence_passed', 'queue_diagnostic_complete', 'human_review_required',
    )) or summary['schema_v1_approved'] is not False):
        raise ValueError('Unexpected suite summary or approval state')
    return {
        'archive_sha256': sha256(archive), 'indexed_files_verified': count,
        'checkpoints_passed': checkpoints, 'matched_frames': comparison['matched_frames'],
        'source_probe_sha256': comparison['source_probe_sha256'],
        'queue_diagnostic_reproduced': True, 'schema_v1_approved': False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.archive, args.out), indent=2))


if __name__ == '__main__':
    main()
