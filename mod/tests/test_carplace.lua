-- luajit mod/tests/test_carplace.lua
-- carplace.lua: is the spot the player's car was put on one to drive off from, and the lane it is set in when not. A
-- world of a ground height function and solid walls stands in for the game's rays.
local T = dofile((arg[0]:match('^(.*)[/\\]') or '.') .. '/testlib.lua')
local C = require('beamngEarth/carplace')
local gps = require('beamngEarth/gps')
local HW, HL = 0.95, 2.3

-- walls: { ax, ay, bx, by, z0, z1 }; ground(x, y)
local function world(ground, walls)
  return function(x, y, z, dx, dy, dz, len)
    if dz < -0.99 then
      local g = ground(x, y)
      return g and g <= z and z - g < len and z - g or nil
    end
    local best
    for _, w in ipairs(walls or {}) do
      local ex, ey = w[3] - w[1], w[4] - w[2]
      local det = dx * ey - dy * ex
      if math.abs(det) > 1e-9 then
        local t = ((w[1] - x) * ey - (w[2] - y) * ex) / det
        local u = ((w[1] - x) * dy - (w[2] - y) * dx) / det
        local h = z + t * dz
        if t >= 0 and t <= len and u >= 0 and u <= 1 and h >= w[5] and h <= w[6] and (not best or t < best) then best = t end
      end
    end
    return best
  end
end
local function road(ax, ay, bx, by, r, opt)
  opt = opt or {}
  local e = { inNode = 'a', outNode = 'b', inRadius = r, outRadius = r, oneWay = opt.oneWay, lanes = opt.lanes }
  return { a = { pos = { x = ax, y = ay, z = opt.za or 0 }, radius = r, links = { b = e } },
           b = { pos = { x = bx, y = by, z = opt.zb or 0 }, radius = r, links = { a = e } } }
end
local function decide(nodes, ray, x, y, z, hdg, fresh, wet)
  local a = math.rad(hdg)
  return C.decide(x, y, z, math.sin(a), math.cos(a), HW, HL, fresh, { gps = gps, nodes = nodes, ray = ray, wetAt = wet })
end
local function flat() return 0 end

-- a two-way road running north-south, 3.6 m to each side, a guardrail 0.6 m past its west edge
local NS = road(0, -200, 0, 200, 3.6)
local rail = { { -4.2, -200, -4.2, 200, 0.3, 0.9 } }
-- (heading 180: the right lane is on the west)
local s = decide(NS, world(function(x) return x < -3.6 and -0.5 or 0 end, rail), -3.7, 0, -0.2, 180, true)
T.check(s ~= nil, 'half on the edge beside a guardrail: moved')
T.check(s and s.x < -HW and s.x > -3.6 + HW - 0.01 and math.abs(s.y) < 0.1, '... into the lane next to it')
T.check(s and s.dy < -0.99, '... facing the way it faced, along the road')
for _, h in ipairs({ 150, 210, 100, 265 }) do
  local q = decide(NS, world(flat, rail), -3.7, 0, 0, h, true)
  T.check(q and q.dy < -0.99, 'heading ' .. h .. ': set along the road, southbound')
end
s = decide(NS, world(flat, rail), -3.7, 0, 0, 180, false)
T.check(s ~= nil, 'beside another car, onto the edge: moved too')

-- the player's own choices stay
T.check(decide(NS, world(flat), 40, 0, 0, 90, true) == nil, 'open ground 36 m from a road: left')
T.check(decide(NS, world(flat), 8.5, 0, 0, 0, true) == nil, 'open ground 4 m beside the road: left')
T.check(decide(NS, world(flat), 1.8, 0, 0, 0, true) == nil, 'in the lane already: left')
T.check(decide(NS, world(flat), 1.8, 0, 0, 90, false) == nil, '"where you left off" across the road: left')
T.check(decide({}, world(flat, { { -1, 0.5, 1, 0.5, 0, 2 } }), 0, 0, 0, 0, true) == nil, 'against a wall, no road: left')
s = decide(NS, world(flat), 0, 0, 0, 90, true)
T.check(s and math.abs(s.dy) > 0.99, 'a teleport across the centre line: along the lane')
s = decide(NS, world(flat), 5.0, 0, 0, 0, true)
T.check(s and s.x < 3.6 - HW + 0.01, 'just beside the road, fresh: into the lane')
s = decide(NS, world(flat, { { 19, -1, 21, 1, 0, 2 } }), 20, 0, 0, 0, true)
T.check(s and s.x > 0 and s.x < 3.6, 'something solid through the car 16 m from a road: onto the road')

