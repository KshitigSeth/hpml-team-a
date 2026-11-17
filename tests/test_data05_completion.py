"""Acceptance failures for the real-capture audit, training isolation and distribution."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import test_data01
from run_data05_match import audit_capture
from analyse_data05 import Moments, analyse_states, fit_training
from package_data05 import archive_file
from restore_data05 import restore_file, safe_path
from report_data05 import stage_record
from data05_resource_guard import validate_profile
from checkpoint_data05 import checkpoint_match, publication_paths
from package_data05 import FILES


class RawAuditTests(unittest.TestCase):
    def setUp(self):
        fixture = test_data01.MatchTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.join()
        self.run = fixture.root
        for name in ('data', 'decoded'):
            (self.run / name).mkdir()
        for source, target in [(fixture.states, 'data/bar_state_frames.jsonl'),
                               (fixture.commands, 'decoded/commands.jsonl'),
                               (fixture.script, 'decoded/startscript.txt'),
                               (fixture.decoded, 'decoded/summary.json')]:
            shutil.copyfile(source, self.run / target)
        self.events = [{'kind': 'game_over', 'frame': 2},
                       {'kind': 'completion', 'complete': True, 'reason': 'game_over',
                        'sampledFrames': 3, 'lastFrame': 2, 'gameOverFrame': 2,
                        'diagnosticEvents': 0, 'diagnosticEventsDropped': 0}]
        self.write_events()

    def write_events(self):
        (self.run / 'data/bar_state_command_widget.jsonl').write_text(''.join(json.dumps(e) + '\n' for e in self.events))

    def test_valid_raw_pairs_and_groups_are_verified(self):
        result = audit_capture(self.run)
        self.assertEqual(result['pairs_verified'], 2)
        self.assertEqual(result['groups_verified'], 1)

    def test_summary_cannot_hide_empty_actual_pairs(self):
        (self.run / 'paired/state_command_pairs.jsonl').write_text('')
        with self.assertRaisesRegex(ValueError, 'missing pair'):
            audit_capture(self.run)

    def test_changed_observation_cannot_pass(self):
        path = self.run / 'paired/state_command_pairs.jsonl'
        pairs = [json.loads(line) for line in path.read_text().splitlines()]
        pairs[0]['state']['units'] = [{'id': 99, 'health': 999}]
        path.write_text(''.join(json.dumps(p) + '\n' for p in pairs))
        with self.assertRaisesRegex(ValueError, 'changed pair observation'):
            audit_capture(self.run)

    def test_actual_gameover_evidence_is_required(self):
        self.events.pop(0)
        self.write_events()
        with self.assertRaisesRegex(ValueError, 'GameOver'):
            audit_capture(self.run)

    def test_dropped_diagnostics_are_rejected(self):
        self.events[-1]['diagnosticEventsDropped'] = 1
        self.write_events()
        with self.assertRaisesRegex(ValueError, 'dropped'):
            audit_capture(self.run)

    def test_same_frame_command_reordering_is_rejected(self):
        path = self.run / 'paired/state_action_groups.jsonl'
        group = json.loads(path.read_text())
        group['actions'].reverse()
        path.write_text(json.dumps(group) + '\n')
        with self.assertRaisesRegex(ValueError, 'reordered group'):
            audit_capture(self.run)

    def test_wrong_group_perspective_is_rejected(self):
        path = self.run / 'paired/state_action_groups.jsonl'
        group = json.loads(path.read_text())
        group['view_team'] = 999
        path.write_text(json.dumps(group) + '\n')
        with self.assertRaisesRegex(ValueError, 'perspective'):
            audit_capture(self.run)


class TrainingIsolationTests(unittest.TestCase):
    def row(self):
        return {'viewTeam': 0, 'frame': 0, 'phase': 'GameFrame', 'state': {
            'resources': {'metal': {'current': 5}}, 'units': [
                {'id': 1, 'defID': 1, 'teamID': 0, 'position': [1, 2, 3], 'health': 10, 'queue': {}},
                {'id': 2, 'defID': 2, 'teamID': 1, 'position': [4, 5, 6], 'health': 1000}]}}

    def analysis(self, split='train', replay_id='train-a'):
        result = analyse_states([self.row()], {0}, 3, split == 'train')
        result.update(split=split, replay_id=replay_id, states_sha256='states', commands_sha256='commands', packets_sha256='packets',
                      actions={'command_names': {'MOVE': 2}, 'command_families': {'MOVE': 2},
                               'packet_network_types': {'COMMAND': 1}, 'packet_family_sets': {'MOVE': 1},
                               'expanded_records': 2, 'original_order_packets': 1, 'requested_unit_applications': 2})
        return result

    def test_held_out_values_and_frequencies_cannot_change_fit(self):
        train = self.analysis()
        held = self.analysis('validation', 'held-a')
        reference = fit_training([train, held])
        held['training_moments'] = {'poison': {'invalid': True}}
        held['actions'] = None
        self.assertEqual(fit_training([train, held]), reference)
        held['split'] = 'test'
        self.assertEqual(fit_training([train, held]), reference)

    def test_enemy_health_never_enters_numeric_recipe(self):
        row = self.row()
        first = analyse_states([row], {0}, 3, True)['training_moments']
        row['state']['units'][1]['health'] = -999999
        self.assertEqual(analyse_states([row], {0}, 3, True)['training_moments'], first)
        self.assertNotIn('unit.non_own_los.health', first)

    def test_terminal_and_gaia_rows_do_not_enter_fit(self):
        good = self.row()
        terminal = deepcopy(good)
        terminal['frame'] = 3
        terminal['state']['resources']['metal']['current'] = 99999
        gaia = deepcopy(good)
        gaia['viewTeam'] = 2
        one = analyse_states([good], {0}, 3, True)
        all_rows = analyse_states([good, terminal, gaia], {0}, 3, True)
        self.assertEqual(one['training_moments'], all_rows['training_moments'])
        self.assertEqual(all_rows['counts']['terminal_rows_excluded'], 1)
        self.assertEqual(all_rows['counts']['nonhuman_rows_excluded'], 1)

    def test_missing_values_do_not_become_real_zeros(self):
        moments = Moments()
        moments.add(None)
        moments.add(0)
        moments.add(float('nan'))
        self.assertEqual(moments.record()['count'], 1)
        self.assertEqual(moments.record()['missing'], 2)
        self.assertEqual(moments.record()['mean'], 0)
        self.assertEqual(moments.record()['scale'], 1)

    def test_duplicate_training_match_is_rejected(self):
        record = self.analysis()
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            fit_training([record, record])

    def test_population_moments_merge_matches_direct_fit(self):
        direct, first, second = Moments(), Moments(), Moments()
        for value in (1, 3, 5):
            direct.add(value)
        first.add(1)
        first.add(3)
        second.add(5)
        first.merge(second.record())
        self.assertEqual(first.record(), direct.record())
        self.assertEqual(first.record()['mean'], 3)


class DistributionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / 'original'
        self.raw = b'first record\nsecond record\n'
        self.source.write_bytes(self.raw)
        self.release = self.root / 'release'
        self.record = archive_file(self.source, self.release, chunk_bytes=7)
        self.target = self.root / 'restored'

    def test_ordered_parts_restore_exact_original_bytes(self):
        self.assertGreater(len(self.record['parts']), 1)
        restore_file(self.release, self.target, self.record)
        self.assertEqual(self.target.read_bytes(), self.raw)
        self.assertEqual(self.record['sha256'], hashlib.sha256(self.raw).hexdigest())

    def test_reordered_parts_cannot_publish_a_target(self):
        self.record['parts'].reverse()
        with self.assertRaisesRegex(ValueError, 'mismatch'):
            restore_file(self.release, self.target, self.record)
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.root.glob('.data05-*')), [])

    def test_corrupt_compressed_part_is_rejected(self):
        path = self.release / self.record['parts'][0]['path']
        path.write_bytes(b'corrupt')
        with self.assertRaisesRegex(ValueError, 'Corrupt'):
            restore_file(self.release, self.target, self.record)
        self.assertFalse(self.target.exists())

    def test_existing_local_edit_is_preserved(self):
        self.target.write_bytes(b'local edit')
        with self.assertRaisesRegex(ValueError, 'refusing overwrite'):
            restore_file(self.release, self.target, self.record)
        self.assertEqual(self.target.read_bytes(), b'local edit')

    def test_manifest_paths_cannot_escape_destination(self):
        with self.assertRaisesRegex(ValueError, 'Unsafe'):
            safe_path(self.root, '../escape')


class StageTests(unittest.TestCase):
    def metadata(self):
        fields = ('replay_id', 'start_time_utc', 'duration_s', 'map_name', 'map_file',
                  'engine_version', 'game_version', 'faction_a', 'faction_b', 'skill_a', 'skill_b')
        result = dict.fromkeys(fields, '')
        result.update(stage_metadata_candidate='True', reject_reason='', engine_version='2026.07.04',
                      game_version='Beyond All Reason test-31368-8379d65')
        return result

    def test_unattempted_playback_is_neither_failure_nor_validation(self):
        result = stage_record(self.metadata(), {'downloaded': 'True', 'structurally_complete': 'True'})
        self.assertEqual(result['download_status'], 'passed')
        self.assertEqual(result['playback_status'], 'not_attempted')
        self.assertEqual(result['validation_status'], 'not_attempted')
        self.assertEqual(result['failure_reason'], '')

    def test_metadata_rejection_keeps_its_reason(self):
        metadata = self.metadata()
        metadata.update(stage_metadata_candidate='False', reject_reason='shorter_than_minimum')
        result = stage_record(metadata)
        self.assertEqual(result['metadata_reject_reason'], 'shorter_than_minimum')
        self.assertEqual(result['download_status'], 'not_attempted')


class PublicationCheckpointTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.row = {'replay_id': '0' * 32, 'split': 'train'}
        release = self.root / 'output/data-05/release'
        source = self.root / 'raw'
        source.write_bytes(b'test record\n')
        record = archive_file(source, release)
        self.part = release / record['parts'][0]['path']
        manifest = {'metadata': self.row, 'complete': True, 'split': 'train',
                    'checks': {'coverage': True, 'independent_raw_audit': True, 'engine_compatible': True},
                    'files': {name: record for name in (*FILES, 'replay.sdfz')}}
        (release / 'manifests').mkdir()
        self.manifest = release / 'manifests' / ('0' * 32 + '.json')
        self.manifest.write_text(json.dumps(manifest))
        reports = self.root / 'evidence/data-05/completion/matches'
        reports.mkdir(parents=True)
        analysis = dict(self.row, states_sha256=record['sha256'], commands_sha256=record['sha256'], packets_sha256=record['sha256'])
        (reports / ('0' * 32 + '.analysis.json')).write_text(json.dumps(analysis))
        (reports / ('0' * 32 + '.run.json')).write_text(json.dumps({'status': dict(self.row, complete=True)}))

    def test_checkpoint_allowlist_contains_no_unrelated_files(self):
        (self.root / 'user-edit.py').write_text('local work')
        paths = publication_paths(self.row, self.root)
        self.assertEqual(len(paths), 4)
        self.assertNotIn('user-edit.py', paths)
        self.assertIn(self.part.relative_to(self.root).as_posix(), paths)

    def test_corrupt_part_cannot_be_staged(self):
        self.part.write_bytes(b'corrupt')
        with self.assertRaisesRegex(ValueError, 'checksum'):
            publication_paths(self.row, self.root)

    def test_unrelated_staged_work_prevents_automatic_commit(self):
        def fake_git(arguments, **kwargs):
            if 'branch' in arguments:
                return subprocess.CompletedProcess(arguments, 0, 'team-a\n', '')
            if '--cached' in arguments:
                return subprocess.CompletedProcess(arguments, 0, 'user-edit.py\0', '')
            self.fail('No staging/commit/push is allowed after unrelated staged work is found')
        with patch('checkpoint_data05.subprocess.run', side_effect=fake_git):
            with self.assertRaisesRegex(ValueError, 'unrelated staged'):
                checkpoint_match(self.row, self.root)


class ResourcePolicyTests(unittest.TestCase):
    def profile(self):
        return {'memory_max': str(8 * 1024 ** 3), 'swap_max': '0',
                'cpu_max': '150000 100000', 'nice': 10, 'io_priority': 'idle', 'oom_score_adj': 500}

    def test_verified_limits_are_accepted(self):
        self.assertEqual(validate_profile(self.profile()), self.profile())

    def test_authorized_native_cpu_policy_preserves_memory_limits(self):
        profile = self.profile();profile['cpu_max']='300000 100000'
        self.assertEqual(validate_profile(profile,max_cpu=3.0),profile)
        with self.assertRaises(ValueError):validate_profile(profile)
        profile['cpu_max']='350000 100000'
        with self.assertRaises(ValueError):validate_profile(profile,max_cpu=3.0)
        profile['cpu_max']='300000 100000';profile['memory_max']=str(9*1024**3)
        with self.assertRaises(ValueError):validate_profile(profile,max_cpu=3.0)

    def test_missing_or_relaxed_controls_are_rejected(self):
        for key, value in [('memory_max', 'max'), ('memory_max', str(9 * 1024 ** 3)),
                           ('swap_max', 'max'), ('cpu_max', 'max 100000'),
                           ('cpu_max', '200000 100000'), ('nice', 0), ('io_priority', 'best-effort'), ('oom_score_adj', 0)]:
            with self.subTest(key=key, value=value):
                profile = self.profile()
                profile[key] = value
                with self.assertRaises(ValueError):
                    validate_profile(profile)

    def test_parallel_capture_cli_fails_before_starting_work(self):
        script = Path(__file__).resolve().parents[1] / 'scripts/run_data05_release.py'
        result = subprocess.run([sys.executable, str(script), '--workers', '2'], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('parallel captures are disabled', result.stderr)


if __name__ == '__main__':
    unittest.main()
