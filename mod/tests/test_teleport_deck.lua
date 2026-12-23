-- luajit mod/tests/test_teleport_deck.lua
-- core.lua with a scripted server (as test_teleport_nocar.lua): a teleport onto a bridge puts the car on its deck once
-- that is solid (deckplace.lua; 2026-12-21, the Chesapeake Bay Bridge), and no teleport, hold or guard step acts on
-- another player's car, or stays on after the held car or the level is gone.
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
local S = dofile(dir .. '/stubs.lua')
require('beamngEarth/farfield').SPARE_MAX = 0
local framing = require('beamngEarth/framing')
local calls = S.calls

local wire, wireN = {}, 0
function jsonEncode(msg) wireN = wireN + 1; wire['k' .. wireN] = msg; return 'k' .. wireN end
function jsonDecode(s) return wire[s] end

------------------------------------------------------------------------------------------
-- no car; the free camera (core/camera.lua getPositionXYZ / getForwardXYZ / setPosRot). camLag: a setPosRot shows in
-- getPositionXYZ only that many frames later (the game may report the camera's move late)

local veh = nil
function getPlayerVehicle() return veh end
function getAllVehicles() return veh and { veh } or {} end
spawn = { safeTeleport = function(v, pos) S.count('safeTeleport'); v.pos = vec3(pos.x, pos.y, pos.z) end }
local freeCam = true
commands = { isFreeCamera = function() return freeCam end }
core_celestial = { setLocation = function() end }
local cam = { pos = vec3(40, -30, 1500), fx = 1, fy = 0, fz = 0, lag = 0, queue = {}, puts = {} }
local frameNo = 0
core_camera = {
  getPositionXYZ = function() return cam.pos.x, cam.pos.y, cam.pos.z end,
  getForwardXYZ = function() return cam.fx, cam.fy, cam.fz end,
  getFovDeg = function() return 65 end,
  setPosRot = function(_, x, y, z, qx, qy, qz, qw)
    S.count('camSetPosRot')
    cam.puts[#cam.puts + 1] = { frame = frameNo, x = x, y = y, z = z }
    cam.queue[#cam.queue + 1] = { due = frameNo + cam.lag, pos = vec3(x, y, z) }
  end,
}
local function cameraStep()
  local keep = {}
  for _, q in ipairs(cam.queue) do
    if q.due <= frameNo then cam.pos = q.pos else keep[#keep + 1] = q end
  end
  cam.queue = keep
end
-- the static collision: ground at groundAt(x, y, fromZ) (nil: a hole), a ray down from `from` meeting it (fromZ: a
-- tunnel's floor under the hill for a ray from inside the tube)
local groundAt = function() return nil end
function castRayStatic(from, dirv, len)
  if dirv.z > -0.5 then return len end         -- (nothing stands on it)
  local g = groundAt(from.x, from.y, from.z)
  if not g or g > from.z or from.z - g > len then return nil end
  return from.z - g
end
ui_imgui = setmetatable({ Begin = function() return true end, BoolPtr = function(v) return { [0] = v } end,
  DoublePtr = function(v) return { [0] = v } end, FloatPtr = function(v) return { [0] = v } end,
  Button = function() return false end }, { __index = function() return function() end end })
package.loaded['core/cameraUpdate'] = { onPreRender = function() return { main = { camData = { pos = vec3(), prevPos = vec3(),
  vehPos = vec3(), prevVehPos = vec3(), vel = vec3() }, finalCameraData = { pos = vec3() }, lastValidData = { pos = vec3() },
  vehicleCamerasCache = {}, globalCamerasCache = {} } } end }

------------------------------------------------------------------------------------------
-- fake luasocket + scripted server

local server = { inbox = framing.newReassembler(), sent = {}, toClient = '' }
local function serverSend(msg) server.toClient = server.toClient .. framing.encode(jsonEncode(msg)) end
local function received(typ)
  local r = {}
  for _, m in ipairs(server.sent) do if m.type == typ then r[#r + 1] = m end end
  return r
end
local function last(typ) local r = received(typ); return r[#r] end
math.randomseed(11)
package.preload['socket'] = function()
  local socket = {}
  function socket.gettime() return os.clock() end
  function socket.tcp()
    local c = {}
    function c:settimeout() end
    function c:connect() return 1 end
    function c:setoption() end
    function c:getpeername() return '127.0.0.1', 47613 end
    function c:close() end
    function c:send(data, i)
      server.inbox:feed(data:sub(i or 1))
      while true do
        local p = server.inbox:pop()
        if not p then break end
        server.sent[#server.sent + 1] = jsonDecode(p)
      end
      return #data
    end
    function c:receive()
      local k = math.min(#server.toClient, math.random(0, 40))
      local chunk = server.toClient:sub(1, k)
      server.toClient = server.toClient:sub(k + 1)
      return nil, 'timeout', chunk
    end
    return c
  end
  return socket
end

------------------------------------------------------------------------------------------

-- (its socket stands for a server already known as ours: test_net_server.lua tests how it is known)
require('beamngEarth/net').CHECK = false
local core = require('beamngEarth/core')
require('beamngEarth/statusbar').enabled = false
local wallNow = 0
core._governor().clock = function() return wallNow end
local function frame()
  frameNo = frameNo + 1
  wallNow = wallNow + 16
  core.onUpdate(0.05, 0.05)
  if veh then veh:physics() end
  cameraStep()
  core.onPreRender(0.05, 0.05)
end
local function frames(n) for _ = 1, n do frame() end end
local function pumpUntil(cond, max)
  for _ = 1, max or 400 do
    if cond() then return true end
    frame()
  end
  return cond()
end
local SQ = require('beamngEarth/follow').SQUARE_SIZE
local function terrainMsg(cx, cy, path, zBase)
  return { cx = cx, cy = cy, heightmap = path, size = 1024, squareSize = SQ, zBase = zBase or 1100, maxHeight = 3500 }
end
local function near(a, b, eps) return math.abs(a - b) <= (eps or 1e-6) end
local nAnchor = 0
-- a teleport's anchor ready: the commit; returns the request
local function answer(groundZ, extra)
  local req = last('prepare_anchor')
  nAnchor = nAnchor + 1
  local msg = { type = 'anchor_ready', requestId = req.requestId, anchorId = 10 + nAnchor, lat = req.lat, lon = req.lon,
    groundZ = groundZ, px = req.px, py = req.py, terrain = terrainMsg(req.cx or 0, req.cy or 0, '/temp/beamngEarth/s1/hm_' .. nAnchor .. '.png', 1100) }
  for k, v in pairs(extra or {}) do msg[k] = v end
  serverSend(msg)
  return req
end

-- (the modding API's rebased event, api.lua 1.7: what core says at each move of the origin)
local rebased = {}
beamngEarth_api = { _event = function(event, info) if event == 'rebased' then rebased[#rebased + 1] = info end end }

core.onExtensionLoaded()
local st = core._state()       -- (the level's state: made fresh on load)
frames(3)
T.check(#received('hello') == 1, 'connected (hello sent)')
serverSend({ type = 'hello', overtureRelease = '2026-11-18.0', protocol = 4, format = 3, serverVersion = '0.4.0', sessionId = 's1', farFormat = 'cdae',
  material = 'bngEarthFar_v3', nearVisual = 'terrain' })
T.check(pumpUntil(function() return #received('prepare_anchor') == 1 end), 'the level start\'s teleport asked with no car')

------------------------------------------------------------------------------------------
-- cars, a road graph and a bridge over the ground

local objects = {}
function getObjectByID(id) return objects[id] end
be.enterVehicle = function(_, _, v) veh = v end
be.exitVehicle = function() veh = nil end
local pausedSim = false
simTimeAuthority = { pause = function(on) pausedSim = on end, getPause = function() return pausedSim end }
core_environment = { getGravity = function() return -9.81 end }
local said = {}
ui_message = function(text) said[#said + 1] = tostring(text) end
local function car(id)
  local v = { id = id, pos = vec3(0, 0, 500), g = -9.81, moved = 0 }
  function v:getID() return self.id end
  v.getId = v.getID
  function v:getJBeamFilename() return 'etk800' end
  function v:getPosition() return vec3(self.pos.x, self.pos.y, self.pos.z) end
  function v:getVelocity() return vec3(0, 0, 0) end
  function v:getDirectionVector() return vec3(0, 1, 0) end
  function v:setClusterPosRelRot(_, x, y, z) self.pos = vec3(x, y, z); self.moved = self.moved + 1 end
  function v:applyClusterVelocityScaleAdd() end
  function v:getRefNodeId() return 0 end
  function v:getNodePosition() return vec3(0, 0, 0) end
  function v:physics() end
  function v:queueLuaCommand(c) local g = c:match('^obj:setGravity%((.-)%)'); if g then self.g = tonumber(g) end end
  function v:getSpawnWorldOOBB()
    local p = self.pos
    return { getCenter = function() return vec3(p.x, p.y, p.z + 0.7) end, getHalfExtents = function() return vec3(0.95, 2.3, 0.7) end,
      getMatrix = function() return { toQuatF = function() return { x = 0, y = 0, z = 0, w = 1 } end } end }
  end
  objects[id] = v
  return v
end
function getAllVehicles() local r = {}; for _, v in pairs(objects) do r[#r + 1] = v end; return r end
spawn.safeTeleport = function(v, pos) S.count('safeTeleport'); v.pos = vec3(pos.x, pos.y, pos.z); v.moved = v.moved + 1 end

local nav, roadsMod = require('beamngEarth/navgraph'), require('beamngEarth/roads')
local solid, graphIn = false, false
nav.appliedFor = function() return graphIn end
roadsMod.settledFor = function() return solid end
roadsMod.readyAround = function() return solid end
local ox, oy = 0, 0                 -- (the spot asked)
local roads = {}                    -- { z, half }: roads north through the spot
_G.map = { objects = {}, getMap = function()
  local nodes = {}
  for i, r in ipairs(roads) do
    local e = { inNode = 'a' .. i, outNode = 'b' .. i, inRadius = r.half, outRadius = r.half }
    nodes['a' .. i] = { pos = vec3(ox + (r.dx or 0), oy - 400, r.z), radius = r.half, links = { ['b' .. i] = e } }
    nodes['b' .. i] = { pos = vec3(ox + (r.dx or 0), oy + 400, r.z), radius = r.half, links = {} }
  end
  return { nodes = nodes }
end }
-- the ground at `ground`, the solid decks over it
local ground = 0
local function world(x, _, fromZ)
  local best = ground
  for _, r in ipairs(roads) do
    if (solid or r.z == ground) and not r.missing and math.abs(x - ox - (r.dx or 0)) <= r.half + 0.5 and r.z <= (fromZ or 1e9)
      and r.z > best then best = r.z end
  end
  return best
end
local function go(lat, lon, opts, heading)
  solid, graphIn = false, false
  groundAt = world
  if heading then core._teleportTo(lat, lon, nil, 'start', heading) else core.teleport(lat, lon, nil, opts) end
  local r = last('prepare_anchor')
  ox, oy = r.px or 0, r.py or 0
  answer(ground)
  local n = #received('commit_anchor')
  T.check(pumpUntil(function() return #received('commit_anchor') == n + 1 end), 'commit')
  T.check(pumpUntil(function() return st.placeFrames == nil end, 10), 'placed')
  frames(5)
end
local function tilesIn() solid, graphIn = true, true; frames(30) end

answer(0)
frames(10)

-- 1. a bridge 20 m over the sea: on the water first, onto the deck once it is in, in a lane
local mine = car(1)
veh = mine
roads = { { z = 20, half = 3.6 } }
go(37.05884, -76.04570)
T.check(near(mine.pos.z, 1), 'before the bridge is in: at the server\'s height (' .. mine.pos.z .. ')')
mine.pos = vec3(mine.pos.x - 4.2, mine.pos.y, -3)      -- (drifted and sunk, as in the session)
frames(30)
T.check(mine.pos.z < 0, 'waiting for the tiles')
tilesIn()
T.check(mine.pos.z > 20 and mine.pos.z < 22, string.format('the deck is in: the car on it (%.1f)', mine.pos.z))
T.check(math.abs(mine.pos.x - ox) < 3.6 - 0.9 and near(mine.pos.y, oy, 1), 'in a lane at the spot asked')
local m = mine.moved
frames(40)
T.check(mine.moved == m, 'then left alone')

-- 2. a road under the bridge too: a map click takes the bridge; "Where you left off" and a tool's spot stay down
roads = { { z = 0, half = 3.6 }, { z = 8, half = 3.6 } }
go(36.9, -76.2); tilesIn()
T.check(mine.pos.z > 8, string.format('a click where roads cross: the upper one, as on the map (%.1f)', mine.pos.z))
go(36.91, -76.2, nil, 0); tilesIn()
T.check(mine.pos.z < 3, string.format('left off with a road under the bridge: on the ground (%.1f)', mine.pos.z))
roads = { { z = 8, half = 3.6 } }
go(36.92, -76.2, nil, 0); tilesIn()
T.check(mine.pos.z > 8, string.format('left off, only the bridge there: on the bridge (%.1f)', mine.pos.z))
go(36.93, -76.2, { record = false }); tilesIn()
T.check(mine.pos.z > 8 and near(mine.pos.x, ox), 'a tool: the deck, its exact spot')

-- 3. no bridge at the spot (one 40 m away); driven off meanwhile
roads = { { z = 8, half = 3.6, dx = 40 } }
go(36.94, -76.2); tilesIn()
T.check(mine.pos.z < 3, 'beside a bridge: on the ground')
roads = { { z = 8, half = 3.6 } }
go(36.95, -76.2)
mine.pos = vec3(mine.pos.x + 60, mine.pos.y, 1)
frames(10); tilesIn()
T.check(mine.pos.z < 3 and near(mine.pos.x, ox + 60, 1), 'driven off meanwhile: left alone')

roads = { { z = 20, half = 3.6, dx = 12 } }
go(36.951, -76.2); tilesIn()
T.check(mine.pos.z < 3, 'on land 12 m beside a bridge: on the ground')
local seaMod = require('beamngEarth/sea')
local surf = seaMod.surfaceAt
seaMod.surfaceAt = function() return 0 end
go(36.952, -76.2); tilesIn()
T.check(mine.pos.z > 20 and math.abs(mine.pos.x - ox - 12) < 3.6, string.format('at sea 12 m beside it: on the bridge (%.1f)', mine.pos.z))
seaMod.surfaceAt = surf
roads = { { z = 8, half = 3.6 } }

-- 4. the graph has a deck that never gets solid: said, once
roads = { { z = 8, half = 3.6, missing = true } }
go(36.96, -76.2); tilesIn()
T.check(#said == 0, 'waiting')
frames(3700)
T.check(#said == 1 and said[1]:find('bridge', 1, true) ~= nil, 'never solid: the player is told (' .. tostring(said[1]) .. ')')

-- 5. no car: the free camera over the deck
veh = nil
roads = { { z = 20, half = 3.6 } }
go(36.97, -76.2); tilesIn()
T.check(near(cam.pos.z, 20 + 1 + core.CAM_ABOVE_M, 0.1), string.format('no car: the camera over the deck (%.1f)', cam.pos.z))

-- 6. BeamMP: a teleport with the camera on another player's car moves our own
local other = car(2)
local owned = { [1] = true }
_G.MPVehicleGE = { isOwn = function(id) return owned[id] == true end, getVehicles = function()
  return { a = { gameVehicleID = 2, ownerID = 5, isSpawned = true }, b = { gameVehicleID = 1, ownerID = 3 } } end }
_G.MPCoreNetwork = { isMPSession = function() return true end }
roads = {}
veh, other.moved, mine.moved = other, 0, 0
go(35.0, -80.0); tilesIn()
T.check(other.moved == 0, "teleport: another player's car is not moved")
T.check(mine.moved > 0 and veh == mine, '... our own is, and the camera is on it')
objects[1] = nil
veh, other.moved = other, 0
go(35.1, -80.0)
T.check(other.moved == 0 and veh == nil, 'no car of our own: the free camera, the other car left alone')

-- 7. BeamMP: looking at a car far away is no drop of ours
objects[1] = mine
solid = true
veh, mine.pos = mine, vec3(0, 0, 1)
frames(5)
other.pos, other.moved = vec3(9000, 0, 50), 0
veh = other
frames(10)
T.check(other.g == -9.81 and not core.dropHoldState().active, "a far car of another player's: not held")
veh = mine
frames(5)
T.check(mine.g == -9.81, 'back in our own, at its place on the ground: not held')

-- 8. our own car dropped off the block: held; then another car: the hold lets go and never sets that one down
mine.pos = vec3(9000, 500, 50)
frames(3)
T.check(core.dropHoldState().active and mine.g == 0, 'our own dropped far away: held')
local mine2 = car(3)
owned[3] = true
veh = mine2
mine2.pos, mine2.moved = vec3(9000, 500, 50), 0
frames(3)
T.check(mine.g == -9.81, 'another car now: the first has its gravity back')
objects[3], veh, objects[1] = nil, mine, mine
mine.pos = vec3(0, 0, 1); frames(5)
mine.pos = vec3(9000, 500, 50); frames(3)
T.check(core.dropHoldState().active, 'held again')
objects[1], veh = nil, nil
frames(3)
T.check(not core.dropHoldState().active and not require('beamngEarth/simhold').paused(), 'the held car deleted: no hold is left')

-- 8b. a question net gave up: the search field and the map's layers get an answer that says so
core._noAnswer('geocode', 41); core._noAnswer('plants', 42); core._noAnswer('debug_map', 43); core._noAnswer('cache_map', 44)
local gone = { core.takeGeocode(41), core.takePlants(42), core.takeDebugMap(43), core.takeCacheMap(44) }
T.check(#gone == 4 and gone[1].text == 'No answer from the companion server' and gone[1].error and gone[2].error
  and gone[3].error and gone[4].error, 'given up questions answered')

-- 9. the level ends under a hold: the car has its gravity back, nothing goes on into the next level
objects[1], veh = mine, mine
mine.g, mine.pos = -9.81, vec3(0, 0, 1); frames(5)
mine.pos = vec3(9000, 500, 50); frames(3)
T.check(core.dropHoldState().active and mine.g == 0, 'held')
core.onClientEndMission()
T.check(mine.g == -9.81 and not core.dropHoldState().active and not require('beamngEarth/simhold').paused(),
  'the level ended: let go')
-- 10. BeamMP's mod loaded, no session joined: isOwn is false for every car; the car is ours all the same
do
  local owned0, session0 = _G.MPVehicleGE, _G.MPCoreNetwork
  _G.MPVehicleGE = { isOwn = function() return false end, getVehicles = function() return {} end }
  _G.MPCoreNetwork = { isMPSession = function() return false end }
  T.check(core._deckCtx.getVeh() == mine, 'single player with BeamMP loaded: the deck guard has our car')
  local H = require('beamngEarth/simhold')
  T.check(H.own(mine) and H.ownId(mine:getID()), '... and so have the others')
  _G.MPVehicleGE, _G.MPCoreNetwork = owned0, session0
end
-- ... in single player the game's pause
_G.MPVehicleGE, _G.MPCoreNetwork = nil, nil
core.onExtensionUnloaded()
T.done('test_teleport_deck')
