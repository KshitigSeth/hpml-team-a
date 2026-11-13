#!/usr/bin/env python3
"""Validate a restricted-spectator probe's guard and frame accounting only."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path


def validate(path,expected_mode="restricted_spectator"):
    if expected_mode not in ("restricted_spectator","active_player"):raise ValueError("unknown perspective mode")
    meta=None;completion=None;previous=None;count=0;diagnostics=Counter();digest=hashlib.sha256();guard_failures=[]
    with path.open('rb') as stream:
        for raw in stream:
            digest.update(raw);row=json.loads(raw)
            if row['kind']=='probe_meta':
                if meta is not None or count:raise ValueError('duplicate or late metadata')
                if row.get('perspectiveMode','restricted_spectator')!=expected_mode:raise ValueError('perspective mode mismatch')
                meta=row
            elif row['kind']==('player_probe' if expected_mode=='active_player' else 'restricted_probe'):
                if meta is None or completion is not None:raise ValueError('state outside capture')
                if row['spectating'] is not (expected_mode=='restricted_spectator') or row['fullView'] is not False or row['readTeam']!=meta['viewTeam'] or row['viewTeam']!=meta['viewTeam'] or row['readAllyTeam']!=meta['expectedAllyTeam']:
                    raise ValueError('read-team guard failed')
                if row['frame']!=(0 if previous is None else previous+1):raise ValueError('missing/reordered frame')
                previous=row['frame'];count+=1
                units=row['units'] if isinstance(row['units'],list) else []
                for unit in units:
                    diagnostics['unit_occurrences']+=1
                    los=unit.get('los',{})
                    if isinstance(los,dict) and los.get('radar') and not los.get('los'):diagnostics['radar_only_occurrences']+=1
                    if not unit['healthAvailable']:diagnostics['health_api_nil']+=1
                    if not unit['positionAvailable']:diagnostics['position_api_nil']+=1
            elif row['kind']=='probe_guard_failure':
                guard_failures.append(row)
            elif row['kind']=='probe_completion':
                if completion is not None:raise ValueError('duplicate completion')
                completion=row
            else:raise ValueError('unknown probe record kind')
    if meta is None or completion is None or not completion['complete'] or not count:
        raise ValueError(f'incomplete probe: {(completion or {}).get("reason", "missing completion")}; guard details: {guard_failures}')
    if previous!=meta['maxFrame'] or completion['lastFrame']!=previous or completion['sampledFrames']!=count or completion['firstFrame']!=0:
        raise ValueError('endpoint/count mismatch')
    return {'capture_accounting_valid':True,'source_sha256':digest.hexdigest(),
      'view_team':meta['viewTeam'],'frame_rows':count,'first_frame':0,'last_frame':previous,
      'diagnostics':diagnostics,'engine':meta.get('engine'),'gameVersion':meta.get('gameVersion'),
      'limits':'Restricted-spectator API evidence only. Engine checksum audit is separate. Nil causes, identity privacy and radar uncertainty are not certified. This does not pass controlled scenario or schema-v1 checks.'}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('probe',type=Path);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();result=validate(a.probe);a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))

if __name__=='__main__':main()
