local root=arg[1]
local module=dofile(root..'/lua/data03/controlled_scenarios.lua')
local units={};local sequence=0;local destroyed=0
local api={
 GetAllUnits=function()return {}end,
 AreTeamsAllied=function(a,b)return a==b or (a==0 and b==2)end,
 GetGroundHeight=function()return 0 end,
 CreateUnit=function(name,x,y,z,facing,team)
  sequence=sequence+1;units[sequence]={x=x,z=z,team=team,name=name,sensors={}};return sequence
 end,
 SetUnitPosition=function(id,x,z)assert(units[id]);units[id].x=x;units[id].z=z end,
 SetUnitHealth=function(id,value)units[id].health=value.health end,
 SetUnitSensorRadius=function(id,kind,radius)units[id].sensors[kind]=radius end,
 GiveOrderToUnit=function(id,cmd,params)assert(cmd==45 and params[1]==0)end,
 DestroyUnit=function(id)assert(units[id]);units[id]=nil;destroyed=destroyed+1 end,
}
local controller=module.new(api,{enabled=true,x=1000,z=2000,fireStateCommand=45})
controller:step(0);assert(sequence==0)
controller:step(30);assert(sequence==3 and units[controller.enemy].x==2800)
controller:step(90);assert(units[controller.enemy].x==1100)
controller:step(150);assert(units[controller.enemy].health==1234)
controller:step(210);assert(units[controller.enemy].x==1700)
controller:step(330);assert(units[controller.enemy].x==2800)
controller:step(450);assert(units[controller.enemy].x==1100)
controller:step(570);assert(units[controller.enemy].x==2800)
local old=controller.enemy
controller:step(690);assert(destroyed==1 and controller.enemy==nil)
controller:step(810);assert(controller.enemy~=old)
controller:step(900);assert(units[controller.observer].x==2800 and units[controller.ally].x==3600)
controller:step(990);assert(units[controller.observer].x==2800 and units[controller.ally].x==1150)
local disabled=module.new(api,{enabled=false})
assert(not pcall(function()disabled:step(30)end));assert(sequence==4)
gadget={};gadgetHandler={IsSyncedCode=function()return true end}
Spring={GetModOptions=function()return {}end}
assert(dofile(root..'/lua/data03/controlled_visibility_gadget.lua')==false)
print('Controlled schedule and disabled-gadget guards passed; no engine visibility result claimed')

-- Regression: real synced Spring does not expose IsReplay. Exercise the enabled
-- Initialize path, rather than only the disabled opt-in branch.
gadget={};local emitted={}
Spring={
 GetModOptions=function()return {data03fixture='1'}end,
 GetTeamList=function()return {0,1,2,3}end,
 Echo=function(line)emitted[#emitted+1]=line end,
}
Game={mapSizeX=3072,mapSizeZ=4096,mapName='Great Divide V1',gameVersion='0.2'}
Engine={version='2026.07.04'};CMD={FIRE_STATE=45}
VFS={Include=function(path)
 if path=='LuaRules/Utilities/data03_controlled_scenarios.lua' then return module end
 if path=='bar_proof_common.lua' then return dofile(root..'/lua/bar_proof_common.lua') end
 error('unexpected include '..path)
end}
assert(Spring.IsReplay==nil)
dofile(root..'/lua/data03/controlled_visibility_gadget.lua')
gadget:Initialize()
assert(#emitted==1 and emitted[1]:find('DATA03_SCENARIO_JSON ',1,true))
print('Enabled synced gadget initializes without unsynced-only APIs')

local x,z=module.geometry(3072,4096)
assert(x==128 and z==2048 and x+2600<=3072-128)
for _,offset in ipairs({0,100,150,700,1800,2600}) do
 assert(x+offset>=128 and x+offset<=3072-128)
end
assert(not pcall(function()module.geometry(2800,4096)end))
assert(not pcall(function()module.geometry(3072,200)end))
print('Pinned-map corridor fits; genuinely undersized maps rejected')

-- Queue diagnostics use synced reads and never change queue state.
Spring.GetTeamUnits=function(team)assert(team==0);return {99}end
Spring.GetUnitDefID=function(id)assert(id==99);return 52 end
Spring.GetUnitCommands=function(id,cap)assert(id==99 and cap==16);return {{id=0,params={},tag=1}}end
Spring.GetGameFrame=function()return 60 end
local before=#emitted
gadget:GameFrame(0)
assert(#emitted==before+2)
assert(emitted[before+1]:find('before_controller',1,true))
assert(emitted[before+2]:find('after_controller',1,true))
gadget:UnitCommand(99,52,0,0,{}, {coded=0},1,0,false,true)
assert(emitted[#emitted]:find('DATA03_COMMAND_JSON ',1,true))
assert(emitted[#emitted]:find('"fromSynced":false',1,true))
assert(emitted[#emitted]:find('"fromLua":true',1,true))
local n=#emitted;gadget:UnitCommand(98,52,1,0,{}, {},1,0,false,true);assert(#emitted==n)
print('Synced queue snapshots and accepted-command provenance recorded')

CMD.INSERT=1;CMD.STOP=0
Spring.GetGameFrame=function()return 58 end
assert(not gadget:AllowCommand(99,52,0,CMD.STOP,{}, {coded=0},0,0,true,false,{alt=true}))
assert(emitted[#emitted]:find('blocked_insert_stop',1,true))
assert(gadget:AllowCommand(99,52,1,CMD.STOP,{}, {coded=0},0,0,true,false,{alt=true}))
assert(gadget:AllowCommand(99,52,0,CMD.STOP,{}, {coded=0},0,0,true,false))
assert(gadget:AllowCommand(99,52,0,CMD.STOP,{10}, {coded=0},0,0,true,false,{alt=true}))
Spring.GetGameFrame=function()return 90 end
assert(gadget:AllowCommand(99,52,0,CMD.STOP,{}, {coded=0},0,0,true,false,{alt=true}))
local registered
gadgetHandler.RegisterAllowCommand=function(_,cmd)registered=cmd end
gadget:Initialize()
assert(registered==CMD.STOP)
