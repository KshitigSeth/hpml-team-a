#!/usr/bin/env python3
"""Prepare an opt-in BAR dependency overlay; engine launch is not validated yet.

Contains our fixture code only. BAR/engine/map assets are not bundled.
"""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[1]


def package(output):
    if output.exists():raise ValueError('overlay exists; choose a new version/path')
    probe=(ROOT/'lua/data03_visibility_probe_widget.lua').read_text()
    needle="assert(Spring.IsReplay(),'Probe requires replay')"
    if needle not in probe:raise ValueError('probe source changed; review fixture adaptation')
    probe=probe.replace(needle,"assert(not Spring.IsReplay() and tostring(Spring.GetModOptions().data03fixture)=='1','Controlled sandbox only')")
    probe=probe.replace("Spring.GetConfigInt('Data03MaxFrame',6500)","Spring.GetConfigInt('Data03MaxFrame',1050)")
    probe=probe.replace('experimental restricted-spectator API capture; not controlled scenario validation','controlled sandbox probe; actual sensor transitions still require validation')
    files={
      'modinfo.lua':"return {name='BAR DATA03 Visibility Sandbox',shortname='BAR-DATA03',version='0.1',modtype=1,depend={'Beyond All Reason test-31368-8379d65'},description='Artificial visibility fixture; never training demonstrations'}\n",
      'modoptions.lua':"return {{key='data03fixture',name='Enable artificial DATA03 fixture',type='bool',def=false}}\n",
      'LuaRules/Gadgets/data03_controlled_visibility.lua':(ROOT/'lua/data03/controlled_visibility_gadget.lua').read_text(),
      'LuaRules/Utilities/data03_controlled_scenarios.lua':(ROOT/'lua/data03/controlled_scenarios.lua').read_text(),
      'bar_proof_common.lua':(ROOT/'lua/bar_proof_common.lua').read_text(),
      'LuaUI/Widgets/data03_controlled_probe_widget.lua':probe,
    }
    manifest={'status':'prepared_not_engine_executed','requires':['fresh non-replay local sandbox','teams 0 and 2 allied, team 1 enemy','data03fixture=1','pinned BAR dependency and map','launch/startscript integration and terrain inspection'],
      'training_data':False,'controlled_scenarios_passed':False,
      'file_sha256':{name:hashlib.sha256(data.encode()).hexdigest() for name,data in files.items()}}
    output.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(output,'x',compression=zipfile.ZIP_DEFLATED) as archive:
        for name,data in files.items():archive.writestr(name,data)
        archive.writestr('data03_manifest.json',json.dumps(manifest,indent=2)+'\n')
    return manifest


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args();package(args.out);print('Prepared sandbox overlay:',args.out,'(not engine validated)')

if __name__=='__main__':main()
