-- luajit mod/tests/test_deck325_chain.lua
-- Bug 325 step 1 (2026-12-28): the look chains onto the span that follows from another deck. entersAt used to refuse a
-- non-abutted end ahead, so a gap on the next deck -- the span begins on the one the car rides -- was seen only once the
-- car was already on it (nearC / memB / the laptop fell this way). Now the look follows the deck ahead for as many spans
-- in a row as the braking distance needs. At a fork (2+ branches from one node) with no route it brakes only when EVERY
-- branch in the corridor has the gap, so a branch not taken never holds the car.
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
dofile(dir .. '/stubs.lua')
local G = require('beamngEarth/deckguard')

-- The decks sit over a valley (ground 2); hills (ground 10, the deck's level) only at the abutted ends -- the first
-- span's start at x=100 and the last span's landing at farHill -- so levelAt gets 10 and a missing tile over the valley
-- is a real drop.
local function world(miss, farHill)
  return {
    deckAt = function(x, y) if miss(x, y) then return 'missing', 'g17_ch' end return 'ready' end,
    groundAt = function(x, y) if x <= 120 or x >= farHill then return 10 end return 2 end,
  }
end

local function guard(spans, abut)
  local g = G.new()
  G.onSpans(g, { anchorId = 1, cx = 400, cy = 0, r = 1200, spans = spans, abut = abut }, 1)
  return g
end

local function look(g, w, x, vx, vy, clock)
  return G.look(g, { clock = clock or 0, x = x, y = 0, z = 10.5, vx = vx, vy = vy or 0,
    deckAt = w.deckAt, groundAt = w.groundAt, vehId = 1 })
end

-- Chaining onto a non-abutted span ahead needs the car to have been riding a deck on the look before (g.riding), as it
-- always has in play (the guard looks every 0.25 s). Prime one look, then test on the next.
local function look2(g, w, x, vx, vy)
  look(g, w, x, vx, vy, 0)
  return look(g, w, x, vx, vy, 0.25)
end

-- 1) a single continuation: deck A (start on the ground, far end at x=400 on another deck), deck B carries on from there
--    and lands on the ground at x=700. B's road is missing past x=520. The car on A is braked for B's gap, by the chain
--    rule ('ahead'), not the backstop (which would step aside because a span of the list reaches the gap).
do
  local w = world(function(x, y) return x > 520 end, 680)
  local g = guard({ { 100, 0, 400, 0 }, { 400, 0, 700, 0 } }, { 1, 2 })
  local d = look2(g, w, 380, 30)
  T.check(d ~= nil and d.rule == 'ahead', 'chained onto the next deck: braked, rule ' .. tostring(d and d.rule))
  T.check(d and d.key == 'g17_ch', 'the tile it waits for on the next deck')
  T.check(d and d.d >= 100 and d.d <= 230, 'the gap on the next deck: ' .. tostring(d and d.d))
end

-- 2) several short decks in a row at 150 mph: A(ground)->B->C->D(ground), all begin on the one before. The gap is on D
--    at x>700, about 550 m ahead; the look chains through B and C to find it well within the braking distance.
do
  local w = world(function(x, y) return x > 700 end, 780)
  local g = guard({ { 100, 0, 300, 0 }, { 300, 0, 450, 0 }, { 450, 0, 600, 0 }, { 600, 0, 800, 0 } }, { 1, 0, 0, 2 })
  local d = look2(g, w, 150, 67)
  T.check(d ~= nil and d.rule == 'ahead', '150 mph: chained through several decks to the gap, rule ' .. tostring(d and d.rule))
  T.check(d and d.d >= 500 and d.d <= 600, 'the gap ~550 m ahead, in reach to stop from 150 mph: ' .. tostring(d and d.d))
end

-- 3) a fork, EVERY branch missing: both branches of the fork at x=340 lose their road past x=450, so the car falls
--    whichever way -- the guard brakes (rule 'fork').
do
  local w = world(function(x, y) return x > 450 end, 580)
  local g = guard({ { 100, 0, 340, 0 }, { 340, 0, 600, 0 }, { 340, 0, 600, 100 } }, { 1, 2, 2 })
  local d = look2(g, w, 300, 30)
  T.check(d ~= nil and d.rule == 'fork', 'a fork with every branch gone: braked, rule ' .. tostring(d and d.rule))
end

