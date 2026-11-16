local root,out=arg[1],arg[2]
local frame,calls=0,0
local function ids()
  if frame==3 then return {1} end
  if frame==4 then return {1,3} end
  if frame==2 then return {2,1} end
  return {1,2}
end
Spring={
 GetUnitTeam=function(id) if id==1 and frame==2 then return 1 end;return id==1 and 0 or 1 end,
 GetTeamList=function() return {0,1,2} end,
 GetTeamInfo=function(team) return 0,0,0,0,0,team end,
 AreTeamsAllied=function(a,b) return a==b or (frame==4 and a<2 and b<2) end,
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
Engine={version='2026.07.04'}
local function pack(fmt,input)
 local values=type(input)=='table' and input or {input};local out={}
 for i,v in ipairs(values) do out[i]=string.pack(fmt,v) end
 return table.concat(out)
end
VFS={PackU32=function(v)return pack('<I4',v)end,PackF32=function(v)return pack('<f',v)end}
local B=dofile(root..'/lua/bar_capture_native.lua')
local native=B.new(U,C.fields,3,false);local fields=B.new(U,C.fields,3,true)
local nativeFile=assert(io.open(out..'/native.bin','wb'));nativeFile:write(native:header())
local fieldsFile=assert(io.open(out..'/fields.bin','wb'));fieldsFile:write(fields:header())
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
 nativeFile:write(native:encode(f,optimized));fieldsFile:write(fields:encode(f,optimized))
 for _,view in ipairs(original) do
  legacy:write(U.json({kind='state',phase='GameFrame',frame=f,timeSeconds=f/30,viewTeam=view.teamID,state=view}),'\n')
 end
end
legacy:close();compact:close()
nativeFile:close();fieldsFile:close()
local bad=C.collect(U,Spring.GetTeamList(),ids());bad[1].units[1].unexpected_field=1
assert(not pcall(function()fields:encode(8,bad)end),'unknown fields must not be silently discarded')
