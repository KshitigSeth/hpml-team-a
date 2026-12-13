#!/usr/bin/env python3
"""Build candidate observations from a validated restricted-view capture.

Writes a new derivative, never modifies either raw source or the legacy dataset.
"""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import time
from player_observation import LEGACY_CANDIDATE, SCHEMA_CANDIDATES
from restricted_view_adapter import RestrictedViewAdapter
from validate_visibility_probe import validate


def build(probe,output,summary_path,match_id,allied_teams,memory_max_age_frames=None,schema_version=LEGACY_CANDIDATE):
    validation=validate(probe)
    with probe.open() as stream:meta=json.loads(next(stream))
    if meta.get('engine')!='2026.07.04' or meta.get('gameVersion')!='test-31368-8379d65':
        raise ValueError('adapter currently audited for the pinned engine/game only')
    if output.resolve()==probe.resolve() or summary_path.resolve() in (probe.resolve(),output.resolve()):
        raise ValueError('input, output, and summary must be separate paths')
    if output.exists() or summary_path.exists():raise ValueError('output or summary exists; choose new derivative paths')
    adapter=RestrictedViewAdapter(match_id,int(meta['viewTeam']),int(meta['expectedAllyTeam']),allied_teams,
                                  memory_max_age_frames,schema_version=schema_version)
    counts=Counter();examples={};digest=hashlib.sha256();source_digest=hashlib.sha256();started=time.perf_counter()
    output.parent.mkdir(parents=True,exist_ok=True);partial=output.with_name(output.name+'.partial')
    try:
        with partial.open('xb') as target,probe.open('rb') as source:
            for line in source:
                source_digest.update(line)
                row=json.loads(line)
                if row['kind']!='restricted_probe':continue
                result=adapter.step(row)
                counts['frames']+=1;counts['current_contacts']+=len(result['contacts']);counts['memory_contacts']+=len(result['memory'])
                for contact in result['contacts']:
                    counts[contact['visibility']+'_contacts']+=1
                    for name,value in contact['features'].items():counts[name+'.'+value['status']]+=1
                if result['frame'] in (0,5566,5668,5771,5789,5859,6080,6500):
                    # Compact, policy-only examples retain masked values and memory ages.
                    enemies=[c for c in result['contacts'] if c['relation']=='enemy']
                    examples[str(result['frame'])]={'frame':result['frame'],'enemy_contacts':enemies,'memory':result['memory']}
                raw=(json.dumps(result,separators=(',',':'),allow_nan=False)+'\n').encode()
                digest.update(raw);target.write(raw)
        if source_digest.hexdigest()!=validation['source_sha256']:
            raise ValueError('source changed between validation and conversion')
        # Atomic no-overwrite publication on the same filesystem.
        os.link(partial,output);partial.unlink()
    except BaseException:
        # Never delete a partial file that existed before this invocation.
        # An existing partial fails at open('xb') and is retained for inspection.
        raise
    summary={'schema_version':schema_version,'source_sha256':validation['source_sha256'],
      'source_view_team':validation['view_team'],'match_id':match_id,'allied_teams':sorted(set(allied_teams)),
      'memory_max_age_frames':memory_max_age_frames,'derivative_sha256':digest.hexdigest(),'derivative_bytes':output.stat().st_size,
      'wall_seconds':time.perf_counter()-started,'counts':counts,'examples':examples,
      'adapter_source_sha256':hashlib.sha256(Path(__file__).with_name('restricted_view_adapter.py').read_bytes()).hexdigest(),
      'builder_source_sha256':hashlib.sha256(Path(__file__).with_name('player_observation.py').read_bytes()).hexdigest(),
      'limits':['Restricted-spectator data, not certified active-player equivalence.','Radar positions preserved; error bounds are unavailable, not measured from truth.','Typed-radar properties suppressed conservatively.','No observed death events in source; disappearance never asserts death.','Contact identities reset after detection gaps; memory can retain stale unmatched contacts.','Memory has no TTL unless explicitly configured.','Schema v1 and controlled multi-ally/death fixtures remain pending.']}
    summary_path.parent.mkdir(parents=True,exist_ok=True)
    with summary_path.open('x') as target:json.dump(summary,target,indent=2);target.write('\n')
    return summary


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--probe',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--summary',type=Path,required=True)
    p.add_argument('--match-id',required=True);p.add_argument('--allied-team',type=int,action='append',required=True)
    p.add_argument('--memory-max-age-frames',type=int)
    p.add_argument('--schema-version', choices=SCHEMA_CANDIDATES, default=LEGACY_CANDIDATE)
    a=p.parse_args();result=build(a.probe,a.out,a.summary,a.match_id,a.allied_team,a.memory_max_age_frames,a.schema_version)
    print(json.dumps({'frames':result['counts']['frames'],'bytes':result['derivative_bytes'],'sha256':result['derivative_sha256']}))

if __name__=='__main__':main()
