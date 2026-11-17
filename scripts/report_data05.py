#!/usr/bin/env python3
"""Reconcile every frozen census row with separate measured processing stages."""
from collections import Counter
import argparse
import csv
import json
from pathlib import Path
from run_data01 import sha256
from run_data05_match import ROOT, require, save
from split_replays import assign_split, describe, history_windows


def stage_record(metadata, download=None, split=None, run=None, asset=None):
    candidate = metadata['stage_metadata_candidate'] == 'True'
    selected = split is not None and split['in_v0'] == 'True'
    record = {key: metadata[key] for key in ('replay_id', 'start_time_utc', 'duration_s', 'map_name',
              'map_file', 'engine_version', 'game_version', 'faction_a', 'faction_b', 'skill_a', 'skill_b')}
    record.update(metadata_candidate=candidate, metadata_reject_reason=metadata['reject_reason'],
                  split=split['split'] if split else '', selected_v0=selected,
                  engine_metadata_status='passed' if metadata['engine_version'] == '2026.07.04' else 'failed',
                  game_metadata_status='passed' if metadata['game_version'] == 'Beyond All Reason test-31368-8379d65' else 'failed',
                  download_status='not_attempted', map_asset_status='not_attempted',
                  engine_runtime_status='not_attempted', game_runtime_status='not_attempted', map_runtime_status='not_attempted',
                  decode_status='not_attempted', playback_status='not_attempted', extraction_status='not_attempted',
                  validation_status='not_attempted', failure_stage='', failure_reason='', run_evidence='',
                  not_attempted_reason='metadata rejection' if not candidate else 'outside frozen first-20 release' if not selected else '')
    if download:
        record['download_status'] = 'passed' if download['downloaded'] == 'True' and download['structurally_complete'] == 'True' else 'failed'
        if record['download_status'] == 'failed':
            record.update(failure_stage='download', failure_reason=download.get('error') or 'structurally incomplete demo')
    if asset:
        record['map_asset_status'] = 'passed' if asset['status'] == 'asset_verified' else 'failed'
        if asset['status'] == 'failed':
            record.update(failure_stage='map_asset', failure_reason=asset['error'])
    if run:
        status = run['status']
        for stage in ('engine', 'game', 'map'):
            record[stage + '_runtime_status'] = 'passed' if status['stages'][stage] == 'runtime_verified' else 'not_attempted'
        for stage in ('decode', 'playback', 'extraction', 'validation'):
            record[stage + '_status'] = status['stages'][stage]
        record['failure_stage'] = status.get('failure_stage', '')
        record['failure_reason'] = status.get('error', '')
        record['run_evidence'] = f'evidence/data-05/completion/matches/{metadata["replay_id"]}.run.json'
        if not status['complete'] and not record['failure_reason']:
            record['not_attempted_reason'] = 'processing incomplete'
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--completion', type=Path, default=ROOT / 'evidence/data-05/completion')
    args = parser.parse_args()
    evidence = ROOT / 'evidence/data-05'
    completion = args.completion
    frozen = json.loads((completion / 'input-provenance.json').read_text())
    for name, record in frozen['frozen_inputs'].items():
        require(sha256(evidence / name) == record['sha256'], f'frozen input changed: {name}')
    load_csv = lambda path: list(csv.DictReader(path.open()))
    census = load_csv(evidence / 'census_manifest.csv')
    downloads = {r['replay_id']: r for r in load_csv(ROOT / 'output/data-05/downloads/downloads.csv')}
    splits = {r['replay_id']: r for r in load_csv(evidence / 'split_manifest.csv')}
    selected = load_csv(evidence / 'v0_matches.csv')
    assets = {r['map_file']: r for r in json.loads((completion / 'assets.json').read_text())['maps']}
    records, analyses = [], []
    for metadata in census:
        rid = metadata['replay_id']
        path = completion / 'matches' / (rid + '.run.json')
        run = json.loads(path.read_text()) if path.exists() else None
        split = splits.get(rid)
        if split:
            require(split['split'] == assign_split(rid), 'frozen split rule mismatch')
        selected_here = split and split['in_v0'] == 'True'
        record = stage_record(metadata, downloads.get(rid), split, run, assets.get(metadata['map_file']) if selected_here else None)
        if run:record['run_evidence'] = path.relative_to(ROOT).as_posix()
        records.append(record)
        if selected_here:
            require(run is not None and run['status']['complete'], f'unvalidated selected match {rid}')
            analysis = json.loads((completion / 'matches' / (rid + '.analysis.json')).read_text())
            analyses.append(analysis)
    require(len(analyses) == 20, 'exactly 20 measured analyses required')
    with (completion / 'stages.csv').open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(records)
    stages = [key for key in records[0] if key.endswith('_status')]
    phase_summary = {}
    boundaries = []
    validated_rows = []
    for row in selected:
        analysis = next(a for a in analyses if a['replay_id'] == row['replay_id'])
        run = json.loads((completion / 'matches' / (row['replay_id'] + '.run.json')).read_text())
        validated_rows.append({'replay_id': row['replay_id'], 'split': row['split'],
                               'frames': analysis['actual_gameover_frame'],
                               'captured_frames': run['independent-audit']['recorded_endpoint_frame'] + 1,
                               'archive_estimated_frames': row['frames'],
                               'player_to_team': json.dumps(run['independent-audit']['player_to_team'], sort_keys=True, separators=(',', ':')),
                               'map_name': row['map_name'], 'game_version': row['game_version'],
                               'states_sha256': analysis['states_sha256'], 'commands_sha256': analysis['commands_sha256'],
                               'restored_states_path': row['replay_id'] + '/data/' + ('bar_state_frames.native.bin' if run['manifest'].get('capture_format') == 'native-field' else 'bar_state_frames.jsonl')})
        for phase, values in analysis['phases'].items():
            phase_summary.setdefault(phase, Counter()).update(values)
            phase_summary[phase].update(analysis['actions']['phases'][phase])
        # Actual extracted preterminal frames replace archive-duration estimates.
        frames = analysis['actual_gameover_frame']
        for history in (1, 8, 32, 128):
            count = 0
            for first, last in history_windows(frames, history, stride=15):
                require(0 <= first <= last < frames, 'actual release history crosses match end')
                count += 1
            boundaries.append({'replay_id': row['replay_id'], 'split': row['split'], 'history': history,
                               'observation_stride_frames': 1, 'decision_stride_frames': 15,
                               'actual_preterminal_frames': frames, 'windows_checked': count,
                               'both_player_views_share_split': True})
    with (completion / 'validated_manifest.csv').open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(validated_rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(validated_rows)
    summary = {'census_rows': len(records), 'stage_counts': {key: dict(Counter(r[key] for r in records)) for key in stages},
               'metadata_rejections': dict(Counter(r['metadata_reject_reason'] for r in records if r['metadata_reject_reason'])),
               'validated_matches': len(analyses), 'selected_matches_replaced': 0,
               'release_description': describe(selected), 'candidate_description': describe(list(splits.values())),
               'version_composition': {name: {field: dict(Counter(row[field] for row in subset))
                                               for field in ('engine_version', 'game_version')}
                                       for name, subset in [('screened_duels', census), ('eligible_candidates', list(splits.values())), ('validated_release', selected)]},
               'actual_preterminal_match_hours': sum(a['actual_gameover_frame'] for a in analyses) / 30 / 3600,
               'actual_preterminal_player_hours': 2 * sum(a['actual_gameover_frame'] for a in analyses) / 30 / 3600,
               'phases': {key: dict(value) for key, value in phase_summary.items()},
               'action_counts': dict(sum((Counter({key: a['actions'].get(key, 0) for key in ('expanded_records', 'original_order_packets', 'requested_unit_applications')}) for a in analyses), Counter())),
               'capture_rows': dict(sum((Counter(a['counts']) for a in analyses), Counter())),
               'observed_definition_ids': sorted({value for a in analyses for value in a['observed_definition_ids']}),
               'split_counts': dict(Counter(a['split'] for a in analyses)),
               'extraction_failures_in_selected_set': [r for r in records if r['selected_v0'] and r['failure_reason']],
               'stage_manifest_sha256': sha256(completion / 'stages.csv'),
               'phase_definition': 'Equal temporal thirds of each actual engine preterminal interval; these are not economic milestones.',
               'scope': 'Only the frozen first 20 were played back/extracted. Remaining candidates are explicitly not attempted, not failed or validated.'}
    summary['validated_manifest_sha256'] = sha256(completion / 'validated_manifest.csv')
    save(completion / 'corpus-summary.json', summary)
    save(completion / 'actual-history-boundary-checks.json', {'passed': True, 'checks': boundaries,
         'observation_hz': 30, 'decision_stride_frames': 15, 'histories_are_timesteps_not_tokens': True})
    print(json.dumps({'validated_matches': summary['validated_matches'], 'split_counts': summary['split_counts'],
                      'actual_preterminal_match_hours': summary['actual_preterminal_match_hours']}))


if __name__ == '__main__':
    main()
