-- Where the player's car stands after a teleport or once it is picked from the vehicle menu (the user, 2026-12-22, at
-- 37.144800, -79.667800 in BeamMP: the car half on the road's edge against a guardrail, its wheels spinning).
--
-- Nothing looked at the spot: a teleport sets the car on its exact coordinates (core.lua placePlayer), and a car picked
-- where there is none (BeamMP starts players without one) is spawned by the game under the free camera, facing its way
-- (ge_utils.lua sanitizeVehicleSpawnOptions; spawn.lua only moves it off what its box cuts, by the metre); picked beside
-- another car, 5 m to its left. Now, once the road tiles round it are in and solid and the AI road graph is there, the
-- spot is judged once, and the car set in the nearest lane, along it, when it is not one to drive off from:
--   blocked      something solid through its box, or no even ground under it: always (a road within FAR_M)
--   on the edge  partly on the road, or within VERGE_M beside it: only a car just put there (fresh: a teleport, picked
--                under the camera; not "where you left off", nor one picked beside another car)
--   on the road  only fresh and across it or against the traffic
--   else         free in open ground: left where it is, the player's own choice
-- Never a car the player has moved meanwhile (MOVED_M), nor one of traffic or another player.
--
-- Pure decisions with the ray and the graph passed in (tests: mod/tests/test_carplace.lua); core.lua calls request /
-- spawned / update.
local M = {}

M.WAIT_S = 900          -- s at most for the tiles and the graph; then the car stays where it is (90 s until
                        -- 2026-12-27: a first visit to Washington took 8 minutes, its houses came round the car after)
M.FRESH_S = 90          -- s after which only a car something solid stands in is moved, none for the road's sake
M.EVERY_S = 0.25
M.SETTLE_S = 0.5        -- s the car stands before it is judged (just set down, it drops onto its springs)
M.MOVED_M = 3.0         -- m from where it was put: the player drives it
M.TILES_M = 40          -- m: the road tiles this near must be in
M.VERGE_M = 3.0
M.FAR_M = 40
M.LEVEL_M = 4.0         -- m between the car and a road's height: more is another road (over a bridge, under it)
M.MARGIN_M = 0.3        -- m kept free round the car's box
M.PROBE_UP_M = 0.55     -- m over the ground the rays go out (a guardrail's beam; over a kerb)
M.UNEVEN_M = 0.15       -- m a corner's ground may lie off the plane of the others (a kerb is less, a slab's edge more)
M.STEEP = 0.45          -- rise over run under the car
M.STEPS_M = { 0, 6, -6, 12, -12, 18, -18, 26, -26, 34, -34 }   -- along the road: a free place looked for
M.ALONG = 0.9           -- cos of the angle to the lane: still along it
M.GROUP_M = 200         -- m from where the others went: still one of them (o.group)
M.TAKEN_M = 6           -- another player's car this near a place on the road: taken (o.group)

-- The ground under (x, y) looked for from `from` down, REACH m; nil: none.
local REACH = 9
local function groundAt(ray, x, y, from)
  local d = ray(x, y, from, 0, 0, -1, REACH)
  return d and d < REACH and from - d or nil
end

