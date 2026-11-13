#!/usr/bin/env python3
"""Prepare a NEW isolated DATA-03 restricted-spectator probe directory.

Experimental engine diagnostic; does not approve player visibility or schema v1.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
from run_data01 import sha256

ROOT=Path(__file__).resolve().parents[1]


def prepare(engine, assets, output, team, max_frame):
    engine,assets,output=engine.resolve(),assets.resolve(),output.resolve()
    if team not in (0,1) or max_frame<0: raise ValueError('pinned replay supports teams 0/1 and nonnegative frames')
    if output.exists(): raise ValueError('Output exists; use a new isolated directory')
    for name in ('maps','pool','packages'):
        if not (assets/name).is_dir(): raise ValueError(f'Missing asset directory: {name}')
    subprocess.run([sys.executable,str(ROOT/'scripts/prepare_runtime.py'),str(engine),str(output),'--max-frame',str(max_frame),'--auto-quit'],check=True)
    # Replace only files in the newly created directory, never an existing capture.
    (output/'LuaUI/Widgets/bar_state_command_proof_widget.lua').unlink()
    shutil.copy2(ROOT/'lua/data03_visibility_probe_widget.lua',output/'LuaUI/Widgets')
    (output/'LuaUI/Config/BYAR.lua').write_text("return {allowUserWidgets=true, order={['DATA03 Restricted Visibility Probe']=1},data={}}\n")
    (output/'springsettings.cfg').write_text(f'Data03ViewTeam = {team}\nData03MaxFrame = {max_frame}\nData03PlaybackSpeed = 20\nHangTimeout = 120\n')
    for name in ('maps','pool','packages'):
        target=output/name
        if target.exists(): target.rmdir()
        target.symlink_to(assets/name,target_is_directory=True)
    manifest={'status':'prepared_not_executed','view_team':team,'max_frame':max_frame,
      'source_sha256':{p:sha256(ROOT/p) for p in ['lua/bar_proof_common.lua','lua/data03_visibility_probe_widget.lua','scripts/prepare_visibility_probe.py']},
      'warning':'Experimental restricted-spectator capture. Requires matching engine/assets and log audit; not schema-v1 approval.'}
    (output/'probe_manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    return output


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--engine',type=Path,required=True)
    parser.add_argument('--assets',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--team',type=int,choices=[0,1],default=0)
    parser.add_argument('--max-frame',type=int,default=6500)
    args=parser.parse_args()
    print('Prepared',prepare(args.engine,args.assets,args.out,args.team,args.max_frame))

if __name__=='__main__':main()
