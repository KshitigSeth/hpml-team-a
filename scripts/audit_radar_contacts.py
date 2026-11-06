#!/usr/bin/env python3
"""Audit restricted radar contacts against separate owner-view truth.

Position differences are diagnostics only, never a policy uncertainty model.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import statistics
from validate_visibility_probe import validate


def visibility(unit):
    los=unit.get('los',{})
    if los.get('los'): return 'los'
    if los.get('radar'): return 'radar'
    return 'unknown'


def audit(probe,spectator,owner_team):
    checked=validate(probe);radar={};previous={};events=[];counts=Counter();contact_ids=set()
    with probe.open() as stream:
        for line in stream:
            row=json.loads(line)
            if row['kind']!='restricted_probe':continue
            now={u['id']:visibility(u) for u in row['units']}
            for unit in row['units']:
                if visibility(unit)!='radar':continue
                radar[(row['frame'],unit['id'])]=unit;contact_ids.add(unit['id'])
                counts['radar_occurrences']+=1
                for key in ('defID','health','maxHealth','paralyze','capture','buildProgress','queue'):
                    counts[key+'_present' if key in unit else key+'_absent']+=1
            for uid in sorted(now.keys()|previous.keys()):
                before,after=previous.get(uid,'absent'),now.get(uid,'absent')
                if before!=after and 'radar' in (before,after):
                    events.append({'frame':row['frame'],'unit_id':uid,'from':before,'to':after})
            previous=now
    expected=len(radar);digest=hashlib.sha256();offsets=[];examples=[]
    with spectator.open('rb') as stream:
        for raw in stream:
            digest.update(raw)
            if not radar:continue
            row=json.loads(raw)
            if row.get('kind')!='state' or row['viewTeam']!=owner_team:continue
            for unit in row['state']['units']:
                key=(row['frame'],unit['id'])
                restricted=radar.pop(key,None)
                if restricted is None:continue
                true=unit['position'];reported=restricted['position']
                offset=math.hypot(true[0]-reported[0],true[2]-reported[2]);offsets.append(offset)
                if len(examples)<3:examples.append({'frame':row['frame'],'unit_id':unit['id'],'restricted_position':reported,'owner_position':true,'horizontal_offset_world_units':offset,'audit_only':True})
    if radar:raise ValueError(f'{len(radar)} radar records lack matching owner evidence')
    return {'evidence_class':'privileged paired radar audit; never policy inputs','restricted_source_sha256':checked['source_sha256'],
      'spectator_source_sha256':digest.hexdigest(),'view_team':checked['view_team'],'owner_team':owner_team,
      'radar_counts':counts,'unique_radar_unit_ids':len(contact_ids),'paired_position_count':expected,'transitions':events,
      'horizontal_position_offset_world_units':{'min':min(offsets),'median':statistics.median(offsets),'max':max(offsets),'nonzero_count':sum(x>0 for x in offsets)} if offsets else None,
      'examples':examples,'limits':'Offsets are measured against privileged owner truth for this trace, not an engine-provided radius, a confidence bound or a feature to feed the policy. Engine/API nil reasons and identity association need separate validation. No controlled scenario was created.'}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--probe',type=Path,required=True);p.add_argument('--spectator',type=Path,required=True);p.add_argument('--owner-team',type=int,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();result=audit(a.probe,a.spectator,a.owner_team);a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({'counts':result['radar_counts'],'offsets':result['horizontal_position_offset_world_units']}))

if __name__=='__main__':main()
