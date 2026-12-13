#!/usr/bin/env python3
"""Prepare an isolated three-team controlled sandbox with passive NullAI teams.

Preparation is portable. Engine execution must use Linux x86-64. This NEVER
launches against a replay or reuses a capture directory.
"""
import argparse
import json
from pathlib import Path
import shutil
from package_controlled_visibility import package, FIXTURE_VERSION
from run_data01 import sha256
from controlled_visibility_spec import END_FRAME, CHECKPOINTS

ROOT=Path(__file__).resolve().parents[1]
NULL_AI='AI/Skirmish/NullAI/0.1/libSkirmishAI.so'
NULL_INTERFACE='AI/Interfaces/C/0.1/libAIInterface.so'
ARCHIVE_NAME='bar-data03-controlled-0.2.sdz'


def startscript(archive=ARCHIVE_NAME,seed=1701,port=8452,perspective="restricted_spectator",production=False,ui_review=False):
    if not archive or any(c in archive for c in ';{}\n\r') or '/' in archive or '\\' in archive:
        raise ValueError('archive must be a simple filename')
    if isinstance(seed,bool) or not isinstance(seed,int) or not 0<seed<=4294967295:raise ValueError('seed must be positive uint32')
    if isinstance(port,bool) or not isinstance(port,int) or not 1024<=port<=65535:raise ValueError('invalid loopback port')
    if perspective not in ('restricted_spectator','active_player'):raise ValueError('unknown perspective')
    if production and perspective != 'active_player':raise ValueError('production fixture requires the active-player view')
    if ui_review and (production or perspective != 'active_player'):
        raise ValueError('rendered review requires a separate active-player visibility fixture')
    spectator=int(perspective=='restricted_spectator')
    production_option = ' data02production=1;' if production else ''
    ui_option = ' data03uireview=1;' if ui_review else ''
    parts=[f'''[GAME]
{{
 MapName=Great Divide V1;
 GameType={archive};
 IsHost=1;
 HostIP=127.0.0.1;
 HostPort={port};
 MyPlayerName=DATA03Observer;
 NumPlayers=1;
 NumTeams=3;
 NumAllyTeams=2;
 StartPosType=3;
 FixedRNGSeed={seed};
 GameStartDelay=0;
 RecordDemo=1;
 [PLAYER0] {{Name=DATA03Observer; Spectator={spectator}; Team=0;}}
 [MODOPTIONS] {{data03fixture=1;{production_option}{ui_option}}}
 [ALLYTEAM0] {{NumAllies=0;}}
 [ALLYTEAM1] {{NumAllies=0;}}
''']
    ai_index=0
    for team,(ally,x,z,color) in enumerate(((0,500,500,'0 0.5 1'),(1,500,3500,'1 0 0'),(0,2500,3500,'0 1 0'))):
        parts.append(f' [TEAM{team}] {{TeamLeader=0; AllyTeam={ally}; Side=Armada; StartPosX={x}; StartPosZ={z}; RgbColor={color};}}\n')
        if team==0 and perspective=='active_player':continue
        parts.append(f' [AI{ai_index}] {{Name=DATA03Passive{team}; ShortName=NullAI; Version=0.1; Team={team}; Host=0;}}\n')
        ai_index+=1
    return ''.join(parts)+'}\n'


