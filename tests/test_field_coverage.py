"""Presence reporting must not silently conflate missing, null or empty data."""
import importlib.util
from pathlib import Path
import unittest

SPEC = importlib.util.spec_from_file_location('coverage_tool', Path(__file__).resolve().parents[1] / 'scripts/profile_state_fields.py')
TOOL = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(TOOL)


class FieldCoverageTests(unittest.TestCase):
    def test_own_empty_queue_and_hidden_queue_are_distinct(self):
        row = {'units': [{'queue': {}}, {}, {'queue': None}, {'queue': [{'id': 10}]}]}
        self.assertEqual(list(TOOL.values_at(row, ['units[]', 'queue'])), ['empty', 'missing', 'null', 'present'])

    def test_empty_units_do_not_invent_missing_unit_fields(self):
        for empty in ([], {}):
            self.assertEqual(list(TOOL.values_at({'units': empty}, ['units[]', 'health'])), [])

    def test_corrupt_collection_is_reported(self):
        self.assertEqual(list(TOOL.values_at({'units': 'invalid'}, ['units[]', 'health'])), ['invalid_container'])

    def test_zero_and_false_are_present(self):
        self.assertEqual(list(TOOL.values_at({'health': 0}, ['health'])), ['present'])
        self.assertEqual(list(TOOL.values_at({'los': False}, ['los'])), ['present'])

class ProfileTests(unittest.TestCase):
    def run_profile(self, rows, **kwargs):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'states.jsonl'
            path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
            inv = {'inventory_version': 'test', 'fields': [{'path': 'state.units[].health', 'status': 'captured'}]}
            return TOOL.profile(path, inv, **kwargs)

    def row(self, frame, team, units=None):
        return {'kind': 'state', 'frame': frame, 'viewTeam': team, 'state': {'units': units or []}}

    def test_gaia_and_gameover_frame_are_separated(self):
        rows = [self.row(9, 0), self.row(9, 2), self.row(10, 0)]
        result = self.run_profile(rows, human_teams=[0], terminal_start=10)
        self.assertEqual(result['scopes']['all_perspectives']['state_rows'], 3)
        self.assertEqual(result['scopes']['human_preterminal']['state_rows'], 1)
        self.assertEqual(result['scopes']['human_terminal_context']['state_rows'], 1)
        self.assertEqual(result['scopes']['nonhuman']['state_rows'], 1)

    def test_own_missing_queue_is_not_counted_as_enemy_omission(self):
        rows = [self.row(0, 0, [{'teamID': 0, 'health': -1}, {'teamID': 1, 'health': 100}])]
        result = self.run_profile(rows)
        diagnostic = result['scopes']['all_perspectives']['diagnostics']
        self.assertEqual(diagnostic['own_queue_missing'], 1)
        self.assertEqual(diagnostic['non_own_queue_intentionally_omitted'], 1)
        self.assertEqual(diagnostic['nonpositive_health_occurrences'], 1)

    def test_queue_cap_does_not_claim_proven_truncation(self):
        counts, _ = TOOL.unit_diagnostics([{'teamID': 0, 'queue': [{}] * 16}], 0)
        self.assertEqual(counts['queues_at_cap_possible_truncation'], 1)
        self.assertEqual(counts['queues_over_cap'], 0)

    def test_malformed_input_gives_line_number(self):
        with self.assertRaisesRegex(ValueError, r':1:.*frame'):
            self.run_profile([self.row(-1, 0)])

    def test_compressed_and_plain_input_have_identical_source_hash(self):
        import gzip
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'states.jsonl'
            packed = Path(temp) / 'states.jsonl.gz'
            payload = (json.dumps(self.row(0, 0)) + '\n').encode()
            path.write_bytes(payload)
            packed.write_bytes(gzip.compress(payload))
            inv = {'inventory_version': 'test', 'fields': []}
            self.assertEqual(TOOL.profile(path, inv)['source_sha256'], TOOL.profile(packed, inv)['source_sha256'])
