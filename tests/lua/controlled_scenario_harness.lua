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
controller:step(930);assert(units[controller.observer].x==2800 and units[controller.ally].x==1150)
local disabled=module.new(api,{enabled=false})
assert(not pcall(function()disabled:step(30)end));assert(sequence==4)
gadget={};gadgetHandler={IsSyncedCode=function()return true end}
Spring={GetModOptions=function()return {}end}
assert(dofile(root..'/lua/data03/controlled_visibility_gadget.lua')==false)
print('Controlled schedule and disabled-gadget guards passed; no engine visibility result claimed')
