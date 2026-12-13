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
FIXTURE_VERSION='0.2'
FIXTURE_NAME='Beyond All Reason DATA03 Visibility Sandbox'


def package(output, production=False, ui_review=False):
    if output.exists():raise ValueError('overlay exists; choose a new version/path')
    probe=(ROOT/'lua/data03_visibility_probe_widget.lua').read_text()
    needle="assert(Spring.IsReplay(),'Probe requires replay')"
    if needle not in probe:raise ValueError('probe source changed; review fixture adaptation')
    probe=probe.replace(needle,"assert(not Spring.IsReplay() and tostring(Spring.GetModOptions().data03fixture)=='1','Controlled sandbox only')")
    probe=probe.replace("Spring.GetConfigInt('Data03MaxFrame',6500)","Spring.GetConfigInt('Data03MaxFrame',1110)")
    probe=probe.replace('experimental restricted-spectator API capture; not controlled scenario validation','controlled sandbox probe; actual sensor transitions still require validation')
    # Every substitution is anchored and checked; source drift must be reviewed.
    edits = [
      ("local team=Spring.GetConfigInt('Data03ViewTeam',0)", "local team=Spring.GetConfigInt('Data03ViewTeam',0)\nlocal activePlayer=Spring.GetConfigInt('Data03ActivePlayer',0)==1"),
      ("  Spring.SendCommands('specteam '..team)\n  Spring.SendCommands('specfullview 0')", "  if not activePlayer then\n    Spring.SendCommands('specteam '..team)\n    Spring.SendCommands('specfullview 0')\n  end"),
      ("if count==0 and frame==0 then", "if count==0 and frame==0 and not activePlayer then"),
      ("if not spec or fullView or Spring.GetMyTeamID()~=team then", "if spec~=not activePlayer or fullView or Spring.GetMyTeamID()~=team then"),
      ("write({kind='probe_meta',viewTeam=team", "write({kind='probe_meta',perspectiveMode=activePlayer and 'active_player' or 'restricted_spectator',viewTeam=team"),
      ("positionSource='restricted_spectator_GetUnitPosition'", "positionSource=activePlayer and 'active_player_GetUnitPosition' or 'restricted_spectator_GetUnitPosition'"),
      ("write({kind='restricted_probe',frame=frame", "write({kind=activePlayer and 'player_probe' or 'restricted_probe',frame=frame"),
    ]
    for old,new in edits:
        if probe.count(old)!=1:raise ValueError('probe source changed; review controlled perspective adaptation: '+old)
        probe=probe.replace(old,new,1)
    files={
      'modinfo.lua':"return {name='Beyond All Reason DATA03 Visibility Sandbox',shortname='BYAR',version='0.2',modtype=1,depend={'Beyond All Reason test-31368-8379d65'},description='Artificial visibility fixture; never training demonstrations'}\n",
      'LuaRules/Gadgets/data03_controlled_visibility.lua':(ROOT/'lua/data03/controlled_visibility_gadget.lua').read_text(),
      'LuaRules/Utilities/data03_controlled_scenarios.lua':(ROOT/'lua/data03/controlled_scenarios.lua').read_text(),
      'bar_proof_common.lua':(ROOT/'lua/bar_proof_common.lua').read_text(),
      'LuaUI/Widgets/data03_controlled_probe_widget.lua':probe,
    }
    if production:
        for target, name in {
            'LuaRules/Gadgets/data02_production_fixture.lua': 'production_gadget.lua',
            'LuaUI/Widgets/data02_production_probe.lua': 'production_widget.lua',
            'data02_production_sample.lua': 'production_sample.lua',
        }.items():
            files[target] = (ROOT / 'lua/data02' / name).read_text()
    if ui_review:
        files['LuaUI/Widgets/data03_ui_review_widget.lua'] = (ROOT / 'lua/data03/ui_review_widget.lua').read_text()
    manifest={'status':'prepared_not_engine_executed','fixture_version':FIXTURE_VERSION,'opt_in':'data03fixture=1 in startscript; absent means disabled; parent modoptions.lua inherited','requires':['fresh non-replay local sandbox','teams 0 and 2 allied, team 1 enemy','data03fixture=1','pinned BAR dependency and map','engine launch compatibility and terrain inspection'],
      'training_data':False,'controlled_scenarios_passed':False,
      'file_sha256':{name:hashlib.sha256(data.encode()).hexdigest() for name,data in files.items()}}
    output.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(output,'x',compression=zipfile.ZIP_DEFLATED) as archive:
        members=dict(files)
        members['data03_manifest.json']=json.dumps(manifest,indent=2)+'\n'
        for name,data in members.items():
            info=zipfile.ZipInfo(name,date_time=(1980,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED;info.external_attr=0o644 << 16
            archive.writestr(info,data)
    return manifest


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args();package(args.out);print('Prepared sandbox overlay:',args.out,'(not engine validated)')

if __name__=='__main__':main()
