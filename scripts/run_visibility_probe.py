#!/usr/bin/env python3
"""Run a pinned, isolated restricted-spectator replay diagnostic on Linux x86-64.

This is preparatory engine evidence, not controlled visibility certification.
"""
import argparse
import json
from pathlib import Path
import platform
import subprocess
import sys
from prepare_visibility_probe import prepare
from run_data01 import sha256, measure
from validate_visibility_probe import validate

ROOT=Path(__file__).resolve().parents[1]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--engine',type=Path,required=True)
    p.add_argument('--assets',type=Path,required=True)
    p.add_argument('--replay',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--team',type=int,choices=[0,1],default=0)
    p.add_argument('--max-frame',type=int,default=6500)
    p.add_argument('--timeout',type=int,default=1800)
    args=p.parse_args()
    if platform.system()!='Linux' or platform.machine() not in ('x86_64','AMD64'):
        p.error('Run on the GCP Linux x86-64 VM, not macOS')
    if args.max_frame<0 or args.timeout<1:p.error('nonnegative endpoint and positive timeout required')
    engine,assets,replay,out=(v.resolve() for v in (args.engine,args.assets,args.replay,args.out))
    pins=json.loads((ROOT/'evidence/provenance.json').read_text())
    checks=[(replay,'bar_sample.sdfz'),(assets/'maps/great_divide_v1.sd7','great_divide_v1.sd7'),(assets/'packages/94e5ffea31d0f07f69e196472aeba83a.sdp','game_package.sdp')]
    for path,key in checks:
        if sha256(path)!=pins['files'][key]['sha256']:raise ValueError(f'Pinned input mismatch: {path}')
    version=subprocess.check_output([str(engine/'spring-headless'),'--sync-version'],text=True).strip()
    if version!=pins['engineVersion']:raise ValueError('engine version mismatch')
    out.mkdir(parents=True,exist_ok=False)
    data=prepare(engine,assets,out/'data',args.team,args.max_frame)
    (out/'inputs.json').write_text(json.dumps({'engine':version,'engine_executable_sha256':sha256(engine/'spring-headless'),'input_sha256':{key:sha256(path) for path,key in checks},'purpose':'restricted-spectator diagnostic; not controlled fixture validation'},indent=2)+'\n')
    metric=measure('playback',['bash',ROOT/'scripts/run_replay.sh',engine,data,replay],out,args.timeout)
    subprocess.run([sys.executable,str(ROOT/'scripts/audit_engine_log.py'),str(data/'infolog.txt'),'--out',str(out/'engine-audit.json')],check=True)
    result=validate(data/'data03_restricted_view.jsonl')
    (out/'validation.json').write_text(json.dumps(result,indent=2)+'\n')
    (out/'metrics.json').write_text(json.dumps(metric,indent=2)+'\n')
    print('Restricted probe capture validated:',out)
    print('Controlled scenarios, player-side equivalence and schema v1 remain pending.')

if __name__=='__main__':main()
