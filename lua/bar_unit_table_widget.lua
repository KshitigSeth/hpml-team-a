-- Writes the engine's own unitDefID -> name table for the match being played back.
-- Read-only and separate from the capture widget, so existing captures are unaffected.
-- scripts/unit_registry.py predicts this table from the replay; `check-export`
-- compares the two. NOT YET RUN ON THE ENGINE as of 2026-11-20.
function widget:GetInfo()
  return {name='BAR Unit Table Export',desc='Dump unitDefID to unit name once at load',
    author='Team A',layer=-999999,enabled=true}
end

local function quote(s)
  return '"'..tostring(s):gsub('[%c"\\]',function(c) return string.format('\\u%04x',c:byte()) end)..'"'
end

function widget:Initialize()
  local rows={}
  for id,def in pairs(UnitDefs) do rows[#rows+1]={id,def.name} end
  table.sort(rows,function(a,b) return a[1]<b[1] end)
  local parts={}
  for i,row in ipairs(rows) do parts[i]=quote(row[1])..':'..quote(row[2]) end
  local file=assert(io.open('bar_unit_table.json','w'))
  assert(file:write('{"format":"bar-unit-table-v1","engine":',quote(Engine.version),
    ',"gameName":',quote(Game.gameName),',"gameVersion":',quote(Game.gameVersion),
    ',"count":',#rows,',"units":{',table.concat(parts,','),'}}\n'))
  assert(file:close())
  Spring.Echo('BAR_UNIT_TABLE_EXPORTED '..#rows)
  widgetHandler:RemoveWidget(self)
end
