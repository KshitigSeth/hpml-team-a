import contextlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from analyse_data05 import analyse_run
from audit_native_match import audit_native_capture
from join_state_commands import run
from run_data05_match import capture_state_path
from validate_match import validate
from package_data05 import archive_file
from restore_data05 import restore_match


class NativeFullMatchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root = Path(temp.name)
        lua = shutil.which('lua')
        if not lua:self.skipTest('Lua required for the native transport fixture')
        subprocess.run([lua,ROOT/'tests/lua/compact_capture_harness.lua',ROOT,self.root],check=True)
        (self.root/'data').mkdir();(self.root/'decoded').mkdir()
        shutil.move(self.root/'fields.bin',self.root/'data/bar_state_frames.native.bin')
        (self.root/'player_teams.txt').write_text('[game]{[player0]{team=0;spectator=0;}[player1]{team=1;spectator=0;}}')
        self.commands = [{'frame':f,'packet_index':i,'command_index':0,'player_id':0,'command_id':10,
                         'unit_ids':[1,2],'params':[1,2,3],'command_name':'MOVE'} for i,f in enumerate((1,2,2,7))]
        (self.root/'decoded/commands.jsonl').write_text(''.join(json.dumps(c)+'\n' for c in self.commands))
        (self.root/'decoded/command_packets.jsonl').write_text('')
        (self.root/'decoded/summary.json').write_text(json.dumps({'gameover_messages':[{'frame':7}],
            'decoded_command_records':4,'last_sim_frame':8}))
        self.events = [{'kind':'game_over','frame':7},{'kind':'completion','complete':True,'reason':'game_over',
            'firstFrame':0,'lastFrame':7,'sampledFrames':8,'gameOverFrame':7,'fullMatch':True,
            'diagnosticEventsDropped':0,'diagnosticEvents':0,'gapCount':0,'skippedVisibilityFrames':0}]
        self.write_events()
        with contextlib.redirect_stdout(io.StringIO()):
            run(capture_state_path(self.root),self.root/'decoded/commands.jsonl',self.root/'player_teams.txt',self.root/'paired',7,'reference')

    def write_events(self):
        (self.root/'data/bar_state_command_widget.jsonl').write_text(''.join(json.dumps(e)+'\n' for e in self.events))

    def audit(self):return audit_native_capture(self.root,self.root/'player_teams.txt')

    def test_full_coverage_original_orders_and_analysis(self):
        result = validate(capture_state_path(self.root),self.root/'data/bar_state_command_widget.jsonl',
            self.root/'decoded/summary.json',self.root/'player_teams.txt',self.root/'paired/pairing_summary.json')
        self.assertTrue(result['valid'],result['errors'])
        audit = self.audit();self.assertEqual(audit['pairs_verified'],4)
        (self.root/'status.json').write_text(json.dumps({'complete':True}))
        (self.root/'independent-audit.json').write_text(json.dumps(audit))
        analysis = analyse_run({'replay_id':'fixture','split':'train'},self.root)
        self.assertEqual(analysis['counts']['eligible_human_rows'],14)
        self.assertEqual(analysis['actions']['expanded_records'],3)

    def test_changed_state_source_hash_is_rejected(self):
        p = self.root/'paired/pairing_summary.json';row=json.loads(p.read_text())
        row['state_storage']['source_sha256']='0'*64;p.write_text(json.dumps(row))
        with self.assertRaisesRegex(ValueError,'source'):self.audit()

    def test_wrong_reference_perspective_is_rejected(self):
        p=self.root/'paired/state_command_pairs.jsonl';rows=[json.loads(l) for l in p.read_text().splitlines()]
        rows[0]['state_ref'][0]=1;p.write_text(''.join(json.dumps(r)+'\n' for r in rows))
        with self.assertRaisesRegex(ValueError,'perspective'):self.audit()

    def test_missing_actual_gameover_and_reordered_actions_fail(self):
        self.events=self.events[1:];self.write_events()
        with self.assertRaisesRegex(ValueError,'GameOver'):self.audit()

    def test_reordered_native_action_group_is_rejected(self):
        p=self.root/'paired/state_action_groups.jsonl';rows=[json.loads(l) for l in p.read_text().splitlines()]
        rows[1]['actions'].reverse();p.write_text(''.join(json.dumps(r)+'\n' for r in rows))
        with self.assertRaisesRegex(ValueError,'reordered'):self.audit()

    def test_dropped_diagnostics_cannot_complete_a_native_match(self):
        self.events[-1]['diagnosticEventsDropped']=1;self.write_events()
        with self.assertRaisesRegex(ValueError,'dropped'):self.audit()

    def test_truncation_cannot_be_marked_valid(self):
        p=capture_state_path(self.root);p.write_bytes(p.read_bytes()[:-1])
        result=validate(p,self.root/'data/bar_state_command_widget.jsonl',self.root/'decoded/summary.json',self.root/'player_teams.txt')
        self.assertFalse(result['valid'])

    def test_native_archive_restores_original_binary_bytes(self):
        p=capture_state_path(self.root);record=archive_file(p,self.root/'release',chunk_bytes=511)
        manifest={'format':'data05-native-xz-parts-v1','complete':True,'replay_id':'fixture',
                  'files':{'data/bar_state_frames.native.bin':record}}
        with contextlib.redirect_stdout(io.StringIO()):restore_match(self.root/'release',self.root/'restored',manifest)
        self.assertEqual((self.root/'restored/fixture/data/bar_state_frames.native.bin').read_bytes(),p.read_bytes())

    def test_restored_audit_compares_serialized_player_keys_and_rejects_changes(self):
        from run_data05_native import verify_saved_audit
        actual=self.audit();p=self.root/'independent-audit.json'
        p.write_text(json.dumps(actual));verify_saved_audit(self.audit(),p)
        damaged=json.loads(p.read_text());damaged['pairs_verified']+=1;p.write_text(json.dumps(damaged))
        with self.assertRaisesRegex(ValueError,'not reproducible'):verify_saved_audit(self.audit(),p)


class CleanupTests(unittest.TestCase):
    def test_cleanup_keeps_tracked_publications_and_symlink_targets(self):
        from clean_old_capture_outputs import delete_generated
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);capture=root/'capture';capture.mkdir();assets=root/'assets';assets.mkdir()
            (assets/'source').write_text('source replay')
            (capture/'raw.bin').write_bytes(b'old capture')
            (capture/'published.xz').write_bytes(b'published artifact')
            (capture/'maps').symlink_to(assets,target_is_directory=True)
            with patch('clean_old_capture_outputs.ROOT',root):
                delete_generated(capture,{'capture/published.xz'})
            self.assertFalse((capture/'raw.bin').exists())
            self.assertFalse((capture/'maps').exists())
            self.assertEqual((assets/'source').read_text(),'source replay')
            self.assertEqual((capture/'published.xz').read_bytes(),b'published artifact')


if __name__=='__main__':unittest.main()
