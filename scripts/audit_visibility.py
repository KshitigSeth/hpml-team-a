#!/usr/bin/env python3
"""Run DATA-03 synthetic contracts and the actual-exporter Lua mock harness."""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from player_observation import PlayerObservationBuilder

ROOT=Path(__file__).resolve().parents[1]


def check_expected(result, expected):
    contacts, memory = result['contacts'], result['memory']
    assert [c['contact_id'] for c in contacts] == expected['contact_ids']
    assert [c['contact_id'] for c in memory] == expected['memory_ids']
    for label, field in [('position','position'),('health_status','health'),('definition_status','defID')]:
        if label in expected:
            assert contacts[0]['features'][field]['value' if label=='position' else 'status'] == expected[label]
    if 'memory_age' in expected: assert memory[0]['age_frames']==expected['memory_age']
    if 'remembered_position' in expected: assert memory[0]['features']['position']['value']==expected['remembered_position']
    if 'remembered_health_frame' in expected: assert memory[0]['features']['health']['observed_frame']==expected['remembered_health_frame']
    if 'non_own_queue_status' in expected:
        assert all(c['features']['queue']['status']==expected['non_own_queue_status'] for c in contacts if c['relation']!='own')
    if 'own_queue' in expected:
        assert next(c for c in contacts if c['relation']=='own')['features']['queue']['value']==expected['own_queue']
    for field,status in expected.get('availability',{}).items():
        value=contacts[0]['features'][field]
        assert value['status']==status
        if status!='observed': assert 'value' not in value


def contract_checks(fixtures):
    results=[]
    for scene in fixtures['scenarios']:
        builder=PlayerObservationBuilder(); mutated=PlayerObservationBuilder()
        for step in scene['steps']:
            sample=dict(deepcopy(step),match_id='fixture-match',view_team=0)
            expected=sample.pop('expect')
            result=builder.step(sample)
            check_expected(result,expected)
            # Intervention changes privileged truth, not player-visible inputs.
            changed=deepcopy(sample)
            changed['audit']={'secret_health':-99999,'destroyed':True,'true_position':[99999,0,99999], 'future_frame':99999}
            for contact in changed.get('contacts',[]):
                contact['audit']={'true_health':-8888,'true_defID':9999}
                for value in contact.get('features',{}).values():
                    if value['status']!='observed': value['value']={'secret':'must not cross boundary'}
            assert result==mutated.step(changed),scene['name']+' audit noninterference failed'
            results.append({'scenario':scene['name'],'frame':sample['frame'],'expected':expected,
                            'result':result,'expected_assertions':'passed','audit_noninterference':'passed'})
    return results


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,default=ROOT/'evidence/data-03/local_audit.json')
    parser.add_argument('--lua',default='lua')
    args=parser.parse_args()
    lua=shutil.which(args.lua)
    if not lua: raise SystemExit('Lua interpreter required; local audit was NOT completed')
    run=subprocess.run([lua,'tests/lua/visibility_harness.lua'],cwd=ROOT,text=True,capture_output=True,check=True)
    current=[json.loads(line) for line in run.stdout.splitlines() if line.strip()]
    fixtures=json.loads((ROOT/'examples/data-03/visibility_scenarios.json').read_text())
    candidate=contract_checks(fixtures)
    files=['lua/bar_proof_common.lua','tests/lua/visibility_harness.lua','scripts/player_observation.py','scripts/audit_visibility.py','examples/data-03/visibility_scenarios.json']
    result={'evidence_level':'local mock/API-contract tests, NOT a live Recoil visibility validation',
      'current_exporter_checks':current,'candidate_contract_checks':candidate,
      'source_sha256':{p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in files},
      'engine_run':'not part of this local mock audit; see team0/team1_capture_summary.json','schema_v1_approved':False,
      'remaining':['controlled player-side equivalence and production integration','controlled LOS/radar/shared-vision scenarios on pinned engine','per-property player-vs-spectator comparison','radar uncertainty/identity binding','consumer review and integration']}
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(result,indent=2)+'\n')
    print(f'Actual-exporter mock records: {len(current)}; candidate fixture steps: {len(candidate)}')
    print('Controlled engine certification pending; schema v1 NOT approved')

if __name__=='__main__': main()
