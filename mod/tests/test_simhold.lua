-- luajit mod/tests/test_simhold.lua  (the mod's holds: the game's pause alone, our own car only in a BeamMP session)
local T = dofile((arg[0]:match('^(.*)[/\\]') or '.') .. '/testlib.lua')
log = log or function() end
local H = require('beamngEarth/simhold')

local pausedSim = false
simTimeAuthority = { pause = function(on) pausedSim = on end, getPause = function() return pausedSim end }
local car = { id = 7, active = 1, cmds = {}, vel = 5 }
function car:setActive(a) self.active = a end
function car:queueLuaCommand(c) self.cmds[#self.cmds + 1] = c end
function car:getRefNodeId() return 0 end
function car:applyClusterVelocityScaleAdd(node, scale) self.vel = self.vel * scale end
core_environment = { getGravity = function() return -9.81 end }
function car:getID() return self.id end
getPlayerVehicle = function() return car end
getObjectByID = function(id) return id == car.id and car or nil end

-- single player: the game's pause
H.pause(true)
T.check(pausedSim and H.paused() and not H.carHeld() and car.active == 1, 'single player: the game paused, the car as it is')
H.pause(false)
T.check(not pausedSim and not H.paused(), 'single player: resumed')

-- a BeamMP session: only our car held (the other players' cars keep moving on our screen)
MPCoreNetwork = { isMPSession = function() return true end }
H.pause(true)
T.check(not pausedSim and H.paused() and H.carHeld(), 'BeamMP: our car held, the game not paused')
T.check(car.active == 1 and car.cmds[1] == 'obj:setGravity(0)' and car.vel == 0,
  'BeamMP: held by its gravity off and its velocity zeroed, never deactivated (it came back invisible)')
H.pause(false)
T.check(car.active == 1 and car.cmds[2] == 'obj:setGravity(-9.81)' and not H.paused() and not H.carHeld(),
  'BeamMP: our car let go, the level\'s gravity back')
-- an edge hold (keepGravity): the car stands on loaded ground: gravity left on (gravity off floated a car whose springs
-- were loaded, 2026-12-21), kept still every frame instead
car.cmds, car.vel = {}, 5
H.pause(true, true)
T.check(H.carHeld() and #car.cmds == 0 and car.vel == 0, 'BeamMP edge hold: gravity left on, velocity zeroed')
car.vel = 3
H.tick()
T.check(car.vel == 0, 'BeamMP edge hold: kept still every frame')
H.pause(false)
T.check(#car.cmds == 0 and not H.carHeld(), 'BeamMP edge hold let go: no gravity command (never changed)')
car.vel = 3
H.tick()
T.check(car.vel == 3, 'let go: tick does nothing')
H.pause(true)
car.vel = 3
H.tick()
T.check(car.vel == 0 and car.cmds[1] == 'obj:setGravity(0)' and #car.cmds == 1, 'a gravity-off hold (a drop): kept still too')
-- the weather sets every car's gravity (core_environment.setGravity), a reset its own: off again soon
car.cmds = {}
for _ = 1, 20 do H.tick() end
T.check(car.cmds[1] == 'obj:setGravity(0)' and #car.cmds == 1, 'its gravity sent off again a few times a second')
H.pause(false)

-- an edge hold gives the speed back once the ground came (2026-12-23: 149 mph to 0 for a block 0.3 s late)
do
  local now, clock = 100, os.clock
  os.clock = function() return now end
  local c = { v = { 50, 0, 0 }, p = { x = 10, y = 0, z = 0 }, cmds = {} }
  function c:getID() return 21 end
  function c:getRefNodeId() return 0 end
  function c:getVelocity() return { x = self.v[1], y = self.v[2], z = self.v[3] } end
  function c:getPosition() return self.p end
  function c:queueLuaCommand(s) self.cmds[#self.cmds + 1] = s end
  function c:applyClusterVelocityScaleAdd(_, k, x, y, z)
    self.v = { self.v[1] * k + (x or 0), self.v[2] * k + (y or 0), self.v[3] * k + (z or 0) }
  end
  local pv, bo = getPlayerVehicle, getObjectByID
  getPlayerVehicle = function() return c end
  getObjectByID = function(id) return id == 21 and c or nil end
  -- the car's own Lua (LuaJIT), its answer delivered to H
  local function answer(brake)
    local todo = {}
    for _, s in ipairs(c.cmds) do
      local env = { input = { brake = brake }, extensions = { load = function() end },
        obj = { getId = function() return 21 end, setGravity = function() end, queueGameEngineLua = function(_, q) todo[#todo + 1] = q end } }
      setfenv(assert(loadstring(s)), env)()
    end
    c.cmds = {}
    for _, q in ipairs(todo) do assert(loadstring(q))() end
  end
  local function hold(secs, came, brake, during)
    c.v, c.p, c.cmds = { 50, 0, 0 }, { x = 10, y = 0, z = 0 }, {}
    H.pause(true, true); H.pause(true, true)         -- (asked twice: the first velocity counts)
    for _ = 1, 5 do H.tick() end
    if during then during() end
    local stood = c.v[1] == 0
    now = now + secs
    H.pause(false, nil, came); answer(brake or 0)
    return stood and c.v[1]
  end
  T.check(hold(0.3, true) == 50, 'edge hold, the ground came: the speed given back')
  T.check(c.cmds[1] and c.cmds[1]:find('applyRollingSpeed(50.000)', 1, true), '... and the wheels spun to match')
  -- #227: the gear and engine speed are put back before the wheels are spun up, so the engine lands at its
  -- cruise rpm in the pre-hold gear instead of being force-spun in a downshifted gear (overrev / lockup / slide).
  T.check(c.cmds[1]:find('restoreDrivetrain', 1, true)
      and c.cmds[1]:find('restoreDrivetrain', 1, true) < c.cmds[1]:find('applyRollingSpeed', 1, true),
    '#227: the give-back restores the drivetrain before spinning the wheels')
  c.v, c.p, c.cmds = { 50, 0, 0 }, { x = 10, y = 0, z = 0 }, {}
  H.pause(true, true)
  T.check(c.cmds[1] and c.cmds[1]:find('holdDrivetrain', 1, true),
    '#227: the edge hold snapshots the drivetrain on the car')
  now = now + 0.3; H.pause(false, nil, true); answer(0)
  T.check(hold(0.3, false) == 0, 'let go for another reason (a teleport, the guard off): it stands')
  T.check(hold(0.3, true, 1) == 0, 'the player brakes: it stands')
  T.check(hold(30, true) == 0, 'after a long wait: it stands')
  T.check(hold(0.3, true, 0, function() c.p = { x = 60, y = 0, z = 0 } end) == 0, 'reset or moved meanwhile: it stands')
  c.v = { 50, 0, 0 }; c.p = { x = 10, y = 0, z = 0 }
  H.pause(true, true); H.pause(false, nil, true); H.pause(true, true)   -- (held again before the answer)
  c.cmds = {}; H.pause(false, nil, true); answer(0)
  T.check(c.v[1] == 50, 'held twice in a row: the first speed still comes back')
  H.pause(true); H.pause(false, nil, true); answer(0)
  T.check(H.giveBack(21) == false, 'a hold over missing ground (gravity off) gives nothing back')
  getPlayerVehicle, getObjectByID, os.clock = pv, bo, clock
end

-- the held car deleted: no hold any more (it stayed "paused" for good)
H.pause(true)
local was = car.id
car.id = 8
T.check(not H.paused() and not H.carHeld(), 'the held car deleted: nothing held')
H.tick()
car.id = was

-- the camera on another player's car: ours is held, never that one, nor the game
local other = setmetatable({ id = 9, cmds = {}, vel = 5 }, { __index = car })
getObjectByID = function(id) return id == car.id and car or id == 9 and other or nil end
getAllVehicles = function() return { other, car } end
getPlayerVehicle = function() return other end
MPVehicleGE = { isOwn = function(id) return id == 7 end, getVehicles = function() return { { gameVehicleID = 9, ownerID = 4 } } end }
car.cmds, car.vel = {}, 5
H.pause(true)
T.check(#other.cmds == 0 and other.vel == 5, "another player's car: not held")
T.check(H.carHeld() and car.cmds[1] == 'obj:setGravity(0)' and car.vel == 0, '... our own is')
H.reset()
T.check(car.cmds[2] == 'obj:setGravity(-9.81)' and not H.carHeld(), 'reset: let go')
getAllVehicles = function() return { other } end
H.pause(true)
T.check(not H.paused() and not pausedSim and #other.cmds == 0, 'none of our own: nothing held, the game runs on')
T.check(not H.own(other) and H.own(car), 'own')
other.id = 10
T.check(H.own(other), 'a car no player is known to own yet (just spawned): ours')
MPVehicleGE = nil
T.check(H.own(other), 'single player: ours')
MPCoreNetwork = nil
-- kept still without bending it: at rest left alone, a weightless one's slow drift damped, anything faster stopped
do
  local calls, sp = {}, 0
  local c = { getRefNodeId = function() return 0 end, getVelocity = function() return { x = 0, y = 0, z = sp } end,
    applyClusterVelocityScaleAdd = function(_, _, k) calls[#calls + 1] = k end }
  local function at(v, weightless) calls, sp = {}, v; H.keepStill(c, weightless); return calls[1] end
  T.check(at(0, true) == nil and at(0, false) == nil and at(0.04, false) == nil, 'at rest: its springs are left alone')
  T.check(at(0.1, true) == H.DRIFT_KEEP and at(-0.1, false) == 0, 'a slow drift: damped weightless, stopped with its weight')
  T.check(at(-3, true) == 0 and at(3, false) == 0, 'moving: stopped')
end

T.done('test_simhold')