-- a wall across the lane: farther along; a slab's edge under the car: uneven
s = decide(NS, world(flat, { { -3.6, 0, 3.6, 0, 0, 2 } }), 3.6, 0, 0, 0, true)
T.check(s and math.abs(s.y) > HL, 'the lane blocked there: set down farther along')
T.check(not C.free(world(function(x) return x > 0.2 and 0.6 or 0 end), 0, 0, 1.5, 0, 1, HW, HL), 'a slab edge under it is not free')
T.check(C.free(world(function(x, y) return 0.08 * y + 0.05 * x end), 0, 0, 1.5, 0, 1, HW, HL), 'a graded road is')
T.check(C.free(world(function(x) return x > 0.9 and 0.12 or 0 end), 0, 0, 1.5, 0, 1, HW, HL), 'a kerb under one side is')
T.check(not C.free(world(function(x) return x < 0 and 0 or nil end), 0, 0, 1.5, 0, 1, HW, HL), 'a hole is not')

-- one-way: its own direction; left-hand traffic: the other side; a bridge over another road: its own deck
s = decide(road(0, -200, 0, 200, 3.6, { oneWay = true, lanes = '++' }), world(flat, rail), -3.7, 0, 0, 180, true)
T.check(s and s.dy > 0.99, 'a one-way road: along its way, whatever the car faced')
s = C.decide(-3.7, 0, 0, 0, 1, HW, HL, true, { gps = gps, nodes = NS, ray = world(flat, rail), rightHandDrive = true })
T.check(s and s.x < -HW and s.dy > 0.99, 'left-hand traffic: northbound keeps left')
s = decide(NS, world(function() return 12 end), 3.6, 0, 12, 0, true)
T.check(s == nil, 'the road 12 m under it is not its road')
T.check(decide(NS, world(flat, rail), -3.7, 0, 0, 180, true, function(x) return math.abs(x) < 4 end) == nil, 'never into water')

-- bug 308 (S4-17): /goto Mount Everest set the car on the steep, snowy summit and it slid off at 83 km/h (in neutral,
-- the parking brake on) and wrecked 1 km away. Too steep to hold and no road to move to: now set on the nearest spot it
-- can stand on, not left to slide. A ramp (slope 0.5 > STEEP) through the origin, flat ground 4 m out to each side.
local ramp = function(x)
  if x <= -4 then return 2 end
  if x >= 4 then return -2 end
  return -0.5 * x
end
T.check(not C.free(world(ramp), 0, 0, 1.5, 1, 0, HW, HL), 'the steep summit spot is not one to stand on')
s = decide({}, world(ramp), 0, 0, 0, 90, true)
T.check(s ~= nil, 'too steep with no road near: moved, not left to slide off')
T.check(s and C.free(world(ramp), s.x, s.y, s.z + 1.5, s.dx, s.dy, HW, HL), '... onto a spot the car can stand on')
T.check(s and s.x >= 4 - HL, '... on the flat ground off the ramp')
-- a car the player parked on a slope is left where it is; a fresh teleport onto flat ground is left too
T.check(decide({}, world(ramp), 0, 0, 0, 90, false) == nil, 'a car parked on a slope is left alone')
T.check(decide({}, world(flat), 0, 0, 0, 90, true) == nil, 'a fresh teleport onto flat ground, no road: left')

-- another place: a diagonal, sloping road with a wall along its right edge (heading 45, 6 % up)
local slope = function(x, y) return 0.06 * (x + y) / math.sqrt(2) end
local k = 100 / math.sqrt(2)
local D = road(-k, -k, k, k, 4, { za = -6, zb = 6 })
local ox, oy = 4 / math.sqrt(2), -4 / math.sqrt(2)
s = decide(D, world(slope, { { ox - k, oy - k, ox + k, oy + k, -10, 10 } }), ox * 0.9, oy * 0.9, 0, 50, true)
T.check(s and s.dx > 0.7 and s.dy > 0.7, 'a sloping diagonal road: along it')
T.check(s and (s.x - s.y) / math.sqrt(2) > 0.5 and math.abs(s.z - slope(s.x, s.y)) < 1e-6, '... in its right lane, on its ground')

