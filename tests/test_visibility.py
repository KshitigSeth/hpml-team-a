"""Player knowledge, memory and causality contracts; engine evidence is separate."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location('player_observation',ROOT/'scripts/player_observation.py')
VIEW=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(VIEW)
sys.modules['player_observation']=VIEW
SPEC=importlib.util.spec_from_file_location('audit_visibility',ROOT/'scripts/audit_visibility.py')
AUDIT=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(AUDIT)


def sample(frame=0,contacts=None,**kwargs):
    return dict(match_id='match-a',view_team=0,frame=frame,contacts=contacts or [],**kwargs)


def contact(frame=0,visibility='los',health=100):
    return {'contact_id':'opaque-a','relation':'enemy','visibility':visibility,
            'features':{'position':{'status':'observed','value':[1,0,2],'observed_frame':frame},
                        'health':{'status':'observed','value':health,'observed_frame':frame}}}


class VisibilityTests(unittest.TestCase):
    def test_fixture_expected_observations_and_audit_interventions(self):
        fixture=json.loads((ROOT/'examples/data-03/visibility_scenarios.json').read_text())
        results=AUDIT.contract_checks(fixture)
        self.assertEqual(len(results),11)

    def test_hidden_death_cannot_erase_memory(self):
        a=VIEW.PlayerObservationBuilder();b=VIEW.PlayerObservationBuilder()
        a.step(sample(contacts=[contact()]));b.step(sample(contacts=[contact()]))
        self.assertEqual(a.step(sample(30,audit={'dead':True})),b.step(sample(30,audit={'dead':False})))
        self.assertEqual(a.step(sample(60))['memory'][0]['age_frames'],60)

    def test_observed_death_can_erase_memory(self):
        builder=VIEW.PlayerObservationBuilder();builder.step(sample(contacts=[contact()]))
        self.assertEqual(builder.step(sample(1,observed_destroyed_contacts=['opaque-a']))['memory'],[])

    def test_failed_or_hidden_fields_do_not_carry_their_payload(self):
        for status in VIEW.STATUSES:
            if status=='observed': continue
            self.assertEqual(VIEW.feature({'status':status,'value':{'health':999}},0),{'status':status})

    def test_future_features_rejected_without_advancing_builder(self):
        builder=VIEW.PlayerObservationBuilder();bad=contact();bad['features']['health']['observed_frame']=1
        with self.assertRaisesRegex(ValueError,'future'): builder.step(sample(contacts=[bad]))
        self.assertEqual(builder.step(sample())['frame'],0)

    def test_nonfinite_observed_values_rejected(self):
        with self.assertRaisesRegex(ValueError,'nonfinite'):
            VIEW.feature({'status':'observed','observed_frame':0,'value':[float('nan')]},0)

    def test_radar_rejects_spectator_position_or_missing_uncertainty(self):
        for source in ('spectator', 'player_engine'):
            c=contact(visibility='radar');c['position_source']=source
            with self.assertRaises(ValueError): VIEW.PlayerObservationBuilder().step(sample(contacts=[c]))

    def test_radar_true_position_and_health_cannot_override_player_error(self):
        c=contact(visibility='radar');c['position_source']='player_engine'
        c['features']['position_uncertainty']={'status':'observed','value':{'radius':5},'observed_frame':0}
        a=VIEW.PlayerObservationBuilder().step(sample(contacts=[c],audit={'position':[0,0,0]}))
        c['features']['health']['value']=9999
        b=VIEW.PlayerObservationBuilder().step(sample(contacts=[c],audit={'position':[900,0,900]}))
        self.assertEqual(a,b)
        self.assertEqual(a['contacts'][0]['features']['position']['value'],[1,0,2])

    def test_perspective_and_episode_changes_require_reset(self):
        for field,value in [('match_id','match-b'),('view_team',1)]:
            builder=VIEW.PlayerObservationBuilder();builder.step(sample(contacts=[contact()]))
            changed=sample(1);changed[field]=value
            with self.assertRaisesRegex(ValueError,'reset'):builder.step(changed)
            builder.reset();self.assertEqual(builder.step(changed)['memory'],[])

    def test_reordered_and_duplicate_frames_rejected(self):
        builder=VIEW.PlayerObservationBuilder();builder.step(sample(3))
        for frame in (3,2):
            with self.assertRaisesRegex(ValueError,'increase'): builder.step(sample(frame))

    def test_duplicate_contact_ids_rejected(self):
        with self.assertRaisesRegex(ValueError,'duplicate'):
            VIEW.PlayerObservationBuilder().step(sample(contacts=[contact(),contact()]))

    def test_memory_does_not_alias_input_or_returned_output(self):
        c=contact();builder=VIEW.PlayerObservationBuilder();out=builder.step(sample(contacts=[c]))
        c['features']['position']['value'][0]=999
        out['contacts'][0]['features']['position']['value'][0]=888
        memory=builder.step(sample(1))['memory'][0]
        self.assertEqual(memory['features']['position']['value'],[1,0,2])

    def test_rejected_frame_cannot_change_preexisting_memory(self):
        builder = VIEW.PlayerObservationBuilder()
        builder.step(sample(contacts=[contact()]))
        valid, duplicate = contact(frame=1, health=999), contact(frame=1)
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            builder.step(sample(1, contacts=[valid, duplicate]))
        result = builder.step(sample(2))['memory'][0]
        self.assertEqual(result['last_seen_frame'], 0)
        self.assertEqual(result['features']['health']['value'], 100)

    def test_future_suffix_and_same_frame_never_enter_history(self):
        builder=VIEW.PlayerObservationBuilder()
        first=builder.step(sample(0,contacts=[contact()]))
        future={'match_id':'match-b','view_team':1,'frame':3,'future_secret':9999}
        same={'match_id':'match-a','view_team':0,'frame':1}
        self.assertEqual(VIEW.history_window([first,same,future],1,8),[first])

    def test_history_cannot_cross_perspective_or_match(self):
        first={'match_id':'a','view_team':0,'frame':0}
        for second in ({'match_id':'b','view_team':0,'frame':1},{'match_id':'a','view_team':1,'frame':1}):
            with self.assertRaisesRegex(ValueError,'boundary'):VIEW.history_window([first,second],2,8)

    def test_history_is_copy_and_requires_order(self):
        first={'match_id':'a','view_team':0,'frame':0,'values':[1]}
        history=VIEW.history_window([first],1,1);history[0]['values'][0]=999
        self.assertEqual(first['values'],[1])
        with self.assertRaisesRegex(ValueError,'ordered'): VIEW.history_window([dict(first,frame=1),first],2,8)

    def test_actual_lua_helper_and_known_limitations(self):
        lua=shutil.which('lua')
        if not lua:self.skipTest('Lua missing; run audit_visibility.py with Lua before claiming audit completion')
        run=subprocess.run([lua,'tests/lua/visibility_harness.lua'],cwd=ROOT,text=True,capture_output=True,check=True)
        records=[json.loads(line) for line in run.stdout.splitlines()]
        by_name={r['scenario']:r for r in records}
        self.assertEqual(by_name['enemy_radar_only']['requirement_status'],'unsupported_current_exporter')
        self.assertEqual(by_name['enemy_health_noninterference_probe']['requirement_status'],'conditional_boundary_failure')
        self.assertEqual(by_name['own_queue']['assertion'],'passed')

class LiveProbeHarnessTests(unittest.TestCase):
    def test_probe_nil_values_and_guard_failures(self):
        import tempfile
        spec=importlib.util.spec_from_file_location('validate_probe',ROOT/'scripts/validate_visibility_probe.py')
        validator=importlib.util.module_from_spec(spec);spec.loader.exec_module(validator)
        lua=shutil.which('lua')
        if not lua:self.skipTest('Lua needed for probe harness')
        for mode in ('valid','fullview','gap','team_reset','team_stuck'):
            with self.subTest(mode=mode),tempfile.TemporaryDirectory() as temp:
                subprocess.run([lua,str(ROOT/'tests/lua/probe_harness.lua'),str(ROOT),mode],cwd=temp,capture_output=True,text=True,check=True)
                path=Path(temp)/'data03_restricted_view.jsonl'
                if mode in ('valid','team_reset'):
                    result=validator.validate(path)
                    self.assertEqual(result['frame_rows'],3)
                    self.assertEqual(result['diagnostics']['health_api_nil'],3)
                    self.assertEqual(result['view_team'],1 if mode=='team_reset' else 0)
                else:
                    with self.assertRaises(ValueError):validator.validate(path)

    def test_probe_preparation_is_isolated_and_refuses_existing_output(self):
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp);engine=base/'engine';assets=base/'assets';out=base/'probe'
            for folder in [engine/'base',engine/'fonts',assets/'maps',assets/'pool',assets/'packages']:folder.mkdir(parents=True)
            (engine/'spring-headless').write_text('mock engine; not executed')
            command=[sys.executable,str(ROOT/'scripts/prepare_visibility_probe.py'),'--engine',str(engine),'--assets',str(assets),'--out',str(out)]
            subprocess.run(command,cwd=ROOT,capture_output=True,text=True,check=True)
            self.assertFalse((out/'LuaUI/Widgets/bar_state_command_proof_widget.lua').exists())
            self.assertTrue((out/'LuaUI/Widgets/data03_visibility_probe_widget.lua').exists())
            self.assertTrue((out/'pool').is_symlink())
            before=(out/'probe_manifest.json').read_bytes()
            again=subprocess.run(command,cwd=ROOT,capture_output=True,text=True)
            self.assertNotEqual(again.returncode,0)
            self.assertEqual(before,(out/'probe_manifest.json').read_bytes())

class ViewComparisonTests(unittest.TestCase):
    def test_missing_enemy_health_is_not_reported_equal_to_spectator(self):
        spec=importlib.util.spec_from_file_location('compare_views',ROOT/'scripts/compare_visibility_views.py')
        module=importlib.util.module_from_spec(spec)
        validator_spec=importlib.util.spec_from_file_location('validate_visibility_probe',ROOT/'scripts/validate_visibility_probe.py')
        validator=importlib.util.module_from_spec(validator_spec);validator_spec.loader.exec_module(validator)
        previous=sys.modules.get('validate_visibility_probe')
        sys.modules['validate_visibility_probe']=validator
        try:
            spec.loader.exec_module(module)
            self.assertEqual(module.field_difference(3700,None),'spectator_only')
            self.assertEqual(module.field_difference(0,None),'spectator_only')
            self.assertEqual(module.field_difference(None,None),'both_absent')
            self.assertEqual(module.field_difference([1,0,2],[1,0,2]),'equal')
        finally:
            if previous is None: sys.modules.pop('validate_visibility_probe',None)
            else: sys.modules['validate_visibility_probe']=previous

class RadarAuditTests(unittest.TestCase):
    def run_audit(self, owner_frame=0):
        import tempfile
        validator_spec=importlib.util.spec_from_file_location('validate_visibility_probe',ROOT/'scripts/validate_visibility_probe.py')
        validator=importlib.util.module_from_spec(validator_spec);validator_spec.loader.exec_module(validator)
        previous=sys.modules.get('validate_visibility_probe');sys.modules['validate_visibility_probe']=validator
        try:
            spec=importlib.util.spec_from_file_location('radar_audit',ROOT/'scripts/audit_radar_contacts.py')
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            with tempfile.TemporaryDirectory() as temp:
                root=Path(temp);probe=root/'probe.jsonl';truth=root/'truth.jsonl'
                rows=[{'kind':'probe_meta','viewTeam':1,'expectedAllyTeam':1,'maxFrame':0},
                      {'kind':'restricted_probe','frame':0,'viewTeam':1,'readTeam':1,'readAllyTeam':1,'spectating':True,'fullView':False,'units':[{'id':7,'position':[3,0,4],'los':{'radar':True},'healthAvailable':False,'positionAvailable':True}]},
                      {'kind':'probe_completion','complete':True,'firstFrame':0,'lastFrame':0,'sampledFrames':1}]
                probe.write_text(''.join(json.dumps(row)+'\n' for row in rows))
                truth.write_text(json.dumps({'kind':'state','viewTeam':0,'frame':owner_frame,'state':{'units':[{'id':7,'health':999,'position':[0,0,0]}]}})+'\n')
                return module.audit(probe,truth,0)
        finally:
            if previous is None:sys.modules.pop('validate_visibility_probe',None)
            else:sys.modules['validate_visibility_probe']=previous

    def test_offsets_are_privileged_diagnostics_and_hidden_health_stays_absent(self):
        result=self.run_audit()
        self.assertEqual(result['horizontal_position_offset_world_units']['max'],5)
        self.assertEqual(result['radar_counts']['health_absent'],1)
        self.assertNotIn('health',result['examples'][0])
        self.assertTrue(result['examples'][0]['audit_only'])

    def test_owner_truth_must_match_exact_frame(self):
        with self.assertRaisesRegex(ValueError,'lack matching owner'):self.run_audit(owner_frame=1)
