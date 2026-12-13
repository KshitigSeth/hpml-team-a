function gadget:GetInfo()
 return {name='DATA03 Controlled Visibility Sandbox',desc='Explicit opt-in visibility fixture; NOT normal gameplay data',author='HPML Team A',layer=100000,enabled=true}
end
if not gadgetHandler:IsSyncedCode() then return false end
local options=Spring.GetModOptions()
if tostring(options.data03fixture)~='1' then return false end
local renderReview=tostring(options.data03uireview)=='1'
local controllerModule=VFS.Include('LuaRules/Utilities/data03_controlled_scenarios.lua')
local U=VFS.Include('bar_proof_common.lua')
local controller
local function audit(message)
 if not renderReview then Spring.Echo(message) end
end
function gadget:Initialize()
 if gadgetHandler.RegisterAllowCommand then
  gadgetHandler:RegisterAllowCommand(CMD.STOP)
 end
 -- IsReplay is unsynced-only. The launcher selects a fresh startscript and
 -- the unsynced probe rejects replay capture. Synced mutations must remain
 -- deterministic (including when an artificial sandbox demo is played back).
 local x,z=controllerModule.geometry(Game.mapSizeX,Game.mapSizeZ)
 local teams={};for _,id in ipairs(Spring.GetTeamList()) do teams[id]=true end
 assert(teams[0] and teams[1] and teams[2],'Fixture needs three teams')
 controller=controllerModule.new(Spring,{enabled=true,x=x,z=z,fireStateCommand=CMD.FIRE_STATE})
 audit('DATA03_SCENARIO_JSON '..U.json({kind='scenario_meta',artificial=true,trainingData=false,phase='synced GameFrame interventions; unsynced observation precedes main update',map=Game.mapName,engine=Engine.version,gameVersion=Game.gameVersion}))
end
local function auditQueues(frame,phase)
 local units={}
 for _,id in ipairs(Spring.GetTeamUnits(0)) do
  units[#units+1]={id=id,defID=Spring.GetUnitDefID(id),teamID=0,queue=Spring.GetUnitCommands(id,16)}
 end
 audit('DATA03_QUEUE_JSON '..U.json({kind='queue_audit',auditOnly=true,frame=frame,phase=phase,team=0,cap=16,units=units}))
end
-- BAR unpacks INSERT in-place before dispatching to registered gadgets.
function gadget:AllowCommand(id, def, team, cmd, params, options, tag, player, fromSynced, fromLua, fromInsert)
 local startupStop = team == 0 and cmd == CMD.STOP and fromInsert
     and fromInsert.alt and tag == 0 and #params == 0 and options.coded == 0
 if not startupStop then
  return true
 end
 local frame = Spring.GetGameFrame()
 if frame < 0 or frame >= 90 then
  return true
 end
 audit('DATA03_STARTUP_CONTROL_JSON '..U.json({
  frame=frame, unitID=id, defID=def, teamID=team, cmdID=cmd, params=params,
  action='blocked_insert_stop', auditOnly=true,
 }))
 return false
end

function gadget:UnitCommand(id,def,team,cmd,params,opts,tag,player,fromSynced,fromLua)
 if team~=0 then return end
 audit('DATA03_COMMAND_JSON '..U.json({kind='accepted_command',auditOnly=true,frame=Spring.GetGameFrame(),unitID=id,defID=def,teamID=team,cmdID=cmd,params=params,options=opts,tag=tag,playerID=player,fromSynced=fromSynced,fromLua=fromLua}))
end
function gadget:GameFrame(frame)
 auditQueues(frame,'before_controller')
 controller:step(frame)
 auditQueues(frame,'after_controller')
 if controller.started and frame%30==0 then
  local los,hp,position
  if controller.enemy then
   los=Spring.GetUnitLosState(controller.enemy,0,false)
   hp=Spring.GetUnitHealth(controller.enemy)
   local x,y,z=Spring.GetUnitPosition(controller.enemy);position=x and {x,y,z}
  end
  local ox,oy,oz=Spring.GetUnitPosition(controller.observer)
  local ax,ay,az=Spring.GetUnitPosition(controller.ally)
  audit('DATA03_SCENARIO_JSON '..U.json({kind='scenario_audit',auditOnly=true,frame=frame,phase=controller.phase or 'initial_hidden',expected=controller.expected or 'undetected',enemyID=controller.enemy,destroyedEnemyID=controller.destroyedEnemy,observerID=controller.observer,alliedObserverID=controller.ally,observerPosition=ox and {ox,oy,oz},alliedObserverPosition=ax and {ax,ay,az},health=hp,position=position,los=los}))
 end
end
