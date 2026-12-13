#!/usr/bin/env python3
"""Evaluate controlled visibility evidence. Missing or failed checks never pass.

Scenario logs are privileged audit evidence. They select assertions only; they
are NEVER supplied to the player-observation adapter as features or death events.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
from controlled_visibility_spec import CHECKPOINTS, END_FRAME
from package_controlled_visibility import FIXTURE_VERSION
from player_observation import LEGACY_CANDIDATE, RADAR_MASKED_CANDIDATE, SCHEMA_CANDIDATES
from restricted_view_adapter import RestrictedViewAdapter
from validate_visibility_probe import validate

MARKER='DATA03_SCENARIO_JSON '


def scenario_records(log):
    meta=None;audits={}
    with log.open(errors='replace') as stream:
        for line in stream:
            if MARKER not in line:continue
            row=json.JSONDecoder().raw_decode(line.split(MARKER,1)[1].lstrip())[0]
            if row.get('kind')=='scenario_meta':
                if meta is not None:raise ValueError('duplicate scenario meta: multiple fixture gadgets may be active')
                meta=row
            elif row.get('kind')=='scenario_audit':
                frame=row['frame']
                if frame in audits:raise ValueError('duplicate scenario audit frame')
                if row.get('auditOnly') is not True:raise ValueError('scenario truth must be audit-only')
                audits[frame]=row
    if meta is None or not audits:raise ValueError('controlled scenario gadget did not produce evidence')
    if meta.get('artificial') is not True or meta.get('trainingData') is not False:raise ValueError('missing artificial-data boundary')
    if meta.get('engine')!='2026.07.04' or meta.get('gameVersion')!=FIXTURE_VERSION:raise ValueError('unexpected controlled fixture engine/game version')
    normalized=''.join(c.lower() for c in str(meta.get('map','')) if c.isalnum())
    if normalized not in ('greatdividev1','greatdividev1smf'):raise ValueError('unexpected fixture map')
    return meta,audits


def evaluate(probe,log,perspective="restricted_spectator",schema_version=LEGACY_CANDIDATE):
    capture=validate(probe,perspective)
    if capture['view_team']!=0 or capture['last_frame']!=END_FRAME:raise ValueError('controlled suite requires observer 0 and full requested endpoint')
    with probe.open() as stream:probe_meta=json.loads(next(stream))
    if probe_meta.get('engine')!='2026.07.04' or probe_meta.get('gameVersion')!=FIXTURE_VERSION:raise ValueError('probe is not from the controlled overlay')
    meta,audits=scenario_records(log)
    if probe_meta.get('expectedAllyTeam')!=0:raise ValueError('controlled observer must use ally-team 0')
    adapter=RestrictedViewAdapter('controlled-fixture',0,0,[0,2],perspective_mode=perspective,schema_version=schema_version)
    selected={frame:(name,expected) for name,frame,expected in CHECKPOINTS}
    snapshots={};last_seen={};checks=[]
    with probe.open() as stream:
        for line in stream:
            row=json.loads(line)
            if row['kind']!=('player_probe' if perspective=='active_player' else 'restricted_probe'):continue
            out=adapter.step(row)
            raw_units={u['id']:u for u in row['units']}
            for uid,u in raw_units.items():
                if u.get('los',{}).get('los') and u.get('teamID')==1:
                    token=adapter.active[uid]['token']
                    last_seen[uid]={'position':u.get('position'),'frame':row['frame'],'token':token}
            if row['frame'] not in selected:continue
            name,expected=selected[row['frame']]
            audit=audits.get(row['frame'])
            failures=[]
            if audit is None:
                checks.append({'phase':name,'frame':row['frame'],'passed':False,'failures':['missing exact-frame privileged audit']});continue
            if audit.get('phase')!=name:failures.append('scenario phase does not match requested schedule')
            uid=audit.get('enemyID')
            if expected=='hidden_death_memory':uid=audit.get('destroyedEnemyID')
            raw=raw_units.get(uid)
            state='absent' if raw is None else 'los' if raw.get('los',{}).get('los') else 'radar' if raw.get('los',{}).get('radar') else 'unknown'
            privileged_los=audit.get('los') or {}
            if expected in ('absent','absent_memory','hidden_death_memory'):
                if state!='absent':failures.append('enemy still present in restricted view')
                if privileged_los.get('los') or privileged_los.get('radar'):failures.append('physical fixture is not outside detection')
            else:
                desired='radar' if expected=='radar' else 'los'
                if state!=desired:failures.append(f'expected {desired}, observed {state}; inspect terrain/sensor setup')
            current=None
            if uid in adapter.active:
                token=adapter.active[uid]['token'];current=next((c for c in out['contacts'] if c['contact_id']==token),None)
            if expected in ('los','los_masked','new_los','shared_los') and raw is not None:
                if raw.get('healthAvailable') is not False:failures.append('chosen enemy does not exercise engine health hiding')
                if current is None or any(current['features'][key]!={'status':'hidden'} for key in ('health','maxHealth','paralyze')):
                    failures.append('candidate failed to preserve hidden health triplet')
            if expected=='radar' and current is not None:
                if schema_version == RADAR_MASKED_CANDIDATE and current['relation'] != 'unknown':
                    failures.append('radar relation exposed')
                if current['features']['position'].get('value')!=raw.get('position'):failures.append('engine-reported radar position changed')
                if current['features']['position_uncertainty']!={'status':'unavailable'}:failures.append('radar uncertainty was invented')
                if any(v!={'status':'hidden'} for key,v in current['features'].items() if key not in ('position','position_uncertainty')):failures.append('radar property payload exposed')
            if expected in ('absent_memory','hidden_death_memory'):
                previous=last_seen.get(uid)
                remembered=next((m for m in out['memory'] if previous and m['contact_id']==previous['token']),None)
                if previous is None or remembered is None:failures.append('last observed enemy memory was lost')
                elif remembered['features']['position']['value']!=previous['position'] or remembered['age_frames']!=row['frame']-previous['frame']:
                    failures.append('memory used hidden position or incorrect age')
                if out['observed_destroyed_contacts']:failures.append('privileged destruction became player-observed death')
            if expected=='new_los':
                destroyed=snapshots.get('outside_vision_death')
                if destroyed is None or not destroyed.get('remembered_token'):
                    failures.append('no recorded pre-destruction identity for comparison')
                elif current and current['contact_id']==destroyed['remembered_token']:
                    failures.append('new enemy reused a stale contact identity')
            if expected=='los_masked':
                baseline=snapshots.get('los_entry')
                if baseline and baseline['audit'].get('health')==audit.get('health'):failures.append('privileged health intervention did not change health')
            if expected=='shared_los':
                control=snapshots.get('allied_vision_control')
                if control is None or control['state']!='absent':failures.append('missing successful no-vision control')
                elif control['audit'].get('enemyID')!=audit.get('enemyID') or control['audit'].get('position')!=audit.get('position'):
                    failures.append('target changed between allied-vision control and intervention')
            case={'phase':name,'frame':row['frame'],'expected':expected,'observed':state,'passed':not failures,'failures':failures}
            if expected=='radar' and raw and audit.get('position'):
                case['audit_only_horizontal_offset']=math.hypot(raw['position'][0]-audit['position'][0],raw['position'][2]-audit['position'][2])
            checks.append(case)
            snapshots[name]={'audit':audit,'state':state,'remembered_token':last_seen.get(uid,{}).get('token')}
    present={c['phase'] for c in checks}
    for name,frame,expected in CHECKPOINTS:
        if name not in present:checks.append({'phase':name,'frame':frame,'expected':expected,'passed':False,'failures':['missing probe checkpoint']})
    passed=bool(checks) and all(c['passed'] for c in checks)
    return {'capture_accounting_valid':True,'perspective_mode':perspective,'controlled_scenarios_passed':passed,'schema_v1_approved':False,
      'active_player_equivalence':'requires paired comparison and independent UI review; capture mode: '+perspective,
      'probe_sha256':capture['source_sha256'],'scenario_log_sha256':hashlib.sha256(log.read_bytes()).hexdigest(),
      'checkpoints':checks,'remaining':['active-player/UI equivalence review','typed contact/memory policy agreement','consumer schema approval','production loader integration'],
      'limits':'A passing artificial fixture is not archive-wide validation or human review. Audit truth is used only to check outcomes, never as adapter input.'}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--probe',type=Path,required=True);p.add_argument('--log',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--perspective',choices=['restricted_spectator','active_player'],default='restricted_spectator')
    p.add_argument('--schema-version', choices=SCHEMA_CANDIDATES, default=LEGACY_CANDIDATE)
    a=p.parse_args()
    try:result=evaluate(a.probe,a.log,a.perspective,a.schema_version)
    except (ValueError,KeyError,TypeError) as error:
        result={'controlled_scenarios_passed':False,'schema_v1_approved':False,'error':str(error)}
    a.out.parent.mkdir(parents=True,exist_ok=True)
    with a.out.open('x') as target:json.dump(result,target,indent=2);target.write('\n')
    print(json.dumps(result))
    if not result['controlled_scenarios_passed']:raise SystemExit(1)

if __name__=='__main__':main()
