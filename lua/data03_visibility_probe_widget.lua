function widget:GetInfo()
  return {name='DATA03 Restricted Visibility Probe',desc='Experimental read-team replay audit; no game orders',author='HPML Team A',layer=-1000000,enabled=true}
end
local U=VFS.Include('bar_proof_common.lua',nil,VFS.RAW_FIRST)
local team=Spring.GetConfigInt('Data03ViewTeam',0)
local last=Spring.GetConfigInt('Data03MaxFrame',6500)
local speed=Spring.GetConfigInt('Data03PlaybackSpeed',20)
local file,finished,pendingQuit,firstFrame,previousFrame,count=nil,false,false,nil,nil,0
local function write(value)
  assert(file:write(U.json(value),'\n'));assert(file:flush())
end
local function finish(ok,reason)
  if finished then return end
  write({kind='probe_completion',complete=ok,reason=reason,firstFrame=firstFrame,lastFrame=previousFrame,sampledFrames=count})
  assert(file:close());file=nil;finished=true;pendingQuit=true
end
function widget:Initialize()
  assert(Spring.IsReplay(),'Probe requires replay')
  file=assert(io.open('data03_restricted_view.jsonl','w'))
  Spring.SendCommands('specteam '..team)
  Spring.SendCommands('specfullview 0')
  local _,_,_,_,_,expectedAlly=Spring.GetTeamInfo(team,false)
  write({kind='probe_meta',viewTeam=team,expectedAllyTeam=expectedAlly,maxFrame=last,
    engine=Engine and Engine.version,gameVersion=Game.gameVersion,
    evidence='experimental restricted-spectator API capture; not controlled scenario validation',
    warning='API nil reasons and radar uncertainty require audit; never substitute spectator truth'})
end
function widget:GameFrame(frame)
  if finished then return end
  -- Startup or other UI initialization can reset the followed team after
  -- Initialize. Reapply once at frame zero, before reading any state.
  if count==0 and frame==0 then
    Spring.SendCommands('specteam '..team)
    Spring.SendCommands('specfullview 0')
  end
  local spec,fullView=Spring.GetSpectatingState()
  if not spec or fullView or Spring.GetMyTeamID()~=team then
    write({kind='probe_guard_failure',frame=frame,expectedTeam=team,
      readTeam=Spring.GetMyTeamID(),readAllyTeam=Spring.GetMyAllyTeamID(),
      spectating=spec,fullView=fullView})
    finish(false,'read-team guard failed');return
  end
  if previousFrame and frame~=previousFrame+1 then finish(false,'frame gap');return end
  if count==0 then
    if frame~=0 then finish(false,'missing frame zero');return end
    Spring.SendCommands('setspeed '..speed)
  end
  local ally=Spring.GetMyAllyTeamID()
  local _,_,_,_,_,expectedAlly=Spring.GetTeamInfo(team,false)
  if ally~=expectedAlly then finish(false,'ally-team guard failed');return end
  local units={}
  for _,id in ipairs(Spring.GetAllUnits()) do
    local x,y,z=Spring.GetUnitPosition(id)
    local hp,maxhp,paralyze,capture,build=Spring.GetUnitHealth(id)
    local unitTeam=Spring.GetUnitTeam(id)
    local queue
    if unitTeam==team then queue=Spring.GetUnitCommands(id,16) end
    units[#units+1]={id=id,teamID=unitTeam,defID=Spring.GetUnitDefID(id),
      position=x and {x,y,z},health=hp,maxHealth=maxhp,paralyze=paralyze,
      capture=capture,buildProgress=build,queue=queue,
      los=Spring.GetUnitLosState(id,ally,false),
      positionAvailable=x~=nil,healthAvailable=hp~=nil,teamAvailable=unitTeam~=nil,
      positionSource='restricted_spectator_GetUnitPosition'}
  end
  local resources={}
  for _,other in ipairs(Spring.GetTeamList()) do
    resources[tostring(other)]=U.resources(other)
  end
  write({kind='restricted_probe',frame=frame,phase='GameFrame',viewTeam=team,
    readTeam=Spring.GetMyTeamID(),readAllyTeam=ally,spectating=spec,fullView=fullView,
    units=units,resourcesByTeam=resources})
  count=count+1;firstFrame=firstFrame or frame;previousFrame=frame
  if frame>=last then finish(true,'requested endpoint') end
end
function widget:Update()
  if pendingQuit then pendingQuit=false;Spring.SendCommands('quitforce') end
end
function widget:Shutdown()
  if file and not finished then finish(false,'shutdown before endpoint') end
end
