-- luajit mod/tests/test_deck345_lift.lua
-- Bug 345 (2026-12-28): a car the deck guard HELD sits at ground level under an ELEVATED deck whose approach was not
-- raised (the ground under a bridge is not graded). When that deck's tile is really in and solid, the guard puts the car
-- ON the deck (in its lane, facing along its way) instead of letting it drive on under the deck into the abutment. It
-- lifts only onto a deck that is really present (never a merely-planned height, which would drop the car through), only
-- when the deck is clearly above, only one unambiguous deck, and only the car's own route (Autodrive) or a span the car
-- stood on the line of (a player). Needs the server's planned deck heights (sp.dz, deckspans DECK_HEIGHTS).
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
local S = dofile(dir .. '/stubs.lua')
local G = require('beamngEarth/deckguard')

local put
rawset(_G, 'spawn', { safeTeleport = function(_, p) put = p end })
local veh = { applyClusterVelocityScaleAdd = function() end }

-- A guard holding before one straight span along +x from (0,0) to (120,0), its planned deck at height dz, half width hw.
local function heldGuard(dz, hw, extra)
  local g = G.new()
  local spans = { { 0, 0, 40, 0, 80, 0, 120, 0 } }
  local decks = { { dz, hw, dz, hw, dz, hw, dz, hw } }
  if extra then spans[2] = { 0, 0, 40, 0, 80, 0, 120, 0 }; decks[2] = { extra, hw, extra, hw, extra, hw, extra, hw } end
  G.onSpans(g, { anchorId = 1, cx = 0, cy = 0, r = 1200, spans = spans, abut = { 3, 3 }, decks = decks }, 1)
  g.held, g.vehId = true, 1
  return g
end

local function ctx(opts)
  opts = opts or {}
  return { clock = 1, hold = nil, getVeh = function() return veh end,
    solidAt = opts.solidAt or function() return true end, routeDir = opts.routeDir, groundAt = function() return 2 end }
end

-- deckLevelAt: the planned height interpolated along the span, nil without heights or past a published deck.
do
  local g = heldGuard(10, 5)
  local sp = g.spans[1]
  local z, hw = G._deckLevelAt(sp, 60)
  T.check(z == 10 and hw == 5, 'deckLevelAt gives the planned height and half width along the span')
  local plain = G.new()
  G.onSpans(plain, { anchorId = 1, cx = 0, cy = 0, r = 1200, spans = { { 0, 0, 120, 0 } }, abut = { 3 } }, 1)
  T.check(G._deckLevelAt(plain.spans[1], 60) == nil, 'no server heights (sp.dz nil): deckLevelAt is nil')
end

-- The core lift: a held car under a present deck 8 m above, on its route (Autodrive) -> put on the deck, keeping x,y.
do
  put = nil
  local g = heldGuard(10, 5)
  local m = G._liftUp(g, ctx({ routeDir = function() return 1, 0 end }), veh, { x = 60, y = 0, z = 2 })
  T.check(m == 'rescue', 'an Autodrive car held under an arrived deck is lifted (set-back mode)')
  T.check(put and put.x == 60 and put.y == 0, 'it is kept in its lane (same x, y)')
  T.check(put and put.z == 11, 'it is placed on the deck (planned z 10, +1 to settle)')
end

-- Safety: never lift onto a planned-only height -- the tile must be in and solid at the car.
do
  put = nil
  local g = heldGuard(10, 5)
  local m = G._liftUp(g, ctx({ routeDir = function() return 1, 0 end, solidAt = function() return false end }), veh,
    { x = 60, y = 0, z = 2 })
  T.check(m == nil and put == nil, 'the deck tile not solid yet: no lift (no teleport onto a planned-only height)')
end

-- The deck must be clearly above (>= DECK_RISE_M); a car already near deck level is not lifted.
do
  put = nil
  local g = heldGuard(10, 5)
  local m = G._liftUp(g, ctx({ routeDir = function() return 1, 0 end }), veh, { x = 60, y = 0, z = 9 })
  T.check(m == nil and put == nil, 'the car already near the deck level (1 m below): no lift')
end

-- A player (no route) is lifted only when the car stood on the span's line.
do
  put = nil
  local g = heldGuard(10, 5)
  T.check(G._liftUp(g, ctx(), veh, { x = 60, y = 0, z = 2 }) == 'rescue', 'a player on the line is lifted')
  put = nil
  local g2 = heldGuard(10, 5)
  T.check(G._liftUp(g2, ctx(), veh, { x = 60, y = 4, z = 2 }) == nil, 'a player off the line (4 m) is not lifted')
end

-- A stacked overpass (a second deck at a different height above the car): do not guess.
do
  put = nil
  local g = heldGuard(10, 5, 20)
  T.check(G._liftUp(g, ctx({ routeDir = function() return 1, 0 end }), veh, { x = 60, y = 0, z = 2 }) == nil,
    'two decks at different heights above the car: no lift')
end

-- Old server (no decks sent): nothing to lift onto.
do
  put = nil
  local g = G.new()
  G.onSpans(g, { anchorId = 1, cx = 0, cy = 0, r = 1200, spans = { { 0, 0, 120, 0 } }, abut = { 3 } }, 1)
  g.held = true
  T.check(G._liftUp(g, ctx({ routeDir = function() return 1, 0 end }), veh, { x = 60, y = 0, z = 2 }) == nil,
    'no server heights: no lift (the guard behaves exactly as before)')
end

-- Through M.update: a held car with the deck in and above is lifted by the per-frame hook (not left to drive under it).
do
  put = nil
  local g = heldGuard(10, 5)
  g.nextLook = math.huge           -- skip the look; exercise the hold->lift hook
  g.aid = 1
  local c = ctx({ routeDir = function() return 1, 0 end })
  c.pl = { x = 60, y = 0, z = 2, vx = 0, vy = 0, vehicleId = 1 }
  c.anchorId, c.dtSim, c.dtReal = 1, 0.05, 0.05
  T.check(G.update(g, c) == 'rescue' and put and put.z == 11, 'update lifts the held car onto the arrived deck')
  T.check(g.held == nil, 'the hold is released by the lift (it is not re-lifted next frame)')
end

-- Atlanta, 2027-01-01: a car held in a tunnel's cut for its late floor, a street's deck in and solid over it
do
  local right = function() return 1, 0 end
  local g = heldGuard(10, 5)
  g.danger = { span = { tunnel = true } }
  T.check(G._liftUp(g, ctx({ routeDir = right }), veh, { x = 60, y = 0, z = 2 }) == nil, 'held for a tunnel floor: stays down')
  g = heldGuard(10, 5)
  g.spans[#g.spans + 1] = { tunnel = true, id = 't1' }
  g.riding = { t1 = true }
  T.check(G._liftUp(g, ctx({ routeDir = right }), veh, { x = 60, y = 0, z = 2 }) == nil, 'in a tunnel: stays down')
  g = heldGuard(10, 5)
  T.check(G._liftUp(g, ctx({ routeDir = function() return 0.6, 0.8 end }), veh, { x = 60, y = 0, z = 2 }) == nil,
    'its road crosses under the deck: stays down')
end
T.done('deck345_lift')
