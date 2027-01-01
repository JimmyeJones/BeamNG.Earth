-- luajit mod/tests/test_deckstrip_heights.lua
-- Bug 320 extension (2026-12-28): the temporary deck strip follows the server's PLANNED deck heights (sp.dz, deckspans
-- DECK_HEIGHTS) where the plan is published, so it is exact at both ends and sits at the real deck height -- an ELEVATED
-- viaduct is a strip up at the deck, not a chord sagging down onto the ground between the abutments. An end whose deck
-- stands clear of its ground (ELEV_M) starts/ends the strip at the deck, with no ground cap and no ramp down to a ground
-- far below it. Without sp.dz (an old server, the switch off, no plan yet) the strip is the old ground-to-ground chord.
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
dofile(dir .. '/stubs.lua')
local S = require('beamngEarth/deckstrip')
local G = require('beamngEarth/deckguard')

local out = G._outside
-- A 4-point straight span along +x, 120 m, abutted at both ends, with a published deck at height dz (half width 5).
local function decked(dz)
  local flat, deck = { 0, 0, 40, 0, 80, 0, 120, 0 }, {}
  for k = 1, 4 do deck[2 * k - 1], deck[2 * k] = dz, 5 end
  return G._makeSpan(flat, 3, deck)
end
local function ground(_, _) return 2 end          -- flat ground at 2 everywhere (the valley / road under the viaduct)

-- deckZAt: the planned height along the span, nil without heights.
do
  local sp = decked(10)
  T.check(S._deckZAt(sp, 0) == 10 and S._deckZAt(sp, 60) == 10 and S._deckZAt(sp, 120) == 10, 'deckZAt gives the deck height')
  T.check(S._deckZAt(G._makeSpan({ 0, 0, 120, 0 }, 3), 60) == nil, 'no server heights: deckZAt nil (the strip chord stands)')
end

-- An elevated viaduct (deck 10, ground 2): the strip sits at the deck across the span, no ground cap at the ends.
do
  local pts = S.line(decked(10), ground, out, nil)
  T.check(pts ~= nil, 'a strip is laid for the elevated span')
  T.check(#pts == 12, 'elevated ends: just the 4 span points, no ground cap or ramp')
  T.check(pts[1] == 0 and pts[3] == 10, 'it starts at the first span point, up at the deck (10), not the ground (2)')
  T.check(pts[10] == 120 and pts[12] == 10, 'it ends at the last span point, up at the deck')
  local mid = pts[6]                                -- z of the 2nd point (x=40)
  T.check(mid == 10, 'the middle is at the deck height, not sagging toward the ground')
end

-- A deck only mildly above the ground (3 vs 2): ends are NOT elevated, so the ground caps stay, but the deck still
-- follows sp.dz (3), not the sagging chord.
do
  local pts = S.line(decked(3), ground, out, nil)
  T.check(pts ~= nil and #pts > 12, 'a near-grade deck keeps its ground end caps')
  local sawDeck = false
  for k = 1, #pts / 3 do if pts[3 * k] == 3 then sawDeck = true end end
  T.check(sawDeck, 'the span points follow the deck height (3)')
end

-- A steep elevated deck (10 -> 40 over 120 m, grade 0.25 > MAX_GRADE): the ends-too-steep rule does not reject a viaduct.
do
  local flat, deck = { 0, 0, 40, 0, 80, 0, 120, 0 }, { 10, 5, 20, 5, 30, 5, 40, 5 }
  local sp = G._makeSpan(flat, 3, deck)
  local pts = S.line(sp, ground, out, nil)
  T.check(pts ~= nil, 'a steep elevated viaduct is still laid (the grade rule is for ground-to-ground chords)')
  T.check(pts[3] == 10 and pts[#pts] == 40, 'it rises with the deck, 10 to 40')
end

-- The start-step fix (lead's drive data, r3/r4): a raised-but-not-elevated deck ramps from the ground up to the deck,
-- so there is no step where the car drives onto the strip (before, the strip capped at the ground then jumped to the deck).
do
  local pts = S.line(decked(3.5), ground, out, nil)        -- deck 3.5, ground 2: raised 1.5 m (< ELEV_M), kept its caps
  local maxJump = 0
  for k = 2, #pts / 3 do maxJump = math.max(maxJump, math.abs(pts[3 * k] - pts[3 * (k - 1)])) end
  T.check(maxJump <= 0.3, 'no step onto the strip: consecutive heights change <= 0.3 m (a smooth ramp, not a jump)')
end

-- A deck and its road going down at 4 %, the block's ground 0.8 m low just past the end (Atlanta, 33.7581,-84.37846,
-- 2027-01-01): the strip goes on down with the deck, no level piece and dive.
do
  local flat, deck = { 0, 0, 40, 0, 80, 0, 120, 0 }, { 14.8, 5, 13.2, 5, 11.6, 5, 10, 5 }
  local function g(x)
    local road = 10 - 0.04 * (x - 120)
    if x < 0 then return 14.8 end
    return x < 130 and road - 0.8 or road - 0.01
  end
  local pts = S.line(G._makeSpan(flat, 3, deck), g, out, nil)
  local worst, last = 0, nil
  for k = 2, #pts / 3 do
    local x0, x1 = pts[3 * k - 5], pts[3 * k - 2]
    if x1 > 80 and x1 <= 132 and x1 - x0 > 0.5 then
      local s = (pts[3 * k] - pts[3 * k - 3]) / (x1 - x0)
      if last then worst = math.max(worst, math.abs(s - last)) end
      last = s
    end
  end
  T.check(worst <= 0.025, 'past its end the strip keeps the deck\'s slope: greatest kink ' .. worst)
  local sp = G._makeSpan(flat, 3, deck)
  T.check(math.abs(S.edgeHeight(sp, false, 10, 9) - 9.76) < 1e-6, 'the deck\'s slope carried on')
  T.check(S.edgeHeight(sp, false, 10, 9.9) == 9.9, 'not under the ground there')
  T.check(S.edgeHeight(sp, true, 14.8, 14.8) == 14.8, 'not over both')
end

-- No server heights: the strip is the old ground-to-ground chord (here flat at the ground, 2), unchanged.
do
  local sp = G._makeSpan({ 0, 0, 40, 0, 80, 0, 120, 0 }, 3)
  local pts = S.line(sp, ground, out, nil)
  T.check(pts ~= nil, 'a strip is still laid without heights')
  local onGround = true
  for k = 1, #pts / 3 do if pts[3 * k] > 2.01 then onGround = false end end
  T.check(onGround, 'every point sits on the ground chord (<=2): the old behaviour')
end

T.done('deckstrip_heights')
