-- luajit mod/tests/test_ownhold.lua  (the player's own parked cars over no ground: held, let go once it is there)
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
dofile(dir .. '/stubs.lua')
package.loaded['beamngEarth/roads'] = { requestCollision = function() end, reloads = function() return 0 end }
local tp = require('beamngEarth/terrainpatch')
local cf = require('beamngEarth/collisionfoci')
local H = require('beamngEarth/ownhold')

-- the patch: the two cars as at the fall of 2026-12-23 (the watched one 490 m on, the block round it)
local function want(ax, ay, px, py, kind)
  local foci = cf.compute({ { id = 1, x = ax, y = ay, kind = 'player' }, { id = 2, x = px, y = py, kind = kind or 'player' } }, 1, ax, ay)
  return tp.wanted(cf.islands(foci, { x = ax, y = ay, r = cf.PLAYER_R, active = true }), { ax - 512, ay - 512, ax + 511, ay + 511 })
end
local k, box = next(want(735, 1202, 279, 1030))
T.check(k and box[1] <= 279 and box[3] >= 279 and box[2] <= 1030 and box[4] >= 1030, 'a car near the block\'s edge: its patch asked for')
T.check(next(want(300, 1030, 279 + 60, 1030)) == nil, 'near the active car: none')
T.check(next(want(390, 0, 0, 0, 'traffic')) == nil and next(want(390, 0, 0, 0)) ~= nil, 'traffic beside the active car: none')
for d = 0, 2000, 20 do
  local w, ok = want(d, 0, 0, 0), d <= 511 - tp.EDGE_CAR_M
  for _, b in pairs(w) do ok = ok or (b[1] <= 0 and b[3] >= 0 and b[2] <= 0 and b[4] >= 0) end
  if not ok then T.check(false, 'no ground wanted at ' .. d .. ' m') end
end
T.check(true, 'at every distance: the block well round the car, or a patch')

-- the hold
local ground, top = true, -100
local car = { v = -1, z = 5, cmds = {} }
function car:getPosition() return vec3(279, 1030, self.z) end
function car:getNodePosition() return vec3(0, 0, 0) end
function car:getRefNodeId() return 0 end
function car:queueLuaCommand(c) self.cmds[#self.cmds + 1] = c end
function car:applyClusterVelocityScaleAdd(_, k2) self.v = self.v * k2 end
function car:getSpawnWorldOOBB()
  return { getCenter = function() return vec3(279, 1030, self.z) end, getHalfExtents = function() return vec3(1, 2, 0.7) end }
end
function car:setClusterPosRelRot(_, _, _, z) self.z = z end
getObjectByID = function(id) return id == 2 and car or nil end
core_environment = { getGravity = function() return -9.81 end }
castRayStatic = function(p, _, len) local d = p.z - top; return d >= 0 and d < len and d or len end
local foci = { { id = 2, x = 279, y = 1030, kind = 'player' } }
local mine = true
local function step(f, active) H.update(f or foci, active or 1, function() return ground end, function() return mine end) end

step()
T.check(#car.cmds == 0 and car.v == -1, 'ground under it: left alone')
ground, mine = false, false
step()
T.check(#car.cmds == 0, 'another player\'s car: never held')
mine = true
step()
T.check(H.held(2) and car.v == 0 and car.cmds[1] == 'obj:setGravity(0)', 'no ground: held, its gravity off')
car.v = -1
for _ = 1, H.RESEND_TICKS + 1 do step() end
T.check(car.v == 0 and #car.cmds == 2, 'kept still, the gravity sent off again now and then')
ground, top, car.cmds = true, car.z - 0.7 + 0.2, {}
step()
T.check(not H.held(2) and car.cmds[1] == 'obj:setGravity(-9.81)', 'the ground there: let go')
T.check(math.abs(car.z - 5.25) < 1e-6, 'lifted onto ground that came in 0.2 m above its wheels: ' .. car.z)
ground = false
step(); car.cmds = {}
step(foci, 2)
T.check(not H.held(2) and car.cmds[1] == 'obj:setGravity(-9.81)', 'the player gets in: let go (the other holds take over)')
step({ { id = 2, x = 279, y = 1030, kind = 'player', controlled = true } })
T.check(not H.held(2), 'someone sits in it: not held')
step(); car.cmds = {}
H.reset()
T.check(not H.held(2) and #car.cmds == 1, 'the level\'s end: gravity back')
T.done('test_ownhold')
