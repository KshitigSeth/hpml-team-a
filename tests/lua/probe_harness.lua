-- Run in a temporary directory; exercise live-probe guards without an engine.
local root,mode=arg[1],arg[2]
local followedTeam=0
widget={};VFS={RAW_FIRST=1,Include=function() return dofile(root..'/lua/bar_proof_common.lua') end}
Engine={version='fixture'};Game={gameVersion='fixture'}
Spring={
 GetConfigInt=function(name,default)
  if name=='Data03ActivePlayer' and mode=='controlled_player' then return 1 end
  if name=='Data03ViewTeam' and (mode=='team_reset' or mode=='team_stuck') then return 1 end
  if name=='Data03MaxFrame' then return 2 end
  if name=='Data03PlaybackSpeed' then return 1 end
  return default
 end,
 IsReplay=function() return mode~='controlled_player' and mode~='controlled_spectator' end,
 GetModOptions=function()return {data03fixture='1'}end,
 SendCommands=function(cmd)
  if mode=='controlled_player' and cmd:match('^spec') then error('active player must not receive spectator commands') end
  local requested=cmd:match('^specteam (%d+)$')
  if requested and mode~='team_stuck' then followedTeam=tonumber(requested) end
 end,
 GetSpectatingState=function() return mode~='controlled_player',mode=='fullview' end,
 GetMyTeamID=function() return followedTeam end,
 GetMyAllyTeamID=function() return 10+followedTeam end,
 GetTeamInfo=function(team) return nil,nil,nil,nil,nil,10+team end,
 GetAllUnits=function() return {7} end,
 GetUnitPosition=function() return 10,0,10 end,
 GetUnitHealth=function() return nil,nil,nil,nil,0.5 end,
 GetUnitTeam=function() return 1 end,
 GetUnitDefID=function() return 42 end,
 GetUnitLosState=function() return {los=true,radar=true,typed=true} end,
 GetUnitCommands=function() assert(followedTeam==1,'enemy queue must not be read');return {} end,
 GetTeamList=function() return {0,1} end,
 GetTeamResources=function(team)
  if team==1 then return nil end
  return 10,100,0,1,0,0.9,0,0,0
 end,
}
dofile(arg[3] or root..'/lua/data03_visibility_probe_widget.lua')
widget:Initialize()
if mode=='team_reset' then followedTeam=0 end
widget:GameFrame(0)
widget:GameFrame(mode=='gap' and 2 or 1)
widget:GameFrame(2)
widget:Update();widget:Shutdown()
