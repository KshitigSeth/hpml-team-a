-- Pinned-engine native numeric packing. No game commands or extra observations.
local M={}
local LIMIT=8*1024*1024
local function same(a,b)
  if a==b then return true end
  if type(a)~=type(b) or type(a)~='table' then return false end
  for k,v in pairs(a) do if not same(v,b[k]) then return false end end
  for k in pairs(b) do if a[k]==nil then return false end end
  return true
end
local function arena()
  local b={tokens={},integers={},numbers={},strings={}}
  function b:reset() self.nt=0;self.ni=0;self.nn=0;self.ns=0 end
  function b:tag(t) self.nt=self.nt+1;self.tokens[self.nt]=t end
  function b:uint(n) self.ni=self.ni+1;self.integers[self.ni]=n;return self.ni end
  function b:array(n) self:tag('A');return self:uint(n) end
  function b:value(v)
    local t=type(v)
    if t=='nil' then self:tag('0')
    elseif t=='boolean' then self:tag(v and 'T' or 'F')
    elseif t=='number' then
      if v~=v or v==math.huge or v==-math.huge then self:tag('0');return end
      self:tag('N');self.nn=self.nn+1;self.numbers[self.nn]=v==0 and 0 or v
    elseif t=='string' then
      assert(#v<=LIMIT,'native string exceeds record limit')
      self:tag('S');self:uint(#v);self.ns=self.ns+1;self.strings[self.ns]=v
    elseif t=='table' then
      local n,count,isArray=#v,0,true
      for k in pairs(v) do
        count=count+1
        if type(k)~='number' or k<1 or k>n or k%1~=0 then isArray=false end
      end
      if isArray and n>0 then
        self:array(n);for i=1,n do self:value(v[i]) end
      else
        self:tag('O');self:uint(count)
        -- Object ordering is not part of JSON semantics; avoid per-object sorts.
        for k,value in pairs(v) do self:value(tostring(k));self:value(value) end
      end
    else error('unsupported native value type: '..t) end
  end
  function b:finish()
    for i=self.ni+1,#self.integers do self.integers[i]=nil end
    for i=self.nn+1,#self.numbers do self.numbers[i]=nil end
    local tokens=table.concat(self.tokens,'',1,self.nt)
    local strings=table.concat(self.strings,'',1,self.ns)
    local size=16+#tokens+4*self.ni+4*self.nn+#strings
    assert(size<=LIMIT,'native record exceeds 8 MiB; no data was truncated')
    local result=VFS.PackU32(size)..VFS.PackU32({#tokens,self.ni,self.nn,#strings})..tokens..
      (self.ni>0 and VFS.PackU32(self.integers) or '')..
      (self.nn>0 and VFS.PackF32(self.numbers) or '')..strings
    for i=self.nt+1,#self.tokens do self.tokens[i]=nil end
    for i=self.ns+1,#self.strings do self.strings[i]=nil end
    return result
  end
  return b
end
function M.new(U,fields,keyframeInterval,fieldDeltas)
  assert(VFS.PackF32 and VFS.PackU32,'native packing APIs are unavailable')
  assert(Engine and Engine.version=='2026.07.04','native capture requires the pinned engine')
  local bits,allowed={},{}
  for j,k in ipairs(fields) do bits[j]=2^(j-1);allowed[k]=true end
  local writer={cache={},orders={},count=0,buffer=arena(),values={}}
  function writer:header()
    local endian=VFS.PackU32(1):byte(1)==1 and 'little' or 'big'
    return U.json({format='bar-state-native-v1',observation_hz=30,unit_fields=fields,
      keyframe_interval=keyframeInterval,byte_order=endian,record_limit=LIMIT,
      number_contract='finite-engine-f32-null-nonfinite-positive-zero-v1',
      field_deltas=fieldDeltas,visibility='allied plus current LOS only; radar-only and last-seen contacts omitted',
      observation_contract='legacy-DATA01-audit-subset; not certified DATA03 policy input'})..'\n'
  end
  function writer:encode(frame,views)
    local keyframe=self.count%keyframeInterval==0
    if keyframe then self.cache={};self.orders={} end
    self.count=self.count+1
    local b=self.buffer;b:reset();b:array(4);b:value(frame);b:value(keyframe);b:array(#views)
    for _,view in ipairs(views) do
      local team=view.teamID;local cache=self.cache[team] or {};self.cache[team]=cache
      local priorOrder=self.orders[team] or {}
      local order,seen={},{}
      for i,u in ipairs(view.units) do order[i]=u.id;seen[u.id]=true end
      b:array(6);b:value(team);b:value(view.allyTeamID);b:value(view.resources)
      local orderChanged=not same(order,self.orders[team])
      if orderChanged then b:array(#order);for _,id in ipairs(order) do b:value(id) end;self.orders[team]=order
      else b:value(nil) end
      local changesSlot=b:array(0);local changes=0
      for _,u in ipairs(view.units) do
        local old=cache[u.id];local sets,deletes,n=0,0,0
        for k in pairs(u) do assert(allowed[k],'unversioned unit field: '..tostring(k)) end
        if fieldDeltas or not same(u,old) then
          for j,k in ipairs(fields) do
            local value,prior=u[k],old and old[k]
            if value==nil then
              if prior~=nil then deletes=deletes+bits[j] end
            elseif not fieldDeltas or not same(value,prior) then
              sets=sets+bits[j];n=n+1;self.values[n]=value
            end
          end
        end
        if sets~=0 or deletes~=0 then
          changes=changes+1;b:array(4);b:value(u.id);b:value(sets);b:value(deletes);b:array(n)
          for i=1,n do b:value(self.values[i]) end
          cache[u.id]=u
        end
      end
      b.integers[changesSlot]=changes
      local removedSlot=b:array(0);local removed=0
      for _,id in ipairs(priorOrder) do
        if not seen[id] then removed=removed+1;b:value(id);cache[id]=nil end
      end
      b.integers[removedSlot]=removed
    end
    b:value(frame/30)
    return b:finish()
  end
  return writer
end
return M
