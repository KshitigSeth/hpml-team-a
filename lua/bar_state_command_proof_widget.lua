function widget:GetInfo()
  return {name='BAR State Command Proof Widget',desc='Read-only earlier-frame state and per-unit command proof',
    author='Ali Janati',layer=-1000000,enabled=true}
end
local MAX_FRAME=Spring.GetConfigInt('BarProofMaxFrame',1800)
local MAX_EVENTS=Spring.GetConfigInt('BarProofMaxEvents',2000)
local FULL_MATCH=Spring.GetConfigInt('BarProofFullMatch',0)==1
local AUTO_QUIT=Spring.GetConfigInt('BarProofAutoQuit',0)==1
local U=VFS.Include('bar_proof_common.lua',nil,VFS.RAW_FIRST)
local file,stateFile,sequence = nil,nil,0
local sampleFrames,firstSample,lastSample,gaps=0,nil,nil,0
local requestedSpeed=Spring.GetConfigInt('BarProofPlaybackSpeed',1)
local speedRequested,finished,pendingQuit=false,false,false
local current,previous={},{}
local skippedVisibility,eventsDropped=0,0
local observedGameOverFrame,observedWinners
local function emit(record)
  assert(file:write(U.json(record),'\n'))
  assert(file:flush())
  -- Large per-unit callbacks stay in the audit file, not repeated in engine logs.
  if record.kind~='command' and record.kind~='unit_destroyed' then
    Spring.Echo('BAR_PROOF_WIDGET_JSON '..U.json(record))
  end
end
local function closeFiles()
  if stateFile then assert(stateFile:close());stateFile=nil end
  if file then assert(file:close());file=nil end
end
local function finish(reason,gameOverFrame,winners)
  if finished then return end
  finished=true
  emit({kind='cadence',sampledFrames=sampleFrames,firstFrame=firstSample,lastFrame=lastSample,
    gapCount=gaps,expectedSimulationHz=30,stateFile='bar_state_frames.jsonl',
    phase='GameFrame before main simulation update'})
  emit({kind='completion',reason=reason,gameOverFrame=gameOverFrame,winners=winners,
    firstFrame=firstSample,lastFrame=lastSample,sampledFrames=sampleFrames,gapCount=gaps,
    skippedVisibilityFrames=skippedVisibility,diagnosticEvents=sequence,
    diagnosticEventsDropped=eventsDropped,maxEvents=MAX_EVENTS,fullMatch=FULL_MATCH,
    complete=reason=='game_over' and skippedVisibility==0 and firstSample==0 and gaps==0})
  closeFiles()
  pendingQuit=AUTO_QUIT
end
function widget:Initialize()
  assert(Spring.IsReplay(),'Exporter requires a replay')
  file=assert(io.open('bar_state_command_widget.jsonl','w'))
  stateFile=assert(io.open('bar_state_frames.jsonl','w'))
  Spring.SendCommands('specfullview 1')
  emit({kind='meta',exporter='unsynced widget earlier-frame fallback',fps=30,
    engine=Engine and Engine.version,gameVersion=Game.gameVersion,maxFrame=MAX_FRAME,
    maxEvents=MAX_EVENTS,fullMatch=FULL_MATCH,playbackSpeed=requestedSpeed,
    audit='diagnostics are privileged spectator evidence, never player inputs'})
end
function widget:GameFrame(frame)
  if finished then return end
  if not speedRequested and requestedSpeed>1 then
    speedRequested=true
    Spring.SendCommands('setspeed '..tostring(requestedSpeed))
  end
  if frame>MAX_FRAME then finish('frame_limit',observedGameOverFrame,observedWinners);return end
  local spec,fullView=Spring.GetSpectatingState()
  if not (spec and fullView) then skippedVisibility=skippedVisibility+1;return end
  if lastSample and frame~=lastSample+1 then gaps=gaps+1 end
  sampleFrames=sampleFrames+1;firstSample=firstSample or frame;lastSample=frame
  previous=current;current={}
  local all=Spring.GetAllUnits()
  for _,team in ipairs(Spring.GetTeamList()) do
    local _,_,_,_,_,ally=Spring.GetTeamInfo(team,false)
    if ally then
      current[team]={frame=frame,state=U.conservativeView(team,ally,all)}
      assert(stateFile:write(U.json({kind='state',phase='GameFrame',frame=frame,timeSeconds=frame/30,
        viewTeam=team,state=current[team].state}), '\n'))
    end
  end
  assert(stateFile:flush())
  if frame==MAX_FRAME then
    if FULL_MATCH and observedGameOverFrame then
      finish('game_over',observedGameOverFrame,observedWinners)
    elseif not FULL_MATCH then finish('frame_limit') end
  end
end
function widget:UnitCommand(unitID,unitDefID,unitTeam,cmdID,params,opts,tag,playerID,fromSynced,fromLua)
  if finished or Spring.GetGameFrame()>MAX_FRAME then return end
  if sequence>=MAX_EVENTS then eventsDropped=eventsDropped+1;return end
  sequence=sequence+1
  local issuerTeam
  if playerID and playerID>=0 then
    local _,_,_,team=Spring.GetPlayerInfo(playerID,false)
    issuerTeam=team
  end
  local viewTeam=issuerTeam or unitTeam
  local frame=Spring.GetGameFrame()
  local before=current[viewTeam]
  if before and before.frame>=frame then before=previous[viewTeam] end
  emit({kind='command',phase='UnitCommand',frame=frame,timeSeconds=frame/30,sequence=sequence,
    stateFrame=before and before.frame,
    missingPreState=not before,viewTeam=viewTeam,
    command=U.command(unitID,unitDefID,unitTeam,cmdID,params,opts,tag,playerID,fromSynced,fromLua),
    timing='snapshot strictly earlier simulation frame; callback before queue mutation; not proof of acceptance'})
end
function widget:UnitDestroyed(unitID,unitDefID,unitTeam)
  if not finished then
    emit({kind='unit_destroyed',frame=Spring.GetGameFrame(),unitID=unitID,
      unitDefID=unitDefID,unitTeam=unitTeam,auditOnly=true})
  end
end
function widget:GameOver(winners)
  observedGameOverFrame=Spring.GetGameFrame();observedWinners=winners
  if not finished then
    emit({kind='game_over',frame=observedGameOverFrame,winners=winners,auditOnly=true})
    if FULL_MATCH and lastSample==MAX_FRAME then
      finish('game_over',observedGameOverFrame,winners)
    end
  end
end
function widget:Update()
  if pendingQuit then pendingQuit=false;Spring.SendCommands('quitforce') end
end
function widget:Shutdown()
  if not finished and file then finish('shutdown') end
end
