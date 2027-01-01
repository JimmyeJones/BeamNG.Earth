-- luajit mod/tests/test_deckstrip.lua (deckstrip.lua: a temporary strip over a bridge whose road tile is late, bug 320)
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
dofile(dir .. '/stubs.lua')
local geodesy = require('beamngEarth/geodesy')
local S = require('beamngEarth/deckstrip')
local G = require('beamngEarth/deckguard')

-- the engine: objects by id, a clock, a collision rebuild when asked for (E.step)
local E = { objs = {}, n = 0, t = 0, reloads = 0, due = 0, logs = {} }
S.engine = {
  make = function(p) E.n = E.n + 1; E.objs[E.n] = p; return E.n end,
  drop = function(id) E.objs[id] = nil end,
  rebuild = function() E.due = E.due + 1 end,
  gone = function() E.gone = (E.gone or 0) + 1 end,
  reloads = function() return E.reloads end,
  reloadMs = function() return 21 end,
  now = function() return E.t end,
  log = function(s) E.logs[#E.logs + 1] = s end,
}
local function rebuilt() E.reloads, E.due = E.reloads + 1, 0 end
local function live() local n = 0; for _ in pairs(E.objs) do n = n + 1 end; return n end
local function reset() S.clear(); S.setEnabled(true); E.objs, E.logs, E.due = {}, {}, 0 end

-- the height of a piece's top under (x, y), nil beside it (the engine's rotation of its unit box)
local function top(x, y)
  local best
  for _, p in pairs(E.objs) do
    local q = p.q
    local function at(u, v, w)
      local a, b, c = geodesy.beamngRotate(q[1], q[2], q[3], q[4], u, v, w)
      return p.x + a, p.y + b, p.z + c
    end
    local x1, y1, z1 = at(p.len, 0, 0)
    local lx, ly = at(0, 1, 0); lx, ly = lx - p.x, ly - p.y
    local dx, dy = x1 - p.x, y1 - p.y
    local u = ((x - p.x) * dx + (y - p.y) * dy) / (dx * dx + dy * dy)
    local v = (x - p.x) * lx + (y - p.y) * ly
    if u >= 0 and u <= 1 and math.abs(v) <= p.width / 2 then
      local z = p.z + (z1 - p.z) * u
      best = math.max(best or -math.huge, z)
      local _, _, under = at(0, 0, -1)
      T.check(under < p.z, 'the box hangs under its top')
    end
  end
  return best
end

-- I-95 northbound at 39.25679,-76.67570, an empty cache, 90 mph (2026-12-28, the drive's 10 Hz trace, game time 1153 to
-- 1156): the car's x, y and the ground under it. The bridge from (369.97, 749.57) to (386.77, 801.48), its deck, once
-- there, almost straight between its ends.
local TRACE = {
  { 363.41, 728.49, 65.706 },
  { 364.49, 732.04, 65.660 },
  { 365.59, 735.62, 65.611 },
  { 366.71, 739.23, 65.565 },
  { 367.84, 742.84, 65.516 },
  { 368.72, 745.63, 65.477 },
  { 369.97, 749.57, 65.419 },
  { 371.26, 753.58, 65.185 },
  { 372.58, 757.71, 64.752 },
  { 373.93, 761.91, 64.472 },
  { 375.29, 766.14, 64.159 },
  { 376.66, 770.30, 64.541 },
  { 377.91, 774.16, 64.468 },
  { 379.09, 777.82, 64.375 },
  { 379.97, 780.52, 64.300 },
  { 381.12, 784.06, 64.114 },
  { 382.55, 788.48, 62.903 },
  { 383.66, 791.91, 63.167 },
  { 384.78, 795.34, 63.437 },
  { 385.63, 797.96, 63.641 },
  { 386.77, 801.48, 63.916 },
  { 388.14, 805.67, 63.880 },
  { 388.91, 808.05, 63.814 },
  { 389.96, 811.27, 63.729 },
  { 390.97, 814.39, 63.650 },
  { 391.97, 817.45, 63.572 },
  { 393.17, 821.13, 63.473 },
  { 394.11, 824.02, 63.391 },
  { 394.58, 825.42, 63.350 },
  { 395.63, 828.47, 63.261 },
  { 396.63, 831.41, 63.175 },
  { 397.86, 834.87, 63.083 },
  { 398.67, 836.93, 63.029 },
  { 400.06, 840.42, 62.943 },
}
local SPAN = { 369.97, 749.57, 378.4, 775.6, 386.77, 801.48 }
local X0, Y0, UX, UY = 369.97, 749.57, 16.8 / 54.56, 51.91 / 54.56
local function along(x, y) return (x - X0) * UX + (y - Y0) * UY end
local function traceGround(x, y)
  local u = along(x, y)
  local a = TRACE[1]
  if u <= along(a[1], a[2]) then return a[3] - 0.0125 * (u - along(a[1], a[2])) end      -- (the road before it)
  for i = 2, #TRACE do
    local b = TRACE[i]
    local ua, ub = along(a[1], a[2]), along(b[1], b[2])
    if u <= ub then return a[3] + (b[3] - a[3]) * (u - ua) / math.max(ub - ua, 1e-6) end
    a = b
  end
  return a[3]
