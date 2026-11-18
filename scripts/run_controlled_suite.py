#!/usr/bin/env python3
"""Run matched restricted-spectator and active-player controlled scenarios.

Stop after the first failed prerequisite, preserve logs, and never approve schema
v1 automatically. --prepare-only creates reviewable scripts without engine work.
"""
import argparse
import json
from pathlib import Path
import platform
import subprocess
import sys
from prepare_controlled_visibility import prepare,ROOT
from compare_controlled_perspectives import compare
from controlled_artifacts import bundle_suite
from diagnose_controlled_queues import diagnose


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--engine',type=Path,required=True);p.add_argument('--assets',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--prepare-only',action='store_true');p.add_argument('--seed',type=int,default=1701);p.add_argument('--port',type=int,default=8452);p.add_argument('--timeout',type=int,default=1200)
    a=p.parse_args()
    if not a.prepare_only and (platform.system()!='Linux' or platform.machine() not in ('x86_64','AMD64')):p.error('execute on Linux x86-64; --prepare-only is portable')
    if a.timeout<1:p.error('timeout must be positive')
    engine,assets,out=(path.resolve() for path in (a.engine,a.assets,a.out))
    if out.exists():p.error('output exists; use a new isolated suite directory')
    out.mkdir(parents=True,exist_ok=False)
    modes=[('spectator','restricted_spectator'),('player','active_player')]
    if a.prepare_only:
        for name,mode in modes:prepare(engine,assets,out/name,a.seed,a.port,mode)
        (out/'preparation.json').write_text(json.dumps({'status':'prepared_not_executed','engine_scenarios_passed':False,'schema_v1_approved':False,'seed':a.seed},indent=2)+'\n')
        print('Prepared matched scripts only:',out);print('To execute later, use a NEW suite output directory.');return
    result={'controlled_suites_passed':False,'viewer_api_equivalence_passed':False,'schema_v1_approved':False,'human_review_required':True,'runs':{}}
    for name,mode in modes:
        command=[sys.executable,str(ROOT/'scripts/run_controlled_visibility.py'),'--engine',str(engine),'--assets',str(assets),'--out',str(out/name),'--perspective',mode,'--seed',str(a.seed),'--port',str(a.port),'--timeout',str(a.timeout)]
        completed=subprocess.run(command)
        path=out/name/'validation.json'
        run=json.loads(path.read_text()) if path.is_file() else {'controlled_scenarios_passed':False,'error':'launch/preparation failed before capture; inspect terminal output'}
        result['runs'][name]={'returncode':completed.returncode,'controlled_scenarios_passed':run['controlled_scenarios_passed']}
        if completed.returncode or not run['controlled_scenarios_passed']:
            result['failed_prerequisite']=name;break
    else:
        result['controlled_suites_passed']=True
        try:comparison=compare(out/'spectator',out/'player')
        except (ValueError,KeyError,TypeError,FileNotFoundError) as error:comparison={'viewer_api_equivalence_passed':False,'error':str(error)}
        (out/'perspective-comparison.json').write_text(json.dumps(comparison,indent=2)+'\n')
        result['viewer_api_equivalence_passed']=comparison['viewer_api_equivalence_passed']
        try:queue_diagnostic=diagnose(out/'spectator',out/'player')
        except (ValueError,KeyError,TypeError,FileNotFoundError) as error:queue_diagnostic={'diagnostic_complete':False,'error':str(error),'schema_v1_approved':False}
        (out/'queue-diagnostic.json').write_text(json.dumps(queue_diagnostic,indent=2)+'\n')
        result['queue_diagnostic_complete']=queue_diagnostic['diagnostic_complete']
    (out/'suite-validation.json').write_text(json.dumps(result,indent=2)+'\n')
    bundle_suite(out)
    print(json.dumps(result));print('Download:',out/'controlled-suite-results.tar.gz')
    if not result['viewer_api_equivalence_passed']:raise SystemExit(1)
    print('Controlled engine/API checks passed for this fixture. Review the UI boundary, schema choices and consumer integration before closing DATA-03.')

if __name__=='__main__':main()