-- Pure: can a car of half width hw and half length hl stand at (x, y) facing (dx, dy) (a unit vector)? ray(x, y, z, dx,
-- dy, dz, len) -> the distance to something solid, or nil; from: the height the ground is looked for from. Returns
-- true and the ground's height, or false and why ('ground', 'uneven', 'solid').
function M.free(ray, x, y, from, dx, dy, hw, hl)
  local z0 = groundAt(ray, x, y, from)
  if not z0 then return false, 'ground' end
  local rx, ry = dy, -dx                     -- (to its right)
  local pts, sf, ss, sz = {}, 0, 0, 0
  for _, f in ipairs({ -1, 0, 1 }) do
    for _, s in ipairs({ -1, 0, 1 }) do
      local px, py = x + f * hl * dx + s * hw * rx, y + f * hl * dy + s * hw * ry
      local z = groundAt(ray, px, py, from)
      if not z then return false, 'ground' end
      pts[#pts + 1] = { f = f, s = s, z = z, px = px, py = py }
      sf, ss, sz = sf + f * z, ss + s * z, sz + z
    end
  end
  -- the plane nearest the nine (least squares: f and s are -1, 0, 1 thrice each)
  local mean, kf, ks = sz / 9, sf / 6, ss / 6
  if math.sqrt((kf / hl) ^ 2 + (ks / hw) ^ 2) > M.STEEP then return false, 'uneven' end
  for _, p in ipairs(pts) do
    if math.abs(p.z - (mean + kf * p.f + ks * p.s)) > M.UNEVEN_M then return false, 'uneven' end
  end
  -- outward from the middle to each corner and side, and round the box
  local function hit(ax, ay, az, bx, by, bz, extra)
    local ux, uy, uz = bx - ax, by - ay, bz - az
    local L = math.sqrt(ux * ux + uy * uy + uz * uz)
    if L < 1e-6 then return false end
    local d = ray(ax, ay, az, ux / L, uy / L, uz / L, L + extra)
    return d ~= nil and d < L + extra
  end
  local up = M.PROBE_UP_M
  for _, p in ipairs(pts) do
    if hit(x, y, mean + up, p.px, p.py, p.z + up, M.MARGIN_M) then return false, 'solid' end
  end
  local ring = { pts[1], pts[3], pts[9], pts[7], pts[1] }
  for i = 1, 4 do
    local a, b = ring[i], ring[i + 1]
    if hit(a.px, a.py, a.z + up, b.px, b.py, b.z + up, 0) or hit(b.px, b.py, b.z + up, a.px, a.py, a.z + up, 0) then
      return false, 'solid'
    end
  end
  return true, z0
end

-- Pure: the nearest spot to (x, y) a car of half size hw, hl facing (dx, dy) can stand on (M.free), searched outward
-- nearest first; nil if none within STAND_M. For a teleport onto ground too steep to hold with no road to move to
-- (bug 308, S4-17: /goto Mount Everest set the car on the steep, snowy summit and it slid off at 83 km/h though it was
-- in neutral with the parking brake on, and wrecked 1 km away; at Mount Thor and in Dubai the car stood still).
M.STAND_M = 24          -- m a too-steep teleport spot looks out for level ground
M.STAND_STEP_M = 4      -- m between the rings it looks on
function M.levelSpot(ray, x, y, from, dx, dy, hw, hl)
  for r = M.STAND_STEP_M, M.STAND_M, M.STAND_STEP_M do
    local n = math.max(8, math.floor(2 * math.pi * r / M.STAND_STEP_M))
    for i = 0, n - 1 do
      local a = 2 * math.pi * i / n
      local px, py = x + r * math.cos(a), y + r * math.sin(a)
      local ok, g = M.free(ray, px, py, from, dx, dy, hw, hl)
      if ok then return px, py, g end
    end
  end
  return nil
end

-- Pure: how (x, y) facing (dx, dy) lies to a road's nearest point p (gps.nearestEdge3) d m off with half width
-- radius: 'on', 'edge' or 'off', and the m between the car and the road's edge ('off').
function M.relation(p, d, radius, dx, dy, hw, hl)
  local L = math.sqrt(p.dx * p.dx + p.dy * p.dy)
  local c = L > 0 and math.abs(p.dx * dx + p.dy * dy) / L or 1
  local reach = hw * c + hl * math.sqrt(math.max(0, 1 - c * c))      -- (the box across the road)
  if d + reach <= radius + 0.2 then return 'on', 0 end
  if d - reach < radius then return 'edge', 0 end
  return 'off', d - reach - radius
end

-- The road's half width at p (the edge's own, as gps.recoveryOffset).
function M.radiusAt(gps, nodes, p)
  local s = p.segment
  local e = gps.edge(nodes, s.a, s.b)
  local ra, rb = e and e.inRadius, e and e.outRadius
  if e and e.inNode == s.b then ra, rb = rb, ra end
  return (ra or nodes[s.a].radius or 0) * (1 - p.t) + (rb or nodes[s.b].radius or 0) * p.t
end

-- Pure: p's direction the way a car facing (dx, dy) would go along it: a one-way road's own, else the nearer of the two.
local function lane(p, dx, dy)
  if (p.segment[6] or 0) == 0 and p.dx * dx + p.dy * dy < 0 then p.dx, p.dy = -p.dx, -p.dy end
  return p
end

