-- Controlled sandbox scenario controller. NEVER install into a training replay.
-- Enabling data03fixture explicitly permits creating/moving/destroying test units.
local M={}
M.events={
 {frame=90,name='los_entry',action='near',expected='los'},
 {frame=150,name='hidden_health_intervention',action='health',expected='los_health_mask_unchanged'},
 {frame=210,name='los_to_radar',action='radar',expected='radar_only'},
 {frame=330,name='radar_exit',action='hidden',expected='undetected'},
 {frame=450,name='reacquisition',action='near',expected='los'},
 {frame=570,name='hide_before_death',action='hidden',expected='undetected'},
 {frame=690,name='outside_vision_death',action='destroy',expected='stale_player_memory'},
 {frame=810,name='new_enemy_after_death',action='recreate',expected='new_contact'},
 {frame=900,name='allied_vision_control',action='ally_control',expected='undetected'},
 {frame=990,name='allied_vision_only',action='ally',expected='shared_los'},
}
-- Largest intervention offset is 2600; retain a 128-world-unit boundary margin.
function M.geometry(width,height)
 local margin,maxOffset=128,2600
 assert(type(width)=='number' and type(height)=='number' and width>=maxOffset+2*margin and height>=2*margin,
  'DATA03 fixture corridor does not fit map: '..tostring(width)..' x '..tostring(height))
 return margin,height/2
end
function M.new(api,config)
 local c={api=api,config=config,started=false,enemy=nil,observer=nil,ally=nil}
 function c:move(id,distance)
  self.api.SetUnitPosition(id,self.config.x+distance,self.config.z)
 end
 function c:spawn(name,team,distance)
  local x,z=self.config.x+distance,self.config.z
  local id=assert(self.api.CreateUnit(name,x,self.api.GetGroundHeight(x,z),z,0,team),'fixture CreateUnit failed')
  for _,kind in ipairs({'los','airLos','radar','sonar','seismic','radarJammer','sonarJammer'}) do self.api.SetUnitSensorRadius(id,kind,0) end
  self.api.GiveOrderToUnit(id,self.config.fireStateCommand,{0},{})
  return id
 end
 function c:start()
  assert(self.config.enabled,'fixture must be explicitly enabled')
  assert(self.api.AreTeamsAllied(0,2) and not self.api.AreTeamsAllied(0,1),'fixture requires teams 0/2 allied against 1')
  -- Disable ordinary starting-unit sensors and firing; retain units so normal
  -- commander-death victory rules do not terminate the sandbox immediately.
  for _,id in ipairs(self.api.GetAllUnits()) do
   for _,kind in ipairs({'los','airLos','radar','sonar','seismic','radarJammer','sonarJammer'}) do self.api.SetUnitSensorRadius(id,kind,0) end
   self.api.GiveOrderToUnit(id,self.config.fireStateCommand,{0},{})
  end
  self.observer=self:spawn('armrad',0,0)
  self.ally=self:spawn('armrad',2,2600)
  self.enemy=self:spawn('armcom',1,1800)
  self.api.SetUnitSensorRadius(self.observer,'los',300)
  self.api.SetUnitSensorRadius(self.observer,'radar',1000)
  self.started=true
 end
 function c:step(frame)
  if frame==30 then self:start() end
  if not self.started then return end
  for _,event in ipairs(M.events) do
   if frame==event.frame then
    if event.action=='near' then self:move(self.enemy,100)
    elseif event.action=='health' then self.api.SetUnitHealth(self.enemy,{health=1234})
    elseif event.action=='radar' then self:move(self.enemy,700)
    elseif event.action=='hidden' then self:move(self.enemy,1800)
    elseif event.action=='destroy' then self.destroyedEnemy=self.enemy;self.api.DestroyUnit(self.enemy,false,true);self.enemy=nil
    elseif event.action=='recreate' then self.enemy=self:spawn('armcom',1,100)
    elseif event.action=='ally_control' then self:move(self.observer,1800)
    elseif event.action=='ally' then
     self:move(self.ally,150)
     self.api.SetUnitSensorRadius(self.ally,'los',300)
    end
    self.phase=event.name;self.expected=event.expected
   end
  end
 end
 return c
end
return M
