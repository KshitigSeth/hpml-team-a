-- Execute the actual exporter helper against controlled Spring responses.
-- This is a Lua mock test, not a Recoil engine run.
local U = dofile('lua/bar_proof_common.lua')
local scenario, units = {}, {}
local calls = {}
Spring = {
  GetUnitTeam = function(id) return units[id].team end,
  AreTeamsAllied = function(a,b) return a==b or b==2 end,
  GetUnitLosState = function(id, ally)
    assert(ally==10, 'wrong observing ally-team')
    return units[id].los or {los=false,radar=false,typed=false}
  end,
  GetUnitPosition = function(id)
    calls.position=(calls.position or 0)+1
    if units[id].noPosition then return nil end
    return table.unpack(units[id].position or {100,0,100})
  end,
  GetUnitHealth = function(id) return units[id].health or 100,100,0,0,1 end,
  GetUnitDefID = function(id) return units[id].defID or 42 end,
  GetUnitCommands = function(id,cap)
    calls.queue=(calls.queue or 0)+1
    assert(units[id].team==0, 'non-own queue requested')
    assert(cap==16)
    return {}
  end,
  GetTeamResources = function(team,resource)
    assert(team==0, 'non-viewing team resources requested')
    return 10,100,0,1,0,0.9,0,0,0
  end,
}
local function run(name,input,check,requirement,status)
  units=input;calls={};local ids={}
  for id in pairs(units) do ids[#ids+1]=id end
  table.sort(ids)
  local view=U.conservativeView(0,10,ids)
  assert(check(view,calls), name..' current exporter regression')
  print(U.json({scenario=name,execution='mocked Spring API / actual conservativeView',
    assertion='passed',requirement=requirement,requirement_status=status,observation=view}))
  return view
end
run('enemy_hidden', {[7]={team=1,los={los=false,radar=false}}},
 function(v,c) return #v.units==0 and not c.position end,
 'Do not query hidden enemy exact position', 'satisfied_in_mock')
run('enemy_enters_los', {[7]={team=1,los={los=true,radar=true,typed=true}}},
 function(v) return #v.units==1 and v.units[1].id==7 and v.units[1].queue==nil end,
 'Include currently LOS-visible unit, suppress its queue', 'satisfied_in_mock')
run('enemy_radar_only', {[7]={team=1,los={los=false,radar=true,typed=false}}},
 function(v,c) return #v.units==0 and not c.position end,
 'Represent radar-only contact with player-scoped uncertainty', 'unsupported_current_exporter')
run('allied_without_local_los', {[8]={team=2,los={los=false,radar=false}}},
 function(v,c) return #v.units==1 and not c.queue end,
 'Allied-unit branch includes unit without own local LOS; validate actual shared-vision semantics in engine', 'engine_semantics_pending')
run('own_queue', {[9]={team=0,los={los=true,radar=true,typed=true}}},
 function(v,c) return #v.units==1 and c.queue==1 and v.units[1].queue~=nil end,
 'Own queue requested, never an enemy queue', 'satisfied_in_mock')
run('position_api_unavailable', {[7]={team=1,los={los=true},noPosition=true}},
 function(v) return #v.units==0 end,
 'Distinguish extraction failure/unavailable position from hidden contact', 'missing_reason_not_encoded')
local first=run('seen_before_exit', {[7]={team=1,los={los=true},position={1,0,1}}},
 function(v) return #v.units==1 end,'Establish observed location','satisfied_in_mock')
run('leaves_los_and_radar', {[7]={team=1,los={los=false,radar=false},position={900,0,900}}},
 function(v) return #v.units==0 end,
 'Keep last observed position with age; do not refresh from hidden location', 'memory_unsupported')
run('destroyed_outside_vision', {},function(v) return #v.units==0 end,
 'Do not infer observed death from privileged disappearance', 'no_memory_or_death_semantics')
run('reacquisition', {[7]={team=1,los={los=true},position={2,0,2}}},
 function(v) return v.units[1].position[1]==2 end,
 'Fresh LOS position after reacquisition', 'satisfied_in_mock')
local a=run('enemy_property_a', {[7]={team=1,los={los=true},health=100}},
 function(v) return v.units[1].health==100 end,'Audit per-property visibility','engine_semantics_pending')
local b=run('enemy_property_b', {[7]={team=1,los={los=true},health=17}},
 function(v) return v.units[1].health==17 end,'Audit per-property visibility','engine_semantics_pending')
assert(U.json(a)~=U.json(b))
print(U.json({scenario='enemy_health_noninterference_probe',execution='mocked actual exporter',
 assertion='observed_sensitivity',requirement_status='conditional_boundary_failure',
 explanation='If exact enemy health is hidden in a scenario, spectator health changes affect policy output. Whether health is actually hidden requires a pinned-engine/player-side fixture.'}))
