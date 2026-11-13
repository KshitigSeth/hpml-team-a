function gadget:GetInfo()
 return {name='DATA03 Controlled Visibility Sandbox',desc='Explicit opt-in visibility fixture; NOT normal gameplay data',author='HPML Team A',layer=100000,enabled=true}
end
if not gadgetHandler:IsSyncedCode() then return false end
local options=Spring.GetModOptions()
if tostring(options.data03fixture)~='1' then return false end
local controllerModule=VFS.Include('LuaRules/Utilities/data03_controlled_scenarios.lua')
local U=VFS.Include('bar_proof_common.lua')
local controller
function gadget:Initialize()
 assert(not Spring.IsReplay(),'Controlled fixture must never mutate a replay')
 assert(Game.mapSizeX>4000 and Game.mapSizeZ>2000,'Select a sufficiently large pinned map and inspect terrain')
 local teams={};for _,id in ipairs(Spring.GetTeamList()) do teams[id]=true end
 assert(teams[0] and teams[1] and teams[2],'Fixture needs three teams')
 controller=controllerModule.new(Spring,{enabled=true,x=Game.mapSizeX/4,z=Game.mapSizeZ/2,fireStateCommand=CMD.FIRE_STATE})
 Spring.Echo('DATA03_SCENARIO_JSON '..U.json({kind='scenario_meta',artificial=true,trainingData=false,phase='synced GameFrame interventions; unsynced observation precedes main update',map=Game.mapName,engine=Engine.version,gameVersion=Game.gameVersion}))
end
function gadget:GameFrame(frame)
 controller:step(frame)
 if controller.started and frame%30==0 then
  local los
  if controller.enemy then los=Spring.GetUnitLosState(controller.enemy,0,false) end
  Spring.Echo('DATA03_SCENARIO_JSON '..U.json({kind='scenario_audit',auditOnly=true,frame=frame,phase=controller.phase or 'initial_hidden',expected=controller.expected or 'undetected',enemyID=controller.enemy,los=los}))
 end
end
