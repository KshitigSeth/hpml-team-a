import csv
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from serve_capture_dashboard import Snapshot


class DashboardTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.base=self.root/'output/data-05/native-v1';self.base.mkdir(parents=True)
        self.evidence=self.root/'evidence/data-05';self.evidence.mkdir(parents=True)
        self.rows=[{'replay_id':str(i)*32,'map_name':f'Map {i}','split':'train','duration_s':str(10+i)} for i in range(3)]
        with (self.evidence/'v0_matches.csv').open('w') as f:
            w=csv.DictWriter(f,fieldnames=self.rows[0]);w.writeheader();w.writerows(self.rows)
        self.snapshot=Snapshot(self.root,interval=1)

    def save(self,path,obj):
        path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(obj))

    def test_browser_requests_share_the_same_minute_cache(self):
        self.assertEqual(self.snapshot.interval,60)
        with patch.object(self.snapshot,'build',return_value={'published':1}) as build:
            self.assertIs(self.snapshot.get(),self.snapshot.get());self.snapshot.get()
            self.assertEqual(build.call_count,1)

    def test_validated_is_not_published_and_completed_states_are_not_scanned(self):
        first,second=self.rows[:2]
        self.save(self.base/'progress.json',{'completed':1,'matches':[{'replay_id':first['replay_id'],'validated':True,'published_commit':'a'*40}]})
        self.save(self.evidence/'native-v1/release/manifests'/(first['replay_id']+'.json'),{})
        for row in (first,second):
            run=self.base/'runs'/row['replay_id']
            self.save(run/'status.json',{'complete':True})
            self.save(run/'manifest.json',{'expected_end_frame':9})
            self.save(run/'data/capture_profile.json',{'last_frame':9})
        log=self.root/'output/data-05/native-v1.driver.log'
        log.write_text(json.dumps({'starting_fresh_capture':second['replay_id']})+'\n')
        with patch.object(self.snapshot,'resources',return_value={'live':True}),patch.object(self.snapshot,'frame',side_effect=AssertionError('Must not scan completed captures')):
            result=self.snapshot.build()
        self.assertEqual(result['published'],1);self.assertEqual(result['validated'],2)
        self.assertEqual(next(r for r in result['matches'] if r['replay_id']==second['replay_id'])['phase'],'Analysing')
        self.assertFalse(result['pipeline_complete'])

    def test_incomplete_record_is_ignored_then_read_after_it_finishes(self):
        path=self.base/'runs'/('1'*32)/'data/bar_state_frames.native.bin';path.parent.mkdir(parents=True)
        def record(frame):
            body=struct.pack('<4I',1,0,1,0)+b'N'+struct.pack('<f',frame)
            return struct.pack('<I',len(body))+body
        header=json.dumps({'byte_order':'little'}).encode()+b'\n'
        path.write_bytes(header+record(7)+record(8)[:-1])
        self.assertEqual(self.snapshot.frame(path,path.with_name('diagnostics')),7)
        with path.open('ab') as f:f.write(record(8)[-1:])
        self.assertEqual(self.snapshot.frame(path,path.with_name('diagnostics')),8)

    def test_final_completion_requires_the_queues_remote_verified_event(self):
        log=self.root/'output/data-05/native-v1.driver.log'
        log.write_text(json.dumps({'complete':True,'fresh_captures':20,'remote_verified':True})+'\n')
        with patch.object(self.snapshot,'resources',return_value={'live':False}):result=self.snapshot.build()
        self.assertTrue(result['pipeline_complete'])
        self.assertIn('verified on GitHub',result['phase'])


if __name__=='__main__':unittest.main()
