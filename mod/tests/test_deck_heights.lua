-- luajit mod/tests/test_deck_heights.lua
-- Planned deck heights + half widths per span point (deckspans DECK_HEIGHTS; bug 345 / the strip / 339-331, 2026-12-28).
-- The server's deck_spans message may carry, per span, a flat { z1, hw1, z2, hw2, ... } of the published deck height and
-- half width at each sent point (deckspans.DECK_NONE where none is published). makeSpan/onSpans store these as sp.dz[k]
-- and sp.hw[k], nil where no deck is published there; absent entirely (an old server, the switch off, or no plan yet)
-- they stay nil and the straight abutment chord stands as before. This commit only READS and STORES them; 345, the strip
-- and the set-back/drop tests use them in the commits after.
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
dofile(dir .. '/stubs.lua')
local G = require('beamngEarth/deckguard')

-- 1) makeSpan stores a deck height + half width at each point.
do
  local sp = G._makeSpan({ 0, 0, 30, 0, 60, 0 }, 3, { 8.0, 4.0, 9.5, 4.0, 11.0, 4.0 })
  T.check(sp ~= nil and sp.n == 3, 'the span is built')
  T.check(sp.dz and sp.dz[1] == 8.0 and sp.dz[2] == 9.5 and sp.dz[3] == 11.0, 'dz holds the deck height at each point')
  T.check(sp.hw and sp.hw[1] == 4.0 and sp.hw[3] == 4.0, 'hw holds the half width at each point')
end

-- 2) a DECK_NONE point keeps no height there (the chord stands for that point).
do
  local sp = G._makeSpan({ 0, 0, 60, 0, 120, 0 }, 3, { 8.0, 4.0, 10.0, 4.0, -9999, 0 })
  T.check(sp.dz and sp.dz[1] == 8.0 and sp.dz[2] == 10.0, 'the covered points keep their height')
  T.check(sp.dz[3] == nil and sp.hw[3] == nil, 'the point past the deck (DECK_NONE) keeps no height')
end

-- 3) no deck, an empty deck, a short one, or all points DECK_NONE: no heights at all (fallback to the chord, as before).
do
  T.check(G._makeSpan({ 0, 0, 60, 0 }, 3).dz == nil, 'no deck argument: sp.dz is nil')
  T.check(G._makeSpan({ 0, 0, 60, 0 }, 3, {}).dz == nil, 'an empty deck: sp.dz is nil')
  T.check(G._makeSpan({ 0, 0, 60, 0 }, 3, { 8.0 }).dz == nil, 'a deck too short for the points: sp.dz is nil')
  T.check(G._makeSpan({ 0, 0, 60, 0 }, 3, { -9999, 0, -9999, 0 }).dz == nil, 'all points DECK_NONE: sp.dz is nil')
end

-- 4) onSpans threads msg.decks[i] onto each span; a message with no decks leaves every span without heights (old server).
do
  local g = G.new()
  G.onSpans(g, { anchorId = 1, cx = 0, cy = 0, r = 1200,
    spans = { { 0, 0, 60, 0 }, { 0, 100, 60, 100 } }, abut = { 3, 3 },
    decks = { { 8.0, 4.0, 11.0, 4.0 }, {} } }, 1)
  T.check(#g.spans == 2, 'both spans are kept')
  T.check(g.spans[1].dz and g.spans[1].dz[2] == 11.0, 'span 1 got its deck heights')
  T.check(g.spans[2].dz == nil, 'span 2 (an empty decks entry) has no heights')

  local g2 = G.new()
  G.onSpans(g2, { anchorId = 1, cx = 0, cy = 0, r = 1200, spans = { { 0, 0, 60, 0 } }, abut = { 3 } }, 1)
  T.check(g2.spans[1] and g2.spans[1].dz == nil, 'a message with no decks leaves the span without heights')
end

T.done('deck_heights')
