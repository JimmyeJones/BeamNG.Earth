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

-- 5) bug 339: a car on a SOLID deck is never set back. The drop test in fell() is the straight line between the span's
--    abutments; a real deck sags below it, so a car driving the solid deck at speed read as RESCUE_DROP under the line
--    and was "rescued" (b4G: 81 and 73 mph, surface ~0.2 m under the car). A solid surface within SURFACE_HOLD_M under
--    the car means it is on something, not falling.
do
  local g = G.new()
  -- a 100 m span whose abutments sit at z=40; the drop test's line is at 40, while the car (on the real deck) is lower
  G.onSpans(g, { anchorId = 1, cx = 2050, cy = 2277, r = 400, spans = { { 2000, 2277, 2100, 2277 } }, abut = { 3 } }, 1)
  local sp = g.spans[1]
  local function fell(surf, cz)
    g.ep = { id = sp.id, span = sp, vehId = 1, safe = { 2010, 2277, 40, 0 }, confirmed = true, level = 40, untilT = 100 }
    g.released, g.lastRescue = {}, nil
    return G.fell(g, { clock = 10, x = 2051.78, y = 2277.72, z = cz, vx = 36, vy = 0,
      groundAt = function() return 40 end, surfaceAt = surf and function() return surf end or nil, vehId = 1 })
  end
  T.check(fell(nil, 35.296) ~= nil, 'with no surface reading (old code) the car on the deck was set back -- the 339 bug')
  T.check(fell(35.079, 35.296) == nil, '339 (1) b4G 307.45: surface 0.2 m under at 81 mph -- not set back')
  T.check(fell(22.154, 22.355) == nil, '339 (2) b4G 406.76: surface 0.2 m under at 73 mph -- not set back')
  T.check(fell(nil, 35.296) ~= nil, 'no surface at all (truly over a void): still set back')
  T.check(fell(25, 35.296) ~= nil, 'surface 10 m under (a real fall): still set back')
  T.check(fell(34.3, 35.296) == nil, 'surface just within 1 m under: held')
  T.check(fell(34.0, 35.296) ~= nil, 'surface more than 1 m under: a fall, set back')
end

-- 6) bug 331, deck-under-the-wheels, compared with the block's OWN GROUND, not the straight abutment line: onSolidDeck
--    answers for the TILE at (x,y), so a car on the GROUND under a finished viaduct (its tile ready+solid overhead)
--    passes it, and within LEVEL_M the loose level test too. The surface under the wheels must stand DECK_RISE_M (2 m)
--    above the block's own ground to count as a deck.
do
  local w = rworld(400)                     -- valley ground 2 under the deck; tiles ready, not solid past x=400
  local function look2(g, sfn)
    return G.look(g, { clock = 0, x = 300, y = 0, z = 10, vx = 30, vy = 0,
      deckAt = w.deckAt, groundAt = w.groundAt, solidAt = w.solidAt, surfaceAt = sfn, vehId = 1 })
  end
  local g = guard(); local d = look2(g, function() return 10 end)   -- surface 8 m above the ground: a deck
  T.check(d ~= nil, 'a gap is still found (surfaceAt only gates the set-back point, not detection)')
  T.check(g.ep and g.ep.safe ~= nil, 'surface 8 m above the ground: a deck -- the point is kept')
  g = guard(); look2(g, function() return 2 end)                     -- surface level with the ground: under the viaduct
  T.check(g.ep and g.ep.safe == nil, 'surface level with the ground (ground beneath the viaduct): not kept')
  g = guard(); look2(g, function() return 3.5 end)                   -- 1.5 m above the ground: not a deck
  T.check(g.ep and g.ep.safe == nil, 'surface only 1.5 m above the ground: not a deck, not kept')
  g = guard(); look2(g, function() return nil end)                   -- no surface under the car at all
  T.check(g.ep and g.ep.safe == nil, 'no surface under the car (over a void): not kept')
  g = guard(); look2(g, nil)                                         -- no surfaceAt at all (tests / no engine)
  T.check(g.ep and g.ep.safe ~= nil, 'no surfaceAt available: the tile check alone keeps the point, as before')
end

-- 6b) a deck sagging 4 m below the straight abutment line: the line (best.level ~ 14) sits far above the real deck
--     (z 10), so the OLD "surface within 1.5 m of best.level" test rejected this good place and a real fall there found
--     none. Comparing the surface (10) with the block's own ground (2) keeps it. b4G's viaduct was exactly this -- 339
--     fired because the real deck was >3 m under the line.
do
  local w = {                               -- abutment ground 14; valley 2; the real deck the car rides is at z 10
    deckAt = function() return 'ready' end,
    groundAt = function(x, y) if x <= 20 then return 14 end return 2 end,
    solidAt = function(x, y) return x <= 400 end,
  }
  local g = G.new()
  G.onSpans(g, { anchorId = 1, cx = 300, cy = 0, r = 1200, spans = { { 0, 0, 600, 0 } }, abut = { 1 } }, 1)
  local d = G.look(g, { clock = 0, x = 300, y = 0, z = 10, vx = 30, vy = 0,
    deckAt = w.deckAt, groundAt = w.groundAt, solidAt = w.solidAt, surfaceAt = function() return 10 end, vehId = 1 })
  T.check(d ~= nil and d.level and d.level >= 13,
    'the abutment line is ~14, well above the real deck z 10: level=' .. tostring(d and d.level))
  T.check(g.ep and g.ep.safe ~= nil and g.ep.safe[3] == 10,
    'the sagging deck (surface 8 m above the ground) is kept at z 10, not rejected by the line')
end

-- 7) the fallback when NO point qualifies (a first visit, the car already close to the gap, or only the ground under it
--    qualifies): ep.safe stays nil and fell() sets the car back nowhere -- never the ground under the bridge.
do
  local w = rworld(400)
  local g = guard()
  G.look(g, { clock = 0, x = 300, y = 0, z = 10, vx = 30, vy = 0,
    deckAt = w.deckAt, groundAt = w.groundAt, solidAt = w.solidAt, surfaceAt = function() return 2 end, vehId = 1 })
  T.check(g.ep and g.ep.safe == nil, 'only the ground under the car qualifies: ep.safe is nil')
  local back = G.fell(g, { clock = 1, x = 300, y = 0, z = 2, vx = 30, vy = 0,
    groundAt = w.groundAt, surfaceAt = function() return 2 end, vehId = 1 })
  T.check(back == nil, 'with no safe point, fell() returns nil: the car is not set back to the ground under the bridge')
end

T.done('test_deck325_rescue')
