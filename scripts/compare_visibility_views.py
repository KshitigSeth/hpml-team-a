#!/usr/bin/env python3
"""Compare matching spectator-derived and restricted-spectator engine rows.

Comparison artifacts are privileged audit evidence, never policy observations.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from validate_visibility_probe import validate

FIELDS=('defID','teamID','position','health','maxHealth','paralyze','capture','buildProgress','queue','los')


def field_difference(full,restricted):
    if full is None and restricted is None:return 'both_absent'
    if full is None:return 'restricted_only'
    if restricted is None:return 'spectator_only'
    return 'equal' if full==restricted else 'different'


def compare(spectator,probe):
    validation=validate(probe)
    rows={}
    with probe.open() as stream:
        for line in stream:
            row=json.loads(line)
            if row['kind']=='restricted_probe':rows[row['frame']]=row
    team=validation['view_team'];maximum=validation['last_frame']
    counts=Counter();field_counts={relation:{f:Counter() for f in FIELDS} for relation in ('own','non_own','unknown')}
    examples={};digest=hashlib.sha256();matched=set();scenes={}
    with spectator.open('rb') as stream:
        for raw in stream:
            digest.update(raw)
            # Continue hashing the complete source after the probe endpoint.
            if len(matched)==len(rows):continue
            full=json.loads(raw)
            if full.get('kind')!='state' or full['viewTeam']!=team or full['frame'] not in rows:continue
            frame=full['frame'];restricted=rows[frame]
            if frame in matched:raise ValueError('duplicate spectator row')
            matched.add(frame);counts['matched_frames']+=1
            if restricted['phase']!=full['phase']:raise ValueError('frame phases differ')
            full_units={u['id']:u for u in full['state']['units']}
            restricted_units={u['id']:u for u in restricted['units']}
            counts['spectator_only_unit_occurrences']+=len(full_units.keys()-restricted_units.keys())
            counts['restricted_only_unit_occurrences']+=len(restricted_units.keys()-full_units.keys())
            for unit_id in full_units.keys() & restricted_units.keys():
                a,b=full_units[unit_id],restricted_units[unit_id]
                relation='unknown' if b.get('teamID') is None else 'own' if b['teamID']==team else 'non_own'
                counts[relation+'_unit_occurrences']+=1
                for field in FIELDS:
                    category=field_difference(a.get(field),b.get(field));field_counts[relation][field][category]+=1
                    if category not in ('equal','both_absent'):
                        key=relation+'.'+field+'.'+category
                        examples.setdefault(key,[])
                        if len(examples[key])<3:
                            examples[key].append({'frame':frame,'unit_id':unit_id,'los':b.get('los'),'spectator_value':a.get(field),'restricted_value':b.get(field),'restricted_available':field in b})
            own=restricted.get('resourcesByTeam',{}).get(str(int(team)))
            counts['own_resources_equal' if own==full['state']['resources'] else 'own_resources_different']+=1
            if frame in (5667,5668,5761,5762):
                scenes[str(int(frame))]={'unit_24502_spectator':full_units.get(24502),'unit_24502_restricted':restricted_units.get(24502),'audit_only':True}
    if matched!=rows.keys():raise ValueError('probe frames missing in spectator source')
    return {'evidence_class':'paired engine replay diagnostic; privileged audit only',
      'spectator_source_sha256':digest.hexdigest(),'restricted_source_sha256':validation['source_sha256'],
      'view_team':team,'frames':[0,maximum],'restricted_diagnostics':validation['diagnostics'],'counts':counts,'fields':field_counts,'examples':examples,'visibility_scene':scenes,
      'limits':'Restricted spectator is not certified equivalent to a controlled active player. API nil causes require pinned engine/game audit. Radar-only enumeration counts are in restricted_diagnostics; radar uncertainty and identity remain unvalidated. Hidden differences are not automatically assigned reason codes.'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--spectator',type=Path,required=True)
    parser.add_argument('--probe',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args();result=compare(args.spectator,args.probe)
    args.out.parent.mkdir(parents=True,exist_ok=True);args.out.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result['counts']))

if __name__=='__main__':main()
