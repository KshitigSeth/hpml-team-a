import contextlib
import io
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from native_state_stream import canonical_engine
from state_stream import iter_states
from join_state_commands import run


class NativeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        lua = shutil.which('lua')
        if not lua:self.skipTest('Lua required for native writer harness')
        subprocess.run([lua, str(ROOT/'tests/lua/compact_capture_harness.lua'), str(ROOT), str(self.root)], check=True)

    def test_native_and_field_deltas_preserve_canonical_observations_and_history(self):
        legacy = list(iter_states(self.root/'legacy.jsonl'))
        for name in ('native.bin', 'fields.bin'):
            decoded = list(iter_states(self.root/name))
            self.assertEqual(canonical_engine(legacy), canonical_engine(decoded))
            self.assertNotIn('health', decoded[3]['state']['units'][0])
            self.assertIsNone(decoded[15]['state']['units'][0]['health'])
            # Frame-two transfer removes the former owner's queue without stale carry-over.
            self.assertNotIn('queue', next(u for u in decoded[6]['state']['units'] if u['id']==1))
            self.assertIn('queue', decoded[0]['state']['units'][0])

    def test_truncation_lengths_and_initial_keyframe_fail_closed(self):
        raw=(self.root/'fields.bin').read_bytes();end=raw.index(b'\n')+1
        cases={'truncated':raw[:-1], 'oversized':raw[:end]+struct.pack('<I',2**30)+raw[end+4:]}
        nt=struct.unpack_from('<I',raw,end+4)[0]
        damaged=bytearray(raw);damaged[end+4+16+2]=ord('F')
        cases['keyframe']=damaged
        for name,data in cases.items():
            p=self.root/name;p.write_bytes(data)
            with self.assertRaises(ValueError):list(iter_states(p))

    def test_canonicalization_has_no_float_tolerance_or_boolean_coercion(self):
        self.assertEqual(canonical_engine(0.1),canonical_engine(struct.unpack('<f',struct.pack('<f',0.1))[0]))
        self.assertNotEqual(canonical_engine(1.0),canonical_engine(1.0001))
        self.assertNotEqual(canonical_engine(True),canonical_engine(1))
        self.assertNotEqual(canonical_engine({'health':None}),canonical_engine({}))

    def test_file_and_perspective_caches_are_independent(self):
        first=list(iter_states(self.root/'fields.bin'));second=list(iter_states(self.root/'fields.bin'))
        self.assertEqual(first,second)
        self.assertEqual(first[0]['viewTeam'],0)
        self.assertEqual(first[1]['viewTeam'],1)
        self.assertNotIn('queue',next(u for u in first[1]['state']['units'] if u['id']==1))

    def test_reference_join_accepts_native_input_with_unchanged_action_order(self):
        players=self.root/'players';players.write_text('[game]{[player0]{team=0;spectator=0;}}')
        commands=self.root/'commands';actions=[{'frame':f,'player_id':0,'packet_index':i,'command_index':0,'command_id':10} for i,f in enumerate((1,2,2,7))]
        commands.write_text(''.join(json.dumps(a)+'\n' for a in actions))
        with contextlib.redirect_stdout(io.StringIO()):
            summary=run(self.root/'fields.bin',commands,players,self.root/'paired',7,'reference')
        pairs=[json.loads(s) for s in (self.root/'paired/state_command_pairs.jsonl').read_text().splitlines()]
        self.assertEqual([p['action'] for p in pairs],actions)
        self.assertTrue(all(p['state_frame']==p['action_frame']-1 and p['state_phase']=='GameFrame' for p in pairs))
        self.assertEqual(summary['paired_command_records'],4)

    def test_decoded_audit_rows_cannot_bypass_restricted_policy_guard(self):
        from restricted_view_adapter import RestrictedViewAdapter
        row=next(iter_states(self.root/'fields.bin'))
        adapter=RestrictedViewAdapter('fixture',0,0,[0])
        with self.assertRaisesRegex(ValueError,'restricted_probe'):
            adapter.step(row)

    def test_independent_action_audit_detects_reordered_requests(self):
        from verify_native_benchmark import check_actions
        players=self.root/'player_teams.txt';players.write_text('[game]{[player0]{team=0;spectator=0;}}')
        commands=self.root/'commands.jsonl'
        actions=[{'frame':f,'player_id':0,'packet_index':i,'command_index':0,
                  'command_id':10,'unit_ids':[1,2],'options':{'shift':True}} for i,f in enumerate((1,2,2,7))]
        commands.write_text(''.join(json.dumps(a)+'\n' for a in actions))
        with contextlib.redirect_stdout(io.StringIO()):
            run(self.root/'fields.bin',commands,players,self.root/'paired-native-field',7,'reference')
        self.assertEqual(check_actions(self.root,'native-field')['original_requests'],4)
        pairs=self.root/'paired-native-field/state_command_pairs.jsonl'
        rows=pairs.read_text().splitlines();rows[1],rows[2]=rows[2],rows[1]
        pairs.write_text('\n'.join(rows)+'\n')
        with self.assertRaisesRegex(ValueError,'reordered'):
            check_actions(self.root,'native-field')


if __name__=='__main__':unittest.main()
