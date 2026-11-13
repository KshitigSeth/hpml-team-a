"""Synthetic queue/provenance diagnostics; not engine evidence."""
import json
from pathlib import Path
import tempfile
import unittest
from test_controlled_visibility import write_evidence,END_FRAME
from diagnose_controlled_queues import diagnose


def make_run(root,mode,stop=False):
    folder=root/mode;(folder/'data').mkdir(parents=True)
    probe,log=write_evidence(folder/'data',perspective='active_player' if mode=='player' else 'restricted_spectator')
    records=[json.loads(line) for line in probe.read_text().splitlines()]
    lines=[]
    for row in records:
        if row['kind'] not in ('restricted_probe','player_probe'):continue
        queue=[{'id':0,'params':{},'tag':1}] if stop and row['frame']==60 else {}
        own={'id':42,'defID':52,'teamID':0,'queue':queue}
        row['units'].append(own)
        for phase in ('before_controller','after_controller'):
            audit={'kind':'queue_audit','auditOnly':True,'frame':row['frame'],'phase':phase,'team':0,'cap':16,'units':[own]}
            lines.append('DATA03_QUEUE_JSON '+json.dumps(audit))
    if stop:
        lines.append('DATA03_COMMAND_JSON '+json.dumps({'kind':'accepted_command','auditOnly':True,'frame':59,'unitID':42,'teamID':0,'cmdID':0,'playerID':0,'fromSynced':False,'fromLua':True}))
    probe.write_text(''.join(json.dumps(row)+'\n' for row in records))
    probe.rename(folder/'data/data03_restricted_view.jsonl')
    with log.open('a') as output:output.write('\n'.join(lines)+'\n')
    return folder


class QueueDiagnosticTests(unittest.TestCase):
    def test_changed_synced_queue_and_source_flags_are_retained_without_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);a=make_run(root,'spectator');b=make_run(root,'player',True)
            result=diagnose(a,b)
            self.assertTrue(result['diagnostic_complete'])
            self.assertFalse(result['viewer_api_equivalence_approved'])
            self.assertEqual(result['capture_difference_frames'],[60])
            self.assertEqual(result['synced_queue_difference_frames_at_capture_differences'],[60])
            self.assertEqual(result['accepted_team0_commands']['player'][0]['playerID'],0)
            self.assertTrue(result['examples'][0]['capture_matches_synced_samples']['player'])

    def test_missing_synced_audit_fails_instead_of_claiming_no_difference(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);a=make_run(root,'spectator');b=make_run(root,'player')
            log=b/'data/infolog.txt'
            log.write_text('\n'.join(line for line in log.read_text().splitlines() if 'DATA03_QUEUE_JSON ' not in line))
            with self.assertRaisesRegex(ValueError,'missing per-frame'):diagnose(a,b)

    def test_duplicate_sample_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);a=make_run(root,'spectator');b=make_run(root,'player')
            log=b/'data/infolog.txt';line=next(line for line in log.read_text().splitlines() if 'DATA03_QUEUE_JSON ' in line)
            with log.open('a') as out:out.write(line+'\n')
            with self.assertRaisesRegex(ValueError,'duplicate queue'):diagnose(a,b)
