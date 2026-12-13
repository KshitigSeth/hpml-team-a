"""Launch construction and controlled-evidence checks, without claiming an engine run."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from unittest import mock
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import prepare_controlled_visibility as PREPARE
from controlled_visibility_spec import CHECKPOINTS,END_FRAME
from validate_controlled_visibility import evaluate,MARKER


class RenderedFixtureTests(unittest.TestCase):
    def test_rendered_review_is_explicit_and_active_player_only(self):
        player = PREPARE.startscript(perspective='active_player')
        rendered = PREPARE.startscript(perspective='active_player', ui_review=True)
        self.assertNotIn('data03uireview', player)
        self.assertEqual(rendered.replace(' data03uireview=1;', ''), player)
        with self.assertRaisesRegex(ValueError, 'active-player'):
            PREPARE.startscript(ui_review=True)


def write_evidence(folder,missing_phase=None,radar_broken=False,health_exposed=False,perspective="restricted_spectator"):
    probe=folder/'probe.jsonl';log=folder/'infolog.txt'
    rows=[{'kind':'probe_meta','perspectiveMode':perspective,'viewTeam':0,'expectedAllyTeam':0,'maxFrame':END_FRAME,'engine':'2026.07.04','gameVersion':'0.2'}]
    resources={name:{key:0 for key in ('current','storage','pull','income','expense','share','sent','received','excess')} for name in ('metal','energy')}
    for frame in range(END_FRAME+1):
        los=(90<=frame<210 or 450<=frame<570 or 810<=frame<900 or frame>=990)
        radar=210<=frame<330
        units=[]
        if los or radar:
            unit={'id':7 if frame<810 else 8,'teamID':1,'position':[100,0,0] if los else [710,0,10],'positionAvailable':True,'healthAvailable':False,'teamAvailable':True,'los':{'los':los,'radar':True,'typed':True}}
            if los:unit.update(defID=303,capture=0,buildProgress=1)
            if radar_broken and radar:unit['los']['los']=True;unit.update(defID=303,capture=0,buildProgress=1)
            if health_exposed and los:unit.update(health=3700,maxHealth=3700,paralyze=0,healthAvailable=True)
            units=[unit]
        rows.append({'kind':'player_probe' if perspective=='active_player' else 'restricted_probe','frame':frame,'phase':'GameFrame','viewTeam':0,'readTeam':0,'readAllyTeam':0,'spectating':perspective=='restricted_spectator','fullView':False,'resourcesByTeam':{'0':resources},'units':units})
    rows.append({'kind':'probe_completion','complete':True,'firstFrame':0,'lastFrame':END_FRAME,'sampledFrames':END_FRAME+1})
    probe.write_text(''.join(json.dumps(row)+'\n' for row in rows))
    records=[{'kind':'scenario_meta','artificial':True,'trainingData':False,'engine':'2026.07.04','gameVersion':'0.2','map':'Great Divide V1'}]
    for phase,frame,expected in CHECKPOINTS:
        if phase==missing_phase:continue
        los=expected in ('los','los_masked','new_los','shared_los')
        radar=expected=='radar'
        record={'kind':'scenario_audit','auditOnly':True,'frame':frame,'phase':phase,'expected':expected,'enemyID':7 if frame<690 else 8 if frame>=810 else None,'destroyedEnemyID':7 if frame>=690 else None,'health':3700 if frame<150 else 1234,'position':[100,0,0] if los or phase=='allied_vision_control' else [700,0,0] if radar else [1800,0,0],'los':{'los':los,'radar':los or radar}}
        record.update(observerPosition=[1800,0,0] if frame>=900 else [0,0,0],alliedObserverPosition=[150,0,0] if frame>=990 else [2600,0,0])
        records.append(record)
    log.write_text(''.join('[engine] '+MARKER+json.dumps(row)+'\n' for row in records))
    return probe,log


class ControlledEvidenceTests(unittest.TestCase):
    def test_all_controlled_checkpoints_can_pass_with_explicit_synthetic_evidence(self):
        with tempfile.TemporaryDirectory() as temp:
            result=evaluate(*write_evidence(Path(temp)))
            self.assertTrue(result['controlled_scenarios_passed'])
            self.assertFalse(result['schema_v1_approved'])
            self.assertEqual(len(result['checkpoints']),len(CHECKPOINTS))
            self.assertTrue(all(row['passed'] for row in result['checkpoints']))

    def test_missing_checkpoint_never_passes(self):
        with tempfile.TemporaryDirectory() as temp:
            result=evaluate(*write_evidence(Path(temp),missing_phase='radar_exit'))
            self.assertFalse(result['controlled_scenarios_passed'])
            self.assertFalse(next(row for row in result['checkpoints'] if row['phase']=='radar_exit')['passed'])

    def test_terrain_or_sensor_mismatch_is_a_failure_not_an_expected_value_rewrite(self):
        with tempfile.TemporaryDirectory() as temp:
            result=evaluate(*write_evidence(Path(temp),radar_broken=True))
            self.assertFalse(result['controlled_scenarios_passed'])
            self.assertTrue(next(row for row in result['checkpoints'] if row['phase']=='los_to_radar')['failures'])

    def test_unmasked_health_fails_even_when_capture_completed(self):
        with tempfile.TemporaryDirectory() as temp:
            result=evaluate(*write_evidence(Path(temp),health_exposed=True))
            self.assertFalse(result['controlled_scenarios_passed'])
            self.assertFalse(next(row for row in result['checkpoints'] if row['phase']=='hidden_health_intervention')['passed'])

    def test_absent_gadget_never_passes(self):
        with tempfile.TemporaryDirectory() as temp:
            probe,log=write_evidence(Path(temp));log.write_text('No scenario gadget loaded\n')
            with self.assertRaisesRegex(ValueError,'did not produce evidence'):evaluate(probe,log)


class ControlledPreparationTests(unittest.TestCase):
    def test_startscript_is_local_seeded_three_passive_teams(self):
        script=PREPARE.startscript()
        self.assertIn('HostIP=127.0.0.1;',script)
        self.assertIn('FixedRNGSeed=1701;',script)
        self.assertEqual(script.count('ShortName=NullAI;'),3)
        self.assertIn('[TEAM2] {TeamLeader=0; AllyTeam=0;',script)
        self.assertIn('[TEAM1] {TeamLeader=0; AllyTeam=1;',script)
        self.assertNotIn('DemoFile',script)
        for bad in ('evil;DemoFile=replay.sdfz','../game.sdz'):
            with self.assertRaises(ValueError):PREPARE.startscript(archive=bad)

    def test_prepare_pins_inputs_and_refuses_existing_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);engine=root/'engine';assets=root/'assets';repo=root/'repo';out=root/'run'
            for path in (engine/'base',engine/'fonts',assets/'maps',assets/'pool',assets/'packages',repo/'evidence'):path.mkdir(parents=True)
            for relative in ('spring-headless',PREPARE.NULL_AI,PREPARE.NULL_INTERFACE):
                path=engine/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'fixture component')
            files={'great_divide_v1.sd7':assets/'maps/great_divide_v1.sd7','game_package.sdp':assets/'packages/94e5ffea31d0f07f69e196472aeba83a.sdp'}
            pins={}
            for key,path in files.items():path.write_bytes(key.encode());pins[key]={'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
            (repo/'evidence/provenance.json').write_text(json.dumps({'files':pins}))
            for directory in ('scripts','lua'):(repo/directory).symlink_to(ROOT/directory,target_is_directory=True)
            with mock.patch.object(PREPARE,'ROOT',repo):
                manifest=PREPARE.prepare(engine,assets,out)
                self.assertFalse(manifest['schema_v1_approved'])
                self.assertTrue((out/'data/AI').is_symlink())
                self.assertTrue((out/'startscript.txt').exists())
                self.assertTrue((out/'data/games'/PREPARE.ARCHIVE_NAME).exists())
                with self.assertRaises(ValueError):PREPARE.prepare(engine,assets,out)
                files['great_divide_v1.sd7'].write_bytes(b'corrupt map')
                with self.assertRaisesRegex(ValueError,'pin mismatch'):PREPARE.prepare(engine,assets,root/'bad-run')
                self.assertFalse((root/'bad-run').exists())

class PerspectiveTests(unittest.TestCase):
    def paired_fixture(self,folder):
        for name,mode in [('spectator','restricted_spectator'),('player','active_player')]:
            run=folder/name;(run/'data').mkdir(parents=True)
            probe,log=write_evidence(run/'data',perspective=mode)
            probe.rename(run/'data/data03_restricted_view.jsonl')
            manifest={'perspective_mode':mode,'seed':1701,'input_sha256':{'map':'fixture'},'engine_component_sha256':{'engine':'fixture'},'overlay_files':{'gadget':'fixture'},'end_frame':END_FRAME}
            (run/'manifest.json').write_text(json.dumps(manifest))
        return folder/'spectator',folder/'player'

    def test_active_player_requires_correct_explicit_mode(self):
        with tempfile.TemporaryDirectory() as temp:
            probe,log=write_evidence(Path(temp),perspective='active_player')
            self.assertTrue(evaluate(probe,log,'active_player')['controlled_scenarios_passed'])
            with self.assertRaisesRegex(ValueError,'perspective mode'):evaluate(probe,log)

    def test_active_startscript_has_player_and_two_passive_opponents(self):
        text=PREPARE.startscript(perspective='active_player')
        self.assertIn('Spectator=0;',text)
        self.assertEqual(text.count('ShortName=NullAI;'),2)
        self.assertIn('[AI0] {Name=DATA03Passive1;',text)
        self.assertIn('[AI1] {Name=DATA03Passive2;',text)
        self.assertNotIn('[AI2]',text)

    def test_matched_api_views_pass_only_for_this_fixture(self):
        from compare_controlled_perspectives import compare
        with tempfile.TemporaryDirectory() as temp:
            result=compare(*self.paired_fixture(Path(temp)))
            self.assertTrue(result['viewer_api_equivalence_passed'])
            self.assertFalse(result['schema_v1_approved'])
            self.assertTrue(result['human_review_required'])

    def test_changed_world_is_inconclusive_not_visibility_failure(self):
        from compare_controlled_perspectives import compare
        with tempfile.TemporaryDirectory() as temp:
            spectator,player=self.paired_fixture(Path(temp));log=player/'data/infolog.txt'
            lines=[]
            for line in log.read_text().splitlines():
                prefix,payload=line.split(MARKER,1);record=json.loads(payload)
                if record.get('frame')==180:record['health']=1233
                lines.append(prefix+MARKER+json.dumps(record))
            log.write_text('\n'.join(lines)+'\n')
            result=compare(spectator,player)
            self.assertFalse(result['viewer_api_equivalence_passed'])
            self.assertEqual(result['interpretation'],'inconclusive_worlds_differ')

    def test_observable_value_difference_is_reported(self):
        from compare_controlled_perspectives import compare
        with tempfile.TemporaryDirectory() as temp:
            spectator,player=self.paired_fixture(Path(temp));path=player/'data/data03_restricted_view.jsonl'
            records=[json.loads(line) for line in path.read_text().splitlines()]
            record=next(r for r in records if r.get('frame')==120 and r['kind']=='player_probe')
            record['resourcesByTeam']['0']['metal']['current']=1
            path.write_text(''.join(json.dumps(r)+'\n' for r in records))
            result=compare(spectator,player)
            self.assertEqual(result['view_differences'],1)
            self.assertEqual(result['interpretation'],'API_views_differ')

    def test_queue_difference_is_preserved_and_never_approves_equivalence(self):
        from compare_controlled_perspectives import compare
        with tempfile.TemporaryDirectory() as temp:
            spectator,player=self.paired_fixture(Path(temp));path=player/'data/data03_restricted_view.jsonl'
            records=[json.loads(line) for line in path.read_text().splitlines()]
            row=next(r for r in records if r.get('frame')==120 and r['kind']=='player_probe')
            row['units'][0]['queue']=[{'id':0,'params':{}}]
            path.write_text(''.join(json.dumps(r)+'\n' for r in records))
            result=compare(spectator,player)
            self.assertFalse(result['viewer_api_equivalence_passed'])
            self.assertEqual(result['queue_only_difference_frames'],[120])
            self.assertEqual(result['other_view_difference_frames'],0)
            self.assertEqual(result['interpretation'],'inconclusive_queue_state_not_audited')

    def test_generated_probes_compile_and_active_player_never_gets_spectator_commands(self):
        import shutil
        import subprocess
        import zipfile
        from package_controlled_visibility import package
        from validate_visibility_probe import validate
        lua=shutil.which('lua');luac=shutil.which('luac')
        if not lua or not luac:self.skipTest('Lua tools required')
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp);archive=folder/'fixture.sdz';package(archive)
            with zipfile.ZipFile(archive) as source:code=source.read('LuaUI/Widgets/data03_controlled_probe_widget.lua')
            widget=folder/'probe.lua';widget.write_bytes(code)
            subprocess.run([luac,'-p',str(widget)],check=True,capture_output=True)
            for mode,expected in [('controlled_player','active_player'),('controlled_spectator','restricted_spectator')]:
                run=folder/mode;run.mkdir()
                subprocess.run([lua,str(ROOT/'tests/lua/probe_harness.lua'),str(ROOT),mode,str(widget)],cwd=run,capture_output=True,text=True,check=True)
                self.assertEqual(validate(run/'data03_restricted_view.jsonl',expected)['frame_rows'],3)

    def test_overlay_bytes_are_reproducible(self):
        from package_controlled_visibility import package
        with tempfile.TemporaryDirectory() as temp:
            a=Path(temp)/'a.sdz';b=Path(temp)/'b.sdz';package(a);package(b)
            self.assertEqual(hashlib.sha256(a.read_bytes()).hexdigest(),hashlib.sha256(b.read_bytes()).hexdigest())


class ArtifactTests(unittest.TestCase):
    def test_failure_bundle_keeps_logs_overlay_and_skips_linked_assets(self):
        import tarfile
        from controlled_artifacts import finalize_run,bundle_suite
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);run=root/'spectator';(run/'data/games').mkdir(parents=True)
            (run/'validation.json').write_text('{"controlled_scenarios_passed":false}')
            (run/'engine.stderr.log').write_text('fixture launch failed')
            (run/'data/games/bar-data03-controlled-0.2.sdz').write_bytes(b'fixture')
            private=root/'shared-assets';private.mkdir();(private/'secret').write_text('must not bundle')
            (run/'data/pool').symlink_to(private,target_is_directory=True)
            files=finalize_run(run)
            self.assertIn('engine.stderr.log',files)
            self.assertIn('data/games/bar-data03-controlled-0.2.sdz',files)
            (root/'suite-validation.json').write_text('{"viewer_api_equivalence_passed":false}')
            bundle_suite(root)
            with tarfile.open(root/'controlled-suite-results.tar.gz') as archive:
                names=archive.getnames()
            self.assertIn('spectator/engine.stderr.log',names)
            self.assertFalse(any('secret' in name or '/pool' in name for name in names))
