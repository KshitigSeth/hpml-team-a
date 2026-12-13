-- Use only in the isolated, rendered DATA-03 active-player sandbox.
function widget:GetInfo()
    return {name = 'DATA03 UI Review', enabled = true, layer = -2000000}
end

if tostring(Spring.GetModOptions().data03uireview) ~= '1' or Spring.IsReplay() then return false end

local checkpoints = {60, 120, 180, 240, 360, 480, 600, 720, 840, 930, 1020}
local nextShot = 1

function widget:GameFrame(frame)
    if frame ~= 30 and frame ~= 900 and frame ~= 990 then return end
    local x, z = 460, Game.mapSizeZ / 2
    if frame == 900 then x = 1850 end
    Spring.SetCameraTarget(x, Spring.GetGroundHeight(x, z), z, 0)
end

function widget:DrawScreen()
    local requested = checkpoints[nextShot]
    local frame = Spring.GetGameFrame()
    if not requested or frame < requested then return end
    local spectator, fullView = Spring.GetSpectatingState()
    assert(not spectator and not fullView and Spring.GetMyTeamID() == 0, 'Active-player scope required')
    local width, height = gl.GetViewSizes()
    local path = string.format('screenshots/data03-checkpoint-%04d-rendered-%04d.png', requested, frame)
    assert(gl.SaveImage(0, 0, width, height, path), 'Could not save rendered checkpoint')
    nextShot = nextShot + 1
end
