-- luajit mod/tests/test_deck325_rescue.lua
-- Bug 325 step 2 / bug 331 (2026-12-28): a rescue set-back must land ON the solid deck at the deck's height, never on
-- the ground under a viaduct. The recording used M.holds, which took the block's ground within SAFE_GROUND_M under the
-- car as a hold, so a car only ~5 m above the ground recorded a ground point and was set back below the deck (the car
-- then drove on and fell again). Now the approach safe point is kept only where M.onSolidDeck is true: the road tile
-- there is 'ready' AND its deck collider is solid (deckSolidAt). The deck's own height comes from the car's z on the
-- solid deck, so the set-back is at deck height.
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
dofile(dir .. '/stubs.lua')
local G = require('beamngEarth/deckguard')

-- Deck A from (0,0) to (600,0), abutted at its start (abut={1}) so its level is the start's ground, 10. It sits over a
-- valley (ground 2). Every road tile is present ('ready'), but past solidTo the deck collider is not solid yet
-- (deckSolidAt false): the solidity gap. A car riding the solid part is braked; the rescue point must be at z~10 (the
-- solid deck), never the valley ground at z~2.
local function rworld(solidTo)
  return {
    deckAt = function() return 'ready' end,
    groundAt = function(x, y) if x <= 20 then return 10 end return 2 end,
    solidAt = function(x, y) return x <= solidTo end,
  }
end

local function guard()
  local g = G.new()
  G.onSpans(g, { anchorId = 1, cx = 300, cy = 0, r = 1200, spans = { { 0, 0, 600, 0 } }, abut = { 1 } }, 1)
  return g
end

local function look(g, w, x, vx)
  return G.look(g, { clock = 0, x = x, y = 0, z = 10, vx = vx or 0, vy = 0,
    deckAt = w.deckAt, groundAt = w.groundAt, solidAt = w.solidAt, vehId = 1 })
end

-- 1) the safe point is recorded ON the solid deck, at the deck's height (z ~ 10), not on the valley ground (z ~ 2).
do
  local w = rworld(400)                 -- solid to x=400, not solid past it
  local g = guard()
  local d = look(g, w, 300, 30)         -- car on the solid deck at x=300, gap (not solid) past x=400
  T.check(d ~= nil, 'a gap found ahead on the not-solid part')
  T.check(g.ep ~= nil and g.ep.safe ~= nil, 'a rescue safe point was recorded')
  T.check(g.ep.safe and g.ep.safe[3] >= 9 and g.ep.safe[3] <= 11,
    'the safe point is at the deck height ~10, not the valley ground ~2: z=' .. tostring(g.ep.safe and g.ep.safe[3]))
  T.check(g.ep.safe and g.ep.safe[1] <= 400, 'the safe point is on the solid part (x<=400): x=' .. tostring(g.ep.safe and g.ep.safe[1]))
end

-- 2) never a set-back onto a piece not solid yet: a car over a not-solid tile records no safe point there.
do
  local w = rworld(100)                 -- solid only to x=100; the car at x=300 is over a not-solid tile
  local g = guard()
  local d = look(g, w, 300, 30)
  T.check(d ~= nil, 'the not-solid deck under the car is itself a gap')
  T.check(g.ep ~= nil and g.ep.safe == nil, 'no safe point recorded on a not-solid piece')
end

-- 3) M.onSolidDeck: ready+solid yes; ready+not-solid no; missing no; no grid no.
do
  local grid = G.pointGrid(function(x, y) if x > 400 then return 'missing', 'g17_r' end return 'ready' end)
  local solid = function(x, y) return x <= 200 end
  T.check(G.onSolidDeck(grid, solid, 100, 0) == true, 'ready and solid: on the deck')
  T.check(G.onSolidDeck(grid, solid, 300, 0) == false, 'ready but not solid: not on the deck')
  T.check(G.onSolidDeck(grid, solid, 500, 0) == false, 'tile missing: not on the deck')
  T.check(G.onSolidDeck(nil, solid, 100, 0) == false, 'no grid: not on the deck')
  T.check(G.onSolidDeck(grid, nil, 100, 0) == true, 'no solidAt (old callers/tunnels): presence is enough')
end

-- 4) the 331 point itself: the ground under a viaduct, where the deck tile is MISSING but the ground is right under the
--    car. M.holds (the old test) said yes -- that is how the set-back went below the deck. M.onSolidDeck says no.
do
  local grid = G.pointGrid(function(x, y) return 'missing', 'g17_v' end)
  local groundAt = function(x, y) return 4.4 end        -- ground right under a car at z~4.6
  T.check(G.holds(grid, groundAt, 3663, 2218, 4.6) == true, 'old holds: the ground under the viaduct counted as a hold')
  T.check(G.onSolidDeck(grid, function() return true end, 3663, 2218) == false,
    'onSolidDeck: a missing deck tile is never a set-back place, however close the ground')
end

T.done('test_deck325_rescue')