-- Pure: the places along the road looked at (m) for a car on spot k of n that came together: its own first, then
-- those n spots on, never another's (mptogether.step). own: counted from its own spot, not from the middle.
function M.groupSteps(k, n, own)
  local tg, out = require('beamngEarth/mptogether'), {}
  for i = 0, 3 do out[#out + 1] = (tg.step(k + i * n) - (own and tg.step(k) or 0)) * tg.SLOT_M end
  return out
end

-- Pure: what to do with a car at (x, y), its lowest point at z, facing (dx, dy). fresh: just put there (a teleport, a
-- car picked where there was none). o: { gps, nodes, ray, rightHandDrive, wetAt, group }, group: { x, y, k, n, taken(x, y) }
-- for players who came to (x, y) together, each on a spot k of their own (mptogether.lua): in the lane each has their
-- own place too, counted from the road beside (x, y). Returns nil (stay) or
-- { x, y, z (the ground), dx, dy, why }, and what the spot was, for the log.
function M.decide(x, y, z, dx, dy, hw, hl, fresh, o)
  local gps, nodes = o.gps, o.nodes
  local wet = o.wetAt or function() return false end
  local ok, why = M.free(o.ray, x, y, z + 1.5, dx, dy, hw, hl)
  if ok and wet(x, y, why) then ok, why = false, 'water' end
  local segs, R = {}, M.FAR_M + 60           -- (a city's graph has thousands: the few round the car, searched a dozen times)
  for _, s in ipairs(gps.edgeSegments(nodes)) do
    if math.max(s[1], s[3]) > x - R and math.min(s[1], s[3]) < x + R
      and math.max(s[2], s[4]) > y - R and math.min(s[2], s[4]) < y + R then segs[#segs + 1] = s end
  end
  local function level(p, dsq) return dsq <= M.FAR_M ^ 2 and math.abs(p.z - z) <= M.LEVEL_M + math.sqrt(dsq) * 0.15 end
  local d, _, p = gps.nearestEdge3(segs, x, y, z, nil, nil, level)
  if not p then
    -- bug 308: a fresh teleport onto ground too steep to hold with no road to move to is set on the nearest spot it
    -- can stand on, rather than left to slide off (Mount Everest's summit). Only for the too-steep case: a hole in the
    -- ground is placePlayer's safeSpot, and a car the player parked is left alone.
    if fresh and not ok and why == 'uneven' then
      local sx, sy, sg = M.levelSpot(o.ray, x, y, z + 1.5, dx, dy, hw, hl)
      if sx and not wet(sx, sy, sg) then
        return { x = sx, y = sy, z = sg, dx = dx, dy = dy, why = 'too steep' }, 'too steep, moved to level ground'
      end
    end
    return nil, ok and 'free, no road near' or why .. ', no road near'
  end
  lane(p, dx, dy)
  local group = o.group
  if group and (group.x - x) ^ 2 + (group.y - y) ^ 2 > M.GROUP_M ^ 2 then group = nil end   -- (gone on elsewhere since)
  local rel, gap = M.relation(p, d, M.radiusAt(gps, nodes, p), dx, dy, hw, hl)
  if ok then
    if not fresh then return nil, 'free' end
    if rel == 'off' and gap > M.VERGE_M then return nil, 'free, off the road' end
    if rel == 'on' then
      local L = math.sqrt(p.dx * p.dx + p.dy * p.dy)
      if not group and (L == 0 or (p.dx * dx + p.dy * dy) / L >= M.ALONG) then return nil, 'on the road' end
      why = group and 'on the road with others' or 'across the road'
    else why = rel == 'edge' and "on the road's edge" or 'beside the road' end
  end
  if group and fresh then
    -- (one point and one way along for all of them, whatever each faces)
    local _, _, b = gps.nearestEdge3(segs, group.x, group.y, z, nil, nil, level)
    if b then p = lane(b, 1e-3, 1) end
  end
  local L = math.sqrt(p.dx * p.dx + p.dy * p.dy)
  if L < 1e-6 then return nil, why end
  local ux, uy = p.dx / L, p.dy / L
  -- (a car in the line behind another, not fresh, has its own spot under it already)
  for _, s in ipairs(group and M.groupSteps(group.k, group.n, not fresh) or M.STEPS_M) do
    local qx, qy = p.x + s * ux, p.y + s * uy
    local _, _, q = gps.nearestEdge3(segs, qx, qy, p.z, nil, nil, function(pt, dsq)
      return dsq <= 36 and math.abs(pt.z - p.z) <= 1 + math.abs(s) * 0.15 end)
    if q then
      lane(q, ux, uy)
      local QL = math.sqrt(q.dx * q.dx + q.dy * q.dy)
      local off = QL > 1e-6 and gps.recoveryOffset(nodes, q, hw, o.rightHandDrive)
      if off then
        local fx, fy = q.dx / QL, q.dy / QL
        local cx, cy = q.x + fy * off, q.y - fx * off
        local okQ, g = M.free(o.ray, cx, cy, q.z + 3.5, fx, fy, hw, hl)
        if okQ and not wet(cx, cy, g) and not (group and group.taken and group.taken(cx, cy)) then return { x = cx, y = cy, z = g, dx = fx, dy = fy, why = why }, why end
      end
    end
  end
  return nil, why .. ', no free place on the road'
end

------------------------------------------------------------------------------------------
-- the car waiting to be judged

local req, last, clock, seen = nil, -1, 0, { id = nil, spawnedAt = {} }

-- Judge player car id once the world round it is in. fresh: see decide.
function M.request(id, fresh, anchorId)
  req = id and { id = id, fresh = fresh and true or false, t = clock, anchorId = anchorId } or nil
end
function M.cancel() req = nil end
function M.pending() return req end
function M.reset() req, seen = nil, { id = nil, spawnedAt = {} } end

-- onVehicleSpawned: vehicle id was made (also for a reset with other parts: only one new to the player counts, watch).
function M.spawned(id) if id then seen.spawnedAt[id] = clock end end

-- Each frame with the player's car (nil: none) and whether it is a car (no walker): one made in the last seconds that is
-- the player's now and was not before. Where there was none, the camera chose the spot (fresh).
function M.watch(id, mine, anchorId)
  if id ~= seen.id then
    local at = id and seen.spawnedAt[id]
    if at and clock - at < 5 and mine then M.request(id, seen.id == nil, anchorId)
    elseif not id and req then req = nil end
    seen.id = id
  end
  if next(seen.spawnedAt) then
    for k, t in pairs(seen.spawnedAt) do if clock - t >= 5 then seen.spawnedAt[k] = nil end end
  end
end

-- Each frame while the world may be judged. c: { anchorId, id, veh, ready() } with ready: the tiles and the graph are in.
-- env(): decide's o. place(spot): sets the car there. Returns what was done (the log's text) or nil.
function M.update(dt, c, env, place)
  if not req then return nil end
  if clock - req.t > M.WAIT_S or c.id ~= req.id then req = nil; return nil end
  if clock - last < M.EVERY_S then return nil end
  last = clock
  local box = c.veh:getSpawnWorldOOBB()
  local mid, half, dir = box:getCenter(), box:getHalfExtents(), c.veh:getDirectionVector()
  if req.anchorId ~= c.anchorId then req.anchorId, req.x = c.anchorId, nil end      -- (a rebase moved the frame)
  if not req.x then req.x, req.y, req.since = mid.x, mid.y, clock; return nil end
  if (mid.x - req.x) ^ 2 + (mid.y - req.y) ^ 2 > M.MOVED_M ^ 2 then req = nil; return nil end
  if clock - req.since < M.SETTLE_S or not c.ready(mid.x, mid.y) then return nil end
  local L = math.sqrt(dir.x * dir.x + dir.y * dir.y)
  if L < 1e-3 then req = nil; return nil end
  local fresh = req.fresh and clock - req.t <= M.FRESH_S
  req = nil
  local spot, what = M.decide(mid.x, mid.y, mid.z - math.abs(half.z), dir.x / L, dir.y / L, math.abs(half.x),
    math.abs(half.y), fresh, env())
  if not spot then return 'left where it is (' .. tostring(what) .. ')' end
  place(spot, half)
  return string.format('%s: set in the lane %.1f m away', tostring(what),
    math.sqrt((spot.x - mid.x) ^ 2 + (spot.y - mid.y) ^ 2))
end

function M.tick(dt) clock = clock + (dt or 0) end

return M
