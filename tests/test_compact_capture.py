import contextlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from state_stream import iter_states
from join_state_commands import run


class CompactTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        lua = shutil.which('lua')
        if not lua:
            self.skipTest('Lua required for the actual exporter equivalence harness')
        subprocess.run([lua, str(ROOT / 'tests/lua/compact_capture_harness.lua'), str(ROOT), str(self.root)], check=True)

    def test_lossless_deltas_cover_removal_reordering_visibility_nil_and_keyframes(self):
        legacy = list(iter_states(self.root / 'legacy.jsonl'))
        compact = list(iter_states(self.root / 'compact.jsonl'))
        self.assertEqual(legacy, compact)
        self.assertEqual(len(compact), 24)
        self.assertNotIn('health', compact[3]['state']['units'][0])
        self.assertIsNone(compact[15]['state']['units'][0]['health'])

    def test_missing_frame_and_corrupt_order_are_rejected(self):
        lines = (self.root / 'compact.jsonl').read_text().splitlines()
        (self.root / 'gap.jsonl').write_text('\n'.join(lines[:2] + lines[3:]) + '\n')
        with self.assertRaisesRegex(ValueError, 'nonconsecutive'):
            list(iter_states(self.root / 'gap.jsonl'))
        row = json.loads(lines[1]);row[2][0][3] = [999]
        (self.root / 'bad.jsonl').write_text(lines[0] + '\n' + json.dumps(row) + '\n')
        with self.assertRaisesRegex(ValueError, 'order/cache'):
            list(iter_states(self.root / 'bad.jsonl'))

    def test_engine_integral_float_masks_are_lossless(self):
        lines = (self.root / 'compact.jsonl').read_text().splitlines()
        output = [lines[0]]
        for line in lines[1:]:
            frame = json.loads(line)
            for view in frame[2]:
                for unit in view[4]:
                    unit[0] = float(unit[0])
            output.append(json.dumps(frame))
        (self.root / 'engine.jsonl').write_text('\n'.join(output)+'\n')
        self.assertEqual(list(iter_states(self.root / 'legacy.jsonl')), list(iter_states(self.root / 'engine.jsonl')))

    def test_timestamp_values_are_preserved_without_recomputing_division(self):
        import struct
        lines = (self.root / 'compact.jsonl').read_text().splitlines()
        frame = json.loads(lines[2])
        frame[3] = struct.unpack('f', struct.pack('f', 1/30))[0]
        lines[2] = json.dumps(frame)
        (self.root / 'float32.jsonl').write_text('\n'.join(lines)+'\n')
        row = list(iter_states(self.root / 'float32.jsonl'))[3]
        self.assertEqual(row['timeSeconds'], frame[3])
        self.assertNotEqual(row['timeSeconds'], 1/30)

    def test_reference_pairs_preserve_actions_and_f_minus_one_without_state_copies(self):
        (self.root / 'players.txt').write_text('[game]{[player0]{team=0;spectator=0;}[player1]{team=1;spectator=0;}}')
        actions = [{'frame': f, 'player_id': p, 'packet_index': i, 'command_index': 0, 'command_id': 10}
                   for i, (f, p) in enumerate([(1, 1), (1, 0), (4, 0), (7, 1)])]
        (self.root / 'commands.jsonl').write_text(''.join(json.dumps(a)+'\n' for a in actions))
        with contextlib.redirect_stdout(io.StringIO()):
            summary = run(self.root / 'compact.jsonl', self.root / 'commands.jsonl', self.root / 'players.txt', self.root / 'pairs', 7, 'reference')
        pairs = [json.loads(x) for x in (self.root / 'pairs/state_command_pairs.jsonl').read_text().splitlines()]
        self.assertEqual([p['action'] for p in pairs], actions)
        for pair in pairs:
            self.assertEqual(pair['state_ref'], [pair['view_team'], pair['action_frame']-1])
            self.assertNotIn('state', pair)
        self.assertEqual(summary['paired_command_records'], 4)
        self.assertEqual(summary['state_storage']['format'], 'state-reference-v1')


if __name__ == '__main__':
    unittest.main()
