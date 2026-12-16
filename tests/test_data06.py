"""Exercise checkpoint recovery and exact raw join semantics without Recoil."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from join_state_commands import read_jsonl, run
from prepare_data06 import select
from report_data06 import package, restart
from restore_data05 import restore_match
from run_data01 import StageFailure, sha256
from run_data05_match import matching_map_assets, save
from run_data06 import OUTPUT_FILES, replay_job

REPLAY_ID = 'a' * 32
JOB = {'replay_id': REPLAY_ID}


def completed_capture(run):
    for name in OUTPUT_FILES:
        path = run / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('fixture payload\n')
    reports = {'status': {'complete': True, 'replay_id': REPLAY_ID},
               'validation': {'valid': True},
               'independent-audit': {'passed': True, 'source_commands': 3, 'pairs_verified': 3,
                                     'recorded_endpoint_frame': 150},
               'engine-audit': {'compatible': True}, 'unit-table-check': {'passed': True}}
    for name, report in reports.items():
        save(run / (name + '.json'), report)


class MapAssetTests(unittest.TestCase):
    def test_replay_display_name_resolves_underscore_archive(self):
        with tempfile.TemporaryDirectory() as root:
            maps = Path(root)
            alias = maps / 'sunderance_v1.3.sd7'
            alias.touch()
            decoy = maps / 'Sunderance V1.3.txt'
            decoy.touch()
            self.assertEqual(matching_map_assets(maps.iterdir(), 'Sunderance V1.3'), [alias])
            exact = maps / 'Sunderance V1.3.sdz'
            exact.touch()
            self.assertEqual(matching_map_assets(maps.iterdir(), 'Sunderance V1.3'), [exact])


class CheckpointTests(unittest.TestCase):
    def test_incomplete_attempt_starts_fresh_and_completed_results_are_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            interrupted = out / 'resumed' / REPLAY_ID / 'attempt-000001'
            interrupted.mkdir(parents=True)
            partial = interrupted / 'incomplete.jsonl'
            partial.write_text('partial')
            actual = replay_job(JOB, out / 'resumed', completed_capture, 2)
            expected = replay_job(JOB, out / 'clean', completed_capture, 2)

            self.assertEqual(actual['attempt'], 'attempt-000002')
            self.assertEqual(actual['files'], expected['files'])
            self.assertEqual(json.loads((interrupted / 'result.json').read_text())['state'], 'interrupted')
            self.assertEqual(partial.read_text(), 'partial')

            def should_not_run(_):
                self.fail('Verified matches must survive a batch restart')

            reused = replay_job(JOB, out / 'resumed', should_not_run, 2)
            self.assertEqual(reused['state'], 'reused')
            (interrupted.parent / actual['attempt'] / 'run/data/bar_state_frames.native.bin').write_text('corrupt')
            with self.assertRaisesRegex(ValueError, 'failed verification'):
                replay_job(JOB, out / 'resumed', should_not_run, 2)

    def test_timeout_retries_but_content_mismatch_is_retained(self):
        with tempfile.TemporaryDirectory() as tmp, patch('run_data06.time.sleep'):
            root = Path(tmp)
            attempts = []

            def timeout_once(run):
                attempts.append(run)
                if len(attempts) == 1:
                    raise StageFailure('playback', 124, run)
                completed_capture(run)

            result = replay_job(JOB, root / 'timed', timeout_once, 2)
            self.assertEqual(result['state'], 'validated')
            self.assertEqual(len(attempts), 2)

            def mismatch(_):
                raise ValueError('content checksum differs')

            failure = replay_job(JOB, root / 'bad', mismatch, 2)
            self.assertEqual(failure['state'], 'incompatible')
            self.assertEqual(replay_job(JOB, root / 'bad', completed_capture, 2), failure)


    def test_resumed_outputs_pass_restart_report_and_round_trip_corpus_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            demo = root / (REPLAY_ID + '.sdfz')
            demo.write_bytes(b'example replay')
            job = {**JOB, 'compressed_sha256': sha256(demo), 'split': 'train'}
            batch = root / 'batch'
            matches = batch / 'matches'
            interrupted = matches / REPLAY_ID / 'attempt-000001'
            interrupted.mkdir(parents=True)
            resumed = replay_job(job, matches, completed_capture, 2)
            clean = replay_job(job, root / 'clean', completed_capture, 2)
            resume_report = {'matches': [resumed], 'interrupted_attempts': 1, 'reused': 0}
            self.assertTrue(restart({'matches': [clean], 'reused': 0, 'interrupted_attempts': 0},
                                    resume_report)['passed'])
            save(batch / 'batch-report.json', resume_report)
            release = root / 'release'
            index = package([batch], root, release, 1000)
            self.assertEqual(index['novel_validated_matches'], 1)
            self.assertEqual(index['shortfall'], 979)
            self.assertFalse(index['player_policy_approved'])
            manifest = json.loads((release / index['matches'][0]['manifest']).read_text())
            restored = root / 'restored'
            restore_match(release, restored, manifest)
            for name, artifact in resumed['files'].items():
                self.assertEqual(sha256(restored / REPLAY_ID / name), artifact['sha256'])


class DiskJoinTests(unittest.TestCase):
    def test_out_of_order_source_rows_and_packet_order_across_state_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            states, actions, players = (work / name for name in ('states.jsonl', 'actions.jsonl', 'players.txt'))
            players.write_text('[player3] { team=0; }\n[player4] { team=1; }\n')
            frames = [(0, 16.0), (1, 14.0), (0, 14.0), (0, 15.0)]
            rows = [dict(kind='state', phase='GameFrame', viewTeam=team, frame=frame,
                         state={'source': [team, frame]}) for team, frame in frames]
            commands = [dict(frame=15, player_id=p, packet_index=k, command_index=i)
                        for p, k, i in ((3, 5, 0), (4, 6, 0), (3, 7, 0), (3, 7, 1))]
            states.write_text(''.join(json.dumps(row) + '\n' for row in rows))
            actions.write_text(''.join(json.dumps(row) + '\n' for row in commands))
            with contextlib.redirect_stdout(io.StringIO()):
                summary = run(states, actions, players, work / 'joined', end_frame=16)
            pairs = list(read_jsonl(work / 'joined/state_command_pairs.jsonl'))
            groups = list(read_jsonl(work / 'joined/state_action_groups.jsonl'))
            self.assertEqual([pair['action'] for pair in pairs], commands)
            self.assertEqual([pair['state']['source'] for pair in pairs], [[0, 14], [1, 14], [0, 14], [0, 14]])
            self.assertEqual(groups[0]['actions'], [commands[i] for i in [0, 2, 3]])
            self.assertEqual(summary['paired_original_order_packets'], 3)
            self.assertEqual(summary['state_cadence_by_team'][0]['out_of_order_rows'], 1)
            self.assertFalse(list(work.glob('.join-index-*')))

    def test_candidate_selection_preserves_frozen_split_and_avoids_base_matches(self):
        core = select('benchmark', 20, 0)
        expansion = select('expansion', None, 0)
        self.assertEqual(len(expansion), 980)
        self.assertFalse({r['replay_id'] for r in expansion} & {r['replay_id'] for r in core})
        self.assertEqual(len({r['replay_id'] for r in expansion}), len(expansion))


if __name__ == '__main__':
    unittest.main()
