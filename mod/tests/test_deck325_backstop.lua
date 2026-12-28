-- luajit mod/tests/test_deck325_backstop.lua
-- Bug 325 (2026-12-28): the deck-guard backstop. A car riding a deck fell off its far end because the gap ahead lay on a
-- span the look does not reach (a next deck whose span begins on another deck and is only looked at once the car is on it,
-- a span past a fork, or a span list that came late under a server backlog). The backstop walks the car's own path past
-- the far end of the span it rides: where that end is NOT abutted (the deck carries on in the air) and no span of the list
-- reaches on, it brakes for the first missing tile over a drop. It keeps out where the deck lands abutted on the ground,
-- where the car steered off a deck's side, where the car is not on a deck, and where the road ahead is loaded.
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
dofile(dir .. '/stubs.lua')
local G = require('beamngEarth/deckguard')

-- A world: the deck's abutted start sits on a hill at level 10 (ground 10 for x <= 120), a valley (ground 2) under the
-- rest of it and beyond. `miss` decides which tiles are not there; `solid` (optional) which present tiles are not solid.
local function world(miss, solid)
  return {
    deckAt = function(x, y) if miss(x, y) then return 'missing', 'g17_bs_1' end return 'ready' end,
    groundAt = function(x, y) if x <= 120 then return 10 end return 2 end,
    solidAt = solid,
  }
end

local function span(a, b) return { 100, 0, b or 500, 0 } end   -- straight along y = 0, start at x = 100

local function guard(abutBits)
  local g = G.new()
  G.onSpans(g, { anchorId = 1, cx = 300, cy = 0, r = 1200, spans = { span() }, abut = { abutBits } }, 1)
  return g
end

local function look(g, w, x, vx, vy, clock)
  return G.look(g, { clock = clock or 0, x = x, y = 0, z = 10.5, vx = vx, vy = vy or 0,
    deckAt = w.deckAt, groundAt = w.groundAt, solidAt = w.solidAt, vehId = 1 })
end

-- 1) a car riding a deck, the deck ending NOT abutted (abut bit 1 only: start on the ground, far end in the air), the
--    next deck's tile missing past x = 500: the backstop brakes -- and only the backstop (toggle off: no gap found)
do
  local w = world(function(x, y) return x > 500 end)
  local g = guard(1)
  G.BACKSTOP = false
  T.check(look(g, w, 400, 30) == nil, 'backstop off: no span reaches the gap, so no gap found')
  G.BACKSTOP = true
  local d = look(g, w, 400, 30, 0, 0.25)
  T.check(d ~= nil and d.backstop == true, 'backstop on: the drawn road ends past the deck -> a gap')
  T.check(d and d.key == 'g17_bs_1', 'the tile it waits for: ' .. tostring(d and d.key))
  T.check(d and d.d >= 95 and d.d <= 135, 'the gap just past the deck end at x 500: ' .. tostring(d and d.d))
  -- the tile comes: it lets go at once
  local w2 = world(function() return false end)
  T.check(look(g, w2, 400, 30, 0, 0.5) == nil, 'the tile came: the backstop lets go')
end

-- 2) the same, but the deck lands ABUTTED on the ground at its far end (abut bits 1 + 2): the road ended, so even with
--    missing tiles past it the backstop keeps out (the car is meant to drive onto the ground there)
do
  local w = world(function(x, y) return x > 500 end)
  local g = guard(3)
  T.check(look(g, w, 400, 30) == nil, 'a deck landing abutted on the ground: the backstop keeps out')
end

-- 3) the car not on a deck (ground at its level: an ordinary road at grade): never the backstop, even with the same
--    non-abutted end and missing tiles ahead
do
  local w = world(function(x, y) return x > 500 end)
  w.groundAt = function(x, y) return 10 end          -- ground at the car's level all along: not a deck
  local g = guard(1)
  T.check(look(g, w, 400, 30) == nil, 'a road at grade: not on a deck, so no backstop')
end

-- 4) the road ahead is loaded (all tiles ready past the non-abutted end): no gap, no braking at all
do
  local w = world(function() return false end)
  local g = guard(1)
  T.check(look(g, w, 400, 30) == nil, 'a loaded road ahead: never braked for')
end

-- 5) 150 mph (67 m/s): the look reaches far enough that the backstop brakes with room to stop. The deck ends not abutted
--    at x = 700; the gap is further on at x > 850, past the span's own scan, so only the backstop can find it.
do
  local g = G.new()
  G.onSpans(g, { anchorId = 1, cx = 400, cy = 0, r = 1200, spans = { { 100, 0, 700, 0 } }, abut = { 1 } }, 1)
  local w = world(function(x, y) return x > 850 end)
  local d = look(g, w, 250, 67)
  T.check(d ~= nil and d.backstop == true, '150 mph: the backstop finds the gap past the deck end in reach')
  T.check(d and d.d >= 573, 'far enough ahead to stop from 150 mph (needs ~573 m): ' .. tostring(d and d.d))
end

-- 6) the car steered off the deck's side (crossing it, not going along it): not riding, so no backstop
do
  local w = world(function(x, y) return math.abs(y) > 10 end)   -- the gap is off to the side
  local g = guard(1)
  T.check(look(g, w, 300, 0, 30) == nil, 'crossing the deck, not riding it: no backstop')
end

T.done('test_deck325_backstop')
