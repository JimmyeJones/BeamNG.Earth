-- luajit mod/tests/test_deck325_solidity.lua
-- Bug 325 (2026-12-28): a car riding a long deck on I-95 at 100 mph ran past the end of the SOLID road. The next tile's
-- content was in (roads.deckAt 'ready') 4 s before the car, but its deck collider was not solid yet; the guard's
-- presence-only scan found no gap and did not brake, and the car drove off the solid end into a parapet (damage 261332).
-- The fix: the guard takes an optional solidAt(x, y) (core: roads.deckSolidAt). A present 'ready' tile that is not solid
-- there, over ground DROP_M or more under the deck's level, is a gap too. solidAt nil keeps the old presence-only test.
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
dofile(dir .. '/stubs.lua')
local G = require('beamngEarth/deckguard')

-- A straight deck along y = 0 from x = 0 to x = 900 over a valley (ground deckGround under the deck's 10 m level), both
-- ends on the ground at 10 m. Every tile's content is in (deckAt always 'ready': this is NOT bug 320's missing tile).
-- solidAt is false from x >= solidFrom on: the stretch whose deck collider has not gone solid yet (325's late tile).
local SPAN = { 0, 0, 450, 0, 900, 0 }
local function world(opts)
  opts = opts or {}
  local w = { solidFrom = opts.solidFrom, deckGround = opts.deckGround or 2 }
  w.deckAt = function() return 'ready' end
  w.groundAt = function(x, y)
    if x > 3 and x < 897 and math.abs(y) < 30 then return w.deckGround end
    return 10
  end
  w.solidAt = function(x) if w.solidFrom and x >= w.solidFrom then return false end return true end
  return w
end

local function guard()
  local g = G.new()
  T.check(G.onSpans(g, { anchorId = 1, cx = 0, cy = 0, r = 1200, spans = { SPAN }, abut = { 3 } }, 1),
    'span taken for the current anchor')
  return g
end

-- look from a car riding the deck at (x, 0, 10.5); withSolid passes the solidAt (nil otherwise: the old behaviour)
local function look(g, w, x, vx, withSolid, clock)
  return G.look(g, { clock = clock or 0, x = x, y = 0, z = 10.5, vx = vx, vy = 0, vehId = 1,
    deckAt = w.deckAt, groundAt = w.groundAt, solidAt = withSolid and w.solidAt or nil })
end

-- the look distance the guard uses (its own constants): v^2 / 2A + STOP_M + v * LEAD_S, capped
local function L(v) return math.min(G.LOOK_MAX_M, math.max(G.LOOK_MIN_M, v * v / (2 * G.A) + G.STOP_M + v * G.LEAD_S)) end

-- the blind spot: a present-but-unsolid deck ahead, with NO solidAt, is not guarded (the 325 bug, and the old behaviour
-- kept wherever solidAt is not supplied)
do
  local w, g = world({ solidFrom = 400 }), guard()
  T.check(look(g, w, 100, 45, false) == nil, 'ready tile, no solidAt: no gap (presence-only, unchanged)')
  T.check(next(g.riding) ~= nil, 'the car is riding the span (kin == 1)')
end

-- with solidAt: the start of the not-yet-solid stretch is a gap, found within the look distance
do
  local w, g = world({ solidFrom = 400 }), guard()         -- not solid from x = 400; car at x = 100, v = 45 (~100 mph)
  local d = look(g, w, 100, 45, true)
  T.check(d ~= nil, 'a present deck not solid yet ahead: a gap (bug 325)')
  T.check(d and math.abs(d.d - 300) <= G.SCAN_M + 1, 'the gap at the end of the solid road (~300 m): ' .. tostring(d and d.d))
  T.check(L(45) >= 300 and L(45) < 400, 'at 45 m/s the look reaches ~355 m: 300 in, 400 out (' .. string.format('%.0f', L(45)) .. ')')
end

-- a solid deck is never a false gap (solidAt true everywhere)
do
  local w, g = world({ solidFrom = nil }), guard()
  T.check(look(g, w, 100, 45, true) == nil, 'the whole deck solid: no gap, no braking')
end

-- a shallow not-solid stretch (ground ~at the deck's level) is driven on as ground, not a gap (the DROP_M test still
-- applies to a not-solid deck, so roads keeping a deck solid only just ahead is never braked for over flat ground)
do
  local w, g = world({ solidFrom = 400, deckGround = 9.5 }), guard()   -- 0.5 m under the 10 m level, < DROP_M
  T.check(look(g, w, 100, 45, true) == nil, 'not-solid deck over ground at its own level: no gap')
end

-- how far: a gap past the look distance is not seen; faster sees farther
do
  local w, g = world({ solidFrom = 800 }), guard()          -- gap at d = 700, past L(45) ~= 355
  T.check(look(g, w, 100, 45, true) == nil, 'at 45 m/s a gap 700 m ahead is out of reach')
end
do
  local w, g = world({ solidFrom = 700 }), guard()          -- gap at d = 600, within L(68) ~= 726
  local d = look(g, w, 100, 68, true)
  T.check(d ~= nil and math.abs(d.d - 600) <= G.SCAN_M + 1, 'at 68 m/s (~152 mph) a gap 600 m ahead is seen: ' .. tostring(d and d.d))
  T.check(L(68) >= 600 and L(68) < 760, 'at 68 m/s the look reaches ~726 m (' .. string.format('%.0f', L(68)) .. ')')
end
do
  local w, g = world({ solidFrom = 850 }), guard()          -- gap at d = 750, past L(68) ~= 726
  T.check(look(g, w, 100, 68, true) == nil, 'at 68 m/s a gap 750 m ahead is still out of reach')
end

T.done()