end

local function world(ground)
  local w = { state = 'missing', ground = ground }
  local grid = { xy = function(x, y) return x / 237, y / 237 end,
    at = function(ix, iy)
      if type(w.state) == 'function' then return w.state(ix, iy) end
      return w.state, 'g17_1_2'
    end }
  w.h = { groundAt = function(x, y) return w.ground(x, y) end, grid = grid, outside = G._outside, pointAt = G._pointAt,
    cellsAlong = G._cellsAlong }
  function w.look(g, x, y, z, vx, vy)
    return G.look(g, { clock = E.t, x = x, y = y, z = z, vx = vx, vy = vy, vehId = 1, grid = grid, groundAt = w.h.groundAt,
      strip = S, stripCtx = w.h })
  end
  return w
end
local function guard(span, bits, tunnel)
  local g = G.new()
  G.onSpans(g, { anchorId = 1, spans = tunnel and {} or { span }, abut = { bits or 3 }, tunnels = tunnel and { span } or {},
    tunnelAbut = { 3 } }, 1)
  return g
end

-- the drive of the crash, the car 200 m before the bridge at 40 m/s
do
  local w, g = world(traceGround), guard(SPAN)
  local function drop()        -- the largest step down or up of what the car drives on, over 1 m, along the bridge
    local worst, last = 0, nil
    for u = -20, 70, 1 do
      local x, y = X0 + UX * u, Y0 + UY * u
      local z = math.max(traceGround(x, y), top(x, y) or -math.huge)
      if last then worst = math.max(worst, math.abs(z - last)) end
      last = z
    end
    return worst
  end
  local function lowest()      -- how far it lies under the deck at most
    local worst = 0
    for u = 0, 54, 0.5 do
      local x, y = X0 + UX * u, Y0 + UY * u
      worst = math.max(worst, 65.419 + (63.88 - 65.419) * u / 54.56 - math.max(traceGround(x, y), top(x, y) or -math.huge))
    end
    return worst
  end
  T.check(lowest() > 1 and drop() > 0.25, 'the ground alone: a dip with steps in it')
  local x, y = X0 - 200 * UX, Y0 - 200 * UY
  w.look(g, x, y, traceGround(x, y) + 0.2, 40 * UX, 40 * UY)
  T.check(#S.list == 1 and E.due == 1, 'a strip laid before the car comes, its collision asked for')
  T.check(not S.solid(S.list[1] and S.list[1].id), 'not solid before the rebuild')
  rebuilt()
  T.check(S.list[1] and S.solid(S.list[1].id), 'solid after it')
  T.check(lowest() < 0.35, 'the car drives at the deck: at most ' .. lowest())
  T.check(drop() < 0.12, 'without a step: ' .. drop())
  w.look(g, x, y, traceGround(x, y) + 0.2, 40 * UX, 40 * UY)
  T.check(#S.list == 1 and g.danger == nil, 'one strip, nothing braked')
  -- driven over; the tile comes while the car is on it
  local held = function() return S.deckHeld({ 360, 740, 60, 390, 810, 66 }, function(p) return p end) end
  T.check(not S.deckHeld({ 460, 740, 60, 490, 810, 66 }, function(p) return p end), 'another deck is not held')
  for u = -200, 150, 4 do
    E.t = E.t + 0.1
    if u > 10 then w.state = 'ready' end
    S.step({ x = X0 + UX * u, y = Y0 + UY * u, z = 65.5, vx = 40 * UX, vy = 40 * UY }, w.h)
    if u > -150 and u < 58 then T.check(#S.list == 1 and held(), 'the strip stays and the deck waits under the car, u ' .. u) end
  end
  T.check(#S.list == 0 and live() == 0 and not held(), 'behind the car: gone, the deck free')
  T.check(E.gone == 1, 'its collision goes with the next rebuild')
  T.check(#E.logs == 1 and E.logs[1]:find('driven on at 40 m/s', 1, true) and E.logs[1]:find('rebuild 21 ms', 1, true)
    and E.logs[1]:find('its road tile is there', 1, true) and true, 'one line in the log: ' .. tostring(E.logs[1]))
end

-- a deep gap (the 59 m bridge that stopped the car): braked for until the strip is solid, then not
local function valley(x) return x > 303 and x < 357 and 2 or 10 end
local FLAT = { 300, 0, 330, 0, 360, 0 }
do
  reset()
  local w, g = world(valley), guard(FLAT)
  T.check(w.look(g, 120, 0, 10.2, 40, 0) ~= nil, 'a gap while the strip is not solid')
  rebuilt()
  T.check(w.look(g, 130, 0, 10.2, 40, 0) == nil, 'none once it is')
  T.near(top(330, 5.9) or 0, 10, 1e-6, 'its top at the ends\' height, 12 m wide')
  T.check(top(330, 6.1) == nil, 'no wider')
  T.near(top(295, 0) or 0, 10, 0.03, 'it starts on the ground before the end')
  -- the tile comes long before the car: the strip goes at once
  w.state = 'ready'
  E.t = E.t + 1
  S.step({ x = 60, y = 0, z = 10.2, vx = 10, vy = 0 }, w.h)
  T.check(#S.list == 0 and live() == 0, 'the tile in time: no strip any more')
end

-- the log tells solidity relative to the car's distance, and flags a car driven on before the strip was solid (the harm
-- the guard is meant to prevent; a diagnostic for a strip that turns solid too late)
do
  reset()
  local w, g = world(valley), guard(FLAT)
  w.look(g, 120, 0, 10.2, 40, 0)                               -- lays a strip; no rebuild, so it never turns solid
  T.check(#S.list == 1 and not S.solid(S.list[1].id), 'a strip, not solid')
  for x = 280, 420, 5 do E.t = E.t + 0.1; S.step({ x = x, y = 0, z = 10.2, vx = 40, vy = 0 }, w.h) end   -- crosses it, not solid
  E.t = E.t + 2; S.step({ x = 1200, y = 0, z = 10.2, vx = 40, vy = 0 }, w.h)  -- far away: removed and logged
  local lg = E.logs[#E.logs] or ''
  T.check(lg:find('never solid', 1, true) and lg:find('BEFORE it was solid', 1, true),
    'driven on before solid is flagged: ' .. lg)
  reset()
  w, g = world(valley), guard(FLAT)
  w.look(g, 120, 0, 10.2, 40, 0)
  E.t = E.t + 0.1; S.step({ x = 150, y = 0, z = 10.2, vx = 40, vy = 0 }, w.h)
  rebuilt()
  E.t = E.t + 0.1; S.step({ x = 170, y = 0, z = 10.2, vx = 40, vy = 0 }, w.h)   -- now solid, the car still well short of it
  E.t = E.t + 2; S.step({ x = 1200, y = 0, z = 10.2, vx = 40, vy = 0 }, w.h)  -- far away: removed and logged
  local lg2 = E.logs[#E.logs] or ''
  T.check(lg2:find('m ahead of the car', 1, true), 'the distance at which it turned solid is logged: ' .. lg2)
end

-- where none is laid: the guard brakes as before
do
  local function none(what, w, g, x, v)
    reset()
    local d = w.look(g, x or 120, 0, 10.2, v or 40, 0)
    T.check(#S.list == 0 and live() == 0, 'none: ' .. what)
    return d
  end
  T.check(none('an end on another bridge', world(valley), guard(FLAT, 1)) ~= nil, 'the guard brakes')
  T.check(none('the far end not loaded', world(function(x) return x < 350 and valley(x) or nil end), guard(FLAT)) ~= nil,
    'the guard brakes')
  local w = world(valley)
  w.state = function(ix) if ix == 1 then return 'missing', 'k' end return 'ready' end
  none('one of its tiles there', w, guard({ 300, 0, 600, 0 }))
  none('no dip', world(function() return 10 end), guard(FLAT))
  none('the car just before it', world(valley), guard(FLAT), 294, 20)
  none('a tunnel', world(valley), guard(FLAT, 3, true))
  S.setEnabled(false)
  local g = guard(FLAT)
  T.check(world(valley).look(g, 120, 0, 10.2, 40, 0) ~= nil and #S.list == 0, 'switched off: as before')
  S.setEnabled(true)
end

-- bug 330: the ground drops 1.2 m right past the far end (the next tile still missing). The strip must carry on down to
-- the real ground at a grade a car can take, not end in a 1.2 m cliff it drops off at speed (88 mph, 12718 damage).
do
  reset()
  -- the valley under the span (ground 2), abutments at 10, and 1.2 m lower (8.8) past the far edge at x>366
  local function dropG(x) if x > 366 then return 8.8 elseif x > 303 and x < 357 then return 2 else return 10 end end
  local w, g = world(dropG), guard(FLAT)
  w.look(g, 120, 0, 10.2, 40, 0); rebuilt()
  T.check(#S.list == 1, 'a strip over the span')
  -- along x past the far end: the biggest step of what the car drives on (max of ground and the strip's top)
  local worst, last = 0, nil
  for x = 358, 412, 1 do
    local z = math.max(dropG(x), top(x, 0) or -math.huge)
    if last then worst = math.max(worst, math.abs(z - last)) end
    last = z
  end
  T.check(worst <= S.MAX_GRADE * S.STEP_M + 1e-6, 'no cliff past the end -- the ramp grade at most: ' .. worst)
  T.near(top(404, 0) or 0, 8.8, 0.05, 'the strip has come down to the real ground ~8.8, gently (379)')
  local mid = top(368, 0) or 0
  T.check(mid > 8.9 and mid < 10, 'mid-ramp, between the deck and the ground: ' .. mid)
end

-- bug 379 (Atlanta, 33.75188,-84.37975, 2026-12-30): the deck 0.7 m over first ground that falls 7 % across the road. The
-- ramp ended on the middle's ground; 5 m beside it its level front stood 0.35 m over the road (67 mph to 4 mph at once).
do
  local ground = function(x, y) if x > 303 and x < 337 then return 0 end return 10 - 0.07 * math.abs(y) end
  local sp = G._makeSpan({ 300, 0, 320, 0, 340, 0 }, 3, { 10.7, 15.8, 10.7, 15.8, 10.7, 15.8 })
  T.near(S.widthOf(sp), 31.6, 1e-6, 'as wide as the deck')
  T.near(S.widthOf(G._makeSpan({ 300, 0, 340, 0 }, 3)), 12, 1e-6, 'the width not known: as before')
  for _, room in ipairs({ 200, 12 }) do
    local pts = S.line(sp, ground, G._outside, room)
    T.check(pts ~= nil, 'a line')
    local n, steep, low = #pts / 3, 0, 1e9
    for _, k in ipairs({ 1, n }) do
      for y = -15.8, 15.8, 0.4 do
        T.check(pts[3 * k] <= ground(pts[3 * k - 2], y) + 0.021, 'no wall at its end, ' .. y .. ' beside: ' .. pts[3 * k])
      end
    end
    for k = 2, n do steep = math.max(steep, math.abs(pts[3 * k] - pts[3 * k - 3]) / (pts[3 * k - 2] - pts[3 * k - 5])) end
    if room == 200 then T.check(steep < 0.061, 'a gentle ramp where there is room: ' .. steep)
    else T.check(steep < 0.121, 'a steeper one where the car is near: ' .. steep) end
  end
  -- the ground under a ramp changes after it was laid: it lies elsewhere, so it is laid anew
  local a = S.line(sp, ground, G._outside)
  local b = S.line(sp, function(x, y) return ground(x, y) - (x < 296 and 0.3 or 0) end, G._outside)
  T.check(S.moved(a, b) and not S.moved(a, S.line(sp, ground, G._outside)), 'a changed ground under a ramp is seen')
end

-- the ground at an end changes (another block): laid anew while the car is off it, never under it
do
  reset()
  local up = 0
  local w, g = world(function(x) return valley(x) + up end), guard(FLAT)
  w.look(g, 120, 0, 10.2, 40, 0); rebuilt()
  local function at(x) E.t = E.t + 0.3; S.step({ x = x, y = 0, z = 10.2, vx = 5, vy = 0 }, w.h) end
  at(130); up = 0.4; at(132)
  T.near(top(330, 0) or 0, 10.4, 1e-6, 'moved with the ground')
  T.check(live() == 4 and E.due == 1 and not S.solid(S.list[1].id), 'the old one gone, its collision asked for again')
  rebuilt(); at(320); up = 1; at(322)
  T.near(top(330, 0) or 0, 10.4, 1e-6, 'not under the car')
end

-- a re-lay (another terrain block) keeps the first solid time and times its own solid from the re-lay, not from the
-- first laying -- so the log reads "solid after 0.5 s ... solid again after 0.5 s", never the artefact time-since-first
do
  reset()
  local up = 0
  local w, g = world(function(x) return valley(x) + up end), guard(FLAT)
  w.look(g, 120, 0, 10.2, 40, 0); rebuilt()                 -- laid, then its collision built: solid
  local function at(x) E.t = E.t + 0.5; S.step({ x = x, y = 0, z = 10.2, vx = 5, vy = 0 }, w.h) end
  at(130)                                                    -- the first solid is recorded here
  local s = S.list[1]
  local first = s.solidS
  T.check(first ~= nil, 'solid after it was laid')
  up = 0.4; at(132)                                          -- the ground moved: laid anew while the car is off it
  T.check(s.again == 1 and s.solidS == first and s.resolidS == nil,
    're-laid: the first solid time is kept and the re-solid is not yet timed')
  rebuilt(); at(320)                                         -- its new collision built: solid again
  T.check(s.solidS == first and math.abs(s.resolidS - 0.5) < 1e-6,
    'the re-solid is timed from the re-lay (0.5 s), the first solid time unchanged (not the artefact time since first)')
  E.t = E.t + 2; S.step({ x = 1200, y = 0, z = 10.2, vx = 5, vy = 0 }, w.h)   -- far away: removed and logged
  local lg = E.logs[#E.logs]
  T.check(lg:find('solid after', 1, true) and lg:find('solid again after', 1, true) and lg:find('laid anew 1 times', 1, true),
    'the log keeps the first solid time and adds the re-lay\'s own: ' .. lg)
end

-- bug 382 (Atlanta, 33.75201,-84.37946, 2026-12-30): a 31.6 m wide deck, its width not known yet when the strip was laid:
-- 12 m wide, the car 8.4 m beside the line drove past its edge. Wide enough for the path; the deck's own width once known.
do
  reset()
  local w, g = world(valley), guard(FLAT)
  w.look(g, 160, -8.4, 10.2, 40, 0)
  T.check(#S.list == 1, 'laid for a car 8.4 m beside the line')
  for _, y in ipairs({ -12, -8.4, -6.5, 0, 6 }) do T.near(top(330, y) or 0, 9.98, 0.05, 'there at ' .. y) end
  T.check(top(330, -13) == nil, 'no wider than needed')
  rebuilt()
  local sp = G._makeSpan(FLAT, 3, { 10, 15.8, 10, 15.8, 10, 15.8 })
  S.want(sp, 150, 5, w.h, 8.4)
  E.t = E.t + 0.3; S.step({ x = 170, y = -8.4, z = 10.2, vx = 5, vy = 0 }, w.h)
  T.check(top(330, -15.5) ~= nil and top(330, 15.5) ~= nil, 'the deck known: as wide as it')
  T.near(S.list[1].width, 31.6, 1e-6, 'its width kept')
end

-- what the car drives on: no step of more than most m between points a quarter metre apart along y
local function steps(ground, x0, x1, y)
  local worst, last, where = 0, nil, nil
  for x = x0, x1, 0.25 do
    local z = math.max(ground(x, y), top(x, y) or -math.huge)
    if last and math.abs(z - last) > worst then worst, where = math.abs(z - last), x end
    last = z
  end
  return worst, where
end

-- new ground under a car that waits on the strip, 3 m lower past its far end (Atlanta, 33.75809,-84.37846, 2027-01-01)
do
  reset()
  local low = false
  local w, g = world(function(x) if x > 357 and low then return 7 + 0.02 * (x - 357) end return valley(x) end), guard(FLAT)
  w.look(g, 120, 0, 10.2, 40, 0); rebuilt()
  local function at(x, v) E.t = E.t + 0.3; S.step({ x = x, y = 0, z = 10.2, vx = v or 0, vy = 0 }, w.h) end
  at(320); local n = live(); at(320)
  T.check(live() == n and E.due == 0, 'the ground as it was: nothing added')
  low = true; at(320.1)
  T.check(live() > n and E.due == 1, 'its end carried on, the collision asked for')
  rebuilt()
  T.check(steps(w.h.groundAt, 322, 430, 0) < 0.04, 'down to the new ground without a step: ' .. steps(w.h.groundAt, 322, 430, 0))
  n = live(); at(321)
  T.check(live() == n, 'once')
  S.clear(); T.check(live() == 0, 'all of it goes')
  reset(); low = false
  w, g = world(w.ground), guard(FLAT)
  w.look(g, 120, 0, 10.2, 40, 0); rebuilt(); at(355, 20); n = live(); low = true; at(359, 20)
  T.check(live() == n, 'nothing put under a car already there')
end

-- an end 3 m over its ground, a ramp away: one is made (there, and only where it gets down)
do
  reset()
  local ground = function(x) return x > 303 and x < 357 and 2 or 7 end
  local pts = S.line(G._makeSpan(FLAT, 3, { 10, 6, 10, 6, 10, 6 }), ground, G._outside)
  T.check(pts[3] <= 7 and pts[#pts] <= 7, 'both ends on the ground: ' .. pts[3] .. ' ' .. pts[#pts])
end

-- the ground dips only between the strip's edge and the next point out: no wall there either (33.75703,-84.37833)
do
  reset()
  local function ground(x) if x > 303 and x < 357 then return 2 end
    if x > 293 and x <= 303 then return 9.9 elseif x > 292 and x <= 293 then return 10 - 0.1 * (x - 292) end return 10 end
  local w = world(ground)
  S.want(G._makeSpan(FLAT, 3, { 10, 6, 10, 6, 10, 6 }), 180, 30, w.h)
  T.check(#S.list == 1, 'laid')
  local s, where = steps(ground, 270, 330, 0)
  T.check(s < 0.03, 'no front standing over the road: ' .. s .. ' at ' .. tostring(where))
end

-- two bridges that part (33.75195,-84.37961): the route's strip whole, the other's under it
do
  for _, order in ipairs({ 1, 2 }) do
    reset()
    local function ground(x) return x > 303 and x < 357 and 2 or 10 - 0.03 * (x - 300) end
    local w = world(ground)
    w.h.routeDir = function() return 1, 0 end
    local main = G._makeSpan({ 300, 0, 360, 0 }, 3, { 10, 15, 8.2, 15 })
    local side = G._makeSpan({ 291, -6, 318, 7, 345, 30 }, 3, { 10.35, 11, 9.6, 11, 9, 11 })
    for _, sp in ipairs(order == 1 and { main, side } or { side, main }) do S.want(sp, 120, 23, w.h) end
    for _, x in ipairs({ 180, 181 }) do E.t = E.t + 0.3; S.step({ x = x, y = -3, z = 10.2, vx = 5, vy = 0 }, w.h) end
    T.check(#S.list == 2, 'two strips')
    for _, y in ipairs({ -4, -2, 0, 2 }) do
      local s, where = steps(ground, 270, 356, y)
      T.check(s < 0.04, 'order ' .. order .. ', ' .. y .. ' beside: no step on the route: ' .. s .. ' at ' .. tostring(where))
    end
    local n = E.n; E.t = E.t + 0.3; S.step({ x = 182, y = -3, z = 10.2, vx = 5, vy = 0 }, w.h)
    T.check(E.n == n, 'not laid anew again and again')
  end
end

-- a small bridge beside the motorway's bend, met by the path as guessed 230 m before it (33.74617,-84.38837): no strip,
-- its ramp's front stood across the lanes; the bridge the route takes has one
do
  local xs, ys = { 40, 103.9, 147.9, 185.5, 238.5, 325 }, { 2805, 2860.8, 2900.5, 2934.1, 2981.3, 3050.5 }
  local function off(x, y, ux, uy, cx, cy) return G.offLine(xs, ys, #xs, x, y, ux, uy, cx, cy) end
  T.check(off(188.9, 2910.9, 0.986, -0.164), 'passed by')
  T.check(off(185.5, 2934.1, 0.986, -0.164), 'another way from a point on it')
  T.check(off(238.5, 2981.3, -0.75, -0.66), 'the other way')
  T.check(not off(190, 2930, 0.75, 0.66), 'a wide road beside the line, its way')
  T.check(not off(188.9, 2910.9, 0.986, -0.164, 100, 2900), 'a driver who left the route: not told by it')
  T.check(off(188.9, 2910.9, 0.986, -0.164, 50, 2820), 'a driver on it')
  T.check(not G.offLine({}, {}, 0, 1, 1, 1, 0), 'no route')
  for _, away in ipairs({ true, false }) do
    reset()
    local w = world(function(x) return x > 303 and x < 357 and 2 or 10 end)
    local got
    w.h.offRoute = function(x, y, ux, uy) got = { x, y, ux, uy } return away end
    S.want(G._makeSpan(FLAT, 3), 180, 30, w.h, 0, -1)
    T.check(#S.list == (away and 0 or 1), away and 'none' or 'laid')
    T.check(got and math.abs(got[1] - 360) < 1 and got[3] < -0.99, 'asked at the end it is driven onto, its way from there')
  end
end

-- a curved ramp that climbs: no notch at the outer edge of a corner, level across; four at a time
do
  reset()
  local pts, r = {}, 60
  for a = 0, 60, 10 do
    pts[#pts + 1], pts[#pts + 2] = r * math.sin(math.rad(a)), r - r * math.cos(math.rad(a))
  end
  local sp = G._makeSpan(pts, 3)
  local w = world(function(x, y) return (sp.pts[1] - x) ^ 2 + (sp.pts[2] - y) ^ 2 < 400 and x < 1 and 10
    or (x > pts[#pts - 1] - 1 and 13 or 2) end)
  S.want(sp, 100, 20, w.h)
  T.check(#S.list == 1, 'laid')
  for a = 0, 59, 1 do
    for _, off in ipairs({ -5.5, 0, 5.5 }) do
      local s, c = math.sin(math.rad(a)), math.cos(math.rad(a))
      local z = top((r + off) * s, r - (r + off) * c)
      T.check(z ~= nil and math.abs(z - (10 + 3 * a / 60)) < 0.35, 'whole on the curve at ' .. a .. ', ' .. off .. ': ' .. tostring(z))
    end
  end
  local function other(i) return G._makeSpan({ 1000 * i, 0, 1000 * i + 40, 0 }, 3) end
  local v = world(function(x) return x % 1000 > 2 and x % 1000 < 38 and 2 or 10 end)
  for i = 2, 6 do S.want(other(i), 100, 20, v.h) end
  T.check(#S.list == 4, 'four at a time')
  S.clear('another frame')
  T.check(live() == 0, 'a new frame: none left')
end

T.done('test_deckstrip')
