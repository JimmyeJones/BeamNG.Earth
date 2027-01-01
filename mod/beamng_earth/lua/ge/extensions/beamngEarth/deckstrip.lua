-- A temporary strip over a bridge whose road tile is late (bug 320, 2026-12-28). A deck is part of its road tile; the
-- terrain block comes first, with the dip or the gap under it. The deck guard (deckguard.lua) brakes before a deep gap,
-- and drove on over a shallow one as ground: I-95 at 39.25679,-76.67570, an empty cache, 90 mph, ground 0.2 to 1.6 m under
-- the deck with steps in it, damage 12600. The game adapts to the player: no stop, no crash.
--
-- So before the car comes to such a bridge a plain grey strip is laid from end to end: boxes along the span's points,
-- their tops on the straight line between the ground at its two ends. The guard's look ahead asks for it (M.want: a span
-- the car's path drives onto, not a tunnel) and does not brake once it is solid (M.solid). Only where
--   both ends stand on ground that is loaded (else the guard brakes as before),
--   no road tile of the span is there yet (part of a deck, beside a strip, could lie higher or lower: a step),
--   the ground dips DIP_M or more under the line, and the car is AHEAD_M or more before it, never on it.
-- MAX of them at a time.
--
-- The tile comes: its deck may lie higher or lower than the line, so it becomes solid (roads.lua playerIn, M.deckHeld)
-- only when the car is not on the strip nor about to be (KEEP_S); then the strip goes. The ground at an end changes
-- (another block), or under a ramp: the strip is laid anew, only while the car is off it. Its collision comes with one rebuild of
-- roads.lua (M._stripDue), at once.
--
-- One log line a strip, when it goes: made, solid, driven on, why it went, ms of its collision rebuild.
-- Off: require('beamngEarth/deckstrip').setEnabled(false). Pure but for M.engine: mod/tests/test_deckstrip.lua.
local geodesy = require('beamngEarth/geodesy')

local M = {}

M.ON = true
M.MAX = 4
M.WIDTH_M = 12              -- where the deck's own width is not known (sp.hw), and at least
M.WIDTH_MAX_M = 36
M.BESIDE_M = 4              -- m of strip past the car's path, however far beside the span's line it drives (bug 382)
M.SIDE_M = 3                -- m at most between the points looked at across the strip
M.THICK_M = 0.6
M.DIP_M = 0.15              -- m: ground this far under the line somewhere on the span
M.MIN_LEN_M = 4
M.MAX_LEN_M = 600
M.MAX_GRADE = 0.12          -- the line steeper than this: an end's ground is no road's
M.AHEAD_M = 20              -- m before the span's end the car must still be
M.SLOW_MS = 3               -- m/s: slower, or stood still by the guard before the gap (I-95, 2026-12-28: the next block's
M.SLOW_AHEAD_M = 9          -- ground came once the car stood), this near is enough (the strip begins OUT_M[1] before the end)
M.OUT_M = { 6, 16 }         -- m before an end: its road's height and slope are read there, where the block's dip has not
M.END_RISE_M = 1.0          -- begun yet; the end is taken this much over its own ground at most
M.RAMP_M = 40               -- m past an end the strip may carry on, following the ground down to it (bug 330)
M.GRADES = { 0.03, 0.045, 0.06 }   -- a ramp's grade: the first of these that meets the ground in RAMP_M, else MAX_GRADE (379)
M.APART_M = 0.6             -- m: strips nearer in height than this, over the same ground, are made to fit (M.under)
M.RANK = 0.05               -- (cosine) goes the route's way better than another bridge by more than this
M.TAIL_M = 0.15             -- m an end may stand over new ground that came while the car was on it, before it is carried on
M.TAIL_S = 0.5              -- (s, and) m before the car comes to that end there must still be
M.TAIL_NEAR_M = 8
M.SLOPE_M = 4               -- m of the deck before its end its slope is read over
M.LIP_M = 0.02              -- m the strip's first edge lies under the ground it starts on
M.STEP_M = 2                -- m between the points looked at along the span
M.CHECK_S = 0.25
M.MOVED_M = 0.05            -- m: an end's ground moved by more: laid anew
M.KEEP_S = 4                -- s of driving to the strip: kept, its tile's deck held
M.NEAR_M = 6                -- m round it: on it
M.FAR_M = 400               -- m behind or beside: goes, its tile or not
M.HOLD_STEP_M = 4
M.ELEV_M = 2.0              -- m the published deck stands over its end's ground to count as an ELEVATED end (bug 320 ext,
                           -- 2026-12-28): the strip starts/ends there at the deck, not capped to the ground and ramped
                           -- down to a ground far below it (a viaduct does not sit on the ground)
