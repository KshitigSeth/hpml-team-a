#!/usr/bin/env python3
"""Verify DATA-01 gameplay excerpts directly against a complete state export."""
import argparse
import hashlib
import json
from pathlib import Path


def check(states, transitions):
    excerpts = {}
    scenes = {}
    for path in sorted(transitions.glob('*.json')):
        if path.name == 'index.json': continue
        scene = json.loads(path.read_text())
        scenes[scene['kind']] = scene
        for record in scene['records']:
            excerpts.setdefault((record['frame'], record['viewTeam']), []).append((scene['kind'], record))
    checks = []
    opening = None
    digest = hashlib.sha256()
    with states.open('rb') as stream:
        for raw in stream:
            digest.update(raw)
            row = json.loads(raw)
            if row.get('kind') != 'state': continue
            key = row['frame'], row['viewTeam']
            if key == (4, 1): opening = row
            for scene, record in excerpts.pop(key, []):
                selected = set(record['selectedUnitIDs'])
                units = row['state']['units']
                units = units if isinstance(units, list) else []
                actual = [unit for unit in units if unit['id'] in selected]
                if sorted(actual, key=lambda u:u['id']) != sorted(record['units'], key=lambda u:u['id']):
                    raise ValueError(f'{scene}: units differ at {key}')
                if row['phase'] != record['phase'] or row['state']['resources'] != record['resources']:
                    raise ValueError(f'{scene}: phase/resources differ at {key}')
                if record['omitted_units'] != len(units) - len(actual):
                    raise ValueError(f'{scene}: omitted count differs at {key}')
                checks.append({'scene': scene, 'frame': key[0], 'view_team': key[1], 'audit_only': record['auditOnly'], 'selected_ids': sorted(selected)})
    if excerpts: raise ValueError(f'Missing source snapshots: {list(excerpts)}')
    if opening is None: raise ValueError('Missing opening snapshot')
    return {'source_sha256': digest.hexdigest(), 'method':'Exact equality of selected unit fields, resources, phase and omitted-unit counts; original DATA-01 audit flags preserved.',
            'checked_excerpts': len(checks), 'checks': checks, 'opening': opening,
            'scenes': {name: {'evidence': str(transitions / (name + '.json')), 'observation': scene['observation'], 'limitation': scene['limitation']} for name,scene in scenes.items()},
            'limits':'Checks exported state against saved excerpts, not screenshots or independent player-side API access. Privileged owner views and death callbacks are corroboration only; no inference of action causality.'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('states',type=Path)
    parser.add_argument('--transitions',type=Path,default=Path('evidence/data-01/transitions'))
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    result=check(args.states,args.transitions)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(result,indent=2)+'\n')
    print(f"Verified {result['checked_excerpts']} gameplay excerpts -> {args.out}")

if __name__=='__main__': main()
