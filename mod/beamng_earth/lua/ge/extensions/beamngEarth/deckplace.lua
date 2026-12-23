-- A teleport onto a bridge (2026-12-21, the Chesapeake Bay Bridge at 37.05884, -76.04570): the server's height for the
-- spot is the ground's, there the sea's (groundZ 0), and the bridge's road tile comes seconds later: the car was set on
-- the water under the deck and stayed there. Now, once the road tiles round the spot are in and solid and the road graph
-- is there (its nodes on a bridge carry the deck's height), the car goes up onto the deck over the spot, in its lane.
--   the highest road over the spot is the one taken: the one the map shows there
--   a spot that may be meant for the road under the bridge (where the car was left, a tool's or a player's position:
--   sure = false) stays down when a road runs there too
-- Not when the player has driven off meanwhile (MOVED_M: more than a car drifts in the water), nor in another car.
-- Still no solid deck after WAIT_S though the graph has one: the player is told so.
--
-- Pure but for the calls passed in (tests: mod/tests/test_deckplace.lua); core.lua calls request / update.
local M = {}

M.WAIT_S = 180          -- s at most for the tiles (a first visit's bridge tile took 18 s to build, behind others)
M.EVERY_S = 0.25
M.MOVED_M = 15
M.OVER_M = 3.0          -- m a road must be over where the car was set to be a deck over it
M.BESIDE_M = 3.0        -- m beside the road still on it (carplace.VERGE_M: a click on a bridge's edge)
M.BESIDE_WATER_M = 20   -- ... over water: nobody asks for the sea a few metres beside a bridge (the spot of 2026-12-21 is
                        -- 3 m off the bridge's middle, the one read off the map 8 m)
M.PROBE_M = 3.0         -- m over and under the graph's height the deck's surface is looked for
M.TILES_M = 40

-- Pure: the roads of segs (gps.edgeSegments) whose surface covers (x, y): the highest one more than OVER_M over z (as
-- gps.nearestEdge3's point, with d), or nil; and whether one runs at z's own level. radiusAt(p) -> its half width;
-- beside: m beside the road that still count.
function M.over(segs, x, y, z, radiusAt, beside)
  local best, level = nil, false
  for _, s in ipairs(segs) do
    local dx, dy = s[3] - s[1], s[4] - s[2]
    local L2 = dx * dx + dy * dy
    if L2 > 1e-6 and s.za and s.zb then
      local t = math.max(0, math.min(1, ((x - s[1]) * dx + (y - s[2]) * dy) / L2))
      local px, py, pz = s[1] + t * dx, s[2] + t * dy, s.za + t * (s.zb - s.za)
      local d = math.sqrt((px - x) ^ 2 + (py - y) ^ 2)
      if d < 60 then
        local p = { x = px, y = py, z = pz, dx = dx, dy = dy, segment = s, t = t, d = d }
        if (s[6] or 0) < 0 then p.dx, p.dy = -dx, -dy end
        if d <= radiusAt(p) + (beside or M.BESIDE_M) then
          if pz <= z + M.OVER_M then level = level or pz > z - M.OVER_M
          elseif not best or pz > best.z + 0.5 or (pz > best.z - 0.5 and d < best.d) then best = p end
        end
      end
    end
  end
  return best, level
end

local req, last, clock = nil, -1, 0

-- The player's car id was set down at (x, y, z) by a teleport; sure: see the top.
function M.request(id, x, y, z, sure, anchorId)
  req = id and { id = id, x = x, y = y, z = z, sure = sure == true, t = clock, anchorId = anchorId } or nil
end
function M.cancel() req = nil end
function M.pending() return req end
function M.tick(dt) clock = clock + (dt or 0) end

-- Each frame while a request waits. c: { anchorId, id, x, y (the car), ready(x, y) (the tiles and the graph are in),
-- graph() (the graph alone is) }; env(): { segs, radiusAt, water(x, y, z) (is z the sea's
-- surface or its floor there?), ray(x, y, z, len) -> m down to something solid or nil,
-- lane(x, y, z) -> { x, y, z, dx, dy } or nil }; place(spot). Returns the log's text once it is over, and 'failed' when
-- there is a deck the car could not be put on.
function M.update(dt, c, env, place)
  local r = req
  if not r then return nil end
  if c.id ~= r.id then req = nil; return 'another car' end
  if r.anchorId ~= c.anchorId then req = nil; return 'the world moved on' end
  if (c.x - r.x) ^ 2 + (c.y - r.y) ^ 2 > M.MOVED_M ^ 2 then req = nil; return 'driven off' end
  if clock - last < M.EVERY_S then return nil end
  last = clock
  local late = clock - r.t > M.WAIT_S
  local ready = c.ready(r.x, r.y)
  if not ready and not late then return nil end
  if not ready and not c.graph() then req = nil; return 'the roads did not come' end
  local o = env()
  local p, level = M.over(o.segs, r.x, r.y, r.z, o.radiusAt, r.sure and o.water(r.x, r.y, r.z) and M.BESIDE_WATER_M or nil)
  if not p then req = nil; return 'no bridge over the spot' end
  if level and not r.sure then req = nil; return 'a road under the bridge too: left on it' end
  local d = o.ray(p.x, p.y, p.z + M.PROBE_M, 2 * M.PROBE_M)
  if not d or d >= 2 * M.PROBE_M then
    if late then req = nil; return 'the deck did not get solid', 'failed' end
    return nil
  end
  req = nil
  local z = p.z + M.PROBE_M - d
  local spot = (r.sure and o.lane(r.x, r.y, z)) or nil
  if not spot then
    -- (its own spot when the deck is under it, else the road's middle there)
    local e = o.ray(r.x, r.y, z + M.PROBE_M, 2 * M.PROBE_M)
    if e and e < 2 * M.PROBE_M then spot = { x = r.x, y = r.y, z = z + M.PROBE_M - e }
    else spot = { x = p.x, y = p.y, z = z } end
  end
  place(spot)
  return string.format('up onto the bridge over it, %.1f m', z - r.z)
end

return M
