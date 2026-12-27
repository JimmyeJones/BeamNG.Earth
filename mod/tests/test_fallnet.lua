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
T.done('test_fallnet')
