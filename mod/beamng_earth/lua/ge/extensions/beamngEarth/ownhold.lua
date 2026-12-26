-- The player's own parked cars held while there is no ground under them.
--
-- The terrain block follows the active car (in BeamMP the one the camera is on, another player's too). A car left
-- behind gets ground of its own (terrainpatch.lua), but that is made only once the block has left it, a second or more
-- later, and not at all when the server does not answer. A parked car fell through in that time and was still falling
-- minutes later (2026-12-23, two players in Dubai: the owner watched the other's car drive 490 m away). So each frame:
-- an own car nobody sits in, over no ground (terrainpatch.groundReady), stands still with its gravity off until the
-- ground is there, and is then let go, lifted if that ground came in a little above its lowest point.
local M = {}
local simhold = require('beamngEarth/simhold')

M.RESEND_TICKS = 15     -- the weather and a reset give a car its gravity back: sent off again this often (simhold.lua)
M.LIFT_MAX = 1.5        -- m: the most a car is lifted when let go
M.RAY_UP = 3            -- m above the car's middle the ray for the ground starts

local held = {}         -- vehicle id -> ticks since its gravity was sent off
local seen = {}

local function lift(veh)
  local ray = rawget(_G, 'castRayStatic')
  if not ray then return end
  local ob = veh:getSpawnWorldOOBB()
  local c, half = ob:getCenter(), ob:getHalfExtents()
  local bottom = c.z - math.abs(half.z)
  local len = M.RAY_UP + math.abs(half.z) + 1
  local d = ray(vec3(c.x, c.y, c.z + M.RAY_UP), vec3(0, 0, -1), len)
  if type(d) ~= 'number' or d >= len then return end
  local up = c.z + M.RAY_UP - d - bottom
  if up <= 0 or up > M.LIFT_MAX then return end
  local ref = veh:getRefNodeId()
  local n, p = veh:getNodePosition(ref), veh:getPosition()       -- (the node's place relative to the car's)
  veh:setClusterPosRelRot(ref, p.x + n.x, p.y + n.y, p.z + n.z + up + 0.05, 0, 0, 0, 1)
end

local function letGo(id, veh, ground)
  held[id] = nil
  if not veh then return end
  local env = rawget(_G, 'core_environment')
  local g = env and env.getGravity and env.getGravity() or -9.81
  if ground then pcall(lift, veh) end
  veh:queueLuaCommand('obj:setGravity(' .. tostring(g) .. ')')
  log('I', 'beamngEarth', 'own parked car ' .. tostring(id) .. ' let go' .. (ground and ': its ground is there' or ''))
end

-- Each frame (core.lua), after terrainpatch.update: foci collisionfoci.last, activeId the car the camera is on,
-- ready(x, y) terrainpatch.groundReady, own(id) simhold.ownId.
function M.update(foci, activeId, ready, own)
  for id in pairs(seen) do seen[id] = nil end
  for _, f in ipairs(foci or {}) do
    local id = f.id
    if id and f.kind == 'player' and not f.controlled and id ~= activeId then
      local veh = getObjectByID(id)
      if veh then
        local p = veh:getPosition()
        if not ready(p.x, p.y) and (held[id] or own(id)) then
          seen[id] = true
          local n = held[id]
          if not n then log('I', 'beamngEarth', 'own parked car ' .. tostring(id) .. ' held: no ground under it yet') end
          if not n or n >= M.RESEND_TICKS then
            veh:queueLuaCommand('obj:setGravity(0)')
            n = 0
          end
          held[id] = n + 1
          simhold.keepStill(veh, true)
        end
      end
    end
  end
  for id in pairs(held) do
    if not seen[id] then
      local veh = getObjectByID(id)
      local p = veh and veh:getPosition()
      letGo(id, veh, p and id ~= activeId and ready(p.x, p.y))
    end
  end
end

-- The level's end: gravity back to every car still held.
function M.reset() for id in pairs(held) do letGo(id, getObjectByID(id), false) end end

function M.held(id) return held[id] ~= nil end

return M
