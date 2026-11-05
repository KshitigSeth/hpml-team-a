"""Failures that could otherwise make an incomplete or leaking match look valid."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
import join_state_commands as joiner
from validate_match import validate
from compare_captures import compare
from audit_engine_log import audit


def write_rows(path, rows):
    path.write_text(''.join(json.dumps(x)+'\n' for x in rows))


class MatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.states = self.root/'states.jsonl'
        self.commands = self.root/'commands.jsonl'
        self.script = self.root/'startscript.txt'
        self.decoded = self.root/'summary.json'
        self.audit = self.root/'audit.jsonl'
        self.script.write_text('[player0] { team=0; spectator=0; }\n[player1] { team=1; spectator=0; }')
        self.rows = [{'kind': 'state', 'phase': 'GameFrame', 'frame': f, 'timeSeconds': f/30,
                      'viewTeam': t, 'state': {'teamID': t, 'units': []}} for f in range(3) for t in range(2)]
        write_rows(self.states, self.rows)
        self.cmds = [{'frame': 2, 'packet_index': 4, 'command_index': i, 'player_id': 0,
                      'command_id': c, 'params': [], 'unit_ids': [7]} for i, c in enumerate([10, 20])]
        write_rows(self.commands, self.cmds)
        self.decoded.write_text(json.dumps({'gameover_messages': [{'frame': 2}], 'last_sim_frame': 4, 'decoded_command_records': 2}))
        write_rows(self.audit, [{'kind': 'completion', 'firstFrame': 0, 'lastFrame': 2,
                                'complete': True, 'reason': 'game_over', 'gapCount': 0, 'skippedVisibilityFrames': 0}])

    def join(self, end=2):
        with contextlib.redirect_stdout(io.StringIO()):
            return joiner.run(self.states, self.commands, self.script, self.root/'paired', end)

    def report(self):
        return validate(self.states, self.audit, self.decoded, self.script)

    def test_engine_checksums_are_required_and_must_match(self):
        log = self.root/'engine.log'
        log.write_text('[map-checksums]\n server=abc\n client=abc\n[mod-checksums]\n server=def\n client=def\n')
        self.assertTrue(audit(log)['compatible'])
        log.write_text(log.read_text().replace('\n', r'\n').replace(' ', r'\t'))
        self.assertTrue(audit(log)['compatible'])
        log.write_text(log.read_text().replace('client=def', 'client=aaa'))
        self.assertFalse(audit(log)['compatible'])
        log.write_text('ordinary successful output')
        self.assertFalse(audit(log)['compatible'])

    def test_desync_is_fatal_and_player_names_are_not_exported(self):
        log = self.root/'engine.log'
        log.write_text('[map-checksums]\n server=abc\n client=abc\n[mod-checksums]\n server=def\n client=def\n'
                       'Error: [DESYNC WARNING] checksum ab from demo player 1 (PRIVATE_NAME) does not match our checksum cd for frame-number 12\n')
        result = audit(log)
        self.assertFalse(result['compatible'])
        self.assertEqual(result['desync_frames'], [12])
        self.assertNotIn('PRIVATE_NAME', json.dumps(result))

    def test_lua_float32_seconds_are_valid_but_wrong_timestamps_are_not(self):
        import struct
        for row in self.rows:
            row['timeSeconds'] = struct.unpack('<f', struct.pack('<f', row['frame']/30))[0]
        write_rows(self.states, self.rows)
        self.assertTrue(self.report()['valid'])
        self.rows[-1]['timeSeconds'] += 0.01
        write_rows(self.states, self.rows)
        self.assertFalse(self.report()['valid'])

    def test_complete_match(self):
        self.assertTrue(self.report()['valid'])

    def test_truncated_capture_cannot_set_its_own_expected_endpoint(self):
        write_rows(self.states, self.rows[:-2])
        result = self.report()
        self.assertFalse(result['valid'])
        self.assertEqual(result['teams'][0]['missing_ranges'], [[2, 2]])

    def test_missing_team_is_detected(self):
        write_rows(self.states, [r for r in self.rows if r['viewTeam'] == 0])
        self.assertFalse(self.report()['valid'])

    def test_duplicate_is_detected(self):
        write_rows(self.states, self.rows + self.rows[:1])
        self.assertFalse(self.report()['valid'])
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            self.join()

    def test_malformed_row_is_reported(self):
        with self.states.open('a') as stream:
            stream.write('{bad json\n')
        self.assertFalse(self.report()['valid'])

    def test_missing_completion_is_detected(self):
        self.audit.write_text('')
        self.assertFalse(self.report()['valid'])

    def test_callback_or_frame_limit_does_not_prove_completion(self):
        write_rows(self.audit, [{'kind': 'completion', 'firstFrame': 0, 'lastFrame': 2,
                                'complete': False, 'reason': 'frame_limit'}])
        self.assertFalse(self.report()['valid'])

    def test_terminal_same_frame_commands_preserve_order_and_predecessor(self):
        summary = self.join()
        pairs = list(joiner.read_jsonl(self.root/'paired/state_command_pairs.jsonl'))
        groups = list(joiner.read_jsonl(self.root/'paired/state_action_groups.jsonl'))
        self.assertEqual([p['state_frame'] for p in pairs], [1, 1])
        self.assertEqual([p['action']['command_id'] for p in pairs], [10, 20])
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0]['actions']), 2)
        self.assertEqual(summary['paired_command_records'], 2)

    def test_every_excluded_command_is_written(self):
        commands = [dict(self.cmds[0], frame=0, packet_index=1),
                    dict(self.cmds[0], frame=1, packet_index=2, player_id=99),
                    dict(self.cmds[0], frame=2, packet_index=3),
                    dict(self.cmds[0], frame=3, packet_index=4)]
        write_rows(self.commands, commands)
        summary = self.join()
        self.assertEqual(summary['command_records_accounted_for'], 4)
        self.assertEqual(summary['command_outcomes'], {'pregame_or_frame_zero': 1,
            'unmapped_player': 1, 'paired': 1, 'after_match_endpoint': 1})
        self.assertEqual(len(list(joiner.read_jsonl(self.root/'paired/command_outcomes.jsonl'))), 4)

    def test_no_same_frame_fallback(self):
        write_rows(self.states, [r for r in self.rows if r['frame'] != 1])
        self.assertEqual(self.join()['command_outcomes'], {'missing_predecessor_state': 2})

    def test_reordered_commands_rejected(self):
        write_rows(self.commands, list(reversed(self.cmds)))
        with self.assertRaisesRegex(ValueError, 'order'):
            self.join()

    def test_canonical_comparison_normalizes_unit_order_only(self):
        a, b = self.root/'a.jsonl', self.root/'b.jsonl'
        units = [{'id': 2, 'queue': [10, 20]}, {'id': 1, 'health': 1.25}]
        write_rows(a, [{'state': {'units': units}}])
        write_rows(b, [{'state': {'units': list(reversed(units))}}])
        self.assertTrue(compare(a, b)['equivalent'])
        units[0]['queue'].reverse()
        write_rows(b, [{'state': {'units': units}}])
        self.assertFalse(compare(a, b)['equivalent'])
        units[0]['queue'].reverse()
        units[1]['health'] += 1e-12
        write_rows(b, [{'state': {'units': units}}])
        self.assertFalse(compare(a, b)['equivalent'])


if __name__ == '__main__':
    unittest.main()