M.SHAPE = '/levels/beamng_earth/art/shapes/beamngEarth/bne_deck_strip.dae'      -- (a unit box: x 0..1, y -0.5..0.5, z -1..0)

local sqrt, min, max, abs, floor, ceil = math.sqrt, math.min, math.max, math.abs, math.floor, math.ceil

-- Pure: the server's planned deck height (deckspans DECK_HEIGHTS) at u along span sp, interpolated from sp.dz over sp.cum,
-- or nil where the two points around u are not both on a published deck, or sp carries no heights (an old server, the
-- switch off, no plan yet) -- then the strip falls back to the straight ground-to-ground chord, as before.
local function deckZAt(sp, u)
  local dz, cum, n = sp.dz, sp.cum, sp.n
  if not dz then return nil end
  local u2 = min(max(u, cum[1]), cum[n])
  for k = 1, n - 1 do
    if u2 <= cum[k + 1] then
      if not (dz[k] and dz[k + 1]) then return nil end
      local seg = cum[k + 1] - cum[k]
      local f = seg > 1e-6 and (u2 - cum[k]) / seg or 0
      return dz[k] + (dz[k + 1] - dz[k]) * f
    end
  end
  return nil
end
M._deckZAt = deckZAt

-- The engine's part: make(piece) -> the object's id, drop(id), rebuild(box) asks for the collision rebuild, reloads()
-- -> how many ran so far, reloadMs() -> the last one's ms, now() -> s.
M.engine = {
  make = function(p)
    local o = createObject('TSStatic')
    o:setField('shapeName', 0, M.SHAPE)
    o:setField('collisionType', 0, 'Visible Mesh')
    o:setField('decalType', 0, 'None')
    o:setField('dynamic', 0, 'true')
    o.canSave = false
    o:setScale(vec3(p.len, p.width, M.THICK_M))
    o:setPosRot(p.x, p.y, p.z, p.q[1], p.q[2], p.q[3], p.q[4])
    if o:registerObject('') == false then error('could not register the strip') end
    require('beamngEarth/roads').addToGroup(o)
    return o:getID()
  end,
  drop = function(id)
    local o = scenetree.findObjectById(id)
    if o then o:delete() end
  end,
  rebuild = function(box) require('beamngEarth/roads').stripCollision(box) end,
  gone = function(box) require('beamngEarth/roads').requestCollision(box) end,     -- (as a road's collider: no hurry)
  reloads = function() return require('beamngEarth/roads').reloads() end,
  reloadMs = function() return require('beamngEarth/roads').lastReloadMs or 0 end,
  now = os.clock,
  log = function(s) log('I', 'beamngEarth', s) end,
  trace = function(s) log('D', 'beamngEarth', s) end,
}

M.list = {}                 -- the strips there are
M.stats = { made = 0, driven = 0, failed = 0 }

function M.setEnabled(on)
  M.ON = on ~= false
  if not M.ON then M.clear('switched off') end
end

-- Pure: the road's height at a span's end (first or last), and OUT_M[1] before it: the ground there and, where the block
-- dips already before the end, the road's own slope carried on to it. outside(sp, first, m) -> x, y (deckguard.lua's).
-- nil where any of the ground is not loaded.
function M.endHeights(sp, first, groundAt, outside)
  local x0, y0 = outside(sp, first, 0)
  local x1, y1 = outside(sp, first, M.OUT_M[1])
  local x2, y2 = outside(sp, first, M.OUT_M[2])
  local g0, g1, g2 = groundAt(x0, y0), groundAt(x1, y1), groundAt(x2, y2)
  if not (g0 and g1 and g2) then return nil end
  local on = g1 + (g1 - g2) * M.OUT_M[1] / (M.OUT_M[2] - M.OUT_M[1])
  return min(max(g0, on), g0 + M.END_RISE_M), g1, x1, y1
end

-- Pure: the strip's height OUT_M[1] past an end whose deck stands at dz there, the ground at g: the deck's own slope goes
-- on. (Level, a road going down left the strip 0.3 m under it, the ramp then dived at 6 %: a car at 79 mph took off at the
-- kink and landed 20 m on, 1019 damage: Atlanta, 33.7581,-84.37846, 2027-01-01.) Never over both, nor under both.
function M.edgeHeight(sp, first, dz, g)
  local back = min(M.SLOPE_M, sp.len)
  local z = back > 1e-6 and deckZAt(sp, first and back or sp.len - back) or nil
  local s = z and min(M.MAX_GRADE, max(-M.MAX_GRADE, (dz - z) / back)) or 0
  return min(max(dz + s * M.OUT_M[1], min(dz, g)), max(dz, g))
