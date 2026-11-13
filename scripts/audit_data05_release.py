#!/usr/bin/env python3
"""Restore the release, independently audit raw pairs/coverage and reproduce train-only fits."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
from analyse_data05 import analyse_run, fit_training
from restore_data05 import restore_match, safe_path
from run_data01 import sha256
from run_data05_match import ROOT, audit_capture, require, save
from split_replays import assign_split, window_index
from validate_match import validate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release', type=Path, default=ROOT / 'output/data-05/release')
    parser.add_argument('--restored', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    evidence = ROOT / 'evidence/data-05'
    completion = evidence / 'completion'
    frozen = json.loads((completion / 'input-provenance.json').read_text())
    for name, record in frozen['frozen_inputs'].items():
        require(sha256(evidence / name) == record['sha256'], 'frozen input changed: ' + name)
    selected = list(csv.DictReader((evidence / 'v0_matches.csv').open()))
    index = json.loads((args.release / 'index.json').read_text())
    require(index['source_selection_sha256'] == sha256(evidence / 'v0_matches.csv'), 'release selection mismatch')
    require(index['source_split_sha256'] == sha256(evidence / 'split_manifest.csv'), 'release split mismatch')
    entries = {entry['replay_id']: entry for entry in index['matches']}
    require(len(entries) == index['match_count'] == len(selected) == 20, 'exactly 20 distinct matches required')
    require(set(entries) == {r['replay_id'] for r in selected}, 'selected matches were replaced')
    reports, analyses = [], []
    for row in selected:
        rid = row['replay_id']
        entry = entries[rid]
        require(entry['split'] == row['split'] == assign_split(rid), 'split assignment changed')
        path = safe_path(args.release, entry['manifest'])
        require(sha256(path) == entry['sha256'], 'publication manifest hash mismatch')
        manifest = json.loads(path.read_text())
        require(manifest['replay_id'] == rid and manifest['metadata'] == row, 'publication metadata mismatch')
        restore_match(args.release, args.restored, manifest)
        run = args.restored / rid
        coverage = validate(run / 'data/bar_state_frames.jsonl', run / 'data/bar_state_command_widget.jsonl', run / 'decoded/summary.json', run / 'player_teams.txt', run / 'paired/pairing_summary.json')
        require(coverage['valid'], 'restored frame coverage validation failed')
        raw = audit_capture(run, run / 'player_teams.txt')
        engine = json.loads((run / 'engine-audit.json').read_text())
        require(engine['compatible'] and engine['desync_warning_count'] == 0 and not engine['errors'], 'engine compatibility failure')
        require({r['kind'] for r in engine['checksum_records']} == {'map', 'mod'}, 'missing engine checksum records')
        require(all(r['server'] == r['client'] and r['match'] for r in engine['checksum_records']), 'engine checksum mismatch')
        analysis = analyse_run(row, run)
        recorded = json.loads((completion / 'matches' / (rid + '.analysis.json')).read_text())
        require(analysis == recorded, 'raw-state/action analysis is not reproducible: ' + rid)
        analyses.append(analysis)
        reports.append({'replay_id': rid, 'split': row['split'], 'published_files_verified': len(manifest['files']),
                        'raw_bytes_verified': sum(r['bytes'] for r in manifest['files'].values()),
                        'frames_by_team': {team: info['unique_frames'] for team, info in coverage['teams'].items()},
                        'pairs_verified': raw['pairs_verified'], 'groups_verified': raw['groups_verified'],
                        'preterminal_rows': analysis['counts']['eligible_human_rows'],
                        'analysis_reproduced': True, 'runtime_checksum_evidence_consistent': True})
        print(json.dumps({'audited': rid, 'matches_checked': len(reports)}), flush=True)
    fitted = fit_training(analyses)
    expected = json.loads((completion / 'training-statistics.json').read_text())
    require(fitted == expected, 'training-only normalization/frequencies failed reproduction')
    train_ids = {r['replay_id'] for r in selected if r['split'] == 'train'}
    held_ids = {r['replay_id'] for r in selected if r['split'] != 'train'}
    require({r['replay_id'] for r in fitted['sources']} == train_ids and train_ids.isdisjoint(held_ids), 'training fit includes held-out matches')
    actual = list(csv.DictReader((completion / 'validated_manifest.csv').open()))
    require(len(actual) == 20 and {r['replay_id'] for r in actual} == set(entries), 'actual-frame manifest mismatch')
    for record in actual:
        source = next(a for a in analyses if a['replay_id'] == record['replay_id'])
        require(int(record['frames']) == source['actual_gameover_frame'] and record['split'] == source['split'], 'actual frame range/split differs from raw data')
        require(record['states_sha256'] == source['states_sha256'] and record['commands_sha256'] == source['commands_sha256'], 'actual frame manifest source mismatch')
    windows = 0
    for history in (1, 8, 32, 128):
        for rid, split, first, last in window_index(actual, history, stride=15):
            source = next(a for a in analyses if a['replay_id'] == rid)
            require(split == source['split'] and 0 <= first <= last < source['actual_gameover_frame'], 'actual history crossed match/split boundary')
            windows += 1
    stages = list(csv.DictReader((completion / 'stages.csv').open()))
    require(len(stages) == 841 and len({r['replay_id'] for r in stages}) == 841, 'stage ledger lost census rows')
    for stage in stages:
        selected_here = stage['replay_id'] in entries
        if selected_here:
            require(stage['validation_status'] == 'passed' and stage['failure_reason'] == '', 'selected match stage not complete')
        else:
            require(stage['validation_status'] == 'not_attempted', 'unprocessed candidate mislabeled validated')
    summary = {'passed': True, 'method': 'Fresh restoration of exact source bytes, independent raw coverage/pair/group audits, recomputed phases and training-only statistics.',
               'publication_index_sha256': sha256(args.release / 'index.json'), 'matches_verified': len(reports),
               'split_counts': dict(Counter(r['split'] for r in reports)), 'census_rows_reconciled': len(stages),
               'published_files_verified': sum(r['published_files_verified'] for r in reports),
               'raw_bytes_verified': sum(r['raw_bytes_verified'] for r in reports),
               'pairs_verified': sum(r['pairs_verified'] for r in reports), 'groups_verified': sum(r['groups_verified'] for r in reports),
               'training_matches': len(train_ids), 'held_out_matches_excluded_from_fit': len(held_ids),
               'normalization_and_action_frequencies_reproduced': True, 'actual_history_windows_verified': windows,
               'frozen_inputs_unchanged': True, 'matches': reports,
               'limit': 'Verifies saved engine evidence and downloaded data; does not claim a second set of engine executions or DATA-03 controlled visibility certification.'}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    save(args.out, summary)
    print(json.dumps({key: value for key, value in summary.items() if key != 'matches'}), flush=True)


if __name__ == '__main__':
    main()
