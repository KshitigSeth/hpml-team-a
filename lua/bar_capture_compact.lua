-- Lossless frame deltas. API results are shared only within one GameFrame.
local M = {}
M.fields={'buildProgress','capture','defID','health','id','los','maxHealth','paralyze','position','queue','teamID'}
local function same(a,b)
  if type(a)~=type(b) then return false end
  if type(a)~='table' then return a==b end
  for k,v in pairs(a) do if not same(v,b[k]) then return false end end
  for k in pairs(b) do if a[k]==nil then return false end end
  return true
end
local function copy(t)
  local result={};for k,v in pairs(t) do result[k]=v end;return result
end
function M.collect(U,teams,all)
  local owners,base,alliances,views={},{},{},{}
  for _,id in ipairs(all) do owners[id]=Spring.GetUnitTeam(id) end
  for _,team in ipairs(teams) do
    local _,_,_,_,_,ally=Spring.GetTeamInfo(team,false)
    if ally then
      local units={};alliances[team]={}
      for _,id in ipairs(all) do
        local owner=owners[id]
        local allied=alliances[team][owner]
        if allied==nil then
          allied=owner~=nil and Spring.AreTeamsAllied(team,owner) or false
          if owner~=nil then alliances[team][owner]=allied end
        end
        local los=Spring.GetUnitLosState(id,ally,false)
        if allied or (los and los.los) then
          if base[id]==nil then base[id]=U.unit(id,false,owner) or false end
          if base[id] then
            local u=copy(base[id]);u.los=los
            if owner==team then u.queue=Spring.GetUnitCommands(id,16) end
            units[#units+1]=u
          end
        end
      end
      views[#views+1]={teamID=team,allyTeamID=ally,resources=U.resources(team),units=units,
        visibility='allied plus current LOS only; radar-only and last-seen contacts omitted'}
    end
  end
  return views
end
local function array(U,values)
  local out={};for i,v in ipairs(values) do out[i]=U.json(v) end
  return '['..table.concat(out,',')..']'
end
function M.new(U,keyframeInterval)
  local writer={cache={},orders={},count=0}
  function writer:header()
    return U.json({format='bar-state-delta-v2',observation_hz=30,unit_fields=M.fields,
      keyframe_interval=keyframeInterval,visibility='allied plus current LOS only; radar-only and last-seen contacts omitted'})..'\n'
  end
  function writer:encode(frame,views)
    local keyframe=self.count%keyframeInterval==0
    if keyframe then self.cache={};self.orders={} end
    self.count=self.count+1
    local out={}
    for _,view in ipairs(views) do
      local team=view.teamID;local cache=self.cache[team] or {};self.cache[team]=cache
      local changed,removed,order,seen={},{},{},{}
      for i,u in ipairs(view.units) do
        local id=u.id;order[i]=id;seen[id]=true
        if not same(u,cache[id]) then
          local values,mask={},0
          for j,k in ipairs(M.fields) do
            if u[k]~=nil then mask=mask+2^(j-1) end
            values[j]=U.json(u[k])
          end
          changed[#changed+1]='['..U.json(mask)..','..table.concat(values,',')..']'
          cache[id]=u
        end
      end
      for _,id in ipairs(self.orders[team] or {}) do
        if not seen[id] then removed[#removed+1]=id;cache[id]=nil end
      end
      local encodedOrder='null'
      if not same(order,self.orders[team]) then encodedOrder=array(U,order);self.orders[team]=order end
      out[#out+1]='['..U.json(team)..','..U.json(view.allyTeamID)..','..U.json(view.resources)..','..
        encodedOrder..',['..table.concat(changed,',')..'],'..array(U,removed)..']'
    end
    return '['..U.json(frame)..','..tostring(keyframe)..',['..table.concat(out,',')..'],'..U.json(frame/30)..']\n'
  end
  return writer
end
return M
