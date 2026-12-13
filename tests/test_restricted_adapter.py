"""Actual API-shape boundary tests for the restricted-view adapter."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from restricted_view_adapter import RestrictedViewAdapter, RESOURCE_FIELDS
from player_observation import RADAR_MASKED_CANDIDATE
from build_player_observations import build


def unit(uid=7,team=1,radar=False,masked=False):
    result={'id':uid,'teamID':team,'los':{'radar':True},'position':[10,0,20],
      'positionAvailable':True,'healthAvailable':not radar and not masked,'teamAvailable':True}
    if not radar:
        result['los'].update(los=True,typed=True)
        result.update(defID=303,capture=0,buildProgress=1)
        if not masked:result.update(health=100,maxHealth=100,paralyze=0)
        if team==0:result['queue']={}
    return result


def row(frame=0,units=None):
    own={resource:{key:0 for key in RESOURCE_FIELDS} for resource in ('metal','energy')}
    return {'kind':'restricted_probe','phase':'GameFrame','frame':frame,'viewTeam':0,
      'readTeam':0,'readAllyTeam':10,'fullView':False,'spectating':True,
      'resourcesByTeam':{'0':own,'1':{'secret':999}},'units':units or []}


def adapter(ttl=None):return RestrictedViewAdapter('match',0,10,[0],ttl)


class RestrictedAdapterTests(unittest.TestCase):
    def test_hidden_health_payload_cannot_cross_property_mask(self):
        a=row(units=[unit(masked=True)]);b=deepcopy(a)
        for key in ('health','maxHealth','paralyze'):b['units'][0][key]={'privileged':'invalid hidden payload'}
        b['audit']={'dead':True,'future':999};b['resourcesByTeam']['1']={'secret':'changed'}
        first=adapter().step(a);second=adapter().step(b)
        self.assertEqual(first,second)
        for key in ('health','maxHealth','paralyze'):
            self.assertEqual(first['contacts'][0]['features'][key],{'status':'hidden'})

    def test_radar_preserves_noisy_position_with_unknown_error_bound(self):
        u=unit(radar=True);u.update(defID=999,health=999,maxHealth=999,capture=999,queue={'secret':True})
        out=adapter().step(row(units=[u]))['contacts'][0]
        self.assertEqual(out['features']['position']['value'],[10,0,20])
        self.assertEqual(out['features']['position_uncertainty'],{'status':'unavailable'})
        for key in ('defID','health','teamID','queue'):self.assertEqual(out['features'][key],{'status':'hidden'})
        self.assertNotIn('id',out)

    def test_own_queue_normalization_and_whitelist(self):
        own=unit(team=0);out=adapter().step(row(units=[own]))
        self.assertEqual(out['contacts'][0]['features']['queue']['value'],[])
        own['queue']=[{'id':-405,'params':[1,2,3,0],'options':{'shift':True,'coded':32,'secret':999},'audit':999}]
        command=adapter().step(row(units=[own]))['contacts'][0]['features']['queue']['value'][0]
        self.assertEqual(command,{'id':-405,'params':[1,2,3,0],'options':{'shift':True,'coded':32}})

    def test_only_own_resources_and_known_fields_are_copied(self):
        source=row();source['resourcesByTeam']['0']['metal']['secret']=999
        out=adapter().step(source)
        self.assertNotIn('secret',json.dumps(out))
        self.assertEqual(set(out['resources']['value']),{'metal','energy'})

    def test_absence_and_id_reuse_do_not_infer_same_live_unit(self):
        engine=adapter();first=engine.step(row(0,[unit()]))['contacts'][0]['contact_id']
        hidden=engine.step(dict(row(1),audit={'dead':True}))
        self.assertEqual(hidden['memory'][0]['contact_id'],first)
        self.assertEqual(hidden['memory'][0]['age_frames'],1)
        again=engine.step(row(2,[unit()]))
        self.assertNotEqual(again['contacts'][0]['contact_id'],first)
        self.assertEqual(again['memory'][0]['contact_id'],first)

    def test_observed_capture_clears_prior_enemy_memory(self):
        engine=adapter();engine.step(row(0,[unit()]))
        engine.step(row(1,[unit(team=0)]))
        self.assertEqual(engine.step(row(2))['memory'],[])

    def test_continuous_typed_tracking_preserves_token(self):
        engine=adapter();first=engine.step(row(0,[unit()]))['contacts'][0]['contact_id']
        radar=unit(radar=True);radar['los']['typed']=True
        seen=engine.step(row(1,[radar]))
        self.assertEqual(seen['contacts'][0]['contact_id'],first)
        self.assertEqual(seen['memory'][0]['age_frames'],1)

    def test_lost_identity_does_not_link_los_target_to_untyped_blip(self):
        engine=adapter();first=engine.step(row(0,[unit()]))['contacts'][0]['contact_id']
        out=engine.step(row(1,[unit(radar=True)]))
        self.assertNotEqual(out['contacts'][0]['contact_id'],first)

    def test_conservative_radar_masks_relation_and_typed_continuity(self):
        original = RestrictedViewAdapter('match', 0, 10, [0], schema_version=RADAR_MASKED_CANDIDATE)
        mutated = RestrictedViewAdapter('match', 0, 10, [0], schema_version=RADAR_MASKED_CANDIDATE)
        visible = original.step(row(0, [unit()]))
        mutated.step(row(0, [unit()]))
        radar = unit(radar=True)
        hidden_payload = deepcopy(radar)
        hidden_payload.update(teamID={'invalid': 'privileged'}, defID=999, health=488)
        hidden_payload['los']['typed'] = True
        caught = original.step(row(1, [radar]))
        self.assertEqual(mutated.step(row(1, [hidden_payload])), caught)
        self.assertEqual(caught['contacts'][0]['relation'], 'unknown')
        self.assertNotEqual(caught['contacts'][0]['contact_id'], visible['contacts'][0]['contact_id'])
        self.assertEqual(caught['memory'][0]['contact_id'], visible['contacts'][0]['contact_id'])
        reacquired = original.step(row(2, [unit()]))
        self.assertNotEqual(reacquired['contacts'][0]['contact_id'], caught['contacts'][0]['contact_id'])

    def test_rejected_frame_does_not_advance_identity_or_memory(self):
        engine=adapter();bad=unit();bad['position']=[float('nan'),0,1]
        with self.assertRaises(ValueError):engine.step(row(0,[bad]))
        good=engine.step(row(0,[unit()]))
        self.assertEqual(good['contacts'][0]['contact_id'],'contact-000001')

    def test_fullview_and_wrong_team_fail_closed(self):
        for key,value in [('fullView',True),('readTeam',1),('readAllyTeam',11),('kind','state')]:
            source=row();source[key]=value
            with self.assertRaises(ValueError):adapter().step(source)

    def test_explicit_alliance_is_used_and_nonown_queue_stays_suppressed(self):
        engine=RestrictedViewAdapter('match',0,10,[0,2]);other=unit(team=2);other['queue']={'secret':True}
        out=engine.step(row(units=[other]))['contacts'][0]
        self.assertEqual(out['relation'],'allied')
        self.assertEqual(out['features']['queue'],{'status':'not_applicable'})

    def test_optional_ttl_is_aging_not_death(self):
        engine=adapter(ttl=1);engine.step(row(0,[unit()]))
        self.assertEqual(len(engine.step(row(1))['memory']),1)
        out=engine.step(row(2));self.assertEqual(out['memory'],[])
        self.assertEqual(out['observed_destroyed_contacts'],[])

    def test_unsupported_alive_and_missing_own_queue_are_not_zero(self):
        own=unit(team=0);own.pop('queue')
        fields=adapter().step(row(units=[own]))['contacts'][0]['features']
        self.assertEqual(fields['alive'],{'status':'unsupported'})
        self.assertEqual(fields['queue'],{'status':'extraction_failed'})

    def test_builder_writes_new_derivative_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp);probe=folder/'probe.jsonl';out=folder/'out.jsonl';summary=folder/'summary.json'
            records=[{'kind':'probe_meta','viewTeam':0,'expectedAllyTeam':10,'maxFrame':0,'engine':'2026.07.04','gameVersion':'test-31368-8379d65'},row(0,[unit(masked=True)]),{'kind':'probe_completion','complete':True,'firstFrame':0,'lastFrame':0,'sampledFrames':1}]
            payload=''.join(json.dumps(r)+'\n' for r in records);probe.write_text(payload)
            result=build(probe,out,summary,'match',[0]);self.assertEqual(result['counts']['health.hidden'],1)
            self.assertEqual(probe.read_text(),payload)
            before=out.read_bytes()
            with self.assertRaises(ValueError):build(probe,out,summary,'match',[0])
            self.assertEqual(out.read_bytes(),before)

class ControlledFixtureTests(unittest.TestCase):
    def test_controller_schedule_and_disabled_gadget_guard(self):
        import shutil
        import subprocess
        lua=shutil.which('lua')
        if not lua:self.skipTest('Lua required for controller harness')
        root=Path(__file__).resolve().parents[1]
        run=subprocess.run([lua,str(root/'tests/lua/controlled_scenario_harness.lua'),str(root)],capture_output=True,text=True,check=True)
        self.assertIn('guards passed',run.stdout)

    def test_overlay_contains_only_reviewed_code_and_stays_opt_in(self):
        import zipfile
        from package_controlled_visibility import package
        with tempfile.TemporaryDirectory() as temp:
            out=Path(temp)/'fixture.sdz';manifest=package(out)
            self.assertFalse(manifest['controlled_scenarios_passed'])
            with zipfile.ZipFile(out) as archive:
                self.assertNotIn('modoptions.lua',archive.namelist())
                self.assertIn('absent means disabled',manifest['opt_in'])
                self.assertIn('Beyond All Reason test-31368-8379d65',archive.read('modinfo.lua').decode())
                self.assertFalse(any(name.endswith(('.sdfz','.sd7','.sdp')) for name in archive.namelist()))
            with self.assertRaises(ValueError):package(out)

class DerivativeAuditTests(unittest.TestCase):
    def test_independent_validator_detects_restored_hidden_max_health(self):
        from validate_player_observations import check
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp);probe=folder/'probe.jsonl';out=folder/'out.jsonl'
            records=[{'kind':'probe_meta','viewTeam':0,'expectedAllyTeam':10,'maxFrame':0,'engine':'2026.07.04','gameVersion':'test-31368-8379d65'},row(0,[unit(masked=True)]),{'kind':'probe_completion','complete':True,'firstFrame':0,'lastFrame':0,'sampledFrames':1}]
            probe.write_text(''.join(json.dumps(r)+'\n' for r in records))
            build(probe,out,folder/'summary.json','match',[0])
            self.assertTrue(check(probe,out)['valid'])
            payload=json.loads(out.read_text())
            payload['contacts'][0]['features']['maxHealth']={'status':'observed','value':3700,'observed_frame':0}
            out.write_text(json.dumps(payload)+'\n')
            with self.assertRaisesRegex(ValueError,'mask incomplete'):check(probe,out)

    def test_independent_validator_detects_replaced_radar_position(self):
        from validate_player_observations import check
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp);probe=folder/'probe.jsonl';out=folder/'out.jsonl'
            records=[{'kind':'probe_meta','viewTeam':0,'expectedAllyTeam':10,'maxFrame':0,'engine':'2026.07.04','gameVersion':'test-31368-8379d65'},row(0,[unit(radar=True)]),{'kind':'probe_completion','complete':True,'firstFrame':0,'lastFrame':0,'sampledFrames':1}]
            probe.write_text(''.join(json.dumps(r)+'\n' for r in records));build(probe,out,folder/'summary.json','match',[0])
            self.assertTrue(check(probe,out)['valid'])
            payload=json.loads(out.read_text());payload['contacts'][0]['features']['position']['value']=[999,0,999]
            out.write_text(json.dumps(payload)+'\n')
            with self.assertRaisesRegex(ValueError,'radar position'):check(probe,out)
