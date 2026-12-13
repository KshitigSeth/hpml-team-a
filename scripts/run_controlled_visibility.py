#!/usr/bin/env python3
"""Prepare/run one isolated artificial visibility suite on the GCP Linux VM."""
import argparse
import json
from pathlib import Path
import platform
import subprocess
import sys
from prepare_controlled_visibility import prepare, ROOT
from run_data01 import measure
from validate_controlled_visibility import evaluate
from controlled_artifacts import finalize_run


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--engine',type=Path,required=True);p.add_argument('--assets',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--perspective',choices=['restricted_spectator','active_player'],default='restricted_spectator');p.add_argument('--prepare-only',action='store_true');p.add_argument('--seed',type=int,default=1701);p.add_argument('--port',type=int,default=8452);p.add_argument('--timeout',type=int,default=1200)
    p.add_argument('--production-fixture', action='store_true', help='Also record the opt-in DATA-02 production experiment')
    a=p.parse_args()
    if a.timeout<1:p.error('timeout must be positive')
    if not a.prepare_only and (platform.system()!='Linux' or platform.machine() not in ('x86_64','AMD64')):
        p.error('execute on Linux x86-64; use --prepare-only for portable preparation')
    engine,assets,out=(v.resolve() for v in (a.engine,a.assets,a.out))
    if not a.prepare_only:
        version=subprocess.check_output([str(engine/'spring-headless'),'--sync-version'],text=True).strip()
        if version!='2026.07.04':raise ValueError('engine version mismatch')
    manifest=prepare(engine,assets,out,a.seed,a.port,a.perspective,a.production_fixture)
    if a.prepare_only:
        print('Prepared only:',out,'No engine scenario has passed.');return
    stage='pool_verification'
    try:
        subprocess.run([sys.executable,str(ROOT/'scripts/verify_pool.py'),str(assets/'packages/94e5ffea31d0f07f69e196472aeba83a.sdp'),str(assets/'pool'),'--output',str(out/'pool-validation.json')],check=True)
        stage='engine_execution'
        metric=measure('engine',['bash',ROOT/'scripts/run_replay.sh',engine,out/'data',out/'startscript.txt'],out,a.timeout)
        (out/'metrics.json').write_text(json.dumps(metric,indent=2)+'\n')
        stage='controlled_evidence_validation'
        result=evaluate(out/'data/data03_restricted_view.jsonl',out/'data/infolog.txt',a.perspective)
    except (ValueError,KeyError,TypeError,FileNotFoundError,RuntimeError,subprocess.CalledProcessError) as error:
        result={'controlled_scenarios_passed':False,'schema_v1_approved':False,'failed_stage':stage,'error':str(error)}
    result['overlay_sha256']=manifest['overlay_sha256'];result['seed']=a.seed
    (out/'validation.json').write_text(json.dumps(result,indent=2)+'\n')
    finalize_run(out)
    print(json.dumps(result))
    print('Result bundle:',out/'controlled-results.tar.gz')
    if not result['controlled_scenarios_passed']:raise SystemExit('Controlled checks failed; preserve this directory and inspect logs. Use a new directory for retry.')
    print('Controlled checkpoints passed. Active-player equivalence and schema review are still required.')

if __name__=='__main__':main()