def prepare(engine,assets,out,seed=1701,port=8452,perspective="restricted_spectator",production=False,ui_review=False):
    engine,assets,out=(p.resolve() for p in (engine,assets,out))
    if out.exists():raise ValueError('output exists; choose a new isolated sandbox directory')
    for relative in ('spring-headless',NULL_AI,NULL_INTERFACE):
        if not (engine/relative).is_file():raise ValueError(f'missing engine component: {relative}')
    for directory in ('base','fonts'):
        if not (engine/directory).is_dir():raise ValueError(f'missing engine {directory}')
    for directory in ('maps','pool','packages'):
        if not (assets/directory).is_dir():raise ValueError(f'missing asset directory: {directory}')
    pins=json.loads((ROOT/'evidence/provenance.json').read_text())['files']
    files={'great_divide_v1.sd7':assets/'maps/great_divide_v1.sd7','game_package.sdp':assets/'packages/94e5ffea31d0f07f69e196472aeba83a.sdp'}
    for key,path in files.items():
        if sha256(path)!=pins[key]['sha256']:raise ValueError(f'input pin mismatch: {key}')
    script=startscript(seed=seed,port=port,perspective=perspective,production=production,ui_review=ui_review)
    out.mkdir(parents=True,exist_ok=False)
    data=out/'data';(data/'games').mkdir(parents=True);(data/'LuaUI/Config').mkdir(parents=True)
    for directory in ('base','fonts','AI'):(data/directory).symlink_to(engine/directory,target_is_directory=True)
    for directory in ('maps','pool','packages'):(data/directory).symlink_to(assets/directory,target_is_directory=True)
    overlay=data/'games'/ARCHIVE_NAME;overlay_manifest=package(overlay,production=production,ui_review=ui_review)
    settings = f'Data03ViewTeam = 0\nData03ActivePlayer = {int(perspective=="active_player")}\nData03MaxFrame = {END_FRAME}\nData03PlaybackSpeed = {1 if ui_review else 20}\nHangTimeout = 120\n'
    if ui_review:
        settings += 'Fullscreen = 0\nXResolutionWindowed = 1280\nYResolutionWindowed = 900\n'
        (data/'screenshots').mkdir()
    (data/'springsettings.cfg').write_text(settings)
    widget_order = ",['DATA02 Production Probe']=2" if production else ''
    if ui_review:
        widget_order = ",['DATA03 UI Review']=2"
    (data/'LuaUI/Config/BYAR.lua').write_text("return {allowUserWidgets=true,order={['DATA03 Restricted Visibility Probe']=1"+widget_order+"},data={}}\n")
    (out/'startscript.txt').write_text(script)
    sources=['scripts/prepare_controlled_visibility.py','scripts/package_controlled_visibility.py','scripts/controlled_visibility_spec.py','lua/data03/controlled_scenarios.lua','lua/data03/controlled_visibility_gadget.lua','lua/data03_visibility_probe_widget.lua','lua/bar_proof_common.lua']
    manifest={'status':'prepared_not_executed','artificial':True,'training_data':False,'schema_v1_approved':False,
      'engine_version':'2026.07.04','fixture_version':FIXTURE_VERSION,'perspective_mode':perspective,'seed':seed,'port':port,'end_frame':END_FRAME,
      'allied_teams':[0,2],'enemy_team':1,'passive_ai':'NullAI 0.1','required_review':'active-player/UI equivalence and consuming-team approval',
      'input_sha256':{key:sha256(path) for key,path in files.items()},
      'engine_component_sha256':{relative:sha256(engine/relative) for relative in ('spring-headless',NULL_AI,NULL_INTERFACE)},
      'overlay_sha256':sha256(overlay),'startscript_sha256':sha256(out/'startscript.txt'),
      'source_sha256':{name:sha256(ROOT/name) for name in sources},'overlay_files':overlay_manifest['file_sha256'],
      'checkpoints':[dict(phase=name,frame=frame,expected=expected) for name,frame,expected in CHECKPOINTS]}
    if production:
        manifest['production_fixture'] = True
    if ui_review:
        manifest['rendered_review'] = True
        manifest['source_sha256']['lua/data03/ui_review_widget.lua'] = sha256(ROOT/'lua/data03/ui_review_widget.lua')
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    return manifest


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--engine',type=Path,required=True);p.add_argument('--assets',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--perspective',choices=['restricted_spectator','active_player'],default='restricted_spectator');p.add_argument('--seed',type=int,default=1701);p.add_argument('--port',type=int,default=8452)
    p.add_argument('--ui-review', action='store_true', help='Prepare a rendered active-player fixture with audit messages suppressed')
    a=p.parse_args();prepare(a.engine,a.assets,a.out,a.seed,a.port,a.perspective,ui_review=a.ui_review);print('Prepared controlled sandbox:',a.out,'(not engine validated)')

if __name__=='__main__':main()