-- 4) a fork, only the taken branch (straight, y=0) missing past x=450; the other branch is fine, so the car might take
--    it -- the guard does NOT brake at the fork (a branch not taken never holds the car).
do
  local w = world(function(x, y) return x > 450 and math.abs(y) < 5 end, 580)
  local g = guard({ { 100, 0, 340, 0 }, { 340, 0, 600, 0 }, { 340, 0, 600, 100 } }, { 1, 2, 2 })
  local d = look2(g, w, 300, 30)
  T.check(d == nil, 'a fork with one branch fine: not braked at the fork')
end

-- A look that also passes a route direction (the world unit vector the planned route takes out of a fork node). Prime a
-- riding look first (chaining needs g.riding), then test.
local function look2r(g, w, x, vx, vy, rdir)
  look(g, w, x, vx, vy, 0)
  return G.look(g, { clock = 0.25, x = x, y = 0, z = 10.5, vx = vx, vy = vy or 0,
    deckAt = w.deckAt, groundAt = w.groundAt, vehId = 1,
    routeDir = rdir and function() return rdir[1], rdir[2] end or nil })
end

-- the branch directions out of the fork node (340,0): straight is (1,0); the other, to (600,100), is (0.933, 0.359).
local STRAIGHT, TURN = { 1, 0 }, { 0.93326, 0.35895 }

-- 5) a fork WITH a route that takes the turning branch, and that branch's tile is missing while the straight one is fine.
--    The guard brakes for the branch the route takes even though the other is loaded (the fall the route fix is for).
do
  local w = world(function(x, y) return x > 450 and y > 30 end, 580)   -- only the turning branch (y rises) missing
  local g = guard({ { 100, 0, 340, 0 }, { 340, 0, 600, 0 }, { 340, 0, 600, 100 } }, { 1, 2, 2 })
  local d = look2r(g, w, 300, 30, 0, TURN)
  T.check(d ~= nil and d.rule == 'fork-route', 'route takes the missing branch: braked, rule ' .. tostring(d and d.rule))
end

-- 6) the same fork and the same missing (turning) branch, but the route takes the STRAIGHT branch, which is fine. The
--    guard must NOT brake -- the route's own branch is loaded, and a branch it does not take never holds it.
do
  local w = world(function(x, y) return x > 450 and y > 30 end, 580)
  local g = guard({ { 100, 0, 340, 0 }, { 340, 0, 600, 0 }, { 340, 0, 600, 100 } }, { 1, 2, 2 })
  local d = look2r(g, w, 300, 30, 0, STRAIGHT)
  T.check(d == nil, 'route takes the loaded branch while the other is missing: not braked')
end

-- 7) the released-branch count: a three-way fork whose third branch (to y<0) has been given up (g.released). Both
--    branches still guarded are missing. The fork must still reach 'every guarded branch gapped' and brake -- before the
--    fix the released branch was counted in f.total, so f.gapped (guarded only) never reached it.
do
  local w = world(function(x, y) return x > 450 and math.abs(y) < 120 end, 580)   -- all three branches missing
  local g = guard({ { 100, 0, 340, 0 }, { 340, 0, 600, 0 }, { 340, 0, 600, 100 }, { 340, 0, 600, -100 } }, { 1, 2, 2, 2 })
  look(g, w, 300, 30, 0, 0)                       -- prime (riding)
  g.released[g.spans[4].id] = 0                   -- the -y branch given up
  local d = G.look(g, { clock = 0.25, x = 300, y = 0, z = 10.5, vx = 30, vy = 0, deckAt = w.deckAt, groundAt = w.groundAt, vehId = 1 })
  T.check(d ~= nil and d.rule == 'fork', 'a released branch is not counted: the two guarded branches gapped -> braked, rule ' .. tostring(d and d.rule))
end

-- 8) the same three-way fork, the -y branch released, but now only the straight branch is missing (the turning one is
--    fine). With no route the guard must NOT brake -- a guarded branch is still open, and the car may take it.
do
  local w = world(function(x, y) return x > 450 and math.abs(y) < 5 end, 580)     -- only the straight branch missing
  local g = guard({ { 100, 0, 340, 0 }, { 340, 0, 600, 0 }, { 340, 0, 600, 100 }, { 340, 0, 600, -100 } }, { 1, 2, 2, 2 })
  look(g, w, 300, 30, 0, 0)
  g.released[g.spans[4].id] = 0
  local d = G.look(g, { clock = 0.25, x = 300, y = 0, z = 10.5, vx = 30, vy = 0, deckAt = w.deckAt, groundAt = w.groundAt, vehId = 1 })
  T.check(d == nil, 'a released branch excluded, one guarded branch still open: not braked')
end

T.done('test_deck325_chain')
