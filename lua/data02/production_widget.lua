function widget:GetInfo()
    return {name = 'DATA02 Production Probe', enabled = true, layer = -999999}
end

if tostring(Spring.GetModOptions().data02production) ~= '1' then return false end

local Proof = VFS.Include('bar_proof_common.lua')
local Production = VFS.Include('data02_production_sample.lua')

function widget:Initialize()
    assert(not Spring.IsReplay(), 'Artificial production sandbox only')
end

function widget:GameFrame(frame)
    if not Production.checkpoints[frame] then return end
    local spec, fullView = Spring.GetSpectatingState()
    assert(not spec and not fullView and Spring.GetMyTeamID() == 0, 'Active-player scope required')
    for _, unitID in ipairs(Spring.GetTeamUnits(0)) do
        if Spring.GetUnitDefID(unitID) == UnitDefNames.armlab.id then
            Spring.Echo('DATA02_PRODUCTION_JSON '..Proof.json(Production.sample(unitID, frame, false)))
        end
    end
end
