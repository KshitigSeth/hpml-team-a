#!/usr/bin/env python3
"""Compare actual-player and restricted-spectator API views in matched fixtures.

A pass is bounded to this controlled trace. Unit IDs are omitted for cross-launch
alignment; identity semantics and rendered-UI equivalence require separate review.
"""
import argparse
import hashlib
import json
from pathlib import Path
from validate_controlled_visibility import evaluate,scenario_records


def canonical(row,omit_queue=False):
    units=[]
    source=row['units'] if isinstance(row['units'],list) else []
    for unit in source:
        clean={k:v for k,v in unit.items() if k not in (('id','positionSource','queue') if omit_queue else ('id','positionSource'))}
        units.append(json.dumps(clean,sort_keys=True,separators=(',',':')))
    return {'phase':row['phase'],'units':sorted(units),'resources':row['resourcesByTeam']}


def rows(path,kind):
    with path.open() as stream:
        for line in stream:
            row=json.loads(line)
            if row['kind']==kind:yield row


def compare(spectator_dir,player_dir):
    runs=[spectator_dir,player_dir];modes=['restricted_spectator','active_player']
    results=[evaluate(run/'data/data03_restricted_view.jsonl',run/'data/infolog.txt',mode) for run,mode in zip(runs,modes)]
    if not all(r['controlled_scenarios_passed'] for r in results):raise ValueError('both controlled suites must pass before comparing perspectives')
    manifests=[json.loads((run/'manifest.json').read_text()) for run in runs]
    for key in ('seed','input_sha256','engine_component_sha256','overlay_files','end_frame'):
        if manifests[0][key]!=manifests[1][key]:raise ValueError('matched-run configuration differs: '+key)
    for mode,manifest in zip(modes,manifests):
        if manifest.get('perspective_mode')!=mode:raise ValueError('incorrect perspective manifest')
    truths=[scenario_records(run/'data/infolog.txt')[1] for run in runs]
    differences=[]
    if truths[0].keys()!=truths[1].keys():differences.append({'kind':'world','reason':'audit frame sets differ'})
    keys=('phase','health','position','los','observerPosition','alliedObserverPosition')
    for frame in sorted(truths[0].keys() & truths[1].keys()):
        for audit in (truths[0][frame],truths[1][frame]):
            if any(key not in audit for key in ('observerPosition','alliedObserverPosition')):
                raise ValueError('missing observer world-alignment evidence')
        for key in keys:
            if truths[0][frame].get(key)!=truths[1][frame].get(key):
                differences.append({'kind':'world','frame':frame,'field':key})
    world_differences=len(differences)
    from itertools import zip_longest
    count=0;queue_only_frames=[]
    for a,b in zip_longest(rows(runs[0]/'data/data03_restricted_view.jsonl','restricted_probe'),rows(runs[1]/'data/data03_restricted_view.jsonl','player_probe')):
        if a is None or b is None or a['frame']!=b['frame']:raise ValueError('perspective frame coverage differs')
        count+=1
        if canonical(a)!=canonical(b):
            queue_only=canonical(a,omit_queue=True)==canonical(b,omit_queue=True)
            if queue_only:queue_only_frames.append(a['frame'])
            differences.append({'kind':'view','frame':a['frame'],'queue_only':queue_only})
    return {'viewer_api_equivalence_passed':not differences,'matched_frames':count,'world_differences':world_differences,
      'world_comparison_scope':'Selected scenario checkpoints only; command queues are not audited world state.',
      'queue_only_difference_frames':queue_only_frames,
      'other_view_difference_frames':len(differences)-world_differences-len(queue_only_frames),
      'view_differences':len(differences)-world_differences,'first_differences':differences[:20],
      'interpretation':'inconclusive_worlds_differ' if world_differences else 'passed_for_this_fixture' if not differences else 'inconclusive_queue_state_not_audited' if len(queue_only_frames)==len(differences) else 'API_views_differ',
      'source_probe_sha256':{mode:result['probe_sha256'] for mode,result in zip(modes,results)},
      'schema_v1_approved':False,'human_review_required':True,
      'limits':'Exact API-property comparison after omitting numeric unit IDs and position provenance labels for cross-run alignment. Selected privileged world checkpoints must match. Does not prove all world state identical, identity equivalence, rendered-UI parity, or archive-wide visibility correctness.'}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--spectator-dir',type=Path,required=True);p.add_argument('--player-dir',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    try:result=compare(a.spectator_dir,a.player_dir)
    except (ValueError,KeyError,TypeError,FileNotFoundError) as error:result={'viewer_api_equivalence_passed':False,'schema_v1_approved':False,'error':str(error)}
    a.out.parent.mkdir(parents=True,exist_ok=True)
    with a.out.open('x') as target:json.dump(result,target,indent=2);target.write('\n')
    print(json.dumps(result))
    if not result['viewer_api_equivalence_passed']:raise SystemExit(1)

if __name__=='__main__':main()
