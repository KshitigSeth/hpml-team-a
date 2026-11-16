local root,out=arg[1],arg[2]
local frame,calls=0,0
local function ids()
  if frame==3 then return {1} end
  if frame==4 then return {1,3} end
  if frame==2 then return {2,1} end
  return {1,2}
end
Spring={
 GetUnitTeam=function(id) return id==1 and 0 or 1 end,
 GetTeamList=function() return {0,1,2} end,
 GetTeamInfo=function(team) return 0,0,0,0,0,team end,
 AreTeamsAllied=function(a,b) return a==b end,
 GetAllUnits=ids,
 GetUnitLosState=function(id,ally) return {los=ally<2 and not (frame==6 and ally==1 and id==1),radar=false} end,
 GetUnitPosition=function(id) calls=calls+1;return id+frame/10,0,3 end,
 GetUnitHealth=function(id) if frame==1 then return nil,100,0,0,1 end;return frame==5 and 0/0 or 42,100,0,0,1 end,
 GetUnitDefID=function(id) return id+100+(frame>=5 and 10 or 0) end,
 GetUnitCommands=function(id) return frame%2==0 and {} or {{id=10,params={id,frame},options={shift=true}}} end,
 GetTeamResources=function(team,kind) return 1+frame,100,0,3,2,0,0,0,0 end,
}
local U=dofile(root..'/lua/bar_proof_common.lua')
local C=dofile(root..'/lua/bar_capture_compact.lua')
local writer=C.new(U,2)
local legacy=assert(io.open(out..'/legacy.jsonl','w'))
local compact=assert(io.open(out..'/compact.jsonl','w'));compact:write(writer:header())
for f=0,7 do
 frame=f;calls=0;local original={}
 for _,team in ipairs(Spring.GetTeamList()) do
  original[#original+1]=U.conservativeView(team,team,ids())
 end
 local oldCalls=calls;calls=0
 local optimized=C.collect(U,Spring.GetTeamList(),ids())
 assert(U.json(original)==U.json(optimized),'changed observations at frame '..f)
 assert(calls<oldCalls,'unit queries were not shared')
 compact:write(writer:encode(f,optimized))
 for _,view in ipairs(original) do
  legacy:write(U.json({kind='state',phase='GameFrame',frame=f,timeSeconds=f/30,viewTeam=view.teamID,state=view}),'\n')
 end
end
legacy:close();compact:close()
