function gadget:GetInfo()
    return {name = 'DATA02 Production Fixture', enabled = true, layer = 100001}
end

if not gadgetHandler:IsSyncedCode() or tostring(Spring.GetModOptions().data02production) ~= '1' then
    return false
end

local Proof = VFS.Include('bar_proof_common.lua')
local Production = VFS.Include('data02_production_sample.lua')
local factory

local function enqueue(count)
    -- BAR interprets a shifted production order as a larger purchase.
    for _ = 1, count do Spring.GiveOrderToUnit(factory, -UnitDefNames.armrock.id, {}, {}) end
end

function gadget:GameFrame(frame)
    if frame == 100 then
        local x, z = 800, Game.mapSizeZ / 2 + 512
        factory = assert(Spring.CreateUnit('armlab', x, Spring.GetGroundHeight(x, z), z, 0, 0))
    elseif frame == 200 then
        enqueue(3)
    elseif frame == 350 then
        local _, maxHealth = Spring.GetUnitHealth(factory)
        Spring.SetUnitHealth(factory, {paralyze = 3 * maxHealth})
    elseif frame == 450 then
        enqueue(13)
    elseif frame == 510 then
        enqueue(4)
    end
    if Production.checkpoints[frame] then
        Spring.Echo('DATA02_PRODUCTION_JSON '..Proof.json(Production.sample(factory, frame, true)))
    end
end
