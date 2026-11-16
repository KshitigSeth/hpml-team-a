function widget:GetInfo()
  return {name='BAR State Command Proof Widget',desc='Read-only earlier-frame state and per-unit command proof',
    author='Ali Janati',layer=-1000000,enabled=true}
end
local MAX_FRAME=Spring.GetConfigInt('BarProofMaxFrame',1800)
local START_FRAME=Spring.GetConfigInt('BarProofStartFrame',0)
local FORMAT=Spring.GetConfigInt('BarProofCaptureFormat',0)
local FLUSH_FRAMES=Spring.GetConfigInt('BarProofFlushFrames',FORMAT==0 and 1 or 300)
local PROFILE=Spring.GetConfigInt('BarProofProfile',0)==1
local GC_STEP=Spring.GetConfigInt('BarProofGCStepKB',(FORMAT==1 or FORMAT>=3) and 1024 or 0)
local MAX_EVENTS=Spring.GetConfigInt('BarProofMaxEvents',2000)
local FULL_MATCH=Spring.GetConfigInt('BarProofFullMatch',0)==1
local AUTO_QUIT=Spring.GetConfigInt('BarProofAutoQuit',0)==1
local U=VFS.Include('bar_proof_common.lua',nil,VFS.RAW_FIRST)
local C=(FORMAT==1 or FORMAT>=3) and VFS.Include('bar_capture_compact.lua',nil,VFS.RAW_FIRST)
local B=FORMAT>=3 and VFS.Include('bar_capture_native.lua',nil,VFS.RAW_FIRST)
local writer=B and B.new(U,C.fields,300,FORMAT==4) or (C and C.new(U,300))
local stateName=FORMAT>=3 and 'bar_state_frames.native.bin' or (FORMAT==1 and 'bar_state_frames.compact.jsonl' or 'bar_state_frames.jsonl')
local profile={query_seconds=0,encode_seconds=0,write_seconds=0,flush_seconds=0,
  diagnostic_seconds=0,gc_seconds=0,gc_collections=0,flushes=0,state_bytes=0,
  capture_format=FORMAT,flush_frames=FLUSH_FRAMES,gc_step_kib=GC_STEP}
local windowStart,gcBase
local function timer() if PROFILE then return Spring.GetTimer() end end
local function elapsed(t) if t then return Spring.DiffTimers(Spring.GetTimer(),t) end;return 0 end
local file,stateFile,sequence = nil,nil,0
local sampleFrames,firstSample,lastSample,gaps=0,nil,nil,0
local requestedSpeed=Spring.GetConfigInt('BarProofPlaybackSpeed',1)
local speedRequested,finished,pendingQuit=false,false,false
local current,previous={},{}
local skippedVisibility,eventsDropped=0,0
local observedGameOverFrame,observedWinners
local function emit(record)
  local t=timer()
  assert(file:write(U.json(record),'\n'))
  if FLUSH_FRAMES==1 then assert(file:flush()) end
  -- Large per-unit callbacks stay in the audit file, not repeated in engine logs.
  if record.kind~='command' and record.kind~='unit_destroyed' then
    Spring.Echo('BAR_PROOF_WIDGET_JSON '..U.json(record))
  end
  profile.diagnostic_seconds=profile.diagnostic_seconds+elapsed(t)
end
local function flush()
  local t=timer();assert(stateFile:flush());assert(file:flush())
  profile.flush_seconds=profile.flush_seconds+elapsed(t);profile.flushes=profile.flushes+1
end
local function writeState(encoded)
  local t=timer();assert(stateFile:write(encoded))
  profile.write_seconds=profile.write_seconds+elapsed(t);profile.state_bytes=profile.state_bytes+#encoded
end
local function closeFiles()
  if stateFile then assert(stateFile:close());stateFile=nil end
  if file then assert(file:close());file=nil end
end
local function finish(reason,gameOverFrame,winners)
  if finished then return end
  finished=true
  emit({kind='cadence',sampledFrames=sampleFrames,firstFrame=firstSample,lastFrame=lastSample,
    gapCount=gaps,expectedSimulationHz=30,stateFile=stateName,
    phase='GameFrame before main simulation update'})
  emit({kind='completion',reason=reason,gameOverFrame=gameOverFrame,winners=winners,
    firstFrame=firstSample,lastFrame=lastSample,sampledFrames=sampleFrames,gapCount=gaps,
    skippedVisibilityFrames=skippedVisibility,diagnosticEvents=sequence,
    diagnosticEventsDropped=eventsDropped,maxEvents=MAX_EVENTS,fullMatch=FULL_MATCH,
    complete=reason=='game_over' and skippedVisibility==0 and firstSample==0 and gaps==0})
  closeFiles()
  if PROFILE then
    profile.window_seconds=elapsed(windowStart);profile.first_frame=firstSample;profile.last_frame=lastSample
    profile.frames=sampleFrames;profile.reason=reason
    local p=assert(io.open('capture_profile.json','w'));assert(p:write(U.json(profile),'\n'));assert(p:close())
  end
  pendingQuit=AUTO_QUIT
