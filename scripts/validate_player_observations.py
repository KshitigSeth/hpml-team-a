#!/usr/bin/env python3
"""Independently check derivative masks, positions, resources and causality."""
import argparse
from collections import Counter
import hashlib
from itertools import zip_longest
import json
from pathlib import Path
from player_observation import RADAR_MASKED_CANDIDATE, SCHEMA_CANDIDATES
from restricted_view_adapter import RESOURCE_FIELDS
from validate_visibility_probe import validate


def source_rows(path):
    with path.open() as stream:
        for line in stream:
            row=json.loads(line)
            if row['kind']=='restricted_probe':yield row


def check(probe,observations):
    validated=validate(probe);digest=hashlib.sha256();counts=Counter();identity=None;schema=None
    with observations.open('rb') as stream:
        for source,raw in zip_longest(source_rows(probe),stream):
            if source is None or raw is None:raise ValueError('source/derivative frame count differs')
            digest.update(raw);out=json.loads(raw);frame=out['frame']
            if schema is None:
                schema = out.get('schema_version')
            if schema not in SCHEMA_CANDIDATES or out.get('schema_version') != schema:
                raise ValueError('unknown or mixed observation schema')
            current_id=(out['match_id'],out['view_team'])
            if identity is None:identity=current_id
            if identity!=current_id or frame!=source['frame'] or out['view_team']!=source['viewTeam']:raise ValueError('frame or perspective changed')
            counts['frames']+=1
            raw_units=source['units'] if isinstance(source['units'],list) else []
            expected_radar=Counter(tuple(u['position']) for u in raw_units if not u.get('los',{}).get('los') and u.get('los',{}).get('radar'))
            actual_radar=Counter()
            expected_health=Counter((tuple(u['position']),u['health']) for u in raw_units if u.get('los',{}).get('los') and u.get('healthAvailable') is True)
            actual_health=Counter()
            expected_masked=Counter(tuple(u['position']) for u in raw_units if u.get('los',{}).get('los') and u.get('teamID')!=source['viewTeam'] and u.get('healthAvailable') is False and all(k in u for k in ('capture','buildProgress')))
            actual_masked=Counter()
            tokens=[c['contact_id'] for c in out['contacts']]
            if len(tokens)!=len(set(tokens)):raise ValueError('duplicate contact token')
            for contact in out['contacts']:
                fields=contact['features'];counts['contacts']+=1
                if contact['visibility']=='radar':
                    if schema == RADAR_MASKED_CANDIDATE and contact['relation'] != 'unknown':
                        raise ValueError('radar relation exposed')
                    actual_radar[tuple(fields['position']['value'])]+=1
                    if fields['position_uncertainty']!={'status':'unavailable'}:raise ValueError('invented radar error bound in this source derivative')
                    for key,value in fields.items():
                        if key not in ('position','position_uncertainty') and value!={'status':'hidden'}:raise ValueError('radar property exposed')
                elif fields['health']['status']=='hidden':
                    if any(fields[k]!={'status':'hidden'} for k in ('health','maxHealth','paralyze')):raise ValueError('health triplet mask incomplete')
                    actual_masked[tuple(fields['position']['value'])]+=1
                elif fields['health']['status']=='observed':actual_health[(tuple(fields['position']['value']),fields['health']['value'])]+=1
                if contact['relation']!='own' and fields['queue']['status']=='observed':raise ValueError('non-own queue exposed')
                for value in fields.values():
                    if value['status']=='observed' and value['observed_frame']>frame:raise ValueError('future feature')
                    if value['status']!='observed' and 'value' in value:raise ValueError('non-observed value exposed')
            if actual_radar!=expected_radar:raise ValueError('radar position/count changed')
            if actual_masked!=expected_masked:raise ValueError('hidden health mask differs from restricted source')
            if actual_health!=expected_health:raise ValueError('observed health differs from restricted source')
            counts['radar_positions_preserved']+=sum(actual_radar.values())
            for memory in out['memory']:
                counts['memory_records']+=1
                if memory['age_frames']!=frame-memory['last_seen_frame'] or memory['age_frames']<0:raise ValueError('memory age invalid')
                for value in memory['features'].values():
                    if value['age_frames']!=frame-value['observed_frame'] or value['age_frames']<0:raise ValueError('memory feature age invalid')
            resources={name:{key:source['resourcesByTeam'][str(int(out['view_team']))][name][key] for key in RESOURCE_FIELDS} for name in ('metal','energy')}
            if out['resources']['observed_frame']>frame:raise ValueError('future resources')
            if out['resources']['value']!=resources:raise ValueError('own resource values changed or extra fields exposed')
            if out['observed_destroyed_contacts']!=[]:raise ValueError('probe supplies no player-observed death events')
    return {'valid':True,'source_sha256':validated['source_sha256'],'derivative_sha256':digest.hexdigest(),'counts':counts,
      'checks':['same frames/perspective','exact restricted radar positions','no invented radar radius','restricted observed-health values only','no non-own queues','no payload behind missing-value masks','causal current and memory timestamps','own resources only','no invented death events'],
      'limits':'This validates this derivative against this restricted capture; it does not certify active-player equivalence or controlled engine coverage.'}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--probe',type=Path,required=True);p.add_argument('--observations',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();result=check(a.probe,a.observations);a.out.parent.mkdir(parents=True,exist_ok=True)
    with a.out.open('x') as target:json.dump(result,target,indent=2);target.write('\n')
    print(json.dumps(result['counts']))

if __name__=='__main__':main()
