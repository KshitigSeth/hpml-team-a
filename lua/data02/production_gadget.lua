function gadget:GetInfo()
    return {name = 'DATA02 Production Fixture', enabled = true, layer = 100001}
end

if not gadgetHandler:IsSyncedCode() or tostring(Spring.GetModOptions().data02production) ~= '1' then
    return false
end

local Proof = VFS.Include('bar_proof_common.lua')
local Production = VFS.Include('data02_production_sample.lua')
local factory
local comparisonFactories = {}

local function enqueue(unitID, count)
    -- BAR interprets a shifted production order as a larger purchase.
    for _ = 1, count do Spring.GiveOrderToUnit(unitID, -UnitDefNames.armrock.id, {}, {}) end
end

local function createFactory(x, z, team)
    return assert(Spring.CreateUnit('armlab', x, Spring.GetGroundHeight(x, z), z, 0, team))
end

function gadget:GameFrame(frame)
    if frame == 100 then
        factory = createFactory(800, Game.mapSizeZ / 2 + 512, 0)
    elseif frame == 200 then
        enqueue(factory, 3)
    elseif frame == 350 then
        local _, maxHealth = Spring.GetUnitHealth(factory)
        Spring.SetUnitHealth(factory, {paralyze = 3 * maxHealth})
    elseif frame == 450 then
        enqueue(factory, 13)
    elseif frame == 510 then
        enqueue(factory, 4)
    elseif frame == 605 then
        local mid = Game.mapSizeZ / 2
        -- Use the corridor already verified by the DATA-03 LOS checkpoint.
        comparisonFactories = {createFactory(228, mid, 1), createFactory(240, mid - 140, 2)}
        for _, id in ipairs(comparisonFactories) do
            for _, sensor in ipairs({'los', 'airLos', 'radar', 'sonar', 'seismic', 'radarJammer', 'sonarJammer'}) do
                Spring.SetUnitSensorRadius(id, sensor, 0)
            end
            enqueue(id, 3)
        end
    elseif frame == Production.relation_frame then
        for _, id in ipairs(comparisonFactories) do
            Spring.Echo('DATA02_RELATION_JSON '..Proof.json(Production.relation(id, frame, true)))
        end
    elseif frame == 650 then
        for _, id in ipairs(comparisonFactories) do Spring.DestroyUnit(id, false, true) end
    end
    if Production.checkpoints[frame] then
        Spring.Echo('DATA02_PRODUCTION_JSON '..Proof.json(Production.sample(factory, frame, true)))
    end
end