end
function widget:Initialize()
  assert(Spring.IsReplay(),'Exporter requires a replay')
  file=assert(io.open('bar_state_command_widget.jsonl','w'))
  stateFile=assert(io.open(stateName,FORMAT>=3 and 'wb' or 'w'))
  if FLUSH_FRAMES>1 then assert(stateFile:setvbuf('full',1024*1024));assert(file:setvbuf('full',1024*1024)) end
  if writer then writeState(writer:header()) end
  Spring.SendCommands('specfullview 1')
  emit({kind='meta',exporter='unsynced widget earlier-frame fallback',fps=30,
    engine=Engine and Engine.version,gameVersion=Game.gameVersion,maxFrame=MAX_FRAME,
    maxEvents=MAX_EVENTS,fullMatch=FULL_MATCH,playbackSpeed=requestedSpeed,
    captureFormat=FORMAT,startFrame=START_FRAME,
    audit='diagnostics are privileged spectator evidence, never player inputs'})
end
function widget:GameFrame(frame)
  if finished then return end
  if not speedRequested and requestedSpeed>1 then
    speedRequested=true
    Spring.SendCommands('setspeed '..tostring(requestedSpeed))
  end
  if frame>MAX_FRAME then finish('frame_limit',observedGameOverFrame,observedWinners);return end
  if frame<START_FRAME then return end
  local spec,fullView=Spring.GetSpectatingState()
  if not (spec and fullView) then skippedVisibility=skippedVisibility+1;return end
  if GC_STEP>0 then
    local t=timer()
    if not gcBase then
      profile.lua_kib_before_start_gc=collectgarbage('count')
      collectgarbage('collect');gcBase=collectgarbage('count')
      profile.lua_kib_after_start_gc=gcBase;profile.start_gc_seconds=elapsed(t)
    else
      collectgarbage('step',GC_STEP)
      if collectgarbage('count')>gcBase+65536 then
        collectgarbage('collect');profile.gc_collections=profile.gc_collections+1
      end
      profile.gc_seconds=profile.gc_seconds+elapsed(t)
    end
  end
  if lastSample and frame~=lastSample+1 then gaps=gaps+1 end
  sampleFrames=sampleFrames+1;firstSample=firstSample or frame;lastSample=frame
  if not windowStart then windowStart=timer() end
  previous=current;current={}
  if FORMAT==1 or FORMAT>=3 then
    local t=timer();local views=C.collect(U,Spring.GetTeamList(),Spring.GetAllUnits())
    profile.query_seconds=profile.query_seconds+elapsed(t)
    for _,v in ipairs(views) do current[v.teamID]={frame=frame} end
    t=timer();local encoded=writer:encode(frame,views);profile.encode_seconds=profile.encode_seconds+elapsed(t)
    writeState(encoded)
  elseif FORMAT==0 then
   local t=timer();local all=Spring.GetAllUnits();profile.query_seconds=profile.query_seconds+elapsed(t)
   for _,team in ipairs(Spring.GetTeamList()) do
    local _,_,_,_,_,ally=Spring.GetTeamInfo(team,false)
    if ally then
      t=timer();current[team]={frame=frame,state=U.conservativeView(team,ally,all)}
      profile.query_seconds=profile.query_seconds+elapsed(t)
      t=timer();local encoded=U.json({kind='state',phase='GameFrame',frame=frame,timeSeconds=frame/30,
        viewTeam=team,state=current[team].state})..'\n'
      profile.encode_seconds=profile.encode_seconds+elapsed(t);writeState(encoded)
    end
  end
  end
  if sampleFrames%FLUSH_FRAMES==0 then flush() end
  if frame==MAX_FRAME then
    if FULL_MATCH and observedGameOverFrame then
      finish('game_over',observedGameOverFrame,observedWinners)
    elseif not FULL_MATCH then finish('frame_limit') end
  end
end
function widget:UnitCommand(unitID,unitDefID,unitTeam,cmdID,params,opts,tag,playerID,fromSynced,fromLua)
  if finished or Spring.GetGameFrame()>MAX_FRAME or Spring.GetGameFrame()<START_FRAME or FORMAT==2 then return end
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
  if not finished and Spring.GetGameFrame()>=START_FRAME and FORMAT~=2 then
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
