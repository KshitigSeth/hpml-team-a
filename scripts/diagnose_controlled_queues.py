#!/usr/bin/env python3
"""Separate synced queue state from capture differences, without approving parity."""
import json
from pathlib import Path
from compare_controlled_perspectives import rows,canonical
from controlled_visibility_spec import END_FRAME


def read_audit(log):
    snapshots={};commands=[]
    with log.open(errors='replace') as stream:
        for line in stream:
            for marker,kind in [('DATA03_QUEUE_JSON ','queue_audit'),('DATA03_COMMAND_JSON ','accepted_command')]:
                if marker not in line:continue
                row=json.JSONDecoder().raw_decode(line.split(marker,1)[1].lstrip())[0]
                if row.get('kind')!=kind or row.get('auditOnly') is not True:raise ValueError('invalid queue audit boundary')
                if kind=='accepted_command':commands.append(row);continue
                key=(row['frame'],row['phase'])
                if key in snapshots:raise ValueError('duplicate queue audit frame/phase')
                if row.get('team')!=0 or row.get('cap')!=16:raise ValueError('unexpected queue scope/cap')
                snapshots[key]=row
    expected={(frame,phase) for frame in range(END_FRAME) for phase in ('before_controller','after_controller')}
    if not expected.issubset(snapshots):raise ValueError('missing per-frame synced queue evidence')
    return snapshots,commands


def queue_multiset(row,include_ids=False):
    units=row['units'] if isinstance(row['units'],list) else []
    result=[]
    for unit in units:
        if unit['teamID']!=0:continue
        value={key:unit.get(key) for key in ('defID','teamID','queue')}
        if include_ids:value['id']=unit['id']
        result.append(json.dumps(value,sort_keys=True,separators=(',',':')))
    return sorted(result)


def diagnose(spectator,player):
    runs=[spectator,player];audits=[];commands=[];captures=[]
    for run,kind in zip(runs,('restricted_probe','player_probe')):
        audit,events=read_audit(run/'data/infolog.txt');audits.append(audit);commands.append(events)
        captures.append({row['frame']:row for row in rows(run/'data/data03_restricted_view.jsonl',kind)})
    expected=set(range(END_FRAME+1))
    if any(set(capture)!=expected for capture in captures):raise ValueError('capture frame coverage differs')
    different=[];synced_differences=[];examples=[]
    for frame in range(END_FRAME+1):
        a,b=(capture[frame] for capture in captures)
        if canonical(a)==canonical(b):continue
        different.append(frame)
        same_frame=[]
        for phase in ('before_controller','after_controller'):
            key=(frame,phase)
            if all(key in audit for audit in audits):
                same_frame.append({'phase':phase,'queue_multisets_equal':queue_multiset(audits[0][key])==queue_multiset(audits[1][key])})
        if any(not item['queue_multisets_equal'] for item in same_frame):synced_differences.append(frame)
        if len(examples)>=6:continue
        matches={}
        for mode,capture,audit in zip(('spectator','player'),(a,b),audits):
            matches[mode]=[{'frame':f,'phase':phase} for (f,phase),row in audit.items()
                if abs(f-frame)<=1 and queue_multiset(capture,True)==queue_multiset(row,True)]
        examples.append({'frame':frame,'queue_only':canonical(a,True)==canonical(b,True),
                         'same_frame_synced_comparison':same_frame,'capture_matches_synced_samples':matches})
    return {'diagnostic_complete':True,'schema_v1_approved':False,'viewer_api_equivalence_approved':False,
      'capture_difference_frames':different,'synced_queue_difference_frames_at_capture_differences':synced_differences,
      'accepted_team0_commands':dict(zip(('spectator','player'),commands)),
      'examples':examples,'interpretation':'synced_queue_state_differs_at_some_capture_differences' if synced_differences else 'no_same_frame_synced_queue_difference_found; inspect capture phase and provenance',
      'limits':'Diagnostic only. Synced samples bracket our controller, not every game gadget. Cross-run queue comparison uses multisets of defID/team/queue, not certified unit identity; within-run sample matching uses IDs. Queue cap is 16. Nearby-frame matches are timing clues, not proof of causation. Command flags do not identify a specific Lua widget or gadget.'}
