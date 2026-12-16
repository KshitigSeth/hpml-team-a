#!/usr/bin/env python3
"""Kill the DATA-06 worker during a real join of a published native capture."""
import argparse
import shutil
import subprocess
import sys
import time
from pathlib import Path

from join_state_commands import run as join
from report_data06 import restart
from restore_data05 import restore_match
from run_data01 import sha256
from run_data05_match import ROOT, audit_capture, require, save
from run_data06 import OUTPUT_FILES, read_json, replay_job
from unit_registry import canonical_ids, check_export, match_setup, start_script, table_for
from validate_match import validate

REPLAY_ID = '326cb16ab00eda55152b7a10a7e5433b'
RELEASE = ROOT / 'evidence/data-05/native-v1/release'
EXPORT = ROOT / f'evidence/data-02/observation-contract-v1/engine-unit-table-{REPLAY_ID}.json'
REGENERATED = {
    'data/bar_unit_table.json', 'paired/state_command_pairs.jsonl', 'paired/state_action_groups.jsonl',
    'paired/command_outcomes.jsonl', 'paired/pairing_summary.json', 'unit-table-check.json',
    'unit-ids.json', 'validation.json', 'independent-audit.json', 'status.json',
}


def capture_saved_join(source, run):
    run.mkdir()
    for name in OUTPUT_FILES:
        if name in REGENERATED:
            continue
        destination = run / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, destination)

    states = run / 'data/bar_state_frames.native.bin'
    decoded = run / 'decoded/summary.json'
    players = run / 'player_teams.txt'
    pairing = run / 'paired/pairing_summary.json'
    join(states, run / 'decoded/commands.jsonl', players, pairing.parent, state_mode='reference')
    checked = validate(states, run / 'data/bar_state_command_widget.jsonl', decoded, players, pairing)
    require(checked['valid'], 'Full frame validation failed')
    save(run / 'validation.json', checked)
    save(run / 'independent-audit.json', audit_capture(run, players))

    unit_manifest = ROOT / 'evidence/version-adapt/units-test-31368-8379d65.json'
    vocabulary_file = ROOT / 'evidence/version-adapt/unit_vocabulary.json'
    predicted = table_for(read_json(unit_manifest), match_setup(start_script(source / 'replay.sdfz')))
    export = read_json(EXPORT)
    table = check_export(predicted, export)
    require(table['passed'], 'Published engine table does not match the replay')
    save(run / 'unit-table-check.json', table)
    shutil.copyfile(EXPORT, run / 'data/bar_unit_table.json')
    save(run / 'unit-ids.json', {'format': 'bar-match-stable-unit-ids-v1',
                                'vocabulary_sha256': sha256(vocabulary_file),
                                'raw_to_stable_id': canonical_ids(predicted, read_json(vocabulary_file)['names'])})
    # This status describes the original completed engine run. The replay_job
    # success checkpoint is written separately, after the offline validations.
    shutil.copyfile(source / 'status.json', run / 'status.json')


def exercise(job, source, output):
    def capture(run):
        capture_saved_join(source, run)
    result = replay_job(job, output, capture, retries=2)
    save(output / 'test-result.json', result)


def kill_during_join(out, source):
    work = out / 'resumed'
    target = work / REPLAY_ID / 'attempt-000001/run'
    command = [sys.executable, Path(__file__).resolve(), '--out', work, '--source', source]
    with (out / 'interrupted-worker.log').open('w') as log:
        with subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT) as worker:
            timer = time.monotonic()
            while worker.poll() is None and time.monotonic() - timer < 60:
                if any(index.stat().st_size > 0 for index in target.glob('.join-index-*/states.sqlite')):
                    worker.kill()
                    break
                time.sleep(0.02)
            if worker.poll() is None and time.monotonic() - timer >= 60:
                worker.kill()
                raise RuntimeError('Timed out waiting for the real join index')
            signaled = worker.wait()
    require(signaled == -9, f'Worker was not interrupted during the join: {signaled}')
    require(not (work / REPLAY_ID / 'complete.json').exists(), 'Interrupted attempt acquired a completed checkpoint')
    require(not (target / 'status.json').exists(), 'Interruption did not precede full validation')
    return signaled


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--source', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    out = args.out.resolve()
    manifest = read_json(RELEASE / 'manifests' / f'{REPLAY_ID}.json')
    job = manifest['metadata']
    if args.source is not None:
        exercise(job, args.source, out)
        return

    out.mkdir(parents=True, exist_ok=False)
    restored = out / 'inputs'
    restore_match(RELEASE, restored, manifest)
    source = restored / REPLAY_ID
    exit_code = kill_during_join(out, source)
    exercise(job, source, out / 'resumed')
    exercise(job, source, out / 'clean')
    clean = read_json(out / 'clean/test-result.json')
    resumed = read_json(out / 'resumed/test-result.json')
    require(resumed['attempt'] == 'attempt-000002', 'No fresh retry followed the killed worker')
    artifact_equal = clean['files'] == resumed['files']
    require(artifact_equal, 'A restored or regenerated output differed after restart')
    clean_work = {'matches': [clean], 'reused': 0, 'interrupted_attempts': 0}
    resumed_work = {'matches': [resumed], 'reused': 0, 'interrupted_attempts': 1}
    proof = restart(clean_work, resumed_work)
    restart_marker = read_json(out / 'resumed' / REPLAY_ID / 'attempt-000001/result.json')
    require(restart_marker['state'] == 'interrupted', 'Missing interrupted-attempt ledger entry')
    audited = read_json(out / 'resumed' / REPLAY_ID / resumed['attempt'] / 'run/independent-audit.json')
    proof.update(scope='Offline restart of the real join and validation over a published full native capture.',
                 engine_replayed=False, replay_id=REPLAY_ID, interrupted_worker_returncode=exit_code,
                 interruption_stage='disk-backed state index during the causal join',
                 resumed_attempt=resumed['attempt'], byte_equivalent_output_files=len(resumed['files']),
                 original_requests_audited=audited['source_commands'], pairs_audited=audited['pairs_verified'],
                 ordered_groups_audited=audited['groups_verified'], files=resumed['files'])
    save(out / 'restart-proof.json', proof)
    print(f'{len(resumed["files"])} byte-equivalent files. Proof: {out / "restart-proof.json"}')


if __name__ == '__main__':
    main()
