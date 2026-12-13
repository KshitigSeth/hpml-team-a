local M = {}
M.relation_frame = 630
M.checkpoints = {
    [150] = 'idle', [270] = 'active_start', [300] = 'active_end',
    [390] = 'blocked_start', [420] = 'blocked_end',
    [480] = 'exact_cap', [540] = 'over_cap',
}

function M.sample(unitID, frame, auditOnly)
    local function commands(getter, limit)
        if getter then return getter(unitID, limit) end
    end
    local activeBuild = Spring.GetUnitIsBuilding(unitID)
    local _, _, paralyze = Spring.GetUnitHealth(unitID)
    local _, stunned = Spring.GetUnitIsStunned(unitID)
    local progress
    if activeBuild then
        local _, amount = Spring.GetUnitIsBeingBuilt(activeBuild)
        progress = amount
    end
    return {
        auditOnly = auditOnly, frame = frame, checkpoint = M.checkpoints[frame], unitID = unitID,
        team = Spring.GetUnitTeam(unitID), stunned = stunned, paralyze = paralyze,
        activeBuild = activeBuild, buildProgress = progress,
        unitCommands = commands(Spring.GetUnitCommands, 16),
        unitCommandCount = Spring.GetUnitCommandCount and Spring.GetUnitCommandCount(unitID),
        factoryCommands = commands(Spring.GetFactoryCommands, 16),
        factoryCommandCount = Spring.GetFactoryCommandCount and Spring.GetFactoryCommandCount(unitID),
        fullUnitCommands = auditOnly and commands(Spring.GetUnitCommands, -1) or nil,
        fullFactoryCommands = auditOnly and commands(Spring.GetFactoryCommands, -1) or nil,
    }
end

function M.relation(unitID, frame, auditOnly)
    local sample = M.sample(unitID, frame, auditOnly)
    local los = Spring.GetUnitLosState(unitID, 0, false)
    sample.lineOfSight = los and los.los == true
    return sample
end

return M