end

-- Pure: how wide the strip over span sp is: its deck's planned width (sp.hw), WIDTH_M at least, and with BESIDE_M of it
-- past the car's path, off m from the span's line (bug 382: laid before the deck's width was known it was 12 m wide, the
-- car in the right-hand lanes 8.4 m from the line fell past its edge at 64 mph, Atlanta, 33.75201,-84.37946).
function M.widthOf(sp, off)
  local hw = off and off + M.BESIDE_M or 0
  if sp.hw then for k = 1, sp.n do hw = max(hw, sp.hw[k] or 0) end end
  return min(max(M.WIDTH_M, 2 * hw), M.WIDTH_MAX_M)
end

-- Pure: the lowest ground across the strip at (x, y), its way there (ux, uy); nil: the middle's not loaded.
function M.lowAcross(x, y, ux, uy, width, groundAt)
  local g = groundAt(x, y)
  if not g then return nil end
  local n = ceil(width / 2 / M.SIDE_M)
  for k = 1, n do
    local s = width / 2 * k / n
    g = min(g, groundAt(x - uy * s, y + ux * s) or g, groundAt(x + uy * s, y - ux * s) or g)
  end
  return g
end

-- Pure: ramp points { x, y, z, ... } from a span end outward, starting past OUT_M[1] (where M.line's edge already is),
-- down to the ground at a grade (bug 330: past the strip's end the next tile was still missing and the ground ~1.2 m
-- lower, so the car dropped off at 88 mph). A piece is level across, the ground is not: the ramp ends only where it is
-- under the LOWEST ground across its width (bug 379: it ended on the middle's ground, and 5 m beside it its front stood
-- 0.35 m over the road: 67 mph to 4 mph at once, Atlanta, 33.75188,-84.37975). Where the ground is higher the ramp just
-- lies in it. A road tile already there does not end it: under a deck the ramp is out of the way, and without one
-- its end would be a wall. The gentlest of M.GRADES that gets down within room (m past OUT_M[1]; none: RAMP_M), else
-- MAX_GRADE. Ends early only where the ground is not loaded. outside(sp, first, m) is the guard's; zEdge the strip's
-- height at OUT_M[1]. Empty when the ground at the edge already meets.
local function ramp(sp, first, zEdge, groundAt, outside, width, grade, room)
  local out, z, zLast = {}, zEdge, zEdge
  local px, py = outside(sp, first, M.OUT_M[1])
  for k = 1, floor(room / M.STEP_M) do
    local x, y = outside(sp, first, M.OUT_M[1] + k * M.STEP_M)
    local d = max(1e-6, sqrt((x - px) ^ 2 + (y - py) ^ 2))
    local g = M.lowAcross(x, y, (x - px) / d, (y - py) / d, width, groundAt)
    if not g then return out, false end
    if z <= g then                                         -- the strip meets the ground between here and the last point
      -- (over the ground at its edge: down to it still, else its front is a wall: 5 cm at 57 mph was 1200 damage,
      -- Atlanta, 33.75703,-84.37833, 2027-01-01)
      local e = groundAt(px, py)
      if e and zLast > e then out[#out + 1] = x; out[#out + 1] = y; out[#out + 1] = min(z, g - M.LIP_M) end
      return out, true
    end
    z = max(g - M.LIP_M, z - grade * M.STEP_M)
    out[#out + 1] = x; out[#out + 1] = y; out[#out + 1] = z
    if z <= g then return out, true end                    -- reached the ground: no step past here
    px, py, zLast = x, y, z
  end
  return out, false
end

function M.rampOut(sp, first, zEdge, groundAt, outside, width, room)
  width = width or M.widthOf(sp)
  for _, grade in ipairs(M.GRADES) do
    local out, met = ramp(sp, first, zEdge, groundAt, outside, width, grade, min(M.RAMP_M, max(0, room or M.RAMP_M)))
    if met then return out, true end
  end
  return ramp(sp, first, zEdge, groundAt, outside, width, M.MAX_GRADE, M.RAMP_M)
end

-- Pure: the strip's line { x, y, z, ... } over span sp, or nil and why there is none. room: m before the span's end that
-- a gentle ramp may take (the car is that far away).
function M.line(sp, groundAt, outside, room, width)
  if sp.tunnel then return nil, 'a tunnel' end
  if not (sp.abut0 and sp.abut1) then return nil, 'an end on another bridge' end
  if sp.len < M.MIN_LEN_M or sp.len > M.MAX_LEN_M then return nil, 'its length' end
  local za, ga, ax, ay = M.endHeights(sp, true, groundAt, outside)
  local zb, gb, bx, by = M.endHeights(sp, false, groundAt, outside)
  if not za or not zb then return nil, 'the ground of an end not loaded' end
  local p, n = sp.pts, sp.n
  -- Deck heights (server DECK_HEIGHTS): where the plan is published over this span, the strip follows the real deck
  -- profile, exact at both ends, instead of the ground-to-ground chord that sags under an elevated deck. An end whose
  -- deck stands ELEV_M clear of its ground is elevated: the strip starts/ends there AT the deck, with no ground cap and
  -- no ramp down to a ground far below it (a viaduct, not ends-on-ground). Without sp.dz it is the old chord, unchanged.
  local dza, dzb = deckZAt(sp, 0), deckZAt(sp, sp.len)
  local elevA = dza ~= nil and (dza - ga) > M.ELEV_M
  local elevB = dzb ~= nil and (dzb - gb) > M.ELEV_M
  if dza then za = dza end
  if dzb then zb = dzb end
  if abs(zb - za) > M.MAX_GRADE * sp.len and not (elevA or elevB) then return nil, 'its ends too far apart in height' end
  local pts = {}
  width = width or M.widthOf(sp)
  local function add(x, y, z) pts[#pts + 1] = x; pts[#pts + 1] = y; pts[#pts + 1] = z end
  -- The edge the strip meets its ramp at: the deck height where published (dza/dzb), so the span's end sits at the deck
  -- and the ramp carries the car between the deck and the ground with no step at the seam. Without heights it is the
  -- ground, exactly as before. (An elevated end skips the cap and ramp entirely -- it meets no ground near it.)
  local edgeA = (dza and (M.edgeHeight(sp, true, dza, ga) - M.LIP_M)) or (ga - M.LIP_M)
  local edgeB = (dzb and (M.edgeHeight(sp, false, dzb, gb) - M.LIP_M)) or (gb - M.LIP_M)
  -- (an elevated end whose ground a ramp does reach gets one too: else the car drops off it)
  local function reach(elev, first, edge)
    local r, met = M.rampOut(sp, first, edge, groundAt, outside, width, room)
    if elev and not met then return nil end
    return r
  end
  local nr = reach(elevA, true, edgeA)
  if nr then
    -- (the near end carries on first, from the ground further out inward to the edge: rampOut runs outward, so reversed)
    for k = floor(#nr / 3), 1, -1 do add(nr[3 * k - 2], nr[3 * k - 1], nr[3 * k]) end
    add(ax, ay, edgeA)
  end
  for k = 1, n do add(p[2 * k - 1], p[2 * k], deckZAt(sp, sp.cum[k]) or (za + (zb - za) * sp.cum[k] / sp.len)) end
  local fr = reach(elevB, false, edgeB)
  if fr then
    add(bx, by, edgeB)
    -- (the far end carries on, following the ground down to it: bug 330)
    for k = 1, floor(#fr / 3) do add(fr[3 * k - 2], fr[3 * k - 1], fr[3 * k]) end
  end
  return pts, za, zb
end

-- Pure: the deepest the ground lies under the line from za to zb along span sp (m; an unknown ground: deep).
function M.dip(sp, za, zb, groundAt, pointAt)
  local worst = 0
  local m = max(1, ceil(sp.len / M.STEP_M))
  for j = 0, m do
    local u = sp.len * j / m
    local x, y = pointAt(sp, u)
    local g = groundAt(x, y)
    if not g then return math.huge end
    worst = max(worst, za + (zb - za) * u / sp.len - g)
  end
  return worst
end

-- Pure: line pts as boxes { x, y, z (the start of its top's middle line), len, width, q (the engine's quaternion) }, each
-- a little longer than its stretch where the line turns, so that the outer edge has no notch.
function M.pieces(pts, width)
  width = width or M.WIDTH_M
  local out, n = {}, floor(#pts / 3)
  local dir = {}
  for k = 1, n - 1 do
    local dx, dy, dz = pts[3 * k + 1] - pts[3 * k - 2], pts[3 * k + 2] - pts[3 * k - 1], pts[3 * k + 3] - pts[3 * k]
    local h = sqrt(dx * dx + dy * dy)
    dir[k] = { dx, dy, dz, h, sqrt(h * h + dz * dz) }
  end
  local function turn(a, b)         -- (m of overlap at the corner from piece a to b)
    if not a or not b or a[4] < 0.05 or b[4] < 0.05 then return 0 end
    local c = (a[1] * b[1] + a[2] * b[2]) / (a[4] * b[4])
    local half = math.acos(max(-1, min(1, c))) / 2
    return min(width / 2 * math.tan(min(half, 0.6)), 3)
  end
  for k = 1, n - 1 do
    local d = dir[k]
    if d[4] >= 0.05 then
      local ux, uy, uz, h = d[1] / d[5], d[2] / d[5], d[3] / d[5], d[4] / d[5]
      local lx, ly = -uy / h, ux / h                                  -- (its left, level)
      local before, after = turn(dir[k - 1], d), turn(d, dir[k + 1])
      -- columns: along, left, up = along x left
      local r = { ux, lx, -uz * ly, uy, ly, uz * lx, uz, 0, ux * ly - uy * lx }
      local qx, qy, qz, qw = geodesy.transformOf(r, { 0, 0, 0 }):beamngQuat()
      out[#out + 1] = { x = pts[3 * k - 2] - ux * before, y = pts[3 * k - 1] - uy * before, z = pts[3 * k] - uz * before,
        len = d[5] + before + after, width = width, q = { qx, qy, qz, qw } }
    end
  end
  return out
end

-- Pure: 'missing' while no road tile along span sp is there, 'ready' when all are, else 'part'. grid: roads.deckGrid.
function M.tiles(sp, grid, cellsAlong)
  local missing, ready = false, false
  for k = 1, sp.n - 1 do
    local f0x, f0y = grid.xy(sp.pts[2 * k - 1], sp.pts[2 * k])
    local f1x, f1y = grid.xy(sp.pts[2 * k + 1], sp.pts[2 * k + 2])
    cellsAlong(f0x, f0y, f1x, f1y, function(ix, iy)
      if grid.at(ix, iy) == 'missing' then missing = true else ready = true end
      return missing and ready
    end)
  end
  return missing and (ready and 'part' or 'missing') or 'ready'
end

-- Pure: the height of a strip's top (its middle line pts, width wide) under (x, y), nil beside it.
function M.topAt(pts, width, x, y)
  local best
  for k = 2, #pts / 3 do
    local ax, ay, bx, by = pts[3 * k - 5], pts[3 * k - 4], pts[3 * k - 2], pts[3 * k - 1]
    local dx, dy = bx - ax, by - ay
    local l2 = dx * dx + dy * dy
    if l2 > 1e-6 then
      local t = ((x - ax) * dx + (y - ay) * dy) / l2
      if t >= 0 and t <= 1 and abs((x - ax) * dy - (y - ay) * dx) <= width / 2 * sqrt(l2) then
        best = max(best or -math.huge, pts[3 * k - 3] + (pts[3 * k] - pts[3 * k - 3]) * t)
      end
    end
  end
  return best
end

-- Pure: line pts of a strip width wide, kept just under another strip (its line over, overWidth wide) wherever they
-- share the ground: two bridges that part were given a strip each, and the second's front stood in the first's lanes
-- (57 mph, 1000 damage: Atlanta, 33.75195,-84.37961, 2027-01-01). Decks more than APART_M apart in height: as they are.
function M.under(pts, width, over, overWidth)
  local out, n, hit = {}, #pts / 3, false
  for k = 1, n do
    local x, y, z = pts[3 * k - 2], pts[3 * k - 1], pts[3 * k]
    local j = k < n and k or k - 1
    local dx, dy = pts[3 * j + 1] - pts[3 * j - 2], pts[3 * j + 2] - pts[3 * j - 1]
    local l = max(1e-6, sqrt(dx * dx + dy * dy))
    local nx, ny, nz = pts[3 * k + 1], pts[3 * k + 2], pts[3 * k + 3]
    local m = k < n and max(1, ceil(l / M.STEP_M)) or 1
    for i = 0, m - 1 do
      local f = i / m
      local qx, qy, qz = x, y, z
      if i > 0 then qx, qy, qz = x + (nx - x) * f, y + (ny - y) * f, z + (nz - z) * f end
      local low
      local c = ceil(width / 2 / M.SIDE_M)
      for s = -c, c do
        local o = width / 2 * s / c
        local t = M.topAt(over, overWidth, qx - dy / l * o, qy + dx / l * o)
        if t and abs(t - qz) < M.APART_M then low = min(low or t, t) end
      end
      if low and qz > low - M.LIP_M then qz, hit = low - M.LIP_M, true end
      out[#out + 1] = qx; out[#out + 1] = qy; out[#out + 1] = qz
    end
  end
  return hit and out or pts
end

-- How well strip s's bridge goes the planned route's way (its cosine at the near end; no route: 0).
local function rank(s, h)
  local p = s.sp.pts
  local rx, ry
  if h.routeDir then rx, ry = h.routeDir(p[1], p[2]) end
  if not rx then return 0 end
  local dx, dy = p[3] - p[1], p[4] - p[2]
  return abs(rx * dx + ry * dy) / max(1e-6, sqrt(dx * dx + dy * dy))
end

-- M.line for strip s, under those it must not stand in: the route's on top, else the one laid first.
local function lineOf(s, h, room, width)
  local pts, za, zb = M.line(s.sp, h.groundAt, h.outside, room, width)
  if not pts then return pts, za, zb end
  local mine, later = rank(s, h), false
  for _, o in ipairs(M.list) do
    if o == s then later = true
    else
      local its = rank(o, h)
      if its > mine + M.RANK or its >= mine - M.RANK and not later then pts = M.under(pts, width, o.pts, o.width) end
    end
  end
  return pts, za, zb
end

local function find(id)
  for i, s in ipairs(M.list) do if s.id == id then return s, i end end
end

-- (only: the line of the pieces to make now, the rest of pts there already)
local function lay(s, pts, only)
  local objs = {}
  local ok, err = pcall(function()
    for _, p in ipairs(M.pieces(only or pts, s.width)) do objs[#objs + 1] = M.engine.make(p) end
  end)
  if not ok or #objs == 0 then
    for _, id in ipairs(objs) do pcall(M.engine.drop, id) end
    return false, err
  end
  s.objs, s.pts = objs, pts
  local x0, y0, x1, y1 = math.huge, math.huge, -math.huge, -math.huge
  s.at = {}
  for k = 1, #pts / 3 do
    local x, y, z = pts[3 * k - 2], pts[3 * k - 1], pts[3 * k]
    x0, y0, x1, y1 = min(x0, x), min(y0, y), max(x1, x), max(y1, y)
    if k > 1 then
      local px, py, pz = pts[3 * k - 5], pts[3 * k - 4], pts[3 * k - 3]
      local m = max(1, ceil(sqrt((x - px) ^ 2 + (y - py) ^ 2) / M.HOLD_STEP_M))
      for j = 1, m do
        s.at[#s.at + 1] = { x = px + (x - px) * j / m, y = py + (y - py) * j / m, z = pz + (z - pz) * j / m }
      end
    end
  end
  local half = s.width / 2
  s.box = { x0 - half, y0 - half, x1 + half, y1 + half }
  s.reloads = M.engine.reloads()
  if M.engine.trace then
    local o = {}
    for k = 1, #pts / 3 do o[k] = string.format('%.1f,%.1f,%.2f', pts[3 * k - 2], pts[3 * k - 1], pts[3 * k]) end
    M.engine.trace(string.format('deck strip laid, %.0f m wide: %s', s.width, table.concat(o, ' ')))
  end
  M.engine.rebuild({ s.box[1], s.box[2], 0, s.box[3], s.box[4], 0 })
  return true
end

local function remove(i, why)
  local s = table.remove(M.list, i)
  for _, id in ipairs(s.objs) do pcall(M.engine.drop, id) end
  M.engine.gone({ s.box[1], s.box[2], 0, s.box[3], s.box[4], 0 })
  local t = M.engine.now()
  M.engine.log(string.format('deck strip: %.0f m long, %.0f m wide, %d pieces, ground up to %.1f m under it, road tile %s missing; made '
    .. '%.0f m before the car at %.0f m/s, %s, %s, laid anew %d times, carried on %d times, gone after %.1f s (%s)', s.len, s.width, #s.objs, s.dip,
    tostring(s.key), s.ahead, s.speed,
    s.solidS and (string.format('solid after %.2f s, %.0f m ahead of the car (collision rebuild %.0f ms)', s.solidS,
      s.solidD or -1, s.solidMs) .. (s.resolidS and string.format(', solid again after %.2f s', s.resolidS) or '')) or 'never solid',
    s.driven and string.format('driven on at %.0f m/s%s', s.driven, s.drivenLate and ' BEFORE it was solid' or '')
      or 'not driven on', s.again, s.tails or 0, t - s.t0, why))
end

-- All of them gone (another frame, the guard off).
function M.clear(why)
  for i = #M.list, 1, -1 do remove(i, why or 'another frame') end
end

-- Is the strip over span id solid (the guard need not brake)?
function M.solid(id)
  local s = find(id)
  return s ~= nil and M.engine.reloads() > s.reloads
end

-- (why a late bridge got no strip: said once a reason and bridge)
local function refused(sp, ahead, v, why)
  sp.stripNo = sp.stripNo or {}
  if not sp.stripNo[why] then
    sp.stripNo[why] = true
    M.engine.log(string.format('deck strip: none over a bridge %.0f m long, %.0f m ahead at %.0f m/s: %s', sp.len, ahead, v, why))
  end
  return false
end

-- The guard's look: the car's path drives onto span sp ahead m from here at v m/s. Lays the strip if one is wanted there.
-- h = { groundAt, grid, outside, pointAt, cellsAlong, key }; off: how far beside the span's line the path runs (m, nil:
-- not known); dir: 1 driven onto from its first point, -1 from its last. Returns whether a solid one lies there.
function M.want(sp, ahead, v, h, off, dir)
  if not M.ON then return false end
  local there = find(sp.id)
  if there then
    there.sp = sp               -- (a later list's: its deck may be known by now, M.step)
    there.off = max(there.off or 0, off or 0)
    return M.solid(sp.id)
  end
  if sp.stripFailed then return false end
  local tiles = M.tiles(sp, h.grid, h.cellsAlong)
  if tiles == 'ready' then return false end
  if ahead < (v < M.SLOW_MS and M.SLOW_AHEAD_M or M.AHEAD_M) then return refused(sp, ahead, v, 'too near') end
  if #M.list >= M.MAX then return refused(sp, ahead, v, 'enough strips already') end
  if tiles ~= 'missing' then return refused(sp, ahead, v, 'part of its road is there') end
  -- (the path guessed 230 m ahead met a small bridge 20 m beside the motorway's bend: its strip's ramp stood across the
  -- lanes, 37 mph to 4 mph: Atlanta, 33.74617,-84.38837, 2027-01-01)
  if dir and h.offRoute then
    local u0, u1 = dir > 0 and 0 or sp.len, dir > 0 and min(sp.len, 10) or max(0, sp.len - 10)
    local ax, ay = h.pointAt(sp, u0)
    local bx, by = h.pointAt(sp, u1)
    local l = max(1e-6, sqrt((bx - ax) ^ 2 + (by - ay) ^ 2))
    if h.offRoute(ax, ay, (bx - ax) / l, (by - ay) / l) then return refused(sp, ahead, v, 'the route passes it by') end
  end
  local pts, za, zb = lineOf({ sp = sp }, h, ahead - M.OUT_M[1] - M.SLOW_AHEAD_M, M.widthOf(sp, off))
  if not pts then return refused(sp, ahead, v, za) end
  local dip = M.dip(sp, za, zb, h.groundAt, h.pointAt)
  if dip < M.DIP_M then return false end
  local fx, fy = h.grid.xy(sp.pts[1], sp.pts[2])
  local _, key = h.grid.at(floor(fx), floor(fy))
  local s = { id = sp.id, sp = sp, len = sp.len, dip = dip == math.huge and 99 or dip, width = M.widthOf(sp, off), off = off, key = key, ahead = ahead,
    speed = v, again = 0, t0 = M.engine.now(), next = -math.huge }
  local ok, err = lay(s, pts)
  if not ok then
    sp.stripFailed = true
    M.stats.failed = M.stats.failed + 1
    M.engine.log('deck strip: could not be made: ' .. tostring(err))
    return false
  end
  M.list[#M.list + 1] = s
  M.stats.made = M.stats.made + 1
  return false
end

-- Pure: does line a lie elsewhere than b (MOVED_M in height, or another number of points: a ramp's ground changed)?
function M.moved(a, b)
  if #a ~= #b then return true end
  for k = 3, #a, 3 do if abs(a[k] - b[k]) > M.MOVED_M then return true end end
  return false
end

-- m from (x, y) to the strip's middle line (its points HOLD_STEP_M apart), and the height there.
local function off(s, x, y)
  local best, z = math.huge, nil
  for _, p in ipairs(s.at) do
    local d = (p.x - x) ^ 2 + (p.y - y) ^ 2
    if d < best then best, z = d, p.z end
  end
  return sqrt(best), z
end

-- The car on strip s, or about to be: it is not laid anew, but an end that new ground has left in the air is carried on
-- down to it (the graded block came under a car waiting on the strip, 3 m lower past its end: 36 mph, 7000 damage,
-- Atlanta, 33.75809,-84.37846, 2027-01-01). Returns whether one was.
function M.tails(s, x, y, v, h)
  local any = false
  for _, first in ipairs({ true, false }) do
    local p, n = s.pts, #s.pts / 3
    local i, j = first and 1 or n, first and 2 or n - 1
    local ex, ey, ez = p[3 * i - 2], p[3 * i - 1], p[3 * i]
    local dx, dy = ex - p[3 * j - 2], ey - p[3 * j - 1]
    local l = sqrt(dx * dx + dy * dy)
    local g = h.groundAt(ex, ey)
    if g and l > 1e-6 and ez - g > M.TAIL_M and sqrt((x - ex) ^ 2 + (y - ey) ^ 2) > max(M.TAIL_NEAR_M, v * M.TAIL_S) then
      local r = M.rampOut(s.sp, first, ez, h.groundAt, function(_, _, m)
        return ex + dx / l * (m - M.OUT_M[1]), ey + dy / l * (m - M.OUT_M[1])
      end, s.width)
      if #r > 0 then
        local more, all = { ex, ey, ez }, {}
        for k = 1, #r do more[#more + 1] = r[k] end
        if first then for k = #more / 3, 2, -1 do for q = 2, 0, -1 do all[#all + 1] = more[3 * k - q] end end end
        for k = 1, #p do all[#all + 1] = p[k] end
        if not first then for k = 4, #more do all[#all + 1] = more[k] end end
        local old = s.objs
        if lay(s, all, more) then
          for _, id in ipairs(s.objs) do old[#old + 1] = id end
          s.objs, any = old, true
          s.tails = (s.tails or 0) + 1
        end
      end
    end
  end
  return any
end

-- Every frame. pl: the car (x y z vx vy) or nil; h as M.want's.
function M.step(pl, h)
  if #M.list == 0 then return end
  local t = M.engine.now()
  for i = #M.list, 1, -1 do
    local s = M.list[i]
    local x, y = pl and pl.x or 0, pl and pl.y or 0
    local d, z = off(s, x, y)
    -- when it became solid, how far the car still was (the log: solidity relative to the car's distance). solidD < ~0
    -- would mean the car reached it before it was solid -- it should have been braked for, so that is a bug.
    if M.engine.reloads() > s.reloads then
      if not s.solidS then
        s.solidS, s.solidMs, s.solidD = t - s.t0, M.engine.reloadMs(), pl and d or nil
      elseif s.relaidAt and not s.resolidS then
        s.resolidS = t - s.relaidAt       -- a re-lay's own solid time, from the re-lay (not the artefact t - t0)
      end
    end
    if pl and d <= s.width / 2 + M.HOLD_STEP_M and abs(pl.z - z) < 3 and not s.driven then
      s.driven = sqrt((pl.vx or 0) ^ 2 + (pl.vy or 0) ^ 2)
      s.drivenLate = s.solidS == nil      -- driven onto before it was solid: the guard failed to hold it (a bug if ever seen)
      M.stats.driven = M.stats.driven + 1
    end
    if t >= s.next or t < s.next - 2 * M.CHECK_S then
      s.next = t + M.CHECK_S
      local on = pl ~= nil and d <= s.width / 2 + M.NEAR_M
      -- (about to be on it: driving nearer, less than KEEP_S away)
      local v = pl and sqrt((pl.vx or 0) ^ 2 + (pl.vy or 0) ^ 2) or 0
      local soon = pl ~= nil and s.last ~= nil and d < s.last and d <= v * M.KEEP_S + s.width
      s.last = d
      if not pl or d > M.FAR_M then remove(i, 'the car far from it')
      elseif not on and not soon then
        if M.tiles(s.sp, h.grid, h.cellsAlong) == 'ready' then remove(i, 'its road tile is there')
        else
          local width = M.widthOf(s.sp, s.off)
          local pts = lineOf(s, h, nil, width)
          if pts and (M.moved(pts, s.pts) or abs(width - s.width) > M.MOVED_M) then
            local old = s.objs
            s.width = width
            if lay(s, pts) then
              for _, id in ipairs(old) do pcall(M.engine.drop, id) end
              -- keep the first solid time; time this re-lay's own solid from the re-lay, not from the first laying
              s.again, s.relaidAt, s.resolidS = s.again + 1, t, nil
            end
          end
        end
      elseif M.tails(s, x, y, v, h) then
        s.relaidAt, s.resolidS = t, nil
      end
    end
  end
end

-- roads.lua: must a tile's deck piece with box b (x0 y0 z0 x1 y1 z1, in its tile's frame; to(p) takes a world point there)
-- wait, a strip lying in it?
function M.deckHeld(b, to)
  for _, s in ipairs(M.list) do
    for _, p in ipairs(s.at) do
      local q = to(p)
      if q.x >= b[1] and q.x <= b[4] and q.y >= b[2] and q.y <= b[5] then return true end
    end
  end
  return false
end

return M
