-- luajit mod/tests/test_deckguard.lua (deckguard.lua: the car slowed before a bridge whose road tile has not come)
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
dofile(dir .. '/stubs.lua')
local G = require('beamngEarth/deckguard')

-- A bridge along y = 0 from x = 300 to x = 360 over a valley (its ground 8 m under the road's 10 m), both ends on the
-- ground; the road tile covering x >= 296 missing unless `ready`.
local function world(opts)
  opts = opts or {}
  local w = { ready = opts.ready or false, deckGround = opts.deckGround or 2, x0 = opts.x0 or 300, x1 = opts.x1 or 360 }
  w.deckAt = function(x, y)
    if w.ready or x < w.x0 - 4 then return 'ready' end
    return 'missing', 'g17_1_2'
  end
  w.groundAt = function(x, y)
    if x > w.x0 + 3 and x < w.x1 - 3 and math.abs(y) < 30 then return w.deckGround end
    return 10
  end
  return w
end

local function guard(spans, abut, aid)
  local g = G.new()
  T.check(G.onSpans(g, { anchorId = aid or 1, cx = 0, cy = 0, r = 1200, spans = spans, abut = abut or { 3 } }, 1)
    == ((aid or 1) == 1), 'spans taken for the current anchor only')
  return g
end

local SPAN = { 300, 0, 330, 0, 360, 0 }

local function look(g, w, x, y, z, vx, vy, clock, vehId)
  return G.look(g, { clock = clock or 0, x = x, y = y, z = z or 10.5, vx = vx, vy = vy or 0, deckAt = w.deckAt,
    groundAt = w.groundAt, vehId = vehId or 1 })
end

-- spans
do
  local g = guard({ SPAN }, { 3 }, 2)
  T.check(#g.spans == 0 and g.aid == nil, "another anchor's spans: none")
  local sp = G._makeSpan(SPAN, 2)
  T.check(sp and sp.n == 3 and math.abs(sp.len - 60) < 1e-9 and not sp.abut0 and sp.abut1, 'span parsed: points, length, ends')
  T.check(G._makeSpan({ 1, 2 }, 3) == nil and G._makeSpan({ 1, 2, 0 / 0, 4 }, 3) == nil, 'a bad span is left out')
end

-- the gap ahead: found, at its entry
do
  local w = world()
  local g = guard({ SPAN })
  local d = look(g, w, 120, 0, 10.5, 30, 0)
  T.check(d ~= nil, 'a bridge ahead whose tile has not come: a gap')
  T.check(d and d.d >= 175 and d.d <= 195, 'the gap where the ground under the span drops: ' .. tostring(d and d.d))
  T.check(d and d.key == 'g17_1_2', 'the tile it waits for')
  T.check(G.waitKeys(g)[1] == 'g17_1_2', 'pose.deckWait names it')
  w.ready = true
  T.check(look(g, w, 120, 0, 10.5, 30, 0, 0.25) == nil and G.waitKeys(g) == nil, 'the tile came: no gap')
end

-- tunnels: a tunnel along y = 0 from x = 300 to x = 900, its mouth (open ground) from 298 to 330; the block's ground 10 m
-- before it, a hill over it; the road tiles from 296 on missing unless `ready`
do
  local function tun(open)
    local w = { ready = false }
    w.deckAt = function(x) if w.ready or x < 296 or (w.till and x < w.till) then return 'ready' end return 'missing', 'g17_7_7' end
    w.groundAt = function(x) if x > 330 and x < 870 then return 30 end return 10 end
    w.rays = 0
    w.openAt = function(x) w.rays = w.rays + 1; return open and ((x >= 298 and x <= 330) or (x >= 870 and x <= 902)) end
    return w
  end
  local function tguard()
    local g = G.new()
    G.onSpans(g, { anchorId = 1, spans = {}, abut = {}, tunnels = { { 300, 0, 600, 0, 900, 0 } }, tunnelAbut = { 3 } }, 1)
    return g
  end
  local function tl(g, w, x, z, vx, clock)
    return G.look(g, { clock = clock or 0, x = x, y = 0, z = z, vx = vx, vy = 0, deckAt = w.deckAt, groundAt = w.groundAt,
      openAt = w.openAt, vehId = 1 })
  end
  local w, g = tun(true), tguard()
  T.check(#g.spans == 1 and g.spans[1].tunnel, 'a tunnel from the message')
  local d = tl(g, w, 120, 10.5, 30)
  T.check(d and d.d >= 175 and d.d <= 185 and d.key == 'g17_7_7', 'an open mouth, its tile missing: a gap at the mouth')
  T.check(G.waitKeys(g) and G.waitKeys(g)[1] == 'g17_7_7', 'its tile asked for first')
  w.ready = true
  T.check(tl(g, w, 120, 10.5, 30, 0.25) == nil, 'the tube is there: driven on')
  w, g = tun(false), tguard()
  T.check(tl(g, w, 120, 10.5, 30) == nil and w.rays > 0 and w.rays < 60, 'a tunnel with ground at its mouth: driven on')
  w = tun(true); w.openAt = nil
  T.check(tl(tguard(), w, 120, 10.5, 30) == nil, 'no ray in this game: as before')
  T.check(tl(tguard(), tun(true), 120, 10.5, -30) == nil, 'driving away from it: none')
  -- over the hill on another road along it
  T.check(tl(tguard(), tun(true), 500, 30.5, 30) == nil, 'on the ground over the tunnel: none')
  -- in the tube, deep under the ends' line: the next tile missing is a gap; never a rescue by height
  w, g = tun(true), tguard()
  w.till = 520
  tl(g, w, 299, 10.5, 30, 0)
  d = tl(g, w, 400, -15, 30, 0.25)
  T.check(d and d.x >= 518 and d.x <= 524, 'in the tube, the next piece missing: a gap there: ' .. tostring(d and d.x))
  g.ep.safe, g.ep.confirmed = { 290, 0, 10.5, 0 }, true
  T.check(G.fell(g, { clock = 0.3, x = 400, y = 0, z = -15, vx = 30, vy = 0, groundAt = w.groundAt, vehId = 1 }) == nil,
    'a car deep in its tube is not set back')
end

-- bug 351 (Fort McHenry, tunI drive at 88 mph): an APPROACHING car (not yet in the cut) must brake for a floor tile
-- missing DEEP in the tunnel, past its mouth, while it can still stop -- not meet it at 0 m as it drops into the cut. The
-- mouth tile is loaded (present) and its ground is open; the old scan stopped MOUTH_M = 80 m in and, the mouth not
-- missing, found no gap, so the car drove in and hit the next tile's gap at speed (log: 49968 at 274 m, 49969 at 0 m).
do
  local function tun3(deep)   -- open mouth; tiles ready before `deep`, missing from `deep` on (the deep tile is the gap)
    local w = {}
    w.deckAt = function(x) if x < deep then return 'ready' end return 'missing', 'g17_7_7' end
    w.groundAt = function(x) if x <= 340 or x >= 860 then return 10 end return nil end   -- open cut in the interior
    w.openAt = function(x) return (x >= 298 and x <= 330) or (x >= 870 and x <= 902) end
    return w
  end
  local function tg()
    local g = G.new()
    G.onSpans(g, { anchorId = 1, spans = {}, abut = {}, tunnels = { { 300, 0, 600, 0, 900, 0 } }, tunnelAbut = { 3 } }, 1)
    return g
  end
  local function tl(g, w, x, z, vx, clock, routeDir)
    return G.look(g, { clock = clock or 0, x = x, y = 0, z = z, vx = vx, vy = 0, deckAt = w.deckAt, groundAt = w.groundAt,
      openAt = w.openAt, routeDir = routeDir, vehId = 1 })
  end
  -- the mouth and first 100 m are loaded (ready to 400), the tile at 400 on is missing; car approaching at 40 m/s on the
  -- surface (z 10.5), 150 m before the gap -- the fix commits at the open mouth and finds the deep gap, well before it
  local w, g = tun3(400), tg()
  local d = tl(g, w, 250, 10.5, 40)
  T.check(d and d.x >= 395 and d.x <= 445 and d.key == 'g17_7_7',
    'bug 351: approaching, a deep tile missing past the loaded open mouth is a gap (old code drove in): ' .. tostring(d and d.x))
  -- the mouth is NOT open (the tunnel is not carved on this path) and there is no route: no false brake
  local w2, g2 = tg(), nil
  w2 = { deckAt = function(x) if x < 400 then return 'ready' end return 'missing', 'g17_7_7' end,
    groundAt = function() return 10 end, openAt = function() return false end }
  T.check(tl(tg(), w2, 250, 10.5, 40) == nil, 'bug 351: a closed mouth and no route is driven on, not braked')
  -- the mouth TILE itself is missing (so the ray cannot tell it is open) but the car's route runs straight into the
  -- tunnel: committed, so the missing mouth is braked for (the ray-only test would have driven on)
  local w3 = { deckAt = function(x) if x < 300 then return 'ready' end return 'missing', 'g17_7_7' end,
    groundAt = function() return 10 end, openAt = function() return false end }
  local dr = tl(tg(), w3, 250, 10.5, 40, 0, function() return 1, 0 end)
  T.check(dr and dr.key == 'g17_7_7', 'bug 351: a missing mouth the ray cannot confirm, the route leads in: a gap')
  -- but a route that crosses the tunnel (a road over it) must not commit it -- no false brake
  local dc = tl(tg(), w3, 250, 10.5, 40, 0, function() return 0, 1 end)
  T.check(dc == nil, 'bug 351: a route crossing the tunnel (not into it) does not commit it')
end

-- Atlanta, Piedmont Avenue (2027-01-01): the road lies in an open cut (10) inside the mapped tunnel, and where its cover
-- begins (x = 500, the ground 15, closed) the floor's tile is missing. No route.
do
  local function lk(miss, top, x)
    local g = G.new()
    G.onSpans(g, { anchorId = 1, spans = {}, abut = {}, tunnels = { { 300, 0, 600, 0, 900, 0 } }, tunnelAbut = { 3 } }, 1)
    return G.look(g, { clock = 0, x = x, y = 0, z = 10.5, vx = 30, vy = 0, vehId = 1,
      groundAt = function(gx) return gx >= 500 and top or 10 end, openAt = function() return false end,
      deckAt = function(gx) return (gx >= 500 and miss) and 'missing' or 'ready' end })
  end
  local d = lk(true, 15, 380)
  T.check(d ~= nil and math.abs(d.x - 500) <= 4, 'the floor missing where the cover begins: a gap: ' .. tostring(d and d.x))
  T.check(lk(false, 15, 380) == nil, 'the floor in: driven on')
  T.check(lk(true, 10.8, 380) == nil, 'flat ground over it: driven on')
end
do  -- the route's way at a place, from points far apart
  local xs, ys = { 0, 400, 400 }, { 0, 0, 300 }
  local a, b = G.dirAt(xs, ys, 3, 200, 5)
  T.check(a and a > 0.99 and math.abs(b) < 0.05, 'between two points far apart')
  a, b = G.dirAt(xs, ys, 3, 400, 0)
  T.check(a and math.abs(a) < 1e-9 and b == 1, 'at a corner: the way out of it')
  T.check(G.dirAt(xs, ys, 3, 200, 30) == nil, 'not near the line')
  T.check(G.dirAt(xs, ys, 3, 400, 299) == nil, 'at its end: none')
end

-- #303 (Fort McHenry): a car genuinely in a tunnel's cut must have the next missing floor tile guarded even past the
-- mouth (the old scan started only UNDER_M = 3 m deep, so a car still shallow on the descent fell back to the mouth-only
-- openAt scan and drove into the next gap). But a car that is only "riding" by entersAt's line-229 memory while actually
-- on a road OVER the tunnel, at grade, must NOT be stopped for a late road tile above it. Deck/portals 18, hill over it 20.
do
  local function tun2(till)
    local w = { till = till }
    w.deckAt = function(x) if x < 296 or x < w.till then return 'ready' end return 'missing', 'g17_7_7' end
    w.groundAt = function(x) if x > 330 and x < 870 then return 20 end return 18 end  -- a hill (20) over the tunnel; portals at 18
    w.openAt = function(x) return (x >= 298 and x <= 330) or (x >= 870 and x <= 902) end
    return w
  end
  local function tg()
    local g = G.new()
    G.onSpans(g, { anchorId = 1, spans = {}, abut = {}, tunnels = { { 300, 0, 600, 0, 900, 0 } }, tunnelAbut = { 3 } }, 1)
    return g
  end
  local function tl2(g, w, x, z, vx, clock)
    return G.look(g, { clock = clock or 0, x = x, y = 0, z = z, vx = vx, vy = 0, deckAt = w.deckAt, groundAt = w.groundAt,
      openAt = w.openAt, vehId = 1 })
  end
  -- in the cut: entered at the portal (z 18), now 150 m in (past MOUTH_M) and ~2 m under the hill (18 < 20 - 0.5); the
  -- next missing tile (x >= 520) is a gap -- caught though shallower than the old UNDER_M = 3 m
  local w, g = tun2(520), tg()
  tl2(g, w, 310, 18, 30, 0)
  local d = tl2(g, w, 450, 18, 30, 0.25)
  T.check(d and d.x >= 518 and d.x <= 524,
    '#303: a car in the tunnel cut past the mouth: the next missing tile is a gap: ' .. tostring(d and d.x))
  -- over the tunnel: entered at the portal, then on a road at grade above the tunnel (z 20.5 >= ground 20, not in the
  -- cut); a late road tile there must not stop it, though entersAt still calls it riding (line 229)
  w, g = tun2(520), tg()
  tl2(g, w, 310, 18, 30, 0)
  T.check(tl2(g, w, 450, 20.5, 30, 0.25) == nil,
    '#303: a car on a road over the tunnel (at grade, entered by the mouth) is not stopped for a late tile above it')
  -- the real Fort McHenry case: the tunnel's cut is an open bore -- no ground under the car (groundAt nil) -- and the
  -- deck tile is missing, so the car fell out of the world though inside the committed block (beamng.log 653.1 s, inside
  -- block -1920,-1024). The old z < gcar - 3 test is false when gcar is nil, so the full scan never ran; inCut's
  -- gcar == nil branch is what catches it.
  local function tunHole(till)
    local w = { till = till }
    w.deckAt = function(x) if x < 296 or x < w.till then return 'ready' end return 'missing', 'g17_7_7' end
    w.groundAt = function(x) if x <= 340 or x >= 860 then return 10 end return nil end  -- open cut (no floor) in the interior
    w.openAt = function(x) return (x >= 298 and x <= 330) or (x >= 870 and x <= 902) end
    return w
  end
  w, g = tunHole(520), tg()
  tl2(g, w, 310, 10, 30, 0)                            -- enters at the portal (ground 10), riding
  local dh = tl2(g, w, 450, 10, 30, 0.25)              -- 150 m in, no ground under the car (open cut); tile missing at x >= 520
  T.check(dh and dh.x >= 518 and dh.x <= 524,
    '#303: an open tunnel cut (no ground under the car) with the next tile missing is a gap: ' .. tostring(dh and dh.x))
end

-- #322 (Fort McHenry): the graded ground, with the tunnel's opening, waits while a car is beside a tunnel whose floor is
-- not in (core.lua M._refreshGround)
do
  local g = G.new()
  G.onSpans(g, { anchorId = 1, spans = { { 1000, 0, 1100, 0 } }, abut = { 3 }, tunnels = { { 300, 0, 600, 0, 900, 0 } }, tunnelAbut = { 3 } }, 1)
  local function grid(ready) return { xy = function(x, y) return x / 100, y / 100 end,
    at = function(ix) if ready(ix) then return 'ready' end return 'missing', 'k' .. ix end } end
  local none, all = grid(function() return false end), grid(function() return true end)
  T.check(G.holeNear(g, none, 310, 0) == 'k3', '#322: at the mouth, its floor missing: the ground waits')
  T.check(G.holeNear(g, none, 270, 5) ~= nil, '#322: 30 m before the mouth too')
  T.check(G.holeNear(g, all, 310, 0) == nil, '#322: the floor in: no wait')
  T.check(G.holeNear(g, grid(function(ix) return ix ~= 6 end), 310, 0) == nil, '#322: a missing floor far down the tunnel: no wait')
  T.check(G.holeNear(g, none, 100, 0) == nil and G.holeNear(g, none, 400, 200) == nil, '#322: no tunnel near: no wait')
  T.check(G.holeNear(g, none, 1050, 0) == nil, '#322: a bridge opens no hole: no wait')
  T.check(G.holeNear(g, nil, 310, 0) == nil and G.holeNear(nil, none, 310, 0) == nil, '#322: no grid, no guard: no wait')
end

-- a tunnel whose tube is in, but the block is provisional: the ground over it stands across the lanes (Hampton Roads,
-- 2026-12-27). The road goes down from 10 to 4 at the mouth (x = 310), the ground over the tunnel at 12
do
  local function gnd(x) return x < 310 and 10 - 6 * math.max(0, (x - 200) / 110) or 12 end
  local function lk(rough, x, z, vx, o)
    o = o or {}
    local g = G.new()
    local z0 = o.z0
    G.onSpans(g, { anchorId = 1, spans = {}, abut = {}, tunnels = { { 300, 0, 600, 0, 900, 0 } }, tunnelAbut = { 3 } }, 1)
    return G.look(g, { clock = 0, x = x, y = 0, z = z, vx = vx, vy = 0, deckAt = function() return 'ready' end,
      groundAt = o.ground or gnd, openAt = function() return false end, roughAt = rough, vehId = 1 }), g
  end
  local yes, no = function() return true end, function() return false end
  local d, g = lk(yes, 200, 10.5, 31)
  T.check(d and d.x >= 308 and d.x <= 314, 'the ground across the lanes: a gap there: ' .. tostring(d and d.x))
  T.check(d and G.waitKeys(g) == nil, 'no road tile is waited for')
  T.check(lk(no, 200, 10.5, 31) == nil, 'the graded block: driven on')
  T.check(lk(nil, 200, 10.5, 31) == nil, 'a core without roughAt: as before')
  T.check(lk(yes, 200, 10.5, 31, { ground = function() return 10 end }) == nil, 'flat ground over a short tunnel: driven on')
  T.check(lk(yes, 200, 10.5, 31, { ground = function(x) return 10 + 0.03 * math.max(0, x - 300) end }) == nil,
    'a road going up: driven on')
  d = lk(yes, 200, 10.5, 31, { ground = function(x) return x < 340 and 10 or math.min(14, 10 + 0.3 * (x - 340)) end })
  T.check(d and d.x >= 342 and d.x <= 350, 'a bank a little way in: a gap at its foot: ' .. tostring(d and d.x))
  -- (55ff33b1 / da6a3289: from -3.7 / -5.8 m to 3 m within 2-8 m of the tunnel's end)
  for _, at in ipairs({ 294, 299, 300, 301, 305 }) do
    d = lk(yes, 200, -2.5, 31, { ground = function(x) return x < at and -3 or 3.5 end })
    T.check(d and math.abs(d.x - at) <= 3 and math.abs(d.d - (d.x - 200)) <= 4, 'a wall ' .. (at - 300) .. ' m in: a gap: ' .. tostring(d and d.x))
  end
  d = lk(yes, 1000, 10.5, -31, { ground = function(x) return x > 899 and 10 or 16 end })
  T.check(d and d.x >= 896 and d.x <= 901, 'from its other end too: ' .. tostring(d and d.x))
  T.check(lk(yes, 200, 10.5, -31) == nil, 'driving away from it: none')
  T.check(lk(yes, 600, 12.5, 31) == nil, 'on the ground over the tunnel: none')
  T.check(lk(yes, 450, -10, 31) == nil, 'in the tube: none')
  T.check(lk(function(x) return x < 250 end, 200, 10.5, 31) == nil, 'the mouth in another block: none')
end

-- nothing to guard
do
  local w = world({ deckGround = 9 })
  -- (bug 377: "at its level" only where the planned deck says so; the ends' line alone put a car under a deck to come)
  local function planned(z)
    local g = G.new()
    G.onSpans(g, { anchorId = 1, spans = { SPAN }, abut = { 3 }, decks = z and { { 10, 6, z, 6, 10, 6 } } or nil }, 1)
    return g
  end
  w.groundAt = function() return 9.8 end
  T.check(look(planned(9.8), w, 120, 0, 10.3, 30, 0) == nil, 'the planned deck on the ground: driven on')
  local d = look(planned(12), w, 120, 0, 10.3, 30, 0)
  T.check(d and d.x > 300 and d.x < 325 and d.level > 10, 'the planned deck rises over the ground: a gap there: ' .. tostring(d and d.x))
  d = look(planned(nil), w, 120, 0, 10.3, 30, 0)
  T.check(d and d.d <= 185, 'the deck not known, on a 60 m bridge: waited for')
  w.ready = true
  T.check(look(planned(nil), w, 120, 0, 10.3, 30, 0) == nil, 'its tile there: driven on')
  w.ready = false
  -- (a street beside a long bridge, at its level: the car was never on the bridge)
  local long = { { 300, 0, 600, 0 } }
  T.check(look(guard(long), w, 400, 7, 10.3, 20, 0) == nil, 'on the ground in its middle, never driven onto it: driven on')
  local gb = guard(long)
  look(gb, w, 400, 7, 10.3, 20, 0, 0)
  T.check(look(gb, w, 405, 7, 10.3, 20, 0, 0.25) == nil, '... and at the next look')
  gb = guard(long)
  T.check(look(gb, w, 200, 0, 10.3, 30, 0, 0) ~= nil, 'coming up to its end: waited for')
  T.check(look(gb, w, 350, 0, 10.3, 30, 0, 0.25) ~= nil, '... and past it, seen coming: still a gap')
  local g = G.new()
  G.onSpans(g, { anchorId = 1, spans = { { 300, 0, 320, 0 } }, abut = { 3 } }, 1)
  T.check(look(g, w, 120, 0, 10.3, 30, 0) == nil, 'a 20 m culvert at the ground: driven on')
  w = world()
  -- (a bridge across the path at x = 250, the road the car is on passing under it in a cut 8 m down)
  local wc = world()
  wc.groundAt = function(x, y) if math.abs(x - 250) < 6 and math.abs(y) < 50 then return 2 end return 10 end
  wc.deckAt = function() return 'missing', 'g17_5_5' end
  T.check(look(guard({ { 250, -60, 250, 60 } }), wc, 120, 0, 10.5, 30, 0) == nil, 'a bridge across the path: crossed')
  local wl = world()
  wl.groundAt, wl.deckAt = wc.groundAt, wc.deckAt
  T.check(look(guard({ { 250, -60, 250, 60 } }), wl, 250, -150, 10.5, 0, 30) ~= nil, '... the same one driven along: a gap')
  T.check(look(guard({ SPAN }), w, 120, 0, 10.5, -30, 0) == nil, 'driving away from it: none')
  T.check(look(guard({ SPAN }), w, -2000, 0, 10.5, 30, 0) == nil, 'beyond the braking distance and the lead: none')
  T.check(look(guard({ SPAN }), w, 120, 40, 10.5, 30, 0) == nil, 'a road beside it, 40 m off: none')
  -- a road under it: the path enters it at the deck's end, but well under its abutment's ground
  local g = guard({ SPAN })
  local wu = world()
  wu.groundAt = function(x, y)
    if x >= 300 - 1 and x <= 300 + 1 then return 18 end      -- (its west abutment 7.5 m over the car)
    if x >= 360 - 1 and x <= 360 + 1 then return 18 end
    return 2
  end
  T.check(look(g, wu, 250, 0, 10.5, 20, 0) == nil, 'entering it far under its abutment: a road under it')
  -- (Codex review 2026-11-15: the same road under it driven towards from far off, where the level is not tested yet: a
  -- predicted entry must not count as being on it, the level is tested again once near)
  local gs = guard({ SPAN })
  look(gs, wu, 120, 0, 10.5, 30, 0, 0)
  T.check(look(gs, wu, 250, 0, 10.5, 30, 0, 0.25) == nil, 'driving on under it from far off: no gap once near')
  T.check(look(gs, wu, 290, 0, 10.5, 30, 0, 0.5) == nil, '... nor right at its end')
  T.check(next(gs.riding) == nil, '... never taken as on it')
  -- (Codex review round 2: a road falling away under a bridge predicted from its level far off: the episode the far
  -- look made is dropped once the level check rejects the span, and the car on the road under it is never set back)
  local wd = world()
  wd.groundAt = function(x, y)
    if math.abs(x - 300) <= 15 or math.abs(x - 360) <= 15 then return 18 end   -- (its embankments)
    return 2
  end
  local gd = guard({ SPAN })
  T.check(look(gd, wd, 120, 0, 18.5, 40, 0, 0) ~= nil and gd.ep ~= nil, 'far off at its level: a gap predicted')
  T.check(look(gd, wd, 250, 0, 10.5, 40, 0, 2) == nil, 'the road fell away under its level: no gap')
  T.check(gd.ep == nil, '... and no rescue episode left')
  T.check(G.fell(gd, { clock = 4, x = 310, y = 0, z = 2.5, vx = 20, vy = 0, groundAt = wd.groundAt, vehId = 1 }) == nil,
    '... the car on the road under it never set back')
  T.check(look(guard({}), w, 120, 0, 10.5, 30, 0) == nil, 'no spans: nothing')
end

-- a road above it (Codex review 2026-11-15 round 3): within the corridor at its end but 20 m over the deck's level, the
-- bridge's tile missing: not on the bridge; nor mid-span far over it, with no level check at an end to decide
do
  local w = world()
  local g = guard({ SPAN })
  T.check(look(g, w, 298, 0, 30.5, 30, 0, 0) == nil and next(g.riding) == nil and g.ep == nil,
    'a higher road at its end: no gap, not on it, no episode')
  local _, hold = G.brake(g, { v = 30, dt = 1 / 60 })
  T.check(not hold, '... never held')
  local g2 = guard({ { 300, 0, 400, 0, 500, 0 } })
  w.groundAt = function(x, y) if math.abs(x - 300) <= 1 or math.abs(x - 500) <= 1 then return 10 end return 2 end
  T.check(look(g2, w, 400, 0, 30.5, 30, 0, 0) == nil and next(g2.riding) == nil, 'mid-span 20 m over its level: not on it')
  T.check(look(g2, w, 400, 0, 12, 30, 0, 0.25) ~= nil and g2.riding[g2.spans[1].id], 'mid-span at its level: on it')
  -- a span whose ends stand on other decks (no abutment height known): on it only coming off a deck the car was on
  local g3 = G.new()
  G.onSpans(g3, { anchorId = 1, spans = { SPAN }, abut = { 0 } }, 1)
  T.check(look(g3, world(), 298, 0, 30.5, 30, 0, 0) == nil and next(g3.riding) == nil,
    'no abutment known, not off a deck: not taken as on it')
  g3.riding = { other = true }
  T.check(look(g3, world(), 298, 0, 10.5, 30, 0, 0.25) ~= nil, '... off a deck it was on: on it, the gap ahead')
end

-- Codex review round 4: a short bridge between two path samples on every look (the 8 m sampling's phase)
do
  local w = world({ x0 = 300, x1 = 308 })
  w.groundAt = function(x, y) if x > 301 and x < 307 then return 2 end return 10 end
  local g = guard({ { 300, 0, 308, 0 } })
  local seen, x, clock = 0, 124, 0
  while x <= 300 do
    if look(g, w, x, 0, 10.5, 32, 0, clock) then seen = seen + 1 end
    x, clock = x + 8, clock + 0.25
  end
  T.check(seen >= 20, 'an 8 m bridge whose gap falls between the samples: found at every look (' .. seen .. ')')
end

-- Codex review round 4: a road under a bridge approached from far off (no braking until its height can be checked)
do
  local w = world()
  w.groundAt = function(x, y)
    if math.abs(x - 300) <= 1 or math.abs(x - 360) <= 1 then return 10 end
    return 2
  end
  local g = guard({ SPAN })
  T.check(look(g, w, 210, 0, 2.5, 30, 0, 0) == nil, 'a road 8 m under a bridge, 90 m off: no gap (its road there stays low)')
  -- ... while a road rising onto it is one
  local wr = world()
  wr.groundAt = function(x, y)
    if x > 303 and x < 357 then return 2 end
    if x <= 300 then return math.max(2, 10 - (300 - x) * 0.08) end  -- (an 8 % ramp up to the abutment)
    return 10
  end
  T.check(look(guard({ SPAN }), wr, 160, 0, 2.5, 30, 0, 0) ~= nil, 'a road rising onto it from below, 140 m off: the gap')
end

-- the cost of a look (the worst case: on a 900 m viaduct whose tile is missing and whose ground is at its level, every
-- 2 m of it looked at; 400 spans round the car)
do
  local spans = {}
  for i = 1, 399 do spans[i] = { 5000 + i * 10, 3000, 5005 + i * 10, 3000 } end
  spans[400] = { 0, 0, 450, 0, 900, 0 }
  local w = world()
  w.deckAt = function() return 'missing', 'g17_1_1' end
  w.groundAt = function() return 10 end
  local abut = {}
  for i = 1, 400 do abut[i] = 3 end
  local g = guard(spans, abut)
  local t0 = os.clock()
  for i = 1, 100 do look(g, w, 1, 0, 10.5, 70, 0, i * 0.25) end
  local ms = (os.clock() - t0) * 1000 / 100
  T.check(g.riding[g.spans[400].id] and g.stats.looks >= 100, 'on the viaduct, looked along it')
  T.check(ms < 2, string.format('a worst-case look: %.3f ms', ms))
  print(string.format('  worst-case look %.3f ms', ms))
end

-- the tile grid's walk (Codex review round 5): every cell a piece crosses, a corner clipped too
do
  local cells = {}
  G._cellsAlong(0.5, 0.5, 2.5, 1.6, function(ix, iy, t0, t1) cells[#cells + 1] = ix .. '_' .. iy; return false end)
  T.check(table.concat(cells, ' ') == '0_0 1_0 1_1 2_1', 'the cells crossed, in order: ' .. table.concat(cells, ' '))
  cells = {}
  G._cellsAlong(3.9, 0.2, 3.2, 0.9, function(ix, iy) cells[#cells + 1] = ix .. '_' .. iy end)
  T.check(table.concat(cells, ' ') == '3_0', 'within one cell: that one')
  cells = {}
  G._cellsAlong(0.1, 0.95, 1.2, 1.4, function(ix, iy) cells[#cells + 1] = ix .. '_' .. iy end)
  T.check(table.concat(cells, ' ') == '0_0 0_1 1_1', 'a corner clipped: ' .. table.concat(cells, ' '))
end

-- a missing tile's corner clipped by a diagonal bridge between two tiles that are in (Codex review round 5)
do
  local w = world()
  w.groundAt = function(x, y)
    if (math.abs(x - 300) <= 1 and math.abs(y + 10) <= 1) or (math.abs(x - 360) <= 1 and math.abs(y - 50) <= 1) then
      return 10
    end
    if x < 300 then return 10 end                   -- (its approach)
    return 2
  end
  local grid = {                                    -- (20 m tiles: only the one at x 300-320, y 0-20 missing)
    xy = function(x, y) return x / 20, y / 20 end,
    at = function(ix, iy) if ix == 15 and iy == 0 then return 'missing', 'g17_15_0' end return 'ready' end,
  }
  local g = guard({ { 300, -10, 360, 50 } })
  local d = G.look(g, { clock = 0, x = 200, y = -110, z = 10.5, vx = 30, vy = 30, groundAt = w.groundAt, grid = grid,
    vehId = 1 })
  T.check(d ~= nil and d.key == 'g17_15_0', 'the corner of the missing tile it clips: the gap')
  T.check(d and d.x >= 310 and d.x <= 320 and d.y >= 0 and d.y <= 10, 'at the corner: ' .. tostring(d and d.x) .. ', '
    .. tostring(d and d.y))
end

-- a curved bridge the path's arc leaves: its gap further along it still found (scanned along the span to the look's
-- reach); a fork's branch ahead: never braked for (which branch the car takes is not known; the fork extension of
-- round 5 dropped after Codex review rounds 6 / 7)
do
  local w = world()
  w.deckAt = function(x, y) if x >= 380 then return 'missing', 'g17_8_8' end return 'ready' end
  w.groundAt = function(x, y) if x > 303 then return 2 end return 10 end
  -- (a bridge from (300, 0) curving north: 30 m east, then north-east)
  local g = guard({ { 300, 0, 340, 0, 380, 30, 410, 70 } })
  local d = look(g, w, 150, 0, 10.5, 35, 0, 0)
  T.check(d ~= nil and d.key == 'g17_8_8' and d.d > 200 and d.d < 250, 'a curved bridge: its gap along it ' ..
    tostring(d and d.d))
  -- (A from the ground at (300, 0) to a fork at (340, 0), B on from there; B's tile missing past x 360)
  local wf = world()
  wf.deckAt = function(x, y) if x >= 360 then return 'missing', 'g17_9_9' end return 'ready' end
  wf.groundAt = function(x, y)
    if math.abs(x - 300) <= 1 or math.abs(x - 400) <= 1 then return 10 end
    if x < 300 then return 10 end
    return 2
  end
  local gf = G.new()
  G.onSpans(gf, { anchorId = 1, spans = { { 300, 0, 340, 0 }, { 340, 0, 400, 0 }, { 340, 0, 400, 40 } },
    abut = { 1, 2, 2 } }, 1)
  local df = look(gf, wf, 200, 0, 10.5, 30, 0, 0)
  T.check(df == nil, 'a fork\'s branch ahead, its tile missing: not braked for')
end

-- bug 383 (Atlanta, 33.74698,-84.38730, 2026-12-30): a street's bridge 8.4 m over the motorway, crossed under at 41 deg
-- 38 m from its end on another bridge, its tile missing: held at 56 mph. Its deck's own height is known.
do
  local flat = { 296.4, 2985.3, 287.4, 2985.1, 225.3, 2984.6, 210.4, 2984.6 }
  local function run(deck, z)
    local g = guard({ flat }, { 1 })
    g.spans[1] = G._makeSpan(flat, 1, deck)
    local w = { deckAt = function() return 'missing', 'g17_1_2' end, groundAt = function() return 300 end }
    local d
    for i = 0, 12 do
      for id in pairs(g.riding) do if id ~= g.spans[1].id then g.riding[id] = nil end end
      g.riding.another = true                     -- (a deck of the list it has just come from)
      d = d or look(g, w, 210 + 4 * i, 2957 + 3.47 * i, z, 18.5, 16, i * 0.25)
    end
    return d
  end
  local over = { 307.6, 10.9, 307.7, 2.0, 309.3, 10.9, 309.4, 9.2 }
  T.check(run(over, 300.5) == nil, 'under a deck 8 m up: never held')
  T.check(run(over, 307.0) ~= nil, 'a car at the deck\'s own height: braked for, as before')
  T.check(run(nil, 300.5) ~= nil, 'its height not known: as before')
end

-- a fork on a bridge (Codex review rounds 6 / 7): the car taking one branch, the other's tile missing: never braked or
-- held, before, at or past the fork; once only the branch it took is round it, that one's own gap is found
do
  local function fork(missing, xs)
    local w = world()
    w.deckAt = function(x, y) if missing(x, y) then return 'missing', 'g17_7_7' end return 'ready' end
    w.groundAt = function(x, y)
      if math.abs(x - 300) <= 1 or math.abs(x - 500) <= 1 then return 10 end
      return 2
    end
    local g = G.new()
    G.onSpans(g, { anchorId = 1, spans = { { 300, 0, 340, 0 }, { 340, 0, 500, 0 }, { 340, 0, 500, 100 } },
      abut = { 1, 2, 2 } }, 1)
    local out = {}
    for i, x in ipairs(xs) do out[i] = look(g, w, x, 0, 10.5, 30, 0, i * 0.25) or false end
    return out
  end
  local xs = { 290, 320, 336, 350, 380, 420 }
  local got = fork(function(x, y) return y > 20 end, xs)
  local any = false
  for i = 1, #xs do any = any or got[i] ~= false end
  T.check(not any, 'the branch not taken missing: no gap at any look')
  got = fork(function(x, y) return x > 440 and math.abs(y) < 5 end, xs)
  T.check(not got[2] and not got[4], 'the branch taken missing: not braked for before or right at the fork')
  T.check(got[5] and got[5].x >= 440, '... once it alone is round the car: its gap ' .. tostring(got[5] and got[5].d))
end

-- a shallow fork (Codex review round 7: its branches 10 m apart after 200 m, both round the car all the way; 100 m
-- tiles, the ones north of y = 0 missing: only the branch not taken crosses into them): never braked, never held
do
  local grid = {
    xy = function(x, y) return x / 100, y / 100 end,
    at = function(ix, iy) if iy >= 0 then return 'missing', 'g17_' .. ix .. '_' .. iy end return 'ready' end,
  }
  local groundAt = function(x, y)
    if math.abs(x + 100) <= 1 or math.abs(x - 200) <= 1 then return 10 end
    return 2
  end
  local g = G.new()
  G.onSpans(g, { anchorId = 1, spans = { { -100, -2, 0, -2 }, { 0, -2, 200, -2 }, { 0, -2, 200, 8 } }, abut = { 1, 2, 2 } },
    1)
  local bad = nil
  local x, clock = -110, 0
  while x <= 220 do
    local d = G.look(g, { clock = clock, x = x, y = -2, z = 10.5, vx = 10, vy = 0, grid = grid, groundAt = groundAt,
      vehId = 1 })
    local scale, hold = G.brake(g, { v = 10, dt = 1 / 60 })
    if d or scale < 1 or hold then bad = bad or x end
    x, clock = x + 2.5, clock + 0.25
  end
  T.check(bad == nil, 'a shallow fork, the branch not taken missing: never braked or held (first at ' .. tostring(bad) .. ')')
end

-- already on a solid part of it: the next tile's part missing
do
  local w = world()
  w.deckAt = function(x, y) if x >= 340 then return 'missing', 'g17_9_9' end return 'ready' end
  local g = guard({ SPAN })
  local d = look(g, w, 250, 0, 10.5, 20, 0)
  T.check(d and d.key == 'g17_9_9' and d.d > 80, 'the deck in, its next tile missing: the gap there')
  d = look(g, w, 320, 0, 10.5, 20, 0, 0.25)
  T.check(d and d.d >= 15 and d.d <= 25, 'on the deck now: the gap ahead on it, ' .. tostring(d and d.d))
end

-- a curve: the arc finds a bridge round a bend
do
  local w = world()
  -- the car at (0, 0) going east at 30 m/s and turning left at 0.2 rad/s (r 150 m): 60 degrees round the bend (157 m)
  -- a bridge goes on along its heading there
  local sx, sy = 150 * math.sin(math.pi / 3), 150 * (1 - math.cos(math.pi / 3))
  local ex, ey = sx + 60 * math.cos(math.pi / 3), sy + 60 * math.sin(math.pi / 3)
  w.deckAt = function() return 'missing', 'g17_3_3' end
  w.groundAt = function(x, y) if y > sy + 5 and y < ey - 5 then return 0 end return 10 end
  local g = guard({ { sx, sy, ex, ey } })
  T.check(look(g, w, 0, 0, 10.5, 30, 0, 0) == nil, 'straight on (no turn known yet): it is off the path')
  local th = 0.2 * 0.25
  local d = look(g, w, 0, 0, 10.5, 30 * math.cos(th), 30 * math.sin(th), 0.25)
  T.check(d ~= nil and d.d > 140 and d.d < 175, 'turning: the arc reaches it round the bend ' .. tostring(d and d.d))
  local g2 = guard({ { 0, 140, 0, 200 } })          -- (a span due north, 140 m on: the car heading north)
  w.groundAt = function(x, y) if y > 143 and y < 197 then return 0 end return 10 end
  d = look(g2, w, 0, 0, 10.5, 0, 30, 0)
  T.check(d ~= nil and d.d >= 135 and d.d <= 152, 'straight on: the gap where its ground drops ' .. tostring(d and d.d))
end

-- braking: the car comes to rest short of the gap; the drag first
do
  local g = G.new()
  g.danger, g.dNow = { d = 100, id = 'x' }, 100
  local s = G.brake(g, { v = 30, dt = 1 / 60 })
  T.check(s < 1 and s >= (30 - G.A_MAX / 60) / 30 - 1e-9, 'over the cap: braked, at most A_MAX')
  g.danger, g.dNow = { d = 200, id = 'x' }, 200
  s = G.brake(g, { v = 30, dt = 0.1 })
  T.check(s < 1 and s > 1 - G.K_MAX * 0.1 - 1e-9, '7 s off at 30 m/s: only a little drag (' .. tostring(s) .. ')')
  g.danger, g.dNow = { d = 400, id = 'x' }, 400
  T.check(G.brake(g, { v = 30, dt = 0.1 }) == 1, '13 s off: none yet')
  g.danger, g.dNow = { d = 1000, id = 'x' }, 1000
  T.check(G.brake(g, { v = 30, dt = 0.1 }) == 1, 'far off: none')
  local _, hold = G.brake({ danger = { d = 15 }, dNow = 15 }, { v = 40, dt = 1 / 60 })
  T.check(hold, 'too near to stop at 40 m/s: held')
  _, hold = G.brake({ danger = { d = 200 }, dNow = 200 }, { v = 40, dt = 1 / 60 })
  T.check(not hold, 'room to stop: not held')
  local sb, hb = G.brake({ danger = { d = 5 }, dNow = 5 }, { v = -1.5, dt = 1 / 60 })
  T.check(sb == 1 and not hb, 'backing away from the gap at the line: never braked')
  T.check(G.brake({ danger = { d = 5 }, dNow = 5 }, { v = 0.2, dt = 1 / 60 }) < 1, 'creeping towards it at the line: stopped')
  -- a drive: 45 m/s, the gap 300 m on, throttle kept (the car would gain 2 m/s^2)
  local gd = { danger = { d = 300 }, dNow = 300 }
  local x, v, worst = 0, 45, 0
  for _ = 1, 60 * 40 do
    local sc, h = G.brake(gd, { v = v, dt = 1 / 60 })
    T.check(not h, 'braked in time: never held')
    local nv = v * sc
    worst = math.max(worst, (v - nv) * 60)
    v = nv + 2 / 60
    x = x + v / 60
    gd.danger.d, gd.dNow = 300 - x, 300 - x     -- (the look's distance again)
    if x > 300 then break end
  end
  T.check(x < 300 - G.STOP_M / 2, 'at rest short of the gap: ' .. string.format('%.1f m', 300 - x))
  T.check(worst <= G.A_MAX + 1e-6, string.format('never more than A_MAX taken off (%.2f m/s^2)', worst))
end

-- the rescue: it went over anyway
do
  local w = world()
  local g = guard({ SPAN })
  look(g, w, 200, 0, 10.5, 30, 0, 0)
  T.check(g.ep and g.ep.safe and g.ep.safe[1] == 200, 'the approach remembered')
  T.check(G.fell(g, { clock = 0.1, x = 330, y = 0, z = 4, vx = 20, vy = 0, groundAt = w.groundAt, vehId = 1 }) == nil,
    'only predicted, never entered at its level: no set-back (Codex review 2026-11-15, round 2)')
  look(g, w, 298, 0, 10.5, 30, 0, 0.25)       -- (at its end, at the deck's level: entered)
  T.check(g.ep and g.ep.confirmed and g.ep.safe[1] == 200, 'entered at its level: the episode confirmed, the approach kept')
  -- (Codex review 2026-11-15: another car of the player's, switched to in the window, is never set back)
  T.check(G.fell(g, { clock = 1, x = 330, y = 0, z = 4, vx = 20, vy = 0, groundAt = w.groundAt, vehId = 2 }) == nil,
    'another vehicle under it: not set back')
  local r = G.fell(g, { clock = 1, x = 330, y = 0, z = 4, vx = 20, vy = 0, groundAt = w.groundAt, vehId = 1 })
  T.check(r and r[1] == 200 and r[2] == 0, 'in the gap, under the deck: set back on the approach')
  T.check(G.fell(g, { clock = 1.2, x = 330, y = 0, z = 4, vx = 20, vy = 0, groundAt = w.groundAt, vehId = 1 }) == nil,
    'at most once a RESCUE_GAP_S')
  T.check(G.fell(g, { clock = 3, x = 330, y = 0, z = 9, vx = 20, vy = 0, groundAt = w.groundAt, vehId = 1 }) == nil, 'on the deck: none')
  T.check(G.fell(g, { clock = 3, x = 330, y = 0, z = 4, vx = 0, vy = 20, groundAt = w.groundAt, vehId = 1 }) == nil,
    'crossing under it: none')
  T.check(G.fell(g, { clock = 3, x = 330, y = 40, z = 4, vx = 20, vy = 0, groundAt = w.groundAt, vehId = 1 }) == nil, 'beside it: none')
  T.check(G.fell(g, { clock = 20, x = 330, y = 0, z = 4, vx = 20, vy = 0, groundAt = w.groundAt, vehId = 1 }) == nil,
    'long after the gap was seen: none')
end

-- the rescue's place holds the car (2026-12-21, a 9 km trestle over the sea: the car set back over the water, its
-- tile missing too, fell again and was set back there again every second for the whole window)
do
  local w = world({ x1 = 900 })
  local g = guard({ { 300, 0, 600, 0, 900, 0 } })
  look(g, w, 400, 0, 10.5, 30, 0, 0)          -- (found late: on the span, over the low ground, its tile missing)
  T.check(g.ep ~= nil and g.ep.safe == nil, 'over the gap, nothing under the car: no place to set it back to')
  T.check(G.fell(g, { clock = 1, x = 420, y = 0, z = 1, vx = 20, vy = 0, groundAt = w.groundAt, vehId = 1 }) == nil,
    'fallen there: not set back over the water')
  T.check(G.holds(G.pointGrid(w.deckAt), w.groundAt, 200, 0, 10.5), 'on the approach\'s ground: holds')
  w.ready = true
  T.check(G.holds(G.pointGrid(w.deckAt), w.groundAt, 400, 0, 10.5), 'over the gap with its tile in: holds')
end

-- a set-back that did not hold is not repeated
do
  local w = world()
  local g = guard({ SPAN })
  look(g, w, 200, 0, 10.5, 30, 0, 0)
  look(g, w, 298, 0, 10.5, 30, 0, 0.25)
  g.ep.safe = { 320, 0, 10.5, 0 }              -- (a place that turned out not to hold)
  local r = G.fell(g, { clock = 1, x = 330, y = 0, z = 4, vx = 20, vy = 0, groundAt = w.groundAt, vehId = 1 })
  T.check(r and r[1] == 320, 'fallen: set back')
  T.check(G.fell(g, { clock = 2.2, x = 322, y = 0, z = 4, vx = 0, vy = 0, groundAt = w.groundAt, vehId = 1 }) == nil,
    'fallen again where it was set back: not again')
  T.check(g.ep == nil, '... the episode let go (the player\'s own reset is not undone)')
end

-- with the engine (stubbed): nothing called while nothing is ahead; braking, holding, giving up
do
  local w = world()
  local calls = { veh = 0, scale = 0 }
  local veh = { applyClusterVelocityScaleAdd = function(_, id, s) calls.scale = calls.scale + 1; calls.last = s end }
  local paused, gravity = false, nil
  local hold = { paused = function() return paused end, pause = function(on, keep) paused = on; if on then gravity = keep end end }
  local pl = { x = -3000, y = 0, z = 10.5, vx = 30, vy = 0 }
  local ctx = { clock = 0, dtSim = 1 / 60, dtReal = 1 / 60, pl = pl, anchorId = 1,
    getVeh = function() calls.veh = calls.veh + 1; return veh end, deckAt = w.deckAt, groundAt = w.groundAt, hold = hold }
  local g = guard({ SPAN })
  for i = 1, 120 do
    ctx.clock = i / 60
    T.check(G.update(g, ctx) == 'clear', 'far from the bridge: clear')
  end
  T.check(calls.veh == 0 and calls.scale == 0, 'no engine call while no gap is ahead')
  T.check(g.stats.looks <= 9, 'a look every LOOK_S only: ' .. g.stats.looks)
  pl.x = 150
  ctx.clock = 3
  local m = G.update(g, ctx)
  T.check(m == 'slow' and calls.scale == 1 and calls.last < 1, 'the gap ahead: braked (' .. tostring(m) .. ')')
  ctx.anchorId = 2
  T.check(G.update(g, ctx) == 'off', 'another anchor: off')
  ctx.anchorId = 1
  -- at rest at the line: waiting; the hold for a car too fast for the gap
  pl.x, pl.vx = 290, 0.1
  ctx.clock = 4
  T.check(G.update(g, ctx) == 'wait' and G.waiting(g), 'at rest short of the gap: waiting (pose.guardHold)')
  G.setEnabled(false)
  ctx.force = true
  T.check(G.update(g, ctx) == 'wait', 'the setting off, Autodrive on: still guarded')
  G.setEnabled(true)
  ctx.force = nil
  pl.vx = 40
  ctx.clock = 5
  T.check(G.update(g, ctx) == 'hold' and paused, 'too fast for the gap: held')
  T.check(gravity == true, '... on the approach\'s ground: its gravity kept (BeamMP: a car without rose off the road)')
  w.ready = true
  ctx.clock = 5.5
  T.check(G.update(g, ctx) ~= 'hold' and not paused, 'the tile came: let go')
  -- (found late, over the gap itself: nothing under it, held without its gravity)
  w.ready, g.resumedAt = false, nil
  pl.x = 330
  g.riding[g.spans[1].id] = true
  ctx.clock = 6
  T.check(G.update(g, ctx) == 'hold' and gravity == false, 'over the gap: held, its gravity off')
  w.ready = true
  ctx.clock = 6.5
  G.update(g, ctx)
  pl.x = 290
  -- give up after GIVE_UP_S at the line
  w.ready = false
  pl.vx = 0.1
  ctx.dtReal = 1
  local released = false
  for i = 1, G.GIVE_UP_S + 5 do
    ctx.clock = 10 + i * 0.5
    G.update(g, ctx)
    if next(g.released) then released = true; break end
  end
  T.check(released and g.danger == nil, 'at the line GIVE_UP_S: let go')
  ctx.clock = 80
  T.check(G.update(g, ctx) == 'clear', '... and left alone while the car is on it')
  pl.x = -3000
  ctx.clock = 81
  G.update(g, ctx)
  T.check(next(g.released) == nil, '... the guard\'s again once the car is off it')
  -- a vehicle switch (Codex review 2026-11-15): the old car's gap, approach and hold are not the new one's
  pl.x, pl.vx, pl.vehicleId = 290, 40, 7
  ctx.dtReal = 1 / 60
  ctx.clock = 90
  G.update(g, ctx)
  ctx.clock = 90.5
  T.check(G.update(g, ctx) == 'hold' and paused and g.ep and g.ep.vehId == 7, 'car 7 held before the gap')
  pl.vehicleId, pl.x, pl.z, pl.vx = 8, 330, 2.5, 20     -- (on the road 8 m under it)
  ctx.clock = 90.6
  local m8 = G.update(g, ctx)
  T.check(not paused and g.held == nil, 'switched to car 8: the hold let go')
  T.check(m8 ~= 'rescue' and (g.ep == nil or g.ep.vehId == 8), 'car 8 under the span: not set back to car 7\'s approach')
  G.newFrame(g)
  T.check(#g.spans == 0 and g.aid == nil, 'a new frame: no spans until the next message')
end
-- a car held in the air is set back on the approach, never let go there (I-695 Baltimore 2026-12-27: hung over a bridge's
-- end 18 s, let go when the gap was no longer seen ahead, fell 19 m); after a give-up the rescue stays
do
  local oldSpawn, oldVec, oldQuat = rawget(_G, 'spawn'), rawget(_G, 'vec3'), rawget(_G, 'quatFromDir')
  local put
  rawset(_G, 'vec3', function(x, y, z) return { x = x, y = y, z = z } end)
  rawset(_G, 'quatFromDir', function(d) return d end)
  rawset(_G, 'spawn', { safeTeleport = function(_, p) put = p end })
  local function setup()
    local w, paused, back = world(), false, nil
    put = nil
    local hold = { paused = function() return paused end,
      pause = function(on, _, giveBack) paused = on; if not on then back = giveBack end end }
    local pl = { x = 270, y = 0, z = 10.5, vx = 12, vy = 0, vehicleId = 7 }
    local ctx = { clock = 0, dtSim = 0.25, dtReal = 0.25, pl = pl, anchorId = 1, deckAt = w.deckAt, groundAt = w.groundAt,
      getVeh = function() return { applyClusterVelocityScaleAdd = function() end } end, hold = hold }
    local g = guard({ SPAN })
    G.update(g, ctx)
    return w, g, ctx, pl, function() return paused, back end
  end
  local w, g, ctx, pl, state = setup()
  T.check(g.ep and g.ep.safe and g.ep.safe[1] == 270, 'the approach known')
  pl.x, pl.vx, ctx.clock = 330, 40, 0.5
  g.riding[g.spans[1].id] = true
  T.check(G.update(g, ctx) == 'hold' and g.heldSafe ~= nil, 'over the gap: held')
  pl.vx = 0
  local m
  for i = 1, 8 do ctx.clock = 0.5 + i * 0.25; m = G.update(g, ctx); if put then break end end
  T.check(m == 'rescue' and put and put.x == 270 and state() == false, 'nothing under it for AIR_S: set back on the approach')
  -- the gap no longer seen ahead of a hanging car
  w, g, ctx, pl, state = setup()
  pl.x, pl.vx, ctx.clock = 330, 40, 0.5
  g.riding[g.spans[1].id] = true
  G.update(g, ctx)
  g.spans, g.ep = {}, nil
  pl.vx, ctx.clock = 0, 1
  T.check(G.update(g, ctx) == 'rescue' and put and put.x == 270, 'the gap lost sight of: set back, not dropped')
  -- the tile came: let go with its speed
  w, g, ctx, pl, state = setup()
  pl.vx, pl.x, ctx.clock = 60, 296, 0.5
  T.check(G.update(g, ctx) == 'hold', 'held before the gap')
  w.ready, ctx.clock = true, 1
  G.update(g, ctx)
  local paused, back = state()
  T.check(put == nil and paused == false and back == true, 'the tile came: goes on at the speed it had')
  -- given up, and driven into the gap a minute later
  w, g, ctx, pl, state = setup()
  pl.x, pl.vx = 290, 0.1
  for i = 1, G.GIVE_UP_S * 4 + 8 do ctx.clock = 1 + i * 0.25; G.update(g, ctx) end
  T.check(next(g.released) ~= nil, 'given up')
  pl.x, pl.z, pl.vx, ctx.clock = 325, 3, 10, ctx.clock + 60
  T.check(G.update(g, ctx) == 'rescue' and put and next(g.released) == nil, '... driven off: set back, and guarded again')
  rawset(_G, 'spawn', oldSpawn); rawset(_G, 'vec3', oldVec); rawset(_G, 'quatFromDir', oldQuat)
end

-- a gap found late: braked harder rather than stopped at once
do
  local g = G.new()
  g.danger, g.dNow = { d = 60, id = 'x' }, 60
  local v, dt, t, peak, held = 38, 1 / 60, 0, 0, false
  while v > 1 and t < 10 do
    local s, h = G.brake(g, { v = v, dt = dt })
    held = held or h
    peak = math.max(peak, v * (1 - s) / dt)
    v, t = v * s, t + dt
  end
  T.check(not held and g.dNow > 0 and peak <= G.A_HARD + 0.5 and peak > G.A_MAX,
    string.format('85 mph, 60 m: stops %.0f m short at %.1f m/s2 at most, never held', g.dNow, peak))
end

-- The diagnostics' whole invariant (tq280 round 3): they never change what the guard does. Two guards walked in lockstep
-- through the same inputs, one with G.DIAG on and one off, every frame: the same mode, engine calls (velocity scales,
-- holds, set-backs), terrain queries, guard log lines (main's three: held, let go, set back) and guard state (every field of g but the
-- diagnostics' own g.diag; the spans' cached abutment heights included). The walk: the six cases of Codex r280b first
-- (two tiles within the limiter's gap, a one-frame pause, a rescue on another span, a mission exit and an update failure
-- while braking, a perpendicular pass before the terrain is graded, supported driving down a deck dip), then random steps.
do
  local fmt, abs = string.format, math.abs
  local FRAME = 1 / 60
  -- (the diagnostics' own fields: this round's g.diag; round 2's, so the test runs against f06b360b8 too)
  local DIAGKEYS = { diag = true, logT = true, lg = true, fzId = true, fzT = true, fzRel = true }
  local function ser(v, out, seen, path)
    local t = type(v)
    if t == 'number' then out[#out + 1] = fmt('%.17g', v)
    elseif t ~= 'table' then out[#out + 1] = tostring(v)
    elseif seen[v] then out[#out + 1] = '@' .. seen[v]
    else
      seen[v] = path
      local ks = {}
      for k in pairs(v) do if not (path == 'g' and DIAGKEYS[k]) then ks[#ks + 1] = k end end
      table.sort(ks, function(a, b) if type(a) == type(b) then return a < b end return type(a) < type(b) end)
      out[#out + 1] = '{'
      for _, k in ipairs(ks) do
        out[#out + 1] = tostring(k) .. '='
        ser(v[k], out, seen, path .. '.' .. tostring(k))
        out[#out + 1] = ','
      end
      out[#out + 1] = '}'
    end
  end
  local function guardLine(text)
    return text:find('went into the gap', 1, true) or (text:find('not loaded after', 1, true)
      and text:find(': let go', 1, true)) or text:find('deck guard: held ', 1, true)
  end
  local realLog, realSpawn = log, rawget(_G, 'spawn')
  local cur = nil
  log = function(lvl, tag, text)
    if guardLine(text) then cur.calls[#cur.calls + 1] = lvl .. ' ' .. text; return end
    cur.diag = cur.diag + 1
    for kind, pat in pairs({ brake = 'braking for a bridge', nohold = 'could not hold', ended = 'hold ended',
        below = 'below the deck line' }) do
      if text:find(pat, 1, true) then cur.kinds[kind] = (cur.kinds[kind] or 0) + 1 end
    end
  end
  spawn = { safeTeleport = function(veh, pos)
    cur.calls[#cur.calls + 1] = fmt('t %.17g %.17g %.17g', pos.x, pos.y, pos.z)
    cur.tp = { pos.x, pos.y, pos.z }
  end }
  local function side(on)
    local s = { on = on, diag = 0, kinds = {}, calls = {}, paused = false, mode = 'n' }
    s.veh = { applyClusterVelocityScaleAdd = function(_, id, sc)
      s.calls[#s.calls + 1] = fmt('v%d %.17g', id, sc)
      if id == -1 then s.scale = sc end
    end }
    s.holds = {
      n = { paused = function() return s.paused end,
        pause = function(p) s.calls[#s.calls + 1] = 'p' .. tostring(p); s.paused = p end },
      p = { paused = function() return true end, pause = function(p) s.calls[#s.calls + 1] = 'P' .. tostring(p) end },
    }
    s.ctx = { anchorId = 1, getVeh = function() return s.veh end, hold = s.holds.n }
    return s
  end
  -- (the diagnostics' calls counted, their errors too: update pcalls them, an error there must not hide in the test)
  local derr, dcalls, orig = {}, 0, {}
  for _, name in ipairs({ '_diagActing', '_diagEnded', '_diagLook' }) do
    local f = G[name]
    orig[name] = f
    if f then
      G[name] = function(...)
        dcalls = dcalls + 1
        local ok, e = pcall(f, ...)
        if not ok then derr[#derr + 1] = name .. ': ' .. tostring(e) end
      end
    end
  end
  -- (the walk with the limiter as shipped, then letting every line out: every diagnostic path taken)
  for _, gap in ipairs({ 5, 0 }) do
    G.LOG_GAP_S = gap
    local SA, SB = side(true), side(false)
    local SIDES = { SA, SB }
    -- the world: span A along y = 0 and span B along y = 500 (x 300 to 360, both ends on the ground) over a valley at 2 m,
    -- the ground round them 10 m (graded) or 3 m (not yet: prov); 20 m road tiles, missing where miss; no ground past x 2000
    local w = { prov = false, miss = {}, boom = false }
    local function ground(x, y)
      if x > 2000 then return nil end
      if x > 303 and x < 357 and (abs(y) < 30 or abs(y - 500) < 30) then return 2 end
      return w.prov and 3 or 10
    end
    local grid = { xy = function(x, y) return x / 20, y / 20 end,
      at = function(ix, iy)
        local k = ix .. '_' .. iy
        if w.miss[k] then return 'missing', 'c' .. k end
        return 'ready'
      end }
    local function groundAt(x, y)
      cur.ng = cur.ng + 1                   -- (terrain queries: in the trace, so the diagnostics ask none)
      if w.boom then error('terrain query failed (test)') end
      return ground(x, y)
    end
    local SPANS, ABUT = { SPAN, { 300, 500, 330, 500, 360, 500 } }, { 3, 3 }
    local function fresh()
      for _, s in ipairs(SIDES) do
        s.g = G.new()
        G.onSpans(s.g, { anchorId = 1, spans = SPANS, abut = ABUT }, 1)
        s.failed, s.paused = false, false
      end
    end
    fresh()
    local pl = { x = 150, y = 0, z = 10.5, vx = 30, vy = 0, vehicleId = 1 }
    local car = { fall = false, vz = 0, zr = 0 }
    local clock, frames, bad, label = 3, 0, nil, ''
    local others = false
    local function frame(dt)
      clock = clock + dt
      frames = frames + 1
      if not SA.paused then
        pl.x, pl.y = pl.x + pl.vx * dt, pl.y + pl.vy * dt
        if car.fall then
          car.vz = car.vz - 9.8 * dt
          pl.z = pl.z + car.vz * dt
          local gz = ground(pl.x, pl.y)
          if gz and pl.z < gz + 0.5 then pl.z, car.fall, car.vz = gz + 0.5, false, 0 end
        else
          pl.z = pl.z + car.zr * dt
        end
      end
      for _, s in ipairs(SIDES) do
        cur, s.calls, s.tp, s.scale, s.ng = s, {}, nil, nil, 0
        G.DIAG = s.on
        local g, c = s.g, s.ctx
        c.clock, c.dtReal, c.dtSim, c.pl, c.grid, c.groundAt = clock, dt, s.paused and 0 or dt, pl, grid, groundAt
        local mode
        if s.failed then
          mode = 'failed'
        elseif others or (s.paused and not g.held) then   -- (core: another's pause, the car being placed)
          if g.mode ~= 'off' then pcall(G.release, g, c.hold); g.mode, g.danger = 'off', nil end
          mode = 'others'
        else
          local ok, r = pcall(G.update, g, c)
          if ok then mode = r else s.failed = true; pcall(G.release, g, c.hold); g.mode = 'off'; mode = 'error' end
        end
        local out = { tostring(mode), '|', table.concat(s.calls, ';'), '|', s.ng, '|' }
        ser(g, out, {}, 'g')
        s.trace = table.concat(out)
      end
      G.DIAG = true
      if not bad and SA.trace ~= SB.trace then
        local a, b = SA.trace, SB.trace
        local i = 1
        while i <= #a and a:sub(i, i) == b:sub(i, i) do i = i + 1 end
        bad = fmt('frame %d (%s) at char %d:\n    on:  ...%s\n    off: ...%s', frames, label, i,
          a:sub(math.max(1, i - 120), i + 60), b:sub(math.max(1, i - 120), i + 60))
      end
      if SA.tp then
        pl.x, pl.y, pl.z, pl.vx, pl.vy, car.fall, car.vz, car.zr = SA.tp[1], SA.tp[2], SA.tp[3], 0, 0, false, 0, 0
      elseif SA.scale then
        pl.vx, pl.vy = pl.vx * SA.scale, pl.vy * SA.scale
      end
    end
    local function run(s) local t = clock + s; while clock + FRAME <= t + 1e-9 do frame(FRAME) end end
    local function pose(x, y, z, vx, vy, fall, zr)
      pl.x, pl.y, pl.z, pl.vx, pl.vy = x, y, z, vx, vy
      car.fall, car.vz, car.zr = fall or false, 0, zr or 0
    end
    local function miss(...) w.miss = {}; for _, k in ipairs({ ... }) do w.miss[k] = true end end
    local function hold(m) for _, s in ipairs(SIDES) do s.mode = m; s.ctx.hold = s.holds[m] end end
    local function othersFrame() others = true; frame(FRAME); others = false end
    -- the six cases of Codex r280b
    label = 'perpendicular pass, then graded terrain, then the approach'
    w.prov = true; miss('16_0'); pose(330, -60, 10.5, 0, 30); run(4)
    w.prov = false; pose(150, 0, 10.5, 30, 0); run(3)
    label = 'two tiles within LOG_GAP_S'
    fresh(); miss('15_0', '16_0'); pose(150, 0, 10.5, 30, 0); run(4); w.miss['15_0'] = nil; run(2); w.miss = {}; run(1)
    label = 'a one-frame pause while braking'
    fresh(); miss('16_0'); pose(150, 0, 10.5, 30, 0); run(3); othersFrame(); run(1); w.miss = {}; run(0.5)
    label = 'a rescue on another span'
    fresh(); miss('16_0', '16_25'); pose(150, 0, 10.5, 30, 0); run(3)
    pose(300, 500, 10.5, 25, 0); run(0.5); car.fall = true; run(2)
    label = 'mission exit and an update failure while braking'
    fresh(); miss('16_0'); pose(150, 0, 10.5, 30, 0); run(3); fresh(); run(1)
    pose(150, 0, 10.5, 30, 0); run(3); w.boom = true; frame(FRAME); w.boom = false; run(1); fresh()
    label = 'supported driving down a deck dip'
    miss(); pose(300, 0, 10.5, 25, 0); run(0.5); car.zr = -4; run(1); car.zr = 0; run(1)
    -- (and two more, so that the walk makes every diagnostic line: a hold the tile ends, a fall off a loaded span)
    label = 'held, then the tile came'
    fresh(); miss('16_0'); pose(150, 0, 10.5, 30, 0); run(1); pose(285, 0, 10.5, 40, 0); run(0.5); miss(); run(0.5)
    label = 'off a loaded span, the guard idle'
    fresh(); pose(300, 0, 10.5, 25, 0); run(0.5); car.fall = true; run(2)
    -- then random steps
    local seed = 280280
    local function rnd(n) seed = (seed * 16807) % 2147483647; return seed % n end
    local cells = { '15_0', '16_0', '17_0', '15_25', '16_25', '17_25' }
    local poses = {
      { 150, 0, 10.5, 30, 0 }, { 520, 0, 10.5, -30, 0 }, { 150, 500, 10.5, 30, 0 }, { 290, 0, 10.5, 0.1, 0 },
      { 285, 0, 10.5, 40, 0 }, { 330, -60, 10.5, 0, 30 }, { 250, 0, 2.5, 30, 0 }, { 310, 0, 10.5, 25, 0 },
      { 310, 500, 10.5, 25, 0 }, { -3000, 0, 10.5, 30, 0 }, { 200, 0, 30, 45, 0 }, { 345, 0, 6.5, 25, 0 },
      { 2100, 0, 10.5, 30, 0 }, { 300, 0, 10.5, 25, 0, 0, -4 } }
    local vid = 1
    for step = 1, 500 do
      local ev = rnd(18)
      label = 'random step ' .. step .. ' event ' .. ev
      if ev <= 1 then local c = cells[rnd(#cells) + 1]; w.miss[c] = (not w.miss[c]) or nil
      elseif ev <= 4 then
        local p = poses[rnd(#poses) + 1]
        pose(p[1], p[2], p[3], p[4], p[5], rnd(4) == 0, p[7])
      elseif ev == 5 then othersFrame()
      elseif ev == 6 then othersFrame(); clock = clock + rnd(30)
      elseif ev == 7 then vid = vid + 1; pl.vehicleId = vid
      elseif ev == 8 then for _, s in ipairs(SIDES) do G.newFrame(s.g); G.onSpans(s.g, { anchorId = 1, spans = SPANS,
        abut = ABUT }, 1) end
      elseif ev == 9 then G.setEnabled(not G.ON)
      elseif ev == 10 then hold(({ 'n', 'p', 'none' })[rnd(3) + 1]); if SA.mode == 'none' then for _, s in ipairs(SIDES)
        do s.ctx.hold = nil end end
      elseif ev == 11 then w.prov = not w.prov
      elseif ev == 12 then fresh()
      elseif ev == 13 then w.boom = true; frame(FRAME); w.boom = false; if rnd(2) == 0 then fresh() end
      elseif ev == 14 then frame(0.3)
      elseif ev == 15 then for _, s in ipairs(SIDES) do s.ctx.anchorId = (s.ctx.anchorId == 1) and 2 or 1 end
      elseif ev == 16 then for _, s in ipairs(SIDES) do s.paused = false end      -- (the player resumed by hand)
      else frame(0) end                                                           -- (a frame with no time)
      run(0.1 + rnd(10) / 10)
    end
    G.setEnabled(true)
    for _, s in ipairs(SIDES) do s.ctx.anchorId = 1 end
    T.check(bad == nil, 'the diagnostics never change the guard (DIAG on and off, ' .. frames .. ' frames): '
      .. tostring(bad))
    T.check(SB.diag == 0, 'diagnostics off: no diagnostic line (' .. SB.diag .. ')')
    local k = SA.kinds
    T.check((k.brake or 0) > 0 and (k.nohold or 0) > 0 and (k.ended or 0) > 0 and (k.below or 0) > 0,
      fmt('the walk makes every diagnostic line: brake %d, could not hold %d, hold ended %d, below the line %d',
        k.brake or 0, k.nohold or 0, k.ended or 0, k.below or 0))
    print(fmt('  equivalence walk: %d frames; diagnostic lines %d (brake %d, could not hold %d, hold ended %d, below %d)',
      frames, SA.diag, k.brake or 0, k.nohold or 0, k.ended or 0, k.below or 0))
  end
  G.LOG_GAP_S = 5
  for name, f in pairs(orig) do G[name] = f end
  log, spawn, G.DIAG = realLog, realSpawn, true
  T.check(#derr == 0 and dcalls > 0, 'the diagnostics ran (' .. dcalls .. ' calls) without an error: '
    .. table.concat(derr, '; ', 1, math.min(#derr, 3)))
end

-- the diagnostic lines themselves (tq280): at the moments the guard acts, standalone (no episode), rate limited, no
-- coordinates, never a claim of a fall; a fake clock, every frame updated as core does
do
  local lines = {}
  local realLog, realFormat, realSpawn = log, string.format, rawget(_G, 'spawn')
  spawn = { safeTeleport = function() end }
  log = function(lvl, tag, text) lines[#lines + 1] = { lvl, text } end
  local function count(pat) local n = 0 for _, l in ipairs(lines) do if l[2]:find(pat, 1, true) then n = n + 1 end end return n end
  local function last(pat) local r = nil for _, l in ipairs(lines) do if l[2]:find(pat, 1, true) then r = l[2] end end return r end
  local FRAME = 1 / 60
  local function mk(w)
    local veh = { applyClusterVelocityScaleAdd = function() end }
    local hold = { p = false }
    hold.paused = function() return hold.p end
    hold.pause = function(on) hold.p = on end
    local pl = { x = 150, y = 0, z = 10.5, vx = 30, vy = 0, vehicleId = 1 }
    local ctx = { clock = 3, dtSim = FRAME, dtReal = FRAME, pl = pl, anchorId = 1, getVeh = function() return veh end,
      deckAt = w.deckAt, groundAt = w.groundAt, hold = hold }
    return ctx, pl, hold
  end
  local function run(g, ctx, t)
    ctx.dtReal, ctx.dtSim = FRAME, FRAME
    while ctx.clock + FRAME <= t + 1e-9 do ctx.clock = ctx.clock + FRAME; G.update(g, ctx) end
  end
  -- braking starts: one line, info, the tile key, the span's length, no coordinates; a hold the tile ends: one line
  do
    local w = world()
    local ctx, pl = mk(w)
    local g = guard({ SPAN })
    run(g, ctx, 6)
    T.check(count('braking for a bridge') == 1, 'one line when braking starts: ' .. count('braking for a bridge'))
    local b = last('braking for a bridge') or ''
    T.check(lines[1][1] == 'I' and b:find('g17_1_2', 1, true) and b:find('span 60 m long', 1, true),
      'info level, the tile key and the span: ' .. b)
    T.check(not b:find('300', 1, true) and not b:find('%d%.%d'), 'no coordinates in the line')
    pl.x, pl.vx = 285, 40
    run(g, ctx, 6.5)
    T.check(g.held and count('braking for a bridge') == 1 and count('could not hold') == 0,
      'held: the guard\'s own line, no second braking line')
    ctx.dtReal = 1
    for i = 1, 3 do ctx.clock = ctx.clock + 1; G.update(g, ctx) end
    w.ready = true
    run(g, ctx, ctx.clock + 0.5)
    T.check(not g.held and count('hold ended') == 1, 'the tile came: the hold ended, one line')
    T.check((last('hold ended') or ''):find('after %d+ s waiting %(no gap ahead any more'), tostring(last('hold ended')))
    local n = #lines
    run(g, ctx, ctx.clock + 5)
    T.check(#lines == n, 'idle frames log nothing')
  end
  -- a hold it could not make: the reason from the hold branch's own test (no pause control, already paused, resumed)
  for _, case in ipairs({ { 'no pause control', nil }, { 'the game already paused', true }, { 'resumed by hand', false } }) do
    lines = {}
    local w = world()
    local ctx, pl, hold = mk(w)
    local g = guard({ SPAN })
    if case[2] == nil then ctx.hold = nil else hold.p = case[2] end
    if case[2] == false then g.vehId, g.resumedAt = 1, 3 end      -- (the same car: resumed by hand a moment ago)
    pl.x, pl.vx = 285, 40
    run(g, ctx, 3.3)
    T.check(count('could not hold') == 1 and count(case[1]) == 1, 'could not hold (' .. case[1] .. '): one line '
      .. tostring(last('could not hold')))
  end
  -- off a loaded span, the guard idle: one line, under the line by so much, no claim of a fall
  do
    lines = {}
    local w = world({ ready = true })
    local g = guard({ SPAN })
    local ctx, pl = mk(w)
    pl.x, pl.vx = 300, 25
    run(g, ctx, 3.5)
    local zf, vz = pl.z, 0
    for _ = 1, 90 do
      ctx.clock = ctx.clock + FRAME
      pl.x, vz = pl.x + 25 * FRAME, vz - 9.8 * FRAME
      zf = math.max(2.5, zf + vz * FRAME)
      pl.z = zf
      G.update(g, ctx)
    end
    T.check(count('below the deck line') == 1, 'off the deck, the guard idle: one line: ' .. count('below the deck line'))
    local t = last('below the deck line') or ''
    T.check(t:find('car below the deck line by %d+ m on a mapped bridge span %(guard idle; %d+ m lower than 0%.%d+ s')
      and t:find('road tile under the car ready', 1, true), t)
    T.check(not t:find('fall', 1, true) and not t:find('air', 1, true), 'no claim of a fall or of the air')
    -- the same with the guard braking for that span: none (the guard knows)
    lines = {}
    local w2 = world()
    local g2 = guard({ SPAN })
    local ctx2, pl2 = mk(w2)
    pl2.x, pl2.vx = 300, 25
    run(g2, ctx2, 3.5)
    pl2.z = 6
    run(g2, ctx2, 4)
    T.check(count('below the deck line') == 0, 'the guard had a gap on it: no line')
    -- a road under the bridge (never riding it): none; a span with one end's height only (its line not known): none
    lines = {}
    local g3 = guard({ SPAN })
    local ctx3, pl3 = mk(w)
    pl3.x, pl3.z, pl3.vx = 280, 2.5, 25
    run(g3, ctx3, 6)
    T.check(count('below the deck line') == 0, 'a road under it: no line')
    local g4 = guard({ SPAN }, { 1 })
    local ctx4, pl4 = mk(w)
    pl4.x, pl4.vx = 300, 25
    run(g4, ctx4, 3.5)
    pl4.z = 6
    run(g4, ctx4, 4)
    T.check(count('below the deck line') == 0 and g4.spans[1].z1 == nil, 'one end\'s height known only: no line')
    -- (the line never asks the terrain: the spans' heights are as the guard left them, z1 still unknown)
  end
  -- diagnostics off: no line
  do
    lines = {}
    G.DIAG = false
    local w = world()
    local ctx, pl = mk(w)
    local g = guard({ SPAN })
    run(g, ctx, 5)
    pl.x, pl.vx = 285, 40
    run(g, ctx, 5.5)
    w.ready = true
    run(g, ctx, 6)
    G.DIAG = true
    T.check(#lines == 1 and lines[1][2]:find('deck guard: held', 1, true), 'G.DIAG off: the guard\'s own lines only')
  end
  -- the limiter: one line per kind every LOG_GAP_S, asked before the text is made (a flapping gap)
  do
    lines = {}
    local w = world()
    w.groundAt = function(x, y)
      if x > 303 and x < 357 and (math.abs(y) < 30 or math.abs(y - 500) < 30) then return 2 end
      return 10
    end
    local ctx, pl = mk(w)
    local g = guard({ SPAN, { 300, 500, 330, 500, 360, 500 } }, { 3, 3 })
    local nfmt = 0
    string.format = function(...) nfmt = nfmt + 1; return realFormat(...) end
    for i = 1, 12 do
      pl.y = (i % 2 == 0) and 500 or 0
      run(g, ctx, ctx.clock + 0.25)
      pl.x = (i % 3 == 0) and -3000 or 150
    end
    string.format = realFormat
    T.check(count('braking for a bridge') == 1, 'flapping: one braking line in LOG_GAP_S: ' .. count('braking for a bridge'))
    T.check(nfmt == #lines, 'text made only for the lines that went out: ' .. nfmt .. ' for ' .. #lines)
    G.LOG_GAP_S = 0
    lines = {}
    for i = 1, 6 do pl.x = (i % 2 == 0) and -3000 or 150; run(g, ctx, ctx.clock + 0.5) end
    G.LOG_GAP_S = 5
    T.check(count('braking for a bridge') >= 2, 'without the limiter: a line each time braking starts: '
      .. count('braking for a bridge'))
  end
  log, spawn = realLog, realSpawn
end

-- bug 371 (Atlanta): a missing tile whose ground lies near the deck's level: no gap, but a kink the car must not take at
-- 73 mph. The deck comes down at 7 % to x = 330; the ground from there on climbs at 3 %.
do
  local function kink(up)
    local w = {}
    w.deckAt = function(x) if x < 330 or w.ready then return 'ready' end return 'missing', 'g17_3_7' end
    w.groundAt = function(x)
      if x < 302 then return 12.1 + (300 - x) * 0.07 end
      if x < 326 then return 4 end
      return 10 + (x - 330) * up
    end
    return w
  end
  local DECK = { 12.1, 6, 10, 6, 10 - 30 * 0.07, 6 }
  local function kguard()
    local g = G.new()
    G.onSpans(g, { anchorId = 1, spans = { SPAN }, abut = { 3 }, decks = { DECK } }, 1)
    return g
  end
  local w, g = kink(0.03), kguard()
  T.check(look(g, w, 200, 0, 19.6, 33) == nil and g.joint ~= nil, 'a kink at a missing tile: no gap, a joint')
  local jt = g.joint or { d = 0, v = 0 }
  T.check(jt.v > 9 and jt.v < 20, 'slowed to a speed the hit is harmless at: ' .. tostring(jt.v))
  T.check(jt.d > 110 and jt.d <= 132, 'at the joint: ' .. tostring(jt.d))
  T.check(G.waitKeys(g) and G.waitKeys(g)[1] == 'g17_3_7', 'its tile asked for')
  T.check(G.waiting(g) == false, 'not waiting')
  -- driven: the car is down to that speed at the joint, never stopped or held, and never set back
  local x, v, held, calls = 200, 33, 0, 0
  local veh = { applyClusterVelocityScaleAdd = function(_, _, s) v = v * s; calls = calls + 1 end }
  local ctx = { clock = 0, dtSim = 0.02, dtReal = 0.02, anchorId = 1, getVeh = function() return veh end, force = true,
    deckAt = w.deckAt, groundAt = w.groundAt, pl = { vehicleId = 1 },
    hold = { paused = function() return false end, pause = function() held = held + 1 end } }
  g = kguard(); g.vehId = 1
  local at, low = nil, math.huge
  while x < 420 and ctx.clock < 60 do
    ctx.clock = ctx.clock + 0.02
    v = math.min(33, v + 3 * 0.02)              -- (the AI on the throttle all the while)
    local z = x < 330 and 10 + (330 - x) * 0.07 or w.groundAt(x)
    ctx.pl.x, ctx.pl.y, ctx.pl.z, ctx.pl.vx, ctx.pl.vy = x, 0, z + 0.5, v, 0
    G.update(g, ctx)
    x = x + v * 0.02
    if x >= 330 and not at then at = v end
    low = math.min(low, v)
  end
  T.check(at and at <= jt.v + 1.5, 'at the joint at its speed: ' .. tostring(at))
  T.check(low > 4 and held == 0 and calls > 0 and x >= 420, 'slowed, never stopped: ' .. tostring(low))
  T.check(v > 25, 'past it: let go: ' .. tostring(v))
  -- none where the ground carries the deck's line on, nor with the tile there
  w = kink(-0.07)
  w.groundAt = function(x) if x > 302 and x < 326 then return 4 end return 10 - (x - 330) * 0.07 end
  g = kguard(); look(g, w, 200, 0, 19.6, 33)
  T.check(g.joint == nil, 'ground along the deck\'s line: driven on at speed')
  w = kink(0.03); w.ready = true
  g = kguard(); look(g, w, 200, 0, 19.6, 33)
  T.check(g.joint == nil, 'the tile is there: none')
  -- a step up is slowed for as well
  T.check(G._rideHit({ 10, 10, 10, 10.4, 10.4, 10.4 }, 33) > 3 and G._rideHit({ 10, 10, 10, 10 }, 33) == 0, 'a step, and flat ground')
end

T.done('test_deckguard')