-- players who came together (mptogether.lua): each on a spot 12 m from the next, all beside or on one road; set in the
-- lane, each has a place of its own there too, whichever way each faces
do
  local tg = require('beamngEarth/mptogether')
  for _, across in ipairs({ true, false }) do
    local got, n = {}, 5
    for k = 0, n - 1 do
      local along = tg.step(k) * tg.SLOT_M
      local x, y = across and along or 1.8, across and 0 or along
      local a = math.rad(k * 77)
      local q = C.decide(x, y, 0, math.sin(a), math.cos(a), HW, HL, true, { gps = gps, nodes = NS, ray = world(flat),
        group = { x = across and 0 or 1.8, y = 0, k = k, n = n } })
      q = q or { x = x, y = y }
      for _, o in ipairs(got) do T.check((q.x - o.x) ^ 2 + (q.y - o.y) ^ 2 > 8 ^ 2, 'together: apart, spot ' .. k) end
      got[#got + 1] = q
    end
  end
  local function at(taken, far)
    return (C.decide(-3.7, 0, 0, 0, 1, HW, HL, true, { gps = gps, nodes = NS, ray = world(flat, rail),
      group = { x = far or 0, y = 0, k = 1, n = 3, taken = taken } }))
  end
  local first = at()
  T.check(first and math.abs(first.y + 12) < 0.1, 'together: spot 1 is one place back along the road')
  local nextOne = at(function(x, y) return (x - first.x) ^ 2 + (y - first.y) ^ 2 < C.TAKEN_M ^ 2 end)
  T.check(nextOne and math.abs(nextOne.y - 12) < 0.1, 'together: another player\'s car there: the next that is nobody else\'s')
  local gone = at(nil, 5000)
  T.check(gone and math.abs(gone.y) < 0.1, 'gone on elsewhere since: as alone')
  -- (in the line behind another, not fresh: only a blocked one moves, first to the lane where it stands)
  s = C.decide(-3.7, -24, 0, 0, 1, HW, HL, false, { gps = gps, nodes = NS, ray = world(flat, rail),
    group = { x = 1.8, y = 0, k = 2, n = 3 } })
  T.check(s and math.abs(s.y + 24) < 0.1, 'in line behind another, blocked: into the lane there')
end

------------------------------------------------------------------------------------------
-- when: once, after the world is in; not once driven; not another car
local function car(x, y)
  local v = { x = x, y = y }
  function v:getSpawnWorldOOBB()
    return { getCenter = function() return { x = self.x, y = self.y, z = 0.7 } end,
      getHalfExtents = function() return { x = HW, y = HL, z = 0.7 } end }
  end
  function v:getDirectionVector() return { x = 0, y = -1, z = 0 } end
  return v
end
local ready, puts
local function run(s, id, v, aid)
  for _ = 1, math.floor(s / 0.05 + 0.5) do
    C.tick(0.05)
    C.watch(id, true, aid or 1)
    if id then
      C.update(0.05, { anchorId = aid or 1, id = id, veh = v, ready = function() return ready end },
        function() return { gps = gps, nodes = NS, ray = world(flat, rail) } end,
        function(q) puts[#puts + 1] = q; v.x, v.y = q.x, q.y end)
    end
  end
end
local function fresh() C.reset(); ready, puts = false, {} end
fresh(); run(1, nil)
local v = car(-3.7, 0)
C.spawned(7); run(10, 7, v)
T.check(#puts == 0 and C.pending(), 'a car picked where there was none: waits for the roads')
ready = true; run(3, 7, v)
T.check(#puts == 1 and not C.pending(), '... then set in the lane, once')
C.spawned(7); run(3, 7, v)
T.check(not C.pending(), 'its parts changed: not judged again')
fresh(); run(1, nil); v = car(-3.7, 0); C.spawned(8); run(2, 8, v); v.y = 6; run(1, 8, v); ready = true; run(3, 8, v)
T.check(#puts == 0, 'driven off meanwhile: left alone')
fresh(); run(1, nil); C.spawned(99); run(1, nil); T.check(not C.pending(), 'another car spawned: nothing')
fresh(); run(1, 5, car(1.8, 0)); T.check(not C.pending(), 'a car that was there already: nothing')
v = car(-3.7, 0); C.spawned(6); run(1, 6, v); T.check(C.pending() and not C.pending().fresh, 'picked beside another car: judged, not as fresh')
run(C.WAIT_S + 2, 6, v); T.check(not C.pending() and #puts == 0, 'the world never came: given up')
-- a first visit whose houses and roads took minutes (Washington, 2026-12-27)
fresh(); run(1, nil); v = car(-3.7, 0); C.spawned(7); run(400, 7, v); T.check(C.pending(), 'minutes of loading: still waiting')
ready = true; run(3, 7, v); T.check(#puts == 1, '... something solid in the car: set in the lane')
local function across() local c = car(0, 0); function c:getDirectionVector() return { x = 1, y = 0, z = 0 } end; return c end
fresh(); run(1, nil); v = across(); C.spawned(7); run(400, 7, v); ready = true; run(3, 7, v)
T.check(#puts == 0 and not C.pending(), '... only across the road, free: not touched so late')
fresh(); run(1, nil); v = across(); C.spawned(7); run(20, 7, v); ready = true; run(3, 7, v)
T.check(#puts == 1, '... within FRESH_S: turned')
fresh(); run(1, nil); v = car(-3.7, 0); C.spawned(7); run(2, 7, v); v.x = 500; run(1, 7, v, 2); T.check(C.pending(), "a rebase's shift is not driving")
T.done('test_carplace')
