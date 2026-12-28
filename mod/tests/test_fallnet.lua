-- luajit mod/tests/test_fallnet.lua  (a car fallen out of the world goes back on the last solid place, fallnet.lua)
local T = dofile((arg[0]:match('^(.*)[/\\]') or '.') .. '/testlib.lua')
local F = require('beamngEarth/fallnet')

-- the world: ground at height gz(x), nil a hole
local function world(gz)
  return function(x, y, z, len)
    local g = gz(x, y)
    return g and g <= z and z - g <= len and g or nil
  end
end
local function inp(t, x, z, vz, under, o)
  o = o or {}
  return { t = t, x = x, y = 0, z = z, vz = vz, hx = 1, hy = 0, anchorId = o.a or 1, vehId = o.v or 7, under = under }
end
-- driven to the hole at x = 100 (a tunnel floor that ends), 20 m/s
local function drive(under)
  local s = F.new()
  for i = 0, 10 do assert(F.step(s, inp(i * 0.5, i * 10, 0.5, 0, under)) == nil) end
  return s
end
local tunnel = world(function(x) return x <= 100 and 0 or nil end)
local s = drive(tunnel)
T.check(F.step(s, inp(6, 110, -4, -9, tunnel)) == nil, 'just over the edge: not yet')
local p = F.step(s, inp(8, 125, -40, -25, tunnel))
T.check(p and p.x == 80 and p.hx == 1, 'fallen 40 m, nothing below: back 20 m before the last solid place')
T.check(#s.spots == 5 and s.spots[5] == p, '... the places after it are forgotten')
-- driving on from there and falling again: a place farther back, never the same one for ever
local q = F.step(s, inp(11, 125, -40, -25, tunnel))
T.check(q and q.x < 80, 'fallen again without a new place: farther back')
local n = 0
for i = 1, 20 do if F.step(s, inp(11 + i, 125, -40, -25, tunnel)) then n = n + 1 end end
T.check(n <= F.KEEP, 'never a loop without end')

-- held by a guard of ours while the ground under it went (bug 322, Fort McHenry Tunnel: 3 m/s, 57 s, 170 m deep)
s = drive(tunnel)
local function held(t, x, z, vz, under) local i = inp(t, x, z, vz, under); i.held = true; return i end
T.check(F.step(s, held(6, 110, -1, -2, tunnel)) == nil, 'held, 1 m down: not yet')
p = F.step(s, held(8, 110, -4, -3, tunnel))
T.check(p and p.x <= 100, 'held, 4 m down with nothing below: set back at once')
s = drive(tunnel)
T.check(F.step(s, inp(8, 110, -4, -3, tunnel)) == nil, '... not held: as before')
s = drive(cliff or world(function(x) return x <= 100 and 0 or -900 end))
T.check(F.step(s, held(8, 110, -4, -3, world(function(x) return x <= 100 and 0 or -900 end))) == nil, 'held over ground far below: left alone')
s = F.new()
F.step(s, held(0, 110, 0, 0, tunnel))
p = F.step(s, held(3, 110, -4, -3, tunnel))
T.check(p and math.abs(p.z - 0.5) < 1e-9, 'held where it never stood: on the nearest solid ground')

-- a cliff, a jump off a bridge: ground below, however far: left alone
local cliff = world(function(x) return x <= 100 and 0 or -900 end)
s = drive(cliff)
T.check(F.step(s, inp(8, 125, -40, -25, cliff)) == nil, 'ground 900 m below: the car falls as it should')
-- an aircraft diving over ground not loaded, far from where it took off
s = drive(tunnel)
T.check(F.step(s, inp(40, 3000, -40, -30, tunnel)) == nil, 'far from the last solid place: not a fall through it')
T.check(F.step(s, inp(6 + F.AGE_S + 5, 200, -40, -30, tunnel)) == nil, 'long after it: neither')
-- sinking slowly through a lake bottom, then falling (Smith Mountain Lake 2026-12-26: 5 m/s for 19 s)
s = drive(tunnel)
T.check(F.step(s, inp(20, 120, -100, -5, tunnel)) == nil, 'sinking: not yet')
T.check(F.step(s, inp(25, 125, -140, -30, tunnel)) ~= nil, '... falling out of the world: set back')
-- the lake itself: 274 mph over it, the last road 3 km behind; through the bed (z -4) at the landing, sinking, falling
local lake = world(function(x) return x <= 100 and 0 or -4 end)
s = drive(lake)
for i = 0, 25 do T.check(F.step(s, inp(6 + i, 110 + 122 * i, 40, 0, function() return nil end)) == nil, 'flying on') end
T.check(F.step(s, inp(32, 3200, -7, -2, lake)) == nil and F.step(s, inp(50, 3210, -100, -5, lake)) == nil, 'sinking under the bed')
p = F.step(s, inp(56, 3215, -150, -40, lake))
T.check(p and p.z == -3.5 and math.abs(p.x - 3200) < 11, 'falling: on the bed beside where it went through')
-- another car, another frame: the old places are not its own
s = drive(tunnel)
T.check(F.step(s, inp(8, 125, -40, -25, tunnel, { v = 8 })) == nil, 'another car')
s = drive(tunnel)
T.check(F.step(s, inp(8, 125, -40, -25, tunnel, { a = 2 })) == nil, 'another frame')
-- a place that is no longer solid is not used
local gone = false
local moving = world(function(x) if gone and x > 45 then return nil end return x <= 100 and 0 or nil end)
s = drive(moving)
gone = true
p = F.step(s, inp(8, 125, -40, -25, moving))
T.check(p and p.x == 40, 'the newest place still solid')
-- a jump that sets the car down over a hole (the Hampton Roads tunnel's mouth 2026-12-27): it never stood anywhere here
local hole = world(function(x, y) return (x * x + y * y > 30 * 30) and (x > 0 and 2 or 12) or nil end)
s = F.new()
T.check(F.step(s, inp(0, 0, 1, 0, hole)) == nil, 'set down over a hole: not falling yet')
T.check(F.step(s, inp(1, 0, -6, -10, hole)) == nil, '... not far enough yet')
p = F.step(s, inp(3, 0, -45, -29, hole))
T.check(p and math.abs(math.sqrt(p.x * p.x + p.y * p.y) - 35) < 1e-6, 'the nearest ring that is solid')
T.check(p and p.z == 2.5 and p.hx == 1, '... the side nearest its height, on the ground, heading kept')
T.check(F.step(s, inp(4, p.x, 2.5, 0, hole)) == nil and #s.spots == 1, 'standing there: a place like any other')
-- first seen while falling fast already
s = F.new()
T.check(F.step(s, inp(0, 0, 1, -20, hole)) == nil, 'first seen falling')
T.check(F.step(s, inp(2, 0, -45, -40, hole)) ~= nil, '... set on the ground round it')
-- no ground anywhere: no search without end
local rays = 0
local none = function() rays = rays + 1 return nil end
s = F.new()
F.step(s, inp(0, 0, 1, 0, none))
for i = 1, 40 do T.check(F.step(s, inp(i, 0, -50 * i, -50, none)) == nil, 'nothing solid near: nowhere to go') end
T.check(rays <= F.TRIES * (#F.RINGS * F.RING_N + 2) + 120, 'searched TRIES times at most, ' .. rays .. ' rays')
-- an aircraft set down in the air over ground: it may fall
local plain = world(function() return 0 end)
s = F.new()
F.step(s, inp(0, 0, 900, 0, plain))
T.check(F.step(s, inp(8, 0, 500, -60, plain)) == nil, 'ground below: left alone')

T.done('test_fallnet')
