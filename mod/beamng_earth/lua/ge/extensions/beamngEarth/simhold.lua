-- The mod's holds (the drop hold, core.lua; the edge guard, edgeguard.lua): the ground under the player is not there
-- yet, so nothing may move until it is. In single player the game's own pause (simTimeAuthority, what the pause key
-- does). In a BeamMP session that pause stopped every car on this player's screen, the other players' too, for the
-- seconds the ground took (BeamMP blocks the menu's pause requests but not this call): the 1.6.0 players' "multiplayer
-- freezing" (2026-10-23; a two-player test: a drop 2.5 km off the block held 3.4 s). There only our own car is held,
-- and the others drive on: its gravity off and its velocity zeroed (obj:setGravity, as core_environment sets it for
-- every car), so it stays where it is, visible and still the player's. (It was setActive 0, as vehicle pooling does:
-- the car came back invisible after teleports and rebases until the player switched cars and back, the user
-- 2026-10-23.)
local M = {}

-- What is held (BeamMP): vehicle id -> true, nil when nothing is. Only the player's own cars (M.own): the camera may be
-- on another player's, and a hold took that one, its gravity off on this screen, while the player's own fell.
local held = nil
local heldGravity = false   -- ... held with its gravity on (an edge hold: the car stands on loaded ground; M.tick)
local sent = 0              -- ticks since the gravity was last sent off
M.RESEND_TICKS = 15         -- (the weather sets every car's gravity again, and a car's reset does its own: M.tick)

function M.mpSession()
  local n = rawget(_G, 'MPCoreNetwork')
  return n ~= nil and n.isMPSession ~= nil and n.isMPSession() == true
end

local function sta() return rawget(_G, 'simTimeAuthority') end

-- Is veh the player's own? Single player: yes. BeamMP: MPVehicleGE.isOwn, or a car no player is known to own yet (just
-- spawned here: BeamMP learns the owner from the server a moment later).
-- (BeamMP's mod loaded but no session joined: isOwn is false for every car there.)
function M.own(veh)
  if not veh then return false end
  if type(rawget(_G, 'MPVehicleGE')) ~= 'table' then return true end
  return M.ownId(veh:getID())
end
function M.ownId(id)
  local mp = rawget(_G, 'MPVehicleGE')
  if type(mp) ~= 'table' or type(mp.isOwn) ~= 'function' then return true end
  local ok, v = pcall(mp.isOwn, id)
  if ok and v == true then return true end
  if type(mp.getVehicles) ~= 'function' then return false end
  local okA, all = pcall(mp.getVehicles)
  if not okA or type(all) ~= 'table' then return false end
  for _, o in pairs(all) do
    if type(o) == 'table' and o.gameVehicleID == id and o.ownerID then return false end
  end
  return true
end

-- The player's car: the one the camera follows if it is the player's own, else nil.
function M.ownVehicle()
  local veh = rawget(_G, 'getPlayerVehicle') and getPlayerVehicle(0)
  return veh and M.own(veh) and veh or nil
end

-- One of the player's own cars somewhere in the world (BeamMP, the camera on another player's), or nil.
function M.anyOwn()
  local mp = rawget(_G, 'MPVehicleGE')
  local all = rawget(_G, 'getAllVehicles')
  if type(mp) ~= 'table' or type(mp.isOwn) ~= 'function' or not all then return nil end
  for _, veh in ipairs(all()) do
    local ok, v = pcall(mp.isOwn, veh:getID())
    if ok and v == true then return veh end
  end
  return nil
end

local function byId(id)
  local get = rawget(_G, 'getObjectByID')
  return get and get(id) or nil
end

-- (a car held and deleted meanwhile is no hold any more: "paused" stayed true for good, and no guard acted again)
local function prune()
  if not held or not rawget(_G, 'getObjectByID') then return end
  for id in pairs(held) do if not byId(id) then held[id] = nil end end
  if next(held) == nil then held, heldGravity = nil, false end
end

-- Is the player held (ours, or the game paused)?
function M.paused()
  prune()
  if held then return true end
  local s = sta()
  return s and s.getPause and s.getPause() or false
end

local function still(veh)
  if veh.getRefNodeId and veh.applyClusterVelocityScaleAdd then
    veh:applyClusterVelocityScaleAdd(veh:getRefNodeId(), 0, 0, 0, 0)
  end
end

-- Hold (on) or let go: the game's pause, or in a BeamMP session the player's own car only.
-- keepGravity (BeamMP only): the car stands on loaded ground (the edge guard's hold), so its gravity stays on and its
-- velocity is zeroed every frame instead (M.tick). With gravity off a car whose springs were loaded rose off the road
-- ("car stopped, then floated slowly into the air", the 2026-12-21 two-player test at the HRBT). Gravity off is kept
-- for the holds over ground not there yet (a drop, a generation swap).
-- BeamMP with the camera on another player's car: one of the player's own cars instead. None: nothing is held (never the
-- game: that stops every player's car here); with no car at all the game pauses as before.
function M.pause(on, keepGravity)
  if on then
    if M.mpSession() then
      local cam = rawget(_G, 'getPlayerVehicle') and getPlayerVehicle(0)
      local veh = M.ownVehicle() or (cam and M.anyOwn())
      if veh and veh.queueLuaCommand then
        local id = veh:getID()
        if held and not held[id] then M.pause(false) end       -- (another car was held: let go first)
        heldGravity = keepGravity == true
        if not heldGravity then veh:queueLuaCommand('obj:setGravity(0)') end
        still(veh)
        held, sent = { [id] = true }, 0
        local s = sta()
        log('I', 'beamngEarth', 'BeamMP: our car held (the game runs on: paused ' ..
          tostring(s and s.getPause and s.getPause() or false) .. ')')
        return
      end
      if cam then return end
    end
    local s = sta()
    if s and s.pause then s.pause(true) end
    return
  end
  if held then
    local env = rawget(_G, 'core_environment')
    local g = env and env.getGravity and env.getGravity() or -9.81
    for id in pairs(held) do
      local veh = byId(id)
      if veh and veh.queueLuaCommand and not heldGravity then
        veh:queueLuaCommand('obj:setGravity(' .. tostring(g) .. ')')
      end
    end
    held, heldGravity = nil, false
    log('I', 'beamngEarth', 'BeamMP: our car let go')
    return
  end
  local s = sta()
  if s and s.pause then s.pause(false) end
end

-- Our own car held (BeamMP), rather than the game paused?
function M.carHeld() prune(); return held ~= nil end

-- Every frame while held (core.lua): the car is kept still (its velocity zeroed: the player's throttle cannot drive it
-- off the edge meanwhile). One held with its gravity off has that sent again a few times a second: the weather's
-- gravity (core_environment.setGravity goes to every car) or a reset gave it back, and the car fell out of the hold.
function M.tick()
  prune()
  if not held then return end
  sent = sent + 1
  local again = not heldGravity and sent >= M.RESEND_TICKS
  if again then sent = 0 end
  for id in pairs(held) do
    local veh = byId(id)
    if veh then
      if again and veh.queueLuaCommand then veh:queueLuaCommand('obj:setGravity(0)') end
      still(veh)
    end
  end
end

-- The level or the mod ends: a car still held gets its gravity back. (The game's pause is let go by who took it.)
function M.reset() if held then M.pause(false) end end

return M
