-- GPS to a place picked on the world map (the user, 2026-10-14: "get the game's GPS system to work with this", then
-- "have the server plan out the whole route so it can work with much longer distances"). The destination is kept
-- as latitude / longitude (it outlives anchors and rebases). The server plans the whole road route (routing.py:
-- OSRM on OpenStreetMap); the map draws it, and the game's own route arrows (core_groundMarkers.setPath: arrows on
-- the road, the navigation app, the minimap's line) follow it on our AI road graph (navgraph.lua), which only
-- covers ~1 km around the player: the arrows go to the farthest point of the planned route ahead (up to LOOKAHEAD_M)
-- that the local graph reaches, set again as the player advances or the graph moves on. Leaving the route by more
-- than OFF_ROUTE_M plans it again from where the player is. Without a planned route (offline): steered toward the
-- destination through the graph node nearest it. Arrived (M.arrived: at the planned route's end, else within ARRIVE_M):
-- cleared.
-- Waypoints (M.setRoute, GitHub #935 / #886: a charging stop on the way, a route with several stops): the places the
-- route passes through before the destination, planned in one request (the server's routing.py, OSRM's intermediate
-- coordinates; at most MAX_VIA). Each is reached within ARRIVE_M of it, in order: a message, the API's
-- waypointReached event, and the re-routes from then on leave it out. The destination is not arrived at while a
-- waypoint is still ahead (a round trip ends where it starts).
-- The maps' stops (M.setQueue, tq266) are a queue of plain destinations instead: the route goes to the first stop
-- only, which is arrived at by the same rule as the destination (M.arrived); then, once, the next one is planned
-- (a message, waypointReached, autodrive stops there with the brakes). routeArrived only at the destination.
-- Messages and API events fire after the check (a listener may set or clear the GPS, and that stays).
local i18n = require('beamngEarth/i18n')
local M = {}

M.MAX_VIA = 10          -- (server routing.MAX_VIA)

M.CHECK_S = 1.0
M.ARRIVE_M = 40         -- this close (horizontally): arrived
M.FINAL_M = 60          -- a graph node this close to the destination: the arrows end at the destination itself
M.ON_GRAPH_M = 25       -- route points may project this far onto a nearby graph edge
M.LOOKAHEAD_M = 1500    -- how far along the route the arrows may reach
M.SAMPLE_M = 40         -- route points tried for the arrows' target at least this far apart
M.RETARGET_M = 150      -- the arrows' target is moved on in steps of this much route
M.VIA_M = 250           -- the arrows' path is pinned to the route by a waypoint this often (else the stock planner takes
                        -- its own shortest way to the target: Fells Point 2026-10-14, a loop round a block)
M.VIA_TURN_COS = math.cos(math.rad(30)) -- also pin both sides of sharper planned bends between distance-based pins
M.OFF_ROUTE_M = 120     -- farther from the route: planned again ...
M.REROUTE_S = 20        -- ... at most this often
-- Held with no route on the loaded roads, off the route and standing (#230, I-695 at the Peninsula Expressway exit,
-- 2026-12-28): the route came from OSRM on today's OpenStreetMap, which has the reopened I-695 that the world's map data
-- (Overture and its tags, highway=construction until 2026-12-05) leaves out. Its points projected onto the exit beside
-- it, the AI took the exit and stood at its end for good ("Autodrive waits: no loaded road under the car"): no road of
-- the route ever loads there. Held HELD_REROUTE_S, at least HELD_OFF_M off the route: planned again from the car (at
-- most every REROUTE_S), so the new route starts on the road the car is on.
M.HELD_REROUTE_S = 10
M.HELD_OFF_M = 8
-- Pure: plan the route again for a car held for heldFor s, off m off the route, sinceRequest s after the last request?
function M.heldReroute(heldFor, off, sinceRequest, pending)
  return not pending and (heldFor or 0) >= M.HELD_REROUTE_S and (off or 0) >= M.HELD_OFF_M
    and (sinceRequest or math.huge) > M.REROUTE_S
end
-- Driving back along the route (turned round on the same road: never OFF_ROUTE_M off it, GitHub #623): the route's
-- remaining distance grown by BACKTRACK_M over the least it was since the plan, moving faster than BACKTRACK_MPS:
-- planned again from where the car is, the way it now drives.
M.BACKTRACK_M = 200
M.BACKTRACK_MPS = 5
-- Arrived, on a planned route: its end within ROUTE_ARRIVE_M along it (GitHub #623: 40 m from the destination in a
-- straight line ended the guidance with 82 m and two turns of route still to go round a corner).
M.ROUTE_ARRIVE_M = 30
-- A route request that failed (offline for a moment, the routing service busy or timing out) is asked again after
-- ROUTE_RETRY_S, twice as long after each failure in a row up to ROUTE_RETRY_MAX_S: one failure left the GPS steering
-- in a straight line for the rest of the drive, "no road route: heading straight there" (GitHub #103, #38).
M.ROUTE_RETRY_S = 15
M.ROUTE_RETRY_MAX_S = 240
-- Past the local graph's edge the arrows go on along the planned route itself (the user, 2026-10-14, a Cannonball run:
-- "the in game arrows would keep ending and I'd have to wait a while before they continue": the graph only covers the
-- terrain block, which lags a fast car): the stock planner's path gets the route's next TAIL_M appended, a point every
-- TAIL_STEP_M on the ground below it.
M.TAIL_M = 2000
M.TAIL_STEP_M = 25
-- Autodrive (the user, 2026-10-14: "get the car to auto drive along a gps route"; also a repeatable drive for the
-- performance recordings): the player's car's own AI (vehicle ai.driveUsingPath) drives the graph part of the arrows'
-- path, in its lane, minding traffic, at the legal speed. Compatible updates extend the vehicle's current plan;
-- graph replacement and recovery need a fresh lane-aware start.
M.AUTO_STALL_S = 6
M.AUTO_CREEP_MS, M.AUTO_CREEP_S = 4, 12    -- slower than this for this long without a stop between: the path given again
                          -- (I-95, 2026-12-28: the car's AI had lost its path, the engine's idle rolled it on at 3 m/s for
                          -- 85 s, never slow enough for a stall; in a queue the same path again changes nothing)
M.SIGNAL_WAIT_MAX_S = 180   -- s a red-light stop excuses a standstill at most: a light whose phase never changes (or a
                            -- stale signals table) is then a stall like any other (Codex review of PRs #1280 / #1282)
M.AUTO_NOPROGRESS_S = 30  -- the route's remaining distance not down by AUTO_PROGRESS_M in this long: the path given again
M.AUTO_PROGRESS_M = 20    -- (a car circling at 4 mph to reach a waypoint it could not, never standing still: GitHub #180)
M.BESIDE_M, M.BESIDE_ROAD_M, M.BESIDE_S = 15, 6, 8     -- driving on another road at least this far beside the route, whose
                          -- own road is loaded within BESIDE_ROAD_M of its line, for this long: put on it (a service road
                          -- beside I-64, past the Hampton Roads tunnel's entrance and into the sea, 2026-12-27)
M.SWITCH_M = 1.5          -- m a road must lie nearer the route's line than another to be the route's, where both are near
M.BOX_M = 200
M.DOUBT_M = 4             -- ... and than one that is not loaded: the server simplifies the line by as much (routing.py)
M.FIT_SAMPLES = 5         -- route samples two roads under the car are compared over (SAMPLE_M apart)
M.UNSURE_END_M = 82       -- a route that ends this near is followed to its end at the graph's rim too
M.OTHER_LEVEL_M = 4       -- m of height between two of the route's samples' roads: another road over or under it
M.AUTO_RECOVER_M = 150    -- no progress after the path was given again either: the car put on its own carriageway this far
-- Ferries (Baltimore's Harbor Connector water taxi, 2026-12-20: an autodrive test ended in the harbour): the server
-- routes round them where it can (routing.plan); a route that has to take one lists it (route.ferries, m along the
-- server's route). The autodrive stops FERRY_STOP_M before its terminal (and does not start on it), the recovery never
-- sets the car on or past one, nor anywhere the sea stands more than WET_M over the ground (sea.surfaceAt).
M.FERRY_STOP_M = 60
M.WET_M = 0.5
-- A tunnel on the route that the road graph leaves out (navgraph.tunnelLines): the AI's path ends before its portal and
-- nothing ever leads on. Stopped there for TUNNEL_WAIT_S within TUNNEL_STOP_M of it, the player is told and has the car
-- (the Fort McHenry Tunnel, 2026-12-28: it waited for ever).
M.TUNNEL_STOP_M, M.TUNNEL_WAIT_S = 45, 5
                          -- ahead along the route (wedged against a curb at a junction at 3 mph, the same drive; 40 m put it
                          -- back before the same junction six times)
M.GRAPH_WAIT_S = 4      -- after this wait, hold and request the vehicle graph again (never submit a stale path)
M.AUTO_AGGRESSION = 0.3
-- Safety: the AI brakes to a stop while the world server is away (no new ground or roads: an autodrive left on through
-- server restarts drove off the loaded world and wrecked the car, 2026-10-14) and goes on when it is back; a car
-- damaged this much ends the autodrive.
M.AUTO_DAMAGE = 20000
-- Autodrive belongs to the one car it was started on (autoId; the player's own, simhold.own: never another player's the
-- camera is on in BeamMP). It ends, the controls the player's again, when they take over (the vehicle's autodrive.lua
-- sees it), pick another AI mode in the game's AI app, change, leave or delete the car, teleport (M.onTeleport, or the
-- car found farther than JUMP_M, and what its speed explains, from where the last check saw it) or end the level.
M.JUMP_M = 60
M.RESCUE_KEEP_S = 3       -- s after a deck-guard rescue a jump is the guard's set-back, not the player: Autodrive stays
M.WAIT_TELL_S = 4         -- held this long (the road under the car or ahead not loaded): a message says so, once a hold

local dest = nil        -- { lat, lon, name }
local vias = {}         -- { { lat, lon, name }... } the waypoints still ahead, in order (M.setRoute)
local chained = false   -- the waypoints are the maps' queue (M.setQueue): the route goes to vias[1] only
-- The GPS state's revision (the maps' writes are made from one, settings.uiMapRoute): every change of the destination
-- or the stops moves it on. It is epoch * 2^32 + count. epoch: a random id drawn once per fresh load, 1 .. 2^14 - 1,
-- mixed from os.time, os.clock, a new table's address and math.random (the shared PRNG is not reseeded); count: 0, 1,
-- 2... from there, no clock in it. A codeswap (globals kept) goes on from the global copy, so the new load is past the
-- old one. A Ctrl+L (drops every global) draws a new epoch, so a revision a page kept from an earlier load is never
-- taken by the new one, however many changes either made. The residual: two loads drawing the same epoch (1 in 16383
-- per reload) while the new load's count equals the page's. A count reaching 2^32 draws another epoch (not the same
-- one). Below 2^46 (7.04e13): under 1e14, so the game's JSON (%.14g) carries it to the page exactly, and under 2^53.
local REV_G, EPOCHS, COUNTS = 'beamngEarthGpsRev', 2 ^ 14 - 1, 2 ^ 32
local function drawEpoch(avoid)
  local addr = tonumber((tostring({}):match('0x(%x+)')) or '0', 16) or 0
  local h = 0
  for _, v in ipairs({ os.time() or 0, os.clock() * 1e6, addr, math.random() * COUNTS, avoid or 0 }) do
    h = (h * 31 + math.floor(v) % COUNTS) % 4294967291
  end
  local e = h % EPOCHS + 1
  if e == avoid then e = e % EPOCHS + 1 end
  return e
end
local function nextRev(r)
  if r % COUNTS == COUNTS - 1 then return drawEpoch(math.floor(r / COUNTS)) * COUNTS end
  return r + 1
end
local stopsRev
do
  local prior = tonumber(rawget(_G, REV_G))
  stopsRev = (prior and prior >= COUNTS and prior < (EPOCHS + 1) * COUNTS and prior == math.floor(prior))
    and nextRev(prior) or drawEpoch() * COUNTS
end
rawset(_G, REV_G, stopsRev)
local function changed()
  stopsRev = nextRev(stopsRev)
  rawset(_G, REV_G, stopsRev)
end
local route = nil       -- { points = {{lat, lon}...}, dist, dur, version } | false (no route: steering) | nil (none yet)
local routeVersion = 0
local routeError = nil
local pendingId, nextId = nil, 0
local lastRequest = -math.huge
local enu = nil         -- { anchor, x = {}, y = {}, cum = {} } of the route in the current anchor's frame
local progress = 1      -- index of the route segment the player is on
local progressS = nil   -- ... and the distance along the route there (routePosition: no jumps to another bend)
local routedTo = nil    -- the node id (or 'final') the current arrows go to
local lastCheck = -math.huge
local info = nil        -- { dist, bearing, remaining, eta } at the last check
local auto = false      -- autodrive on
local autoId = nil      -- ... the id of the car it was started on
local autoSeen = nil    -- { lat, lon, speed, at }: that car at the last check (JUMP_M)
local rescueMoveAt = nil -- os.clock() of the last deck-guard set-back (core tells us): a jump within RESCUE_KEEP_S of it
local wrongWay = false  -- held because the road under the car only goes the other way
local blockedAt = nil   -- os.clock() since the AI is held (WAIT_TELL_S); false: told
local autoPath = nil    -- the node ids last given to the AI
local autoFork = false  -- they end before a fork: the route's own road from there is not loaded (routeTarget)
local autoRoadPath = nil -- the same path including its rear endpoint, for underfoot edge continuity
local surfaceGap = false
local tunnelSince = nil  -- os.clock() since the car stands before a tunnel the graph leaves out
local autoFinished = nil -- completed local endpoint: wait for a continuation instead of resubmitting it
local autoSerial = nil  -- the graph (navgraph applies) they were taken from
local autoForce = true -- restart after a stall/recovery, destination change or pause, even on the same path
local autoBlocked = false
local stillSince, creepSince = nil, nil
local progRemaining, progAt = nil, nil   -- the remaining route distance last seen go down, and when (AUTO_NOPROGRESS_S)
local leastRemaining = nil  -- the least remaining route distance since the route came (BACKTRACK_M)
local routeFails = 0        -- route requests failed in a row (ROUTE_RETRY_S)
local stuckTries = 0     -- AUTO_NOPROGRESS_S spells in a row without progress
local recoverAhead       -- (below)
local paused = false    -- the AI holds the car (world server away)
local vehGraph = {}     -- vehicle id -> the game's map buildSerial when its mapmgr last took the graph
local pathWait = nil    -- os.clock() since a path waits for the car to have the graph it was planned on
local signalWaitAt = nil -- recent vehicle confirmation of a deliberate red-light stop
local signalWaitSince = nil -- when the current red-light stop began (SIGNAL_WAIT_MAX_S)
local targetS = nil     -- the route distance of the arrows' target
local downloadProgress = nil   -- { total, done, active } | nil: the route's corridor prefetch (server routeahead.py)

-- Pure: the id and position {x, y, z} of the node in `nodes` (map.getMap().nodes: id -> { pos = {x, y, z} })
-- nearest (tx, ty), and its distance; nil when there are none.
function M.pickNode(nodes, tx, ty)
  local best, bd, bp = nil, math.huge, nil
  for id, n in pairs(nodes or {}) do
    local p = n.pos
    if p then
      local dx, dy = p.x - tx, p.y - ty
      local d = dx * dx + dy * dy
      if d < bd then best, bd, bp = id, d, p end
    end
  end
  if not best then return nil end
  return best, bp, math.sqrt(bd)
end

-- Pure: the segments {ax, ay, bx, by, z} of the graph's edges (each once).
function M.edgeSegments(nodes)
  local segs, seen = {}, {}
  for id, n in pairs(nodes or {}) do
    local a = n.pos
    for other, _ in pairs(n.links or {}) do
      local key = tostring(id) < tostring(other) and (tostring(id) .. '|' .. tostring(other)) or (tostring(other) .. '|' .. tostring(id))
      local o = nodes[other]
      if a and o and o.pos and not seen[key] then
        seen[key] = true
        local e = n.links[other]
        -- the way it may be driven: 0 both, 1 from this node to the other, -1 back (a one-way edge runs from its inNode)
        local way = 0
        if type(e) == 'table' and e.oneWay and e.inNode ~= nil then way = (e.inNode == id) and 1 or -1 end
        segs[#segs + 1] = { a.x, a.y, o.pos.x, o.pos.y, (a.z + o.pos.z) / 2, way, a = id, b = other,
          za = a.z, zb = o.pos.z }
      end
    end
  end
  return segs
end

-- Pure: the distance from (px, py) to the nearest segment of segs, that segment's z, and {x, y, dx, dy}: the point on it
-- and its direction (the way it may be driven for a one-way edge). With a heading (hx, hy): only segments that may be
-- driven that way (a one-way edge against it is left out: the other carriageway of a divided road). Two-way
-- edges face along that heading, independently of their stored endpoint order.
-- Optional accept(point, distanceSquared) filters projections without discarding a farther eligible edge.
function M.nearestEdge(segs, px, py, hx, hy, accept)
  local bd, bz, bp = math.huge, 0, nil
  for _, s in ipairs(segs) do
    local ax, ay, bx, by = s[1], s[2], s[3], s[4]
    local dx, dy = bx - ax, by - ay
    if hx and (s[6] or 0) ~= 0 and (dx * hx + dy * hy) * s[6] <= 0 then goto next end
    local L2 = dx * dx + dy * dy
    local t = L2 > 0 and math.max(0, math.min(1, ((px - ax) * dx + (py - ay) * dy) / L2)) or 0
    local qx, qy = ax + t * dx - px, ay + t * dy - py
    local d = qx * qx + qy * qy
    if d < bd then
      local fx, fy = dx, dy
      if (s[6] or 0) < 0 or ((s[6] or 0) == 0 and hx and dx * hx + dy * hy < 0) then fx, fy = -dx, -dy end
      local point = { x = qx + px, y = qy + py, dx = fx, dy = fy, segment = s, t = t }
      if not accept or accept(point, d) then bd, bz, bp = d, s[5], point end
    end
    ::next::
  end
  return math.sqrt(bd), bz, bp
end

-- Pure: nearestEdge with the height: the segment nearest (px, py, pz) in 3D (its height interpolated along it, za / zb
-- from edgeSegments), so a road under a viaduct is not taken for the carriageway on it (or the other way round): in 2D
-- the farm track under the A7's Zillbach viaduct lay 5 m from the southbound carriageway's line, 24 m under it.
-- Returns the horizontal distance (as nearestEdge's, for ON_GRAPH_M), the height there and the point (z added).
function M.nearestEdge3(segs, px, py, pz, hx, hy, accept)
  local bc, bd, bz, bp = math.huge, math.huge, 0, nil
  for _, s in ipairs(segs) do
    local ax, ay, bx, by = s[1], s[2], s[3], s[4]
    local dx, dy = bx - ax, by - ay
    if not (hx and (s[6] or 0) ~= 0 and (dx * hx + dy * hy) * s[6] <= 0) then
      local L2 = dx * dx + dy * dy
      local t = L2 > 0 and math.max(0, math.min(1, ((px - ax) * dx + (py - ay) * dy) / L2)) or 0
      local qx, qy = ax + t * dx - px, ay + t * dy - py
      local d = qx * qx + qy * qy
      local z = s.za and s.zb and (s.za + t * (s.zb - s.za)) or s[5]
      local c = d + (z - pz) ^ 2
      if c < bc then
        local fx, fy = dx, dy
        if (s[6] or 0) < 0 or ((s[6] or 0) == 0 and hx and dx * hx + dy * hy < 0) then fx, fy = -dx, -dy end
        local point = { x = qx + px, y = qy + py, z = z, dx = fx, dy = fy, segment = s, t = t }
        if not accept or accept(point, d) then bc, bd, bz, bp = c, d, z, point end
      end
    end
  end
  return math.sqrt(bd), bz, bp
end

-- Pure: the up to n graph edges nearest (px, py), nearest first, for a hold diagnostic. Each: { d = its 2D distance,
-- dz = its height less the car's (edge z - pz, interpolated), lie = how it may be driven to the car's heading (hx, hy):
-- 'with' (the car's way), 'against' (only the other way -- a turn-round) or 'across', a / b = its node ids }. Tells why
-- edgeUnder found no road the route's way: too far, the wrong way, or a height gap. segs from M.edgeSegments.
function M.nearEdges(segs, px, py, pz, hx, hy, n)
  local out = {}
  for _, s in ipairs(segs or {}) do
    local ax, ay, bx, by = s[1], s[2], s[3], s[4]
    local dx, dy = bx - ax, by - ay
    local L2 = dx * dx + dy * dy
    local t = L2 > 0 and math.max(0, math.min(1, ((px - ax) * dx + (py - ay) * dy) / L2)) or 0
    local qx, qy = ax + t * dx - px, ay + t * dy - py
    local z = s.za and s.zb and (s.za + t * (s.zb - s.za)) or s[5]
    local lie, L = 'across', math.sqrt(L2)
    if L > 0.1 and hx then
      local dot, way = (dx * hx + dy * hy) / L, s[6] or 0
      if way == 0 then lie = math.abs(dot) > 0.5 and 'with' or 'across'
      elseif dot * way > 0.5 then lie = 'with'
      elseif dot * way < -0.5 then lie = 'against' end
    end
    out[#out + 1] = { d = math.sqrt(qx * qx + qy * qy), dz = pz and (z - pz) or 0, lie = lie, a = s.a, b = s.b }
  end
  table.sort(out, function(p, q) return p.d < q.d end)
  for i = #out, (n or 3) + 1, -1 do out[i] = nil end
  return out
end

-- Pure: the compass bearing (deg, 0 = north) from (x0, y0) to (x1, y1) in the east / north frame.
function M.bearing(x0, y0, x1, y1)
  return (math.deg(math.atan2(x1 - x0, y1 - y0)) + 360) % 360
end

-- Pure: the segment of polyline (xs, ys) nearest (px, py), searched over indices [i0, i1): its index i (segment
-- i -> i + 1), the fraction t along it and the distance.
function M.nearestSegment(xs, ys, px, py, i0, i1)
  local bi, bt, bd = 1, 0, math.huge
  for i = math.max(1, i0 or 1), math.min(#xs - 1, (i1 or #xs) - 1) do
    local ax, ay, bx, by = xs[i], ys[i], xs[i + 1], ys[i + 1]
    local dx, dy = bx - ax, by - ay
    local L2 = dx * dx + dy * dy
    local t = L2 > 0 and math.max(0, math.min(1, ((px - ax) * dx + (py - ay) * dy) / L2)) or 0
    local qx, qy = ax + t * dx - px, ay + t * dy - py
    local d = qx * qx + qy * qy
    if d < bd then bi, bt, bd = i, t, d end
  end
  return bi, bt, math.sqrt(bd)
end

-- Pure: where the car is on the route (polyline xs, ys with arc lengths cum), searched over segments [i0, i1): the
-- segment nearest (px, py), but one that runs against the car's way (vx, vy, moving) costs WRONG_WAY_M more and a jump
-- along the route from where the car last was (sPrev) costs JUMP_W per m beyond JUMP_FREE_M: on a winding road the
-- route's next or last bend can pass nearer the car than its own stretch, and the target was then set from there, at
-- times behind the car (the AI stopped and turned round: GitHub #269, Kern Canyon). Returns i, t, the distance.
M.WRONG_WAY_M = 40
M.JUMP_W = 0.1
M.JUMP_FREE_M = 60
function M.routePosition(xs, ys, cum, px, py, vx, vy, sPrev, i0, i1)
  local moving = (vx or 0) ^ 2 + (vy or 0) ^ 2 > 9
  local bi, bt, bd, bc = 1, 0, math.huge, math.huge
  for i = math.max(1, i0 or 1), math.min(#xs - 1, (i1 or #xs) - 1) do
    local ax, ay, bx, by = xs[i], ys[i], xs[i + 1], ys[i + 1]
    local dx, dy = bx - ax, by - ay
    local L2 = dx * dx + dy * dy
    local t = L2 > 0 and math.max(0, math.min(1, ((px - ax) * dx + (py - ay) * dy) / L2)) or 0
    local qx, qy = ax + t * dx - px, ay + t * dy - py
    local d = math.sqrt(qx * qx + qy * qy)
    local c = d
    if moving and dx * vx + dy * vy < 0 then c = c + M.WRONG_WAY_M end
    if sPrev then
      local jump = math.abs(cum[i] + t * (cum[i + 1] - cum[i]) - sPrev)
      if jump > M.JUMP_FREE_M then c = c + M.JUMP_W * (jump - M.JUMP_FREE_M) end
    end
    if c < bc then bi, bt, bd, bc = i, t, d, c end
  end
  return bi, bt, bd
end

local lineKey = nil      -- (setLineArrows: the route-line arrows' key; nil while the planner's arrows are up)
local lineGround = nil   -- (... and the ground it was set on: core.groundSerial)
local function clearArrows()
  local gm = rawget(_G, 'core_groundMarkers')
  if gm and gm.setPath then pcall(gm.setPath, nil) end
  routedTo, lineKey = nil, nil
end

local function core() return rawget(_G, 'beamngEarth_core') end
-- the "GPS: avoid highways" setting (GitHub #330); the route is planned again when it changes (update)
local function avoidHighways()
  local s = rawget(_G, 'beamngEarth_settings')
  return s ~= nil and s.get('routeAvoidHighways') == true
end
local routedAvoid           -- its value the route was last asked with

-- Pure: the compass bearing (degrees, 0 north, clockwise) of a direction (x east, y north), or nil when it is ~vertical.
function M.compass(dx, dy)
  if not dx or not dy or dx * dx + dy * dy < 0.01 then return nil end
  return math.floor((math.deg(math.atan2(dx, dy)) + 360) % 360 + 0.5) % 360
end

-- (the player's own only: in BeamMP the camera may be on another player's car)
local function playerVeh()
  local get = rawget(_G, 'getPlayerVehicle')
  local veh = get and get(0) or nil
  return veh and require('beamngEarth/simhold').own(veh) and veh or nil
end
local function idOf(veh) return veh and veh.getId and veh:getId() or nil end

local function requestRoute(player)
  local c = core()
  if not c or not c.requestRoute or not dest or not player or not player.lat then return end
  nextId = nextId + 1
  -- the car's heading: the route starts on the carriageway it drives on, the way it drives (without it OSRM began
  -- divided boulevards on the other carriageway, the car turned round to follow, left the route and was routed
  -- back again, over and over: Timisoara 2026-10-15)
  local veh = playerVeh()
  local d = veh and veh.getDirectionVector and veh:getDirectionVector()
  local b = d and M.compass(d.x, d.y)
  local to, via = chained and vias[1] or dest, nil    -- (the maps' queue: to its first stop, alone)
  if not chained and #vias > 0 then
    via = {}
    for k, w in ipairs(vias) do via[k] = { w.lat, w.lon } end
  end
  if c.requestRoute(nextId, player.lat, player.lon, to.lat, to.lon, b, via) then
    pendingId, lastRequest, routedAvoid = nextId, os.clock(), avoidHighways()
  end
end

-- a latitude and longitude: numbers (not NaN), in range (tq255, Codex r250a: NaN passed the < and > checks)
local function placeOk(lat, lon)
  return lat ~= nil and lon ~= nil and lat == lat and lon == lon and math.abs(lat) <= 90 and math.abs(lon) <= 180
end

-- A new leg: the planned route, its request and the car's place on it start again (planned at the next update).
-- Autodrive stays on and takes the new leg (as on dev); it stops with the brakes only at a stop reached and when a map
-- edit changes the active stop (setStops).
local function newLeg()
  autoFinished = nil
  route, routeError, pendingId, enu, progress, info, progressS = nil, nil, nil, nil, 1, nil, nil
  leastRemaining, routeFails = nil, 0
  routedTo, lastCheck, lastRequest = nil, -math.huge, -math.huge     -- plan and route at the next update
  downloadProgress = nil         -- the previous destination's bar, not this one's (its own push is coming)
  autoForce = true
end

function M.setDestination(lat, lon, name)
  lat, lon = tonumber(lat), tonumber(lon)
  if not placeOk(lat, lon) then return false end
  dest, vias, chained = { lat = lat, lon = lon, name = name }, {}, false
  newLeg()
  changed()
  return true
end

-- Pure: a list of places ({ lat, lon, name? } or { lat, lon }) as waypoints and the destination: the valid ones, in
-- order, the last the destination; nil and why when none, or more than MAX_VIA + 1.
function M.routeStops(points)
  if type(points) ~= 'table' then return nil, 'no points' end
  local out = {}
  for _, p in ipairs(points) do
    if #out >= M.MAX_VIA + 1 then return nil, 'at most ' .. (M.MAX_VIA + 1) .. ' points' end   -- (before the rest)
    local lat, lon = tonumber(type(p) == 'table' and (p.lat or p[1])), tonumber(type(p) == 'table' and (p.lon or p[2]))
    if not placeOk(lat, lon) then return nil, 'bad coordinates' end
    out[#out + 1] = { lat = lat, lon = lon, name = type(p.name) == 'string' and p.name or (type(p[3]) == 'string' and p[3]) or nil }
  end
  if #out == 0 then return nil, 'no points' end
  if #out > M.MAX_VIA + 1 then return nil, 'at most ' .. (M.MAX_VIA + 1) .. ' points' end
  return out
end

local function setStops(points, queue)
  local stops, why = M.routeStops(points)
  if not stops then return false, why end
  local was = chained and vias[1]       -- the maps' queue's active stop (this leg's end), if one
  local last = table.remove(stops)
  if not M.setDestination(last.lat, last.lon, last.name) then return false, 'bad coordinates' end
  vias, chained = stops, queue and #stops > 0
  -- A map edit that moved or removed the active stop: Autodrive stops there with the brakes, as at a stop reached (the
  -- car's old path would drive on toward it while the new leg plans). Any other new destination (an API one, the
  -- finder, a map click with no stops, an edit of a later stop) keeps it on and it takes the new leg, as on dev.
  -- (moved: by over 1e-9 degrees, 0.1 mm; the page's copy came through the game's %.14g JSON and may differ below)
  local now = chained and vias[1] or dest
  if auto and queue and was and (math.abs(now.lat - was.lat) > 1e-9 or math.abs(now.lon - was.lon) > 1e-9) then
    M.setAutodrive(false, true)
  end
  return true
end
-- The GPS through waypoints (the API, one route): points as M.routeStops takes them, the last the destination. True,
-- or false and why.
function M.setRoute(points) return setStops(points, false) end
-- The maps' stops: the same points as a queue of plain destinations, driven to one after another (tq266).
function M.setQueue(points) return setStops(points, true) end

-- The GPS state's revision: changes whenever the destination or the stops ahead do (set, passed, cleared, arrived).
function M.stopsRev() return stopsRev end

-- The waypoints still ahead: { { lat, lon, name }... } (a copy).
function M.waypoints()
  local out = {}
  for k, w in ipairs(vias) do out[k] = { lat = w.lat, lon = w.lon, name = w.name } end
  return out
end

function M.clear()
  surfaceGap=false
  if auto then M.setAutodrive(false, chained) end   -- (the maps' queue cleared: its active stop removed, setStops)
  vias, chained = {}, false
  changed()
  dest, route, routeError, pendingId, enu, info = nil, nil, nil, nil, nil, nil
  downloadProgress = nil
  clearArrows()
end

-- The server's route_download push (routeahead.py): { total, done, active }.
function M.onRouteDownload(msg)
  downloadProgress = { total = tonumber(msg.total) or 0, done = tonumber(msg.done) or 0, active = msg.active == true }
end

-- Whether the game shows lengths in metric units (Options > Display, uiUnitLength; GitHub #327: the map said miles)
local function metric()
  local st = rawget(_G, 'settings')
  local ok, v = pcall(function() return st and st.getValue and st.getValue('uiUnitLength') end)
  return ok and v == 'metric'
end
M.metric = metric

function M.status()
  if not dest then return nil end
  return { lat = dest.lat, lon = dest.lon, name = dest.name, dist = info and info.dist, bearing = info and info.bearing,
           metric = metric(),
           remaining = info and info.remaining, eta = info and info.eta, routeVersion = route and route.version or 0,
           progress = progress, planning = pendingId ~= nil, routeError = routeError, pendingId = pendingId,
           autodrive = auto, autoNodes = autoPath and #autoPath or nil, off = info and info.off, arrows = routedTo,
           avoided = route and route.avoided, avoidHighways = avoidHighways(),
           routeDownload = downloadProgress, replans = M.noProgressReplans, recoveries = M.autoRecoveries,
           waypoints = #vias > 0 and M.waypoints() or nil, legs = route and route.legs or nil,
           queue = chained or nil, stopsRev = stopsRev }  -- (queue: remaining, eta and the route are to the next stop)
end

-- The planned route for the map: { version, points = {{lat, lon}...}, dist, dur, elev = {{distM, elevM}...} } or nil.
function M.route()
  if not route then return nil end
  return { version = route.version, points = route.points, dist = route.dist, dur = route.dur, elev = route.elev,
           legs = route.legs, steps = route.steps }
end

local function toEnu(anchor)
  if enu and enu.anchor == anchor then return enu end
  local xs, ys, cum = {}, {}, { 0 }
  for i, p in ipairs(route.points) do
    xs[i], ys[i] = anchor:geodeticToEnu(p[1], p[2], 0)
    if i > 1 then cum[i] = cum[i - 1] + math.sqrt((xs[i] - xs[i - 1]) ^ 2 + (ys[i] - ys[i - 1]) ^ 2) end
  end
  enu = { anchor = anchor, x = xs, y = ys, cum = cum }
  progress = 1
  return enu
end

-- The arrows' target follows connected projections of the planned route within LOOKAHEAD_M and ON_GRAPH_M.
-- Also reports when the route is already loaded on a different road, so an unreachable join can retain recovery.
-- the graph's changes count: the game's node table stays the same table when a new graph goes in or the old one out
local function graphSerial()
  local ok, ng = pcall(require, 'beamngEarth/navgraph')
  local count = ok and (ng.changes or ng.applies)
  return count and count() or 0
end

local segCache = { nodes = nil, serial = nil, segs = {} }

-- What the loaded graph leaves out at its rim (navgraph.lua ends), or nil.
local function graphEnds()
  local ok, ng = pcall(require, 'beamngEarth/navgraph')
  return ok and ng.ends and ng.ends() or nil
end

-- Pure: the graph's edges for the route's matching: segs (edgeSegments), their links, and missing: the roads that lead
-- out of a loaded node but are not loaded themselves (segments too; in no link), and where a road stops at the rim of
-- the server's window, its next metres straight on. A road whose fork may have lost its
-- other branch (ends.unsure) is no way on: out of the links, its segments marked (unsure = 1 from a to b, -1 back, 0 both).
function M.routeGraph(nodes, ends)
  local segs = M.edgeSegments(nodes)
  local links, missing = M.routeLinks(segs), {}
  local unsure = ends and ends.unsure or {}
  for _, s in ipairs(segs) do
    local there, back = unsure[s.a] and unsure[s.a][s.b], unsure[s.b] and unsure[s.b][s.a]
    if there then links[s.a][s.b] = nil end
    if back then links[s.b][s.a] = nil end
    if there or back then s.unsure = there and back and 0 or (there and 1 or -1) end
  end
  for _, m in ipairs(ends and ends.missing or {}) do
    if nodes[m[1]] and not nodes[m[2]] then
      missing[#missing + 1] = { m[3], m[4], m[6], m[7], (m[5] + m[8]) / 2, m[9], a = m[1], b = m[2],
        za = m[5], zb = m[8], missing = true }
    end
  end
  for _, r in ipairs(ends and ends.rim or {}) do
    local p, q = nodes[r[1]] and nodes[r[1]].pos, nodes[r[2]] and nodes[r[2]].pos
    if p and q then
      local dx, dy = q.x - p.x, q.y - p.y
      local l = math.sqrt(dx * dx + dy * dy)
      if l > 0.1 then
        missing[#missing + 1] = { q.x, q.y, q.x + dx / l * M.UNSURE_END_M, q.y + dy / l * M.UNSURE_END_M, q.z or 0, 1,
          a = r[2], b = false, za = q.z or 0, zb = q.z or 0, missing = true }
      end
    end
  end
  return segs, links, missing
end

-- Pure: does the loaded road end at the forward node of this projection (nothing leads on from it)?
function M.roadEnds(links, point)
  local s = point.segment
  local on, back = s.b, s.a
  if (s[3] - s[1]) * point.dx + (s[4] - s[2]) * point.dy < 0 then on, back = back, on end
  for other in pairs(links[on] or {}) do if other ~= back then return false end end
  return true
end

-- Directed distances on the local graph, shared by all of this update's route samples.
function M.routeLinks(segs)
  local links = {}
  for _, s in ipairs(segs) do
    links[s.a], links[s.b] = links[s.a] or {}, links[s.b] or {}
    local length = math.sqrt((s[3] - s[1])^2 + (s[4] - s[2])^2)
    if s[6] ~= -1 then links[s.a][s.b] = length end
    if s[6] ~= 1 then links[s.b][s.a] = length end
  end
  return links
end

-- Nearby projected samples need a nearby road connection too. Otherwise the next sample can jump onto a
-- service road at the highway's loaded end, sending the planner back through a distant junction to reach it.
-- rear: the node of from's edge the car came by; the way then goes on from the other end only, never back over it.
-- by(node): the nodes the way may go over (nil: any).
function M.routeConnected(links, from, to, limit, rear, by)
  local a, b = from.segment, to.segment
  local la = math.sqrt((a[3] - a[1])^2 + (a[4] - a[2])^2)
  local lb = math.sqrt((b[3] - b[1])^2 + (b[4] - b[2])^2)
  local delta = (to.t - from.t) * la
  if a == b and (a[6] == 0 or delta * a[6] >= 0) and math.abs(delta) <= limit then return true end
  local pending, distance = {}, {}
  local function add(id, d)
    if d <= limit and (not distance[id] or d < distance[id]) and (not by or by(id)) then distance[id], pending[id] = d, d end
  end
  if a[6] ~= 1 and a.a ~= rear then add(a.a, from.t * la) end
  if a[6] ~= -1 and a.b ~= rear then add(a.b, (1 - from.t) * la) end
  if rear then distance[rear] = 0 end
  while next(pending) do
    local id, d = nil, math.huge
    for candidate, cost in pairs(pending) do if cost < d then id, d = candidate, cost end end
    pending[id] = nil
    if (id == b.a and b[6] ~= -1 and d + to.t * lb <= limit)
      or (id == b.b and b[6] ~= 1 and d + (1 - to.t) * lb <= limit) then return true end
    for other, length in pairs(links[id] or {}) do add(other, d + length) end
  end
  return false
end

-- Pure: the node of projection point's edge that it was entered by, coming from projection previous (nil: by direction).
function M.rearNode(point, previous)
  local s, p = point.segment, previous and previous.segment
  if p and p ~= s and not (p.a == s.a and p.b == s.b or p.a == s.b and p.b == s.a) then
    if s.a == p.a or s.a == p.b then return s.a end
    if s.b == p.a or s.b == p.b then return s.b end
  end
  return (s[3] - s[1]) * point.dx + (s[4] - s[2]) * point.dy >= 0 and s.a or s.b
end

-- A loaded edge beyond a graph gap can continue this road even though no path joins them yet.
-- Check both road tangents in 3D, so a parallel service road or a road below a bridge is not a continuation.
function M.loadedContinuation(from, to, nodes)
  local function ends(point)
    local s = point.segment
    local a, b = nodes[s.a], nodes[s.b]
    if not (a and b) then return end          -- (the map was changed since: another mod's reset)
    if (s[3] - s[1]) * point.dx + (s[4] - s[2]) * point.dy < 0 then a, b = b, a end
    local dx, dy, dz = b.pos.x - a.pos.x, b.pos.y - a.pos.y, b.pos.z - a.pos.z
    local length = math.sqrt(dx * dx + dy * dy + dz * dz)
    if length < 0.1 then return end
    return a.pos, b.pos, dx / length, dy / length, dz / length, math.max(a.radius or 0, b.radius or 0)
  end
  local _, finish, ax, ay, az, ar = ends(from)
  local begin, _, bx, by, bz, br = ends(to)
  if not ax or not bx then return false end
  local dx, dy, dz = begin.x - finish.x, begin.y - finish.y, begin.z - finish.z
  local hx, hy, hz = ax + bx, ay + by, az + bz
  local norm = hx * hx + hy * hy + hz * hz
  local forward = dx * hx + dy * hy + dz * hz
  local width = math.min(ar, br)
  -- Road width allows lateral offset, not another road's elevation. Allow at most two metres
  -- of height error after extrapolating the grade through the gap, even on a wide carriageway.
  return forward > 0 and norm > 0 and math.abs(dz - forward * hz / norm) <= 2
    and dx * dx + dy * dy + dz * dz - forward * forward / norm <= width * width
end

-- Pure: the height of a projection (nearestEdge's point) on its edge, or nil.
function M.pointZ(point, nodes)
  local s = point and point.segment
  local a, b = s and nodes[s.a], s and nodes[s.b]
  if not (a and b and a.pos.z and b.pos.z) then return nil end
  return a.pos.z + (point.t or 0) * (b.pos.z - a.pos.z)
end

local besideSince = nil
local startPath = nil     -- (the road the car starts on where two lie under it at a fork: the route's)
local heldSince = nil     -- (held with no route target since: M.heldReroute)
local function routeTarget(e, nodes, i, t)
  local serial = graphSerial()
  local ends = graphEnds()
  if segCache.nodes ~= nodes or segCache.serial ~= serial or segCache.ends ~= ends then
    segCache = { nodes = nodes, serial = serial, ends = ends }
    segCache.segs, segCache.links, segCache.missing = M.routeGraph(nodes, ends)
  end
  local segs, links, missing = segCache.segs, segCache.links, segCache.missing
  local n = #e.x
  local s0 = e.cum[i] + t * (e.cum[i + 1] - e.cum[i])
  local hx, hy = e.x[i + 1] - e.x[i], e.y[i + 1] - e.y[i]
  local rx, ry = e.x[i] + t * hx, e.y[i] + t * hy
  local d0, _, previous = M.nearestEdge(segs, rx, ry, hx, hy)
  if d0 > M.ON_GRAPH_M then previous = nil end
  local differentRoadLoaded = false
  local beside = false            -- (on another road, the route's own loaded right under its line)
  local continuationLoaded = false
  -- the route's point at distance s along it, and its direction there
  local function lineAt(s)
    local k = i
    while k < n - 1 and e.cum[k + 1] < s do k = k + 1 end
    local dx, dy, seg = e.x[k + 1] - e.x[k], e.y[k + 1] - e.y[k], e.cum[k + 1] - e.cum[k]
    local f = seg > 0 and (s - e.cum[k]) / seg or 0
    return e.x[k] + f * dx, e.y[k] + f * dy, dx, dy
  end
  -- Only the roads by the route ahead are looked at for its samples (boxes round every BOX_M of it): the whole graph,
  -- thousands of roads, for each sample took most of this step.
  local boxes, ahead = {}, {}
  do
    local from, to = s0, math.min(s0 + M.LOOKAHEAD_M, e.cum[n])
    local k = i
    while from < to do
      local stop = math.min(from + M.BOX_M, to)
      local x, y = lineAt(from)
      local x1, y1 = lineAt(stop)
      local b = { math.min(x, x1), math.min(y, y1), math.max(x, x1), math.max(y, y1) }
      while k < n and e.cum[k] < stop do
        if e.cum[k] > from then
          b[1], b[2] = math.min(b[1], e.x[k]), math.min(b[2], e.y[k])
          b[3], b[4] = math.max(b[3], e.x[k]), math.max(b[4], e.y[k])
        end
        k = k + 1
      end
      k = math.max(i, k - 1)
      local r = M.ON_GRAPH_M + 1
      b[1], b[2], b[3], b[4] = b[1] - r, b[2] - r, b[3] + r, b[4] + r
      boxes[#boxes + 1] = b
      from = stop
    end
    local function by(list)
      local out = {}
      for _, s in ipairs(list) do
        local x, x1, y, y1 = s[1], s[3], s[2], s[4]
        if x > x1 then x, x1 = x1, x end
        if y > y1 then y, y1 = y1, y end
        for _, b in ipairs(boxes) do
          if x <= b[3] and x1 >= b[1] and y <= b[4] and y1 >= b[2] then out[#out + 1] = s; break end
        end
      end
      return out
    end
    ahead, missing = by(segs), by(missing)
  end
  startPath = nil
  if auto then
    -- On-road, start on the car's actual edge, including elevation: the route line may be nearer a parallel road.
    local veh = playerVeh()
    local p, h = veh and veh:getPosition(), veh and veh:getDirectionVector()
    local a, b, routeA, routeB
    if p and h then
      a, b = M.edgeUnder(nodes, p.x, p.y, h.x, h.y, p.z, nil, autoRoadPath)
      -- Two roads under the car just past a fork: it starts on the one the route follows from here.
      local under = b and M.edgesUnder(segs, p.x, p.y, h.x, h.y, p.z, nodes) or {}
      if #under > 1 then
        local least, own = nil, nil
        for _, u in ipairs(under) do
          local _, _, from = M.nearestEdge({ u.segment }, p.x, p.y, h.x, h.y)
          local sum, count = 0, 0
          for k = 1, M.FIT_SAMPLES do
            local s = s0 + k * M.SAMPLE_M
            if s > e.cum[n] then break end
            local x, y, dx, dy = lineAt(s)
            local function reached(q, dsq)
              return dsq <= M.ON_GRAPH_M^2 and M.routeConnected(links, from, q, k * M.SAMPLE_M + 2 * M.ON_GRAPH_M)
            end
            local d = from and math.min((M.nearestEdge(ahead, x, y, dx, dy, reached)),
              (M.nearestEdge(missing, x, y, dx, dy, reached))) or math.huge
            sum, count = sum + math.min(d, M.ON_GRAPH_M), count + 1
          end
          u.fit = count > 0 and sum / count or 0
          if u.a == a and u.b == b then own = u end
          if not least or u.fit < least.fit then least = u end
        end
        if least ~= own and (not own or least.fit < own.fit - 1) then
          a, b = least.a, least.b
          startPath = { a, b }
        end
      end
      local length = math.sqrt(hx * hx + hy * hy)
      if length > 0.1 then routeA, routeB = M.edgeUnder(nodes, rx, ry, hx / length, hy / length, p.z, M.ON_GRAPH_M) end
    end
    -- Match the route's heading and elevation too: an offset line near a junction or over a lower road is ambiguous.
    differentRoadLoaded = b and routeB and not ((a == routeA and b == routeB) or (a == routeB and b == routeA))
    beside = differentRoadLoaded and d0 <= M.BESIDE_ROAD_M
    for _, seg in ipairs(segs) do
      if b and ((seg.a == a and seg.b == b) or (seg.a == b and seg.b == a)) then
        _, _, previous = M.nearestEdge({ seg }, p.x, p.y)
        break
      end
    end
  end
  -- The first join starts at the car, which can be behind the router's snapped start.
  -- Accepted samples below reset previousS, so this allowance is only used for the initial join.
  local previousS = s0 - (auto and previous and math.sqrt((previous.x - rx)^2 + (previous.y - ry)^2) or 0)
  local start, startS, previousDistanceSq = previous, previousS, d0 * d0
  local best = nil
  local via, lastVia, misses = {}, s0, 0
  local taken, doubt, either = {}, nil, false     -- (the samples accepted so far; a road not loaded that may be the route's own)
  local carSegment = previous and previous.segment
  local px, py = rx, ry            -- (the last accepted sample's route point)
  -- Back to the last sample from which the road that is not loaded can be reached (and, where either may be the route's,
  -- the one taken for it too: before the fork): the route leaves the graph there.
  local function backTo(m, either)
    local last = either and best and best.projection
    local function before(p, rear)
      return M.routeConnected(links, p, m, M.LOOKAHEAD_M, rear) and (not last or M.routeConnected(links, p, last, M.LOOKAHEAD_M))
    end
    while #taken > 0 and not before(taken[#taken].projection, taken[#taken].rear) do table.remove(taken) end
    best = taken[#taken]
    while #via > 0 and (not best or via[#via].s > best.s) do table.remove(via) end
    if not best and start and before(start) then
      local s = start.segment            -- (up to the fork the road is still the route's)
      local on = (s[3] - s[1]) * start.dx + (s[4] - s[2]) * start.dy >= 0 and 3 or 1
      if math.sqrt((s[on] - start.x)^2 + (s[on + 1] - start.y)^2) > 8 then
        best = { s = s0, x = start.x, y = start.y, z = M.pointZ(start, nodes) or 0, final = false, projection = start, routeIndex = i }
      end
    end
  end
  -- of the roads that are not loaded only those that begin on the route ahead matter
  if #missing > 0 then
    local near, reach = {}, math.min(s0 + M.LOOKAHEAD_M, e.cum[n])
    for _, m in ipairs(missing) do
      local k = i
      while k < n and e.cum[k] < reach do
        local ax, ay = e.x[k], e.y[k]
        local dx, dy = e.x[k + 1] - ax, e.y[k + 1] - ay
        local l2 = dx * dx + dy * dy
        local f = l2 > 0 and math.max(0, math.min(1, ((m[1] - ax) * dx + (m[2] - ay) * dy) / l2)) or 0
        if (ax + f * dx - m[1])^2 + (ay + f * dy - m[2])^2 <= M.ON_GRAPH_M^2 then near[#near + 1] = m; break end
        k = k + 1
      end
    end
    missing = near
  end
  -- Does the route's line pass this node (the ends of the car's own edge: yes)? A road that leaves the line on its way is
  -- not the route's own, wherever it ends: an exit whose ramp came back beside the motorway at the graph's rim, 640 m on,
  -- held the car at the exit for good: the next graph comes only once it has driven on (I-81, 37.31295,-80.05817,
  -- 2027-01-01).
  local passes = {}
  local function byLine(id)
    if passes[id] ~= nil then return passes[id] end
    local cs, p, yes = start and start.segment, nodes[id] and nodes[id].pos, false
    if not p or cs and (id == cs.a or id == cs.b) then yes = true end
    local j, reach = i, s0 + M.LOOKAHEAD_M
    while not yes and j < n and e.cum[j] < reach do
      local ax, ay = e.x[j], e.y[j]
      local dx, dy = e.x[j + 1] - ax, e.y[j + 1] - ay
      local l2 = dx * dx + dy * dy
      local f = l2 > 0 and math.max(0, math.min(1, ((p.x - ax) * dx + (p.y - ay) * dy) / l2)) or 0
      yes = (ax + f * dx - p.x)^2 + (ay + f * dy - p.y)^2 <= M.ON_GRAPH_M^2
      j = j + 1
    end
    passes[id] = yes
    return yes
  end
  -- sample along the route every SAMPLE_M from the player's spot (the simplified route's vertices can be far apart)
  local s = s0
  local k = i
  while s - s0 <= M.LOOKAHEAD_M do
    s = math.min(s + M.SAMPLE_M, e.cum[n])
    while k < n - 1 and e.cum[k + 1] < s do k = k + 1 end
    local seg = e.cum[k + 1] - e.cum[k]
    local f = seg > 0 and (s - e.cum[k]) / seg or 0
    local x = e.x[k] + f * (e.x[k + 1] - e.x[k])
    local y = e.y[k] + f * (e.y[k + 1] - e.y[k])
    -- on the graph: near an edge drivable the route's way. A divided road's carriageways lie closer than ON_GRAPH_M:
    -- where the local graph ended a little sooner on the car's side, the target fell on the other one and the AI
    -- turned round across the highway to reach it, then circled at 4 mph (GitHub #180, reproduced on US-1, 2026-10-23)
    local function connected(bp, distanceSq)
      if distanceSq > M.ON_GRAPH_M^2 then return false end
      -- (a road that begins at the graph's rim where the route's own may be cut off: not taken, but for the last metres)
      local u = bp.segment.unsure
      if u and bp.segment ~= carSegment and e.cum[n] - s > M.UNSURE_END_M
        and (u == 0 or u * ((bp.segment[3] - bp.segment[1]) * bp.dx + (bp.segment[4] - bp.segment[2]) * bp.dy) > 0) then
        return false
      end
      if not previous or M.routeConnected(segCache.links, previous, bp, s - previousS + 2 * M.ON_GRAPH_M) then return true end
      if M.loadedContinuation(previous, bp, nodes) then continuationLoaded = true end
      -- A simplified route can lie nearer an exit for one sample. Do not let that tentative
      -- projection prevent a closer continuation still reachable from the car before the fork.
      -- Nor may it be a road over or under this one: the service road across the tunnel's roof lay a hand nearer the
      -- line than the motorway in the tube, and the car left the motorway for it (Hampton Roads, 2026-12-27).
      local bz, pz = M.pointZ(bp, nodes), M.pointZ(previous, nodes)
      if bz and pz and math.abs(bz - pz) > M.OTHER_LEVEL_M then return false end
      if not (distanceSq < previousDistanceSq and start
        and M.routeConnected(segCache.links, start, bp, s - startS + 2 * M.ON_GRAPH_M, nil, byLine)) then return false end
      -- The road followed so far only ends for now (the next piece is not loaded): another one from before the fork is
      -- not its continuation, unless it lay as near the route there already.
      if previous == start or not M.roadEnds(links, previous) then return true end
      local d = M.nearestEdge(ahead, px, py, nil, nil, function(q, dsq)
        return dsq <= M.ON_GRAPH_M^2 and M.routeConnected(links, start, q, previousS - startS + 2 * M.ON_GRAPH_M)
          and M.routeConnected(links, q, bp, s - previousS + 2 * M.ON_GRAPH_M)
          and not M.routeConnected(links, q, previous, M.SAMPLE_M)
      end)
      return d <= math.sqrt(previousDistanceSq) + M.SWITCH_M
    end
    local d, z, bp = M.nearestEdge(ahead, x, y, e.x[k + 1] - e.x[k], e.y[k + 1] - e.y[k], connected)
    local hx, hy = e.x[k + 1] - e.x[k], e.y[k + 1] - e.y[k]
    -- The line is simplified (4 m): just past a fork it can lie nearer the exit than its own road. Where the two have
    -- parted, the road that is clearly nearer wins, though the last sample was on the other.
    if d <= M.ON_GRAPH_M and d > M.SWITCH_M and start and previous and previous ~= start then
      local d2, z2, bp2 = M.nearestEdge(ahead, x, y, hx, hy, function(q, dsq)
        if math.sqrt(dsq) >= d - M.SWITCH_M or q.segment.unsure then return false end
        local qz, pz = M.pointZ(q, nodes), M.pointZ(previous, nodes)
        if qz and pz and math.abs(qz - pz) > M.OTHER_LEVEL_M then return false end
        return M.routeConnected(links, start, q, s - startS + 2 * M.ON_GRAPH_M, nil, byLine)
      end)
      if bp2 then d, z, bp = d2, z2, bp2 end
    end
    -- The same for the roads that are not loaded: is another one than the way on of the road followed so far the route's
    -- own here, the route stops before their fork.
    if #missing > 0 and start and previous then
      local lh = math.sqrt(hx * hx + hy * hy)
      -- (a side road's way back over the junction it was entered by is no way on)
      local followed = d <= M.ON_GRAPH_M and bp or previous
      local rear = d <= M.ON_GRAPH_M and M.rearNode(bp, previous) or nil
      local function wayOn(own)
        return function(q, dsq)
          local l = math.sqrt(q.dx * q.dx + q.dy * q.dy)
          return dsq <= M.ON_GRAPH_M^2 and q.t > 0 and q.t < 1 and q.dx * hx + q.dy * hy > 0.7 * l * lh
            and M.routeConnected(links, start, q, s - startS + 2 * M.ON_GRAPH_M)
            and M.routeConnected(links, followed, q, M.LOOKAHEAD_M, rear) == own
            and (own or M.routeConnected(links, start, q, s - startS + 2 * M.ON_GRAPH_M, nil, byLine))
        end
      end
      local near = math.min(d, (M.nearestEdge(missing, x, y, hx, hy, wayOn(true))))
      if doubt then                       -- (that road goes on straight: has it parted from the line by now?)
        local q = doubt.segment
        local ax, ay = q[3] - q[1], q[4] - q[2]
        local side = math.abs((x - q[1]) * ay - (y - q[2]) * ax) / math.max(0.1, math.sqrt(ax * ax + ay * ay))
        if side > near + M.DOUBT_M then doubt = nil end
      end
      local dm, _, m = M.nearestEdge(missing, x, y, hx, hy, wayOn(false))
      if near > M.ON_GRAPH_M then m = nil end     -- (past what is known of the road followed: nothing to compare)
      if m and dm < near - M.DOUBT_M then
        doubt, either = m, false
        break
      elseif m and not doubt and dm <= near + M.DOUBT_M then doubt, either = m, true end
    end
    local final = s >= e.cum[n] - 1e-6
    if d <= M.ON_GRAPH_M then
      -- Drop only waypoints on the abandoned branch; earlier pins must still guide the planner.
      while #via > 0 and not M.routeConnected(segCache.links, via[#via].projection, bp,
        s - via[#via].s + 2 * M.ON_GRAPH_M) do table.remove(via) end
      lastVia = via[#via] and via[#via].s or s0
      local corner = false
      if best and best.routeIndex ~= k then
        local j = best.routeIndex
        local ax, ay = e.x[j + 1] - e.x[j], e.y[j + 1] - e.y[j]
        local bx, by = e.x[k + 1] - e.x[k], e.y[k + 1] - e.y[k]
        -- Use the planned line's turn, not projection flicker near a fork. An abandoned
        -- branch must not become a new mandatory pin when a closer continuation wins.
        corner = ax * bx + ay * by < M.VIA_TURN_COS * math.sqrt((ax * ax + ay * ay) * (bx * bx + by * by))
          and M.routeConnected(segCache.links, best.projection, bp, s - best.s + 2 * M.ON_GRAPH_M)
        if corner and via[#via] ~= best then via[#via + 1] = best end
      end
      local rear = previous and M.rearNode(bp, previous) or nil
      previous, previousS = bp, s
      previousDistanceSq = d * d
      px, py = x, y
      -- the target / waypoint itself on that edge (not the route's point, which can lie nearer the other carriageway:
      -- the game's planner went for that one, the wrong way up a one-way road, and asked for a U-turn; GitHub #180)
      if bp and not final then x, y = bp.x, bp.y end
      best = { s = s, x = x, y = y, z = z, final = final, projection = bp, routeIndex = k, rear = rear }
      taken[#taken + 1] = best
      misses = 0
      if corner or s - lastVia >= M.VIA_M then via[#via + 1] = best; lastVia = s end
    elseif previous then
      misses = misses + 1                -- the route left the graph (a short gap, a junction's offset: not yet)
      if misses >= 3 then break end
    end
    if final then break end
  end
  if doubt and not (best and best.final) then
    backTo(doubt, either)
    if best then best.fork = true end
  elseif best and not best.final and best.projection then
    -- (or the road simply stops there: another one leads on that is loaded, and the route's own is not, or that one
    -- may be another road: unsure)
    local q = best.projection.segment
    local forward = (q[3] - q[1]) * best.projection.dx + (q[4] - q[2]) * best.projection.dy >= 0
    local at, from = forward and q.b or q.a, forward and q.a or q.b
    local gone = false
    for _, m in ipairs(missing) do if m.a == at and m.b ~= from then gone = true; break end end
    local ends = graphEnds()
    local unsure = ends and ends.unsure and ends.unsure[at] or {}
    if nodes[at] then
      for to, edge in pairs(nodes[at].links or {}) do
        if to ~= from and (gone or unsure[to]) and nodes[to] and not (edge.oneWay and edge.inNode and edge.inNode ~= at) then best.fork = true; break end
      end
    end
  end
  if best then
    if via[#via] == best then via[#via] = nil end
    best.via = via
  end
  return best, differentRoadLoaded or continuationLoaded, beside
end

-- Pure: points {x, y} every step along polyline e (x, y, cum) from distance s0 to s1 (both ends included).
function M.routeSlice(e, s0, s1, step)
  local n = #e.x
  s1 = math.min(s1, e.cum[n])
  local out, k, s = {}, 1, s0
  while true do
    while k < n - 1 and e.cum[k + 1] < s do k = k + 1 end
    local seg = e.cum[k + 1] - e.cum[k]
    local f = seg > 0 and math.max(0, math.min(1, (s - e.cum[k]) / seg)) or 0
    out[#out + 1] = { e.x[k] + f * (e.x[k + 1] - e.x[k]), e.y[k] + f * (e.y[k + 1] - e.y[k]) }
    if s >= s1 then break end
    s = math.min(s + step, s1)
  end
  return out
end

-- Pure: the planner's path counted to the destination, not to its own end: every point's distToTarget (and the
-- planner's distance) plus the planned route's rest past the path (the minimap's and the navigation app's distance is
-- path[1].distToTarget: a 300-mile route showed "2.7 km", the arrows' reach, Discord 2026-10-24). The planner's own
-- updates keep it (they only drop passed points and move the first); a re-plan of its own starts from 0 again.
function M.addRest(rp, rest)
  if not rp or type(rp.path) ~= 'table' or not rest or rest <= 0 then return end
  for _, wp in ipairs(rp.path) do wp.distToTarget = (wp.distToTarget or 0) + rest end
  rp.distance = (rp.distance or 0) + rest
end

-- The planner's path (core_groundMarkers.routePlanner.path, {pos, distToTarget, wp, fixed}) goes on along the
-- route from s0: no node of it fixed (a fixed node behind the car would make the planner re-plan back to it).
local function appendTail(gm, e, s0, z0)
  local rp = gm.routePlanner
  if not rp or type(rp.path) ~= 'table' or #rp.path == 0 or not rp.calcDistance then return end
  local ray = rawget(_G, 'castRayStatic')
  local z = z0
  local pts = M.routeSlice(e, s0, s0 + M.TAIL_M, M.TAIL_STEP_M)
  for _, wp in ipairs(rp.path) do wp.fixed = nil end
  for j = 2, #pts do
    local x, y = pts[j][1], pts[j][2]
    if ray then
      local ok, d = pcall(ray, vec3(x, y, z + 60), vec3(0, 0, -1), 200)
      if ok and d and d < 200 then z = z + 60 - d end
    end
    rp.path[#rp.path + 1] = { pos = vec3(x, y, z) }
  end
  rp:calcDistance()
  local total = e.cum[#e.x]
  M.addRest(rp, total - math.min(s0 + M.TAIL_M, total))
end

-- Restore only nodes the marker planner could merge into one point (within 1 m in 3D).
-- This is not a general route repair: real graph gaps must still be cut by validFrom.
local function unmergedNodes(from, to, centre, nodes, links)
  if not centre or not nodes[from] or not nodes[to] then return end
  local queue, parent, i = { from }, { [from] = false }, 1
  while i <= #queue do
    local id = queue[i]; i = i + 1
    for nextId, edge in pairs(links[id] or {}) do
      if parent[nextId] == nil and ((edge.drivability or 1) > 0)
        and (not edge.oneWay or edge.inNode == nil or edge.inNode == id) then
        local p = nodes[nextId].pos
        local dx, dy, dz = p.x - centre.x, p.y - centre.y, (p.z or 0) - (centre.z or 0)
        if nextId == to or dx * dx + dy * dy + dz * dz <= 1 then
          parent[nextId] = id
          if nextId == to then
            local out = {}
            while id ~= from do table.insert(out, 1, id); id = parent[id] end
            return out
          end
          queue[#queue + 1] = nextId
        end
      end
    end
  end
end

-- Pure: graph nodes in planner order, with consecutive duplicates removed. The stock planner can strip the
-- final wp when projecting a destination onto an edge; retain that edge's forward endpoint for the AI.
function M.pathNodes(path, nodes, edgeFrom, edgeTo)
  local out, links, previous = {}, nil, nil
  for _, p in ipairs(path or {}) do
    if p.wp ~= nil and out[#out] ~= p.wp then
      local from = out[#out]
      if nodes and from and not M.edge(nodes, from, p.wp) then
        if not links then
          links = {}
          for id in pairs(nodes) do links[id] = {} end
          for id, n in pairs(nodes) do
            for other, edge in pairs(n.links or {}) do
              if nodes[other] then
                local data = type(edge) == 'table' and edge or {}
                links[id][other], links[other][id] = data, data
              end
            end
          end
        end
        local centre = previous.pos or (nodes[from] and nodes[from].pos)
        for _, id in ipairs(unmergedNodes(from, p.wp, centre, nodes, links) or {}) do out[#out + 1] = id end
      end
      out[#out + 1], previous = p.wp, p
    end
  end
  local from, last = out[#out], path and path[#path]
  -- fixStartEnd clears a projected road node's wp but keeps its linkCount. Prefer that road point
  -- to the requested destination, which may sit beside the road or below it on a slope.
  for i = #(path or {}), 1, -1 do
    if path[i].wp ~= nil then break end
    if path[i].linkCount ~= nil then last = path[i]; break end
  end
  -- Inside the final edge the planner can project away both endpoint ids. Its two road points
  -- may still identify the forward part of the directed edge already confirmed beneath the car.
  local first = path and path[1]
  local anchored = not from and edgeFrom and edgeTo and first and first.pos
    and first.linkCount ~= nil and last and last.linkCount ~= nil
  if anchored then from = edgeFrom end
  local start = nodes and nodes[from]
  if start and last and not last.wp and last.pos then
    local a, p = start.pos, last.pos
    local best, errorSq = nil, 1 -- same 1 m positional tolerance as the stock planner's node merging
    for id, n in pairs(nodes) do
      local edge = M.edge(nodes, from, id)
      if (not anchored or id == edgeTo) and edge and (type(edge) ~= 'table' or ((edge.drivability or 1) > 0
        and (not edge.oneWay or edge.inNode == nil or edge.inNode == from))) then
        local dx, dy, dz = n.pos.x - a.x, n.pos.y - a.y, (n.pos.z or 0) - (a.z or 0)
        local lengthSq = dx * dx + dy * dy + dz * dz
        if lengthSq > 0 then
          local px, py, pz = p.x - a.x, p.y - a.y, (p.z or 0) - (a.z or 0)
          local t = (px * dx + py * dy + pz * dz) / lengthSq
          local ex, ey, ez = px - t * dx, py - t * dy, pz - t * dz
          local distanceSq = ex * ex + ey * ey + ez * ez
          local forward = true
          if anchored then
            local q = first.pos
            local qx, qy, qz = q.x - a.x, q.y - a.y, (q.z or 0) - (a.z or 0)
            local t0 = (qx * dx + qy * dy + qz * dz) / lengthSq
            forward = t0 >= 0 and t0 < t and (qx - t0 * dx)^2 + (qy - t0 * dy)^2 + (qz - t0 * dz)^2 < 1
          end
          if forward and t > 0 and t <= 1 and distanceSq < errorSq then best, errorSq = id, distanceSq end
        end
      end
    end
    if best then
      if anchored then out[1] = from end
      out[#out + 1] = best
    end
  end
  return out
end

-- Tests only (tools/autodrive_perf.py --ai-mph): drive at this speed (m/s) instead of the legal one.
M.speedOverride = nil

-- Pure: the vehicle Lua that sets its AI on a path of node ids (nil: off).
function M.aiCommand(ids, aggression, brake)
  local load = 'if not beamngEarth_autodrive then extensions.load("beamngEarth_autodrive") end; '
  if not ids then return load .. (brake and 'beamngEarth_autodrive.arrive()' or 'beamngEarth_autodrive.stop("disabled")') end
  local q = {}
  for i, id in ipairs(ids) do q[i] = string.format('%q', tostring(id)) end
  local speed = tonumber(M.speedOverride)
  return load .. 'local result = beamngEarth_autodrive.drive({' .. table.concat(q, ',') .. '}, '
    .. tostring(routeVersion) .. ', ' .. tostring(autoForce) .. ', '
    .. (speed and string.format('%.2f', speed) or 'nil') .. ', '
    .. string.format('%.2f', aggression or M.AUTO_AGGRESSION) .. '); '
    .. [[if result == 'waiting' then obj:queueGameEngineLua("require('beamngEarth/gps').retryAutodrive()") end]]
end

-- The car Autodrive drives was reset (vehicle autodrive.lua onReset): its path again at the next look (bug 364).
function M.onCarReset(id)
  local veh = auto and playerVeh()
  if veh and veh:getId() == id then M.retryAutodrive() end
end

function M.retryAutodrive()
  routedTo, autoForce = nil, true
end

-- Keep a terrain stop eligible for normal progress recovery, including a
-- completed local endpoint. A hold/reset is not evidence that the surface cleared.
function M.onAiSurfaceGap(id, active)
  local veh = auto and playerVeh()
  if veh and veh:getId()==id then surfaceGap=active==true end
end

function M.onAiRouteDone(id)
  local veh = auto and playerVeh()
  if not veh or veh:getId() ~= id then return end
  autoFinished = autoPath and autoPath[#autoPath]
  -- Completion leaves the stock AI in manual mode with no active route. Force a waypoint start,
  -- including when a compatible update was already queued before this notification arrived.
  M.retryAutodrive()
  lastCheck = -math.huge
end

function M.onAiSignalWait(id, waiting)
  local veh=auto and playerVeh()
  if veh and veh:getId()==id then
    signalWaitAt=waiting and os.clock() or nil
    signalWaitSince=waiting and (signalWaitSince or os.clock()) or nil
  end
end

local function holdAutodrive(veh, reason)
  if not autoBlocked then
    blockedAt = os.clock()
    veh:queueLuaCommand('if beamngEarth_autodrive then (beamngEarth_autodrive.hold or beamngEarth_autodrive.stop)() else ai.setMode("stop") end')
    -- bug 200: why the autodrive braked to a stop was silent (S4-11: a stop in the middle of a junction, the cause only
    -- guessed from chat). Say it once when the hold begins (autoBlocked gates it), so a stop that should not happen can
    -- be told from a legitimate wait (the graph loading, the world server away) in the log.
    if log then log('I', 'beamngEarth', 'autodrive: holding the car - ' .. (reason or 'reason not given')) end
  end
  autoBlocked, autoForce, routedTo = true, true, nil
end

-- Pure: the edge data between nodes a and b, or nil. The game keeps each edge on one of its nodes only once a
-- graph is loaded (map.lua convertToSingleSided): a path's step read as no edge half the time, and every rebuild
-- of the graph cut the AI's path to a node behind the car (Lauterbrunnen 2026-10-15).
function M.edge(nodes, a, b)
  local na, nb = nodes[a], nodes[b]
  if not (na and nb) then return nil end
  return (na.links and na.links[b]) or (nb.links and nb.links[a]) or nil
end

-- Pure: may the edge between a and b be driven from a to b (a one-way edge runs from its inNode)?
local function drivable(e, a)
  return not (type(e) == 'table' and e.oneWay and e.inNode ~= nil and e.inNode ~= a)
end

-- Pure: the nearest graph edge (from id, to id) running the car's way, within its local half-width
-- or the existing 8 m horizontal tolerance. Rank by distance including the edge's interpolated height when
-- pz is supplied, so an overlapping road above/below cannot win just because its centreline is closer in XY.
-- A supplied tolerance instead uses the inclusive search radius for approximate planned-route projections.
-- Where fork lanes overlap, retain an edge in the active path while the car is still inside its road width.
-- Outside that segment (including past either endpoint), fall back to the nearest eligible edge as usual.
function M.edgeUnder(nodes, px, py, hx, hy, pz, tolerance, path)
  local preferred = {}
  for i = 2, #(path or {}) do
    local a, b = path[i - 1], path[i]
    preferred[a] = preferred[a] or {}; preferred[b] = preferred[b] or {}
    preferred[a][b], preferred[b][a] = true, true
  end
  local best, bd, kept, kd, surface, sd = nil, math.huge, nil, math.huge, nil, math.huge
  local function try(from, to, e)
    local a, b = nodes[from] and nodes[from].pos, nodes[to] and nodes[to].pos
    if not (a and b) or not drivable(e, from) then return end
    local dx, dy = b.x - a.x, b.y - a.y
    local L = math.sqrt(dx * dx + dy * dy)
    if L > 0.1 and (dx * hx + dy * hy) / L > 0.5 then
      local along = ((px - a.x) * dx + (py - a.y) * dy) / (L * L)
      local t = math.max(0, math.min(1, along))
      local qx, qy = a.x + t * dx - px, a.y + t * dy - py
      local d = math.sqrt(qx * qx + qy * qy)
      local ra, rb = nodes[from].radius or 0, nodes[to].radius or 0
      if type(e) == 'table' then
        -- Edge-specific radii avoid borrowing the width of a wider road at a shared junction.
        local rIn, rOut = e.inRadius, e.outRadius
        if e.inNode == to then rIn, rOut = rOut, rIn end
        ra, rb = rIn or ra, rOut or rb
      end
      local reach = tolerance or math.max(8, ra + t * (rb - ra))
      local dz = pz and a.z and b.z and (a.z + t * (b.z - a.z) - pz) or 0
      local distanceSq = d * d + dz * dz
      if (d < reach or (tolerance and d == reach)) and distanceSq < bd then best, bd = { from, to }, distanceSq end
      -- The fallback tolerance must not select a nearby narrow road over the lane actually occupied.
      if not tolerance and along >= 0 and along <= 1 and d < ra + t * (rb - ra)
        and math.abs(dz) <= 2 and distanceSq < sd then surface, sd = { from, to }, distanceSq end
      if preferred[from] and preferred[from][to] and along >= 0 and along <= 1 and d < ra + t * (rb - ra)
        and math.abs(dz) <= 2 and distanceSq < kd then kept, kd = { from, to }, distanceSq end
    end
  end
  for id, n in pairs(nodes or {}) do
    for other, e in pairs(n.links or {}) do
      try(id, other, e)
      try(other, id, e)
    end
  end
  best = kept or surface or best
  if best then return best[1], best[2] end
end

-- Pure: every loaded road (a -> b, its segment) the car is on: running its way, within its own width and 2 m of height.
function M.edgesUnder(segs, px, py, hx, hy, pz, nodes)
  local out = {}
  for _, s in ipairs(segs) do
    local dx, dy = s[3] - s[1], s[4] - s[2]
    local L = math.sqrt(dx * dx + dy * dy)
    local way = dx * hx + dy * hy >= 0 and 1 or -1
    if L > 0.1 and (dx * hx + dy * hy) * way > 0.5 * L and s[6] * way >= 0 then
      local t = ((px - s[1]) * dx + (py - s[2]) * dy) / (L * L)
      if t >= 0 and t <= 1 then
        local side = math.abs((px - s[1]) * dy - (py - s[2]) * dx) / L
        local e = side < 20 and M.edge(nodes, s.a, s.b)
        if e then
          local ra, rb = nodes[s.a].radius or 0, nodes[s.b].radius or 0
          if type(e) == 'table' then
            local rIn, rOut = e.inRadius, e.outRadius
            if e.inNode == s.b then rIn, rOut = rOut, rIn end
            ra, rb = rIn or ra, rOut or rb
          end
          if side < ra + t * (rb - ra) and math.abs((s.za or 0) + t * ((s.zb or 0) - (s.za or 0)) - (pz or s.za or 0)) <= 2 then
            out[#out + 1] = { a = way > 0 and s.a or s.b, b = way > 0 and s.b or s.a, segment = s }
          end
        end
      end
    end
  end
  return out
end

-- Pure: join through the forward endpoint b of the edge a -> b beneath the car. BeamNG's manual-path AI
-- drives toward path[1] from the car's position; a is behind the car, not an initial segment hint.
-- If the planner starts beyond the junction, keep b so the AI does not cut across the corner.
function M.joinStart(ids, a, b, nodes)
  if not a or not b or #ids == 0 or ids[1] == b then return ids end
  local out, first = {}, 1
  if ids[1] == a then
    if ids[2] ~= b then return ids end -- the planner takes another direction: do not invent a detour
    first = 2
  else
    local e = nodes and M.edge(nodes, b, ids[1])
    if not e or not drivable(e, b) then return ids end
    for _, id in ipairs(ids) do
      if id == a or id == b then return ids end -- do not introduce a loop through a later route node
    end
    out[1] = b
  end
  for i = first, #ids do out[#out + 1] = ids[i] end
  return out
end

-- Only hand off paths connected to the directed segment under the car. A nearby parallel road is not a valid
-- starting point. No segment (off-road, wrong-way, or graph not loaded) means hold and try the planner again.
function M.connectedStart(ids, a, b, nodes)
  if not a or not b then return nil end
  local joined = M.joinStart(ids, a, b, nodes)
  if joined[1] ~= b then return nil end
  -- joinStart guards against added loops; revisiting these nodes in the planned route is valid.
  return joined
end

-- (debug) the AI's new paths: M.TRACE = true logs each with the car's position and its first nodes'
function M.trace(kind, ids, nodes, p)
  if not M.TRACE then return end
  local parts = {}
  for i = 1, math.min(5, #ids) do
    local n = nodes and nodes[ids[i]]
    parts[i] = n and string.format('%s(%.0f,%.0f)', tostring(ids[i]), n.pos.x, n.pos.y) or tostring(ids[i]) .. '(?)'
  end
  log('I', 'beamngEarth', string.format('gps %s at (%.0f,%.0f) t=%.1f: %d nodes %s', kind, p.x, p.y, os.clock(), #ids,
    table.concat(parts, ' ')))
end

-- The vehicles' copies of the graph: the game sends a new graph to each vehicle a frame or more after it goes in
-- (map.request), and the stock AI given a path on the new graph before then indexed a step missing from its copy
-- ('edgeData' nil in graphpath.lua getEdgePositions): the vehicle's Lua stopped and the car ran straight off the
-- road into a pole (Lauterbrunnen 2026-10-15, twice).
function M.onVehicleMapmgrUpdate(id)
  local m = rawget(_G, 'map')
  local gm = m and m.getMap and m.getMap()
  if id then vehGraph[id] = gm and gm.buildSerial end
  local veh = auto and playerVeh()
  if veh and veh:getId() == id then
    -- The stock AI discards its route on a new mapData object. Even an unchanged set of node ids needs a fresh
    -- lane-aware start. Schedule it immediately; the vehicle helper also checks its actual map identity.
    routedTo, lastCheck = nil, -math.huge
  end
end

function M.vehicleHasGraph(veh)
  local m = rawget(_G, 'map')
  local gm = m and m.getMap and m.getMap()
  local serial = gm and gm.buildSerial
  if serial == nil or not (veh and veh.getId) then return true end
  return vehGraph[veh:getId()] == serial
end

-- Exact pins for the projections already accepted by routeTarget. Position-based planner legs can snap
-- independently to overlapping roads; pinning their graph endpoints keeps the confirmed connection.
function M.targetNodes(a, b, target)
  if not a or not b or not target then return end
  local ids = { a, b }
  local function add(point)
    local s = point and point.segment
    if not s then return false end
    local id = (s[3] - s[1]) * point.dx + (s[4] - s[2]) * point.dy >= 0 and s.b or s.a
    if id ~= ids[#ids] then ids[#ids + 1] = id end
    return true
  end
  for _, via in ipairs(target.via or {}) do if not add(via.projection) then return end end
  if add(target.projection) then return ids end
end

local function driveArrowsPath(gm, nodes, target)
  local veh = playerVeh()
  if not veh or not gm.routePlanner then return end
  if not M.vehicleHasGraph(veh) then
    local now = os.clock()
    if not pathWait then
      pathWait = now
      veh:queueLuaCommand('mapmgr.requestMap()')     -- (answered only when its copy is out of date)
    end
    if now - pathWait >= M.GRAPH_WAIT_S then
      M.graphWaitsTimedOut = (M.graphWaitsTimedOut or 0) + 1
      holdAutodrive(veh, 'the road graph has not loaded in time')
      pathWait = now
      veh:queueLuaCommand('mapmgr.requestMap()')
    end
    routedTo = nil
    return -- never give a new-graph route to an old vehicle graph, even after the timeout
  end
  pathWait = nil
  local p, d = veh:getPosition(), veh:getDirectionVector()
  local hl = math.sqrt(d.x * d.x + d.y * d.y)
  local a, b
  if hl > 0.1 then
    -- A call before another argument yields only its first result in Lua: keep both edge endpoints.
    a, b = M.edgeUnder(nodes, p.x, p.y, d.x / hl, d.y / hl, p.z, nil, startPath or autoRoadPath)
  end
  local ids = M.pathNodes(gm.routePlanner.path, nodes, a, b)
  -- the planner's path can be older than the graph (planned before the last apply): a step that is no edge now
  -- disabled the AI's Lua (ai.lua getEdgeLaneConfig, Lauterbrunnen 2026-10-15). The valid part is driven and the
  -- route planned again at the next check
  local valid = M.validFrom(ids, 1, { nodes })
  local joined = M.connectedStart(valid, a, b, nodes)
  local pins = M.targetNodes(a, b, target)
  -- A connected prefix may still omit a turn and final edge stored only as positions.
  if #valid < #ids or not joined or (pins and valid[#valid] ~= pins[#pins]) then
    if pins then
      local ok, planner = pcall(require, '/lua/ge/extensions/gameplay/route/route')
      if ok then
        planner = planner()
        planner:setupPathMultiWaypoints(pins)
        local replacement = M.pathNodes(planner.path, nodes, a, b)
        local nextPin = 1
        for _, id in ipairs(replacement) do if id == pins[nextPin] then nextPin = nextPin + 1 end end
        local connected = M.connectedStart(replacement, a, b, nodes)
        if nextPin > #pins and connected and #M.validFrom(connected, 1, { nodes }) == #connected then
          ids, valid, joined = connected, connected, connected
          M.nodePlans = (M.nodePlans or 0) + 1
        end
      end
    end
  end
  if #valid < #ids then
    ids, routedTo = valid, nil
    M.pathCuts = (M.pathCuts or 0) + 1
  end
  ids = joined
  if not ids or #ids == 0 then holdAutodrive(veh, 'no drivable path from the server'); return end
  if #ids == 1 and ids[1] == autoFinished then
    local n = nodes[ids[1]]
    local dx, dy, dz = p.x - n.pos.x, p.y - n.pos.y, p.z - (n.pos.z or p.z)
    local reach = math.max(8, n.radius or 0)
    -- A late completion may follow an extension to a still-distant endpoint. Only hold at the reached one;
    -- a replacement map alone does not make that endpoint a usable continuation.
    if dx * dx + dy * dy + dz * dz <= reach * reach then
      holdAutodrive(veh, 'at the loaded end of the path, waiting for the rest of the route'); return
    end
  end
  veh:queueLuaCommand(M.aiCommand(ids))
  M.trace('path', ids, nodes, p)
  autoPath, autoSerial, stillSince = ids, graphSerial(), nil
  autoFork = target ~= nil and target.fork == true
  autoRoadPath = { a } -- the rear node is context only; the vehicle still drives toward b first
  for _, id in ipairs(ids) do autoRoadPath[#autoRoadPath + 1] = id end
  autoForce, autoBlocked, wrongWay = false, false, false
  -- A continuation gets its own progress window; waiting at the old endpoint was not a failed attempt.
  if autoFinished and not surfaceGap then progRemaining, progAt, stuckTries = nil, nil, 0 end
  autoFinished = nil
end

-- Pure: the index k of the path edge (ids[k] -> ids[k+1]) nearest (px, py) in nodes (positions), or nil.
function M.pathIndexAt(ids, nodes, px, py)
  local best, bd = nil, math.huge
  for k = 1, #ids - 1 do
    local a, b = nodes[ids[k]], nodes[ids[k + 1]]
    a, b = a and a.pos, b and b.pos
    if a and b then
      local dx, dy = b.x - a.x, b.y - a.y
      local L2 = dx * dx + dy * dy
      local t = L2 > 0 and math.max(0, math.min(1, ((px - a.x) * dx + (py - a.y) * dy) / L2)) or 0
      local qx, qy = a.x + t * dx - px, a.y + t * dy - py
      local d = qx * qx + qy * qy
      if d < bd then best, bd = k, d end
    end
  end
  return best
end

-- Pure: ids[k ..] as far as each step is an edge in every one of the graphs (lists of nodes tables).
function M.validFrom(ids, k, graphs)
  local out = { ids[k] }
  for i = k, #ids - 1 do
    for _, nodes in ipairs(graphs) do
      local e = M.edge(nodes, ids[i], ids[i + 1])
      if not e or not drivable(e, ids[i]) then return out end
    end
    out[#out + 1] = ids[i + 1]
  end
  return out
end

-- The road graph is about to be applied anew (navgraph.lua, before map.reset): what the AI's path needs to stay valid.
-- The stock AI keeps its path's node ids across the map change and crashed on a step that was no longer an edge
-- ('edgeData' nil in ai.lua planAhead: the vehicle's Lua disabled, the car stopped for good; I-70 2026-10-15).
function M.beforeGraph(oldNodes)
  if not auto or paused or not autoPath or not oldNodes then return nil end
  local veh = playerVeh()
  if not veh then return nil end
  local p = veh:getPosition()
  local k = M.pathIndexAt(autoPath, oldNodes, p.x, p.y)
  if not k then return nil end
  return { ids = M.validFrom(autoPath, k, { oldNodes }), full = #autoPath - k + 1 }
end

-- Autodrive's planned road from the car on, for other modules (the bridge guard): { { id, x, y, z }, .. , fork = bool },
-- the graph nodes still ahead in the world's coordinates, the first the end of the edge the car is on. The route's line
-- (M.route) is simplified and can lie nearer another branch past a fork; this is the branch itself. fork: the path ends
-- where it does because the route's own road from there is not loaded yet, whatever else is. nil without Autodrive or
-- before its first path.
function M.pathAhead()
  local m = rawget(_G, 'map')
  local nodes = m and m.getMap and m.getMap()
  nodes = nodes and nodes.nodes
  local ids = autoRoadPath      -- (with the rear node of the edge the path began on)
  local veh = auto and ids and nodes and playerVeh()
  if not veh then return nil end
  local p = veh:getPosition()
  local out = { fork = autoFork }
  for k = (M.pathIndexAt(ids, nodes, p.x, p.y) or 0) + 1, #ids do
    local n = nodes[ids[k]]
    if not n then out.fork = false; break end      -- (a newer graph without it: the rest is planned again in a moment)
    out[#out + 1] = { id = ids[k], x = n.pos.x, y = n.pos.y, z = n.pos.z }
  end
  return #out > 0 and out or nil
end

-- Do not reset the AI on its old map just before the new one arrives. An intact path can finish the handoff;
-- a cut path must stop until a connected replacement is available. The map acknowledgement schedules that start.
function M.afterGraph(keep, newNodes, moved)
  local veh = playerVeh()
  if not keep or not veh or not newNodes then return end
  if moved then M.graphMoves = (M.graphMoves or 0) + 1 end
  local ids = M.validFrom(keep.ids, 1, { newNodes })
  if #ids == keep.full and #ids == #keep.ids then
    M.graphUntouched = (M.graphUntouched or 0) + 1
  else
    holdAutodrive(veh, 'the road graph is reloading')
    M.graphKeeps = (M.graphKeeps or 0) + 1
  end
  autoSerial, routedTo, lastCheck = nil, nil, -math.huge
end

-- At speed the arrows come straight from the planned route's line (LINE_*), not the game's planner on our AI graph:
-- the graph is clipped to the terrain block and lags behind a fast car, so the planner found no road ahead (the
-- arrows pointed at the destination across the land) or re-planned on a stale graph, and they stopped following
-- for a while (the user, 2026-11-09: "if your going fast enough the gps routing can go crazy or stop updating"). The
-- path is a dense line along the route (heights from the ground below), set again every LINE_REBUILD_M; the planner
-- only trims it as the car passes. Also used whenever none of the route ahead is on the local graph. Not with
-- autodrive (the AI drives the graph's path).
-- The line's heights come from rays onto the collision loaded when it was set: a bridge deck or road tile that arrives
-- later (or a new terrain block) left the arrows on the old ground (in the river under a late deck, flat past the
-- block's edge) until the car had driven another LINE_REBUILD_M (the user at 130 mph, 2026-11-21: "the gps route also
-- struggles to keep up"). The line is set again when the ground changed (core.groundSerial: a collision rebuild or a
-- block commit), at most every CHECK_S like every other update.
M.LINE_MPS = 25         -- (56 mph)
M.LINE_M = 1500         -- m of route ahead
M.LINE_STEP_M = 15
M.LINE_REBUILD_M = 120
local function setLineArrows(e, s0, z0)
  local gm = rawget(_G, 'core_groundMarkers')
  if not gm or not gm.setPath or not gm.routePlanner then return false end
  local key = 'L' .. tostring(route and route.version) .. ':' .. math.floor(s0 / M.LINE_REBUILD_M)
  local c = core()
  local ground = c and c.groundSerial and c.groundSerial() or 0
  if key == lineKey and ground == lineGround and gm.endWP then return true end
  local pts = M.routeSlice(e, s0, s0 + M.LINE_M, M.LINE_STEP_M)
  if #pts < 2 then return false end
  local ray = rawget(_G, 'castRayStatic')
  local z, path = z0 or 0, {}
  for j = 1, #pts do
    local x, y = pts[j][1], pts[j][2]
    if ray then
      local ok, d = pcall(ray, vec3(x, y, z + 60), vec3(0, 0, -1), 200)
      if ok and d and d < 200 then z = z + 60 - d end
    end
    path[j] = vec3(x, y, z)
  end
  if not gm.endWP or not lineKey then         -- (the markers' state set up once, to a near point: cheap to plan)
    if not pcall(gm.setPath, path[2], { clearPathOnReachingTarget = false }) then return false end
  end
  local rp = gm.routePlanner
  if rp.clear then pcall(rp.clear, rp) end
  rp.path = rp.path or {}
  for j = 1, #path do rp.path[j] = { pos = path[j] } end
  for j = #rp.path, #path + 1, -1 do rp.path[j] = nil end
  if rp.calcDistance then pcall(rp.calcDistance, rp) end
  local total = e.cum[#e.x]
  M.addRest(rp, total - math.min(s0 + M.LINE_M, total))
  gm.endWP = { path[#path] }
  if gm.sendToApp then pcall(gm.sendToApp) end        -- (the minimap's and the navigation app's route line)
  if key == lineKey then M.lineRefreshes = (M.lineRefreshes or 0) + 1 end
  lineKey, lineGround, routedTo = key, ground, nil
  M.lineSets = (M.lineSets or 0) + 1
  return true
end

local arrowsSerial = nil
-- target: a vec3, or a list of them (waypoints along the route, then the target)
local function setArrows(key, target, tail, nodes, projections)
  local serial = graphSerial()
  if key == routedTo and serial == arrowsSerial then return end
  local gm = rawget(_G, 'core_groundMarkers')
  if not gm or not gm.setPath then return end
  if auto and route and not paused then
    local veh = playerVeh()
    local p, d = veh and veh:getPosition(), veh and veh:getDirectionVector()
    local hl = d and math.sqrt(d.x * d.x + d.y * d.y) or 0
    local a, b
    if hl > 0.1 then a, b = M.edgeUnder(nodes, p.x, p.y, d.x / hl, d.y / hl, p.z, nil, startPath or autoRoadPath) end
    if not b then
      -- (no road this way under the car: one that only goes the other way? The player must turn round, and is told so)
      wrongWay = hl > 0.1 and M.edgeUnder(nodes, p.x, p.y, -d.x / hl, -d.y / hl, p.z) ~= nil
      if veh and not autoBlocked and log then     -- once, as the hold begins: which edges are near, and why none served
        local near = M.nearEdges(M.edgeSegments(nodes), p.x, p.y, p.z, hl > 0.1 and d.x / hl or nil,
          hl > 0.1 and d.y / hl or nil, 3)
        local parts = {}
        for _, e in ipairs(near) do parts[#parts + 1] = string.format('%.1f m %s %+.1f m', e.d, e.lie, e.dz) end
        log('I', 'beamngEarth', string.format('autodrive: no road the route\'s way at (%.0f, %.0f); nearest edges %s',
          p.x, p.y, #parts > 0 and table.concat(parts, ', ') or '(none)'))
      end
      if veh then holdAutodrive(veh, wrongWay and 'no road the route\'s way under the car (a turn-round is needed)'
        or 'no road under the car on the route') end
      return
    end
    -- Pin the planner to the forward junction before the distant route waypoints. Otherwise it can choose a
    -- parallel road as its start, even though that road cannot be reached from the vehicle's current segment.
    local anchored = { b }
    if type(target) == 'table' and target[1] then
      for _, wp in ipairs(target) do anchored[#anchored + 1] = wp end
    else anchored[#anchored + 1] = target end
    target = anchored
  end
  if pcall(gm.setPath, target, { clearPathOnReachingTarget = false }) then
    routedTo, arrowsSerial = key, serial
    -- (not before the route is in: the AI would set off on its own way toward the destination)
    if auto and route ~= nil and not paused then pcall(driveArrowsPath, gm, nodes, projections) end    -- before the tail: the AI drives the graph part only
    if tail then pcall(appendTail, gm, tail.e, tail.s, tail.z) end
    return true
  end
end

-- brake is used only for arrival (and a car left behind); an ordinary toggle hands control straight back to the player.
-- quiet: the car's AI is off already (or the car gone), nothing is sent.
function M.setAutodrive(on, brake, quiet)
  on = on and true or false
  if on == auto then return auto end
  surfaceGap=false
  tunnelSince = nil
  autoSeen, blockedAt = nil, nil
  auto = on
  local ng = require('beamngEarth/navgraph')
  if ng.setAutodrive then ng.setAutodrive(on) end     -- (the graph reaches further ahead on fast roads)
  autoFinished = nil
  autoPath, autoRoadPath, autoSerial, stillSince, paused, pathWait = nil, nil, nil, nil, false, nil
  autoForce, autoBlocked, wrongWay = true, false, false
  signalWaitAt, signalWaitSince = nil, nil
  progRemaining, progAt, stuckTries = nil, nil, 0
  if on then
    autoId = idOf(playerVeh())
    routedTo = nil                       -- the arrows (and the AI's path) set again at the next check
    lastCheck = -math.huge
  else
    -- the car it was started on, also when the player is in another by now
    local get = autoId and rawget(_G, 'getObjectByID')
    local veh
    if get then veh = get(autoId) else veh = playerVeh() end
    autoId = nil
    if veh and not quiet then veh:queueLuaCommand(M.aiCommand(nil, nil, brake)) end
  end
  return auto
end
function M.autodrive() return auto end
-- Autodrive holds the car because the road ahead is not loaded (it comes with the next ground block: core.lua's commit
-- gate does not wait for the far scenery then).
function M.waitsForRoad() return auto and autoBlocked and not wrongWay end

local function tell(key, params, text)
  if log then log('I', 'beamngEarth', 'gps: ' .. text) end     -- (what the player was told, for their bug reports)
  if ui_message then pcall(ui_message, i18n.t(key, params, text), 6, 'beamngEarthGps') end
end

-- Why Autodrive ended by itself: its message, and what the car is told (brake: to a stop, then the player's; quiet: nothing).
local ENDS = {
  player = { 'navigation.autodrivePlayer', 'Autodrive off: you are driving', quiet = true },
  mode = { 'navigation.autodriveMode', 'Autodrive off: another AI mode was chosen', quiet = true },
  gone = { 'navigation.autodriveCar', 'Autodrive off: the car was changed', quiet = true },
  car = { 'navigation.autodriveCar', 'Autodrive off: the car was changed', brake = true },
  teleport = { 'navigation.autodriveTeleport', 'Autodrive off: the car was moved' },
  tunnel = { 'navigation.autodriveTunnel', 'Autodrive off: it cannot drive through the tunnel ahead yet. Please drive through it yourself', brake = true },
  bridge = { 'navigation.autodriveBridge', 'Autodrive off: the bridge ahead has not loaded', brake = true },
}
function M.endAutodrive(why)
  local e = ENDS[why]
  if not auto or not e then return false end
  M.setAutodrive(false, e.brake, e.quiet)
  tell(e[1], nil, e[2])
  return true
end

-- The player's own start (the maps' button, the radial menu, a key, "Manual" in the game's AI app): says where the car
-- drives to, or what is missing. Returns whether Autodrive is on.
function M.startAutodrive()
  if auto then return true end
  if not dest then
    tell('navigation.autodriveNeedsDestination', nil, 'Autodrive needs a GPS destination: set one on the BeamNG.Earth map')
    return false
  end
  if not playerVeh() then
    tell('navigation.autodriveNeedsCar', nil, 'Autodrive needs a car of your own')
    return false
  end
  M.setAutodrive(true)
  local to = chained and vias[1] or dest
  local name = type(to.name) == 'string' and to.name:find('%S') and to.name or nil     -- (a point on the map has '')
  tell('navigation.autodriveOn', { name = name or i18n.t('navigation.destination', nil, 'destination') },
    'Autodrive: driving to ' .. (name or 'destination') .. '. Brake, accelerate or steer to take over.')
  return auto
end
function M.toggleAutodrive()
  if not auto then return M.startAutodrive() end
  M.setAutodrive(false)
  tell('navigation.autodriveOff', nil, 'Autodrive off')
  return false
end

-- Chase / Follow (the game's AI app, target another player's car). Stock ai.lua chasePlan drives a straight line
-- cross-country ("offroad") when either car has no road under it (findBestRoad nil) or both are farther than their
-- road's radius + the car's width from it - which a target 2-4 km away (outside the car's navgraph) always is, so Chase
-- never follows the roads to a distant player (bugs 65; the user, 2026-12-28 "it is not following roads"). We route our
-- own car along the roads to the target instead (reusing Autodrive: it holds for the road, re-plans and recovers to the
-- road on its own), and hand back to stock Chase once both cars are on the graph, where stock does the close pursuit.

-- Pure: would stock chasePlan go "offroad" for these road facts (mirrors lua/vehicle/ai.lua chasePlan)? d1/d2 are the
-- distances of the own car / the target from their nearest road (nil = findBestRoad found none), r1/r2 the larger
-- radius of that road's two ends, w1/w2 the car widths. Offroad when either has no road, or both are off it.
function M.chaseOffroad(d1, r1, w1, d2, r2, w2)
  if d1 == nil or d2 == nil then return true end
  return d1 > (r1 or 0) + (w1 or 0) and d2 > (r2 or 0) + (w2 or 0)
end

-- Pure: what to do this check given stock would go offroad and whether we are already routing the chase.
--   'start'    - take over: route our car along the roads to the target
--   'keep'     - stay routing (re-target as the target moves)
--   'handback' - both cars are on the graph now: stop routing, let stock Chase do the close pursuit
--   'stock'    - stock Chase is fine (on the graph): leave it alone
function M.chaseAction(offroad, driving)
  if offroad then return driving and 'keep' or 'start' end
  return driving and 'handback' or 'stock'
end

-- Pure: ground distance in metres between two lat/lon (equirectangular, good over the few km of a chase).
function M.geoDist(lat1, lon1, lat2, lon2)
  local dlat = (lat2 - lat1) * 111320
  local dlon = (lon2 - lon1) * 111320 * math.cos(math.rad((lat1 + lat2) / 2))
  return math.sqrt(dlat * dlat + dlon * dlon)
end

-- The game's AI app (Vehicle AI, mode "Manual") has a "Target: Map" list of the road graph's node names, read once when
-- the app opens: empty here (our graph comes later and is another one every few hundred metres), and none of its nodes
-- would be the GPS destination. So "Manual" with no target of its own drives to the GPS destination: the vehicle looks
-- whether the AI got one from somebody else (another mod's path) and asks back (onAiNeedsTarget) when it did not.
function M.onAiModeChange(id, mode)
  local veh = playerVeh()
  if not veh or idOf(veh) ~= id then return end
  if mode == 'chase' or mode == 'follow' then
    -- the car watches its own AI target and tells us the road facts each check (onChaseRoad); updateChase drives
    veh:queueLuaCommand('if not beamngEarth_autodrive then extensions.load("beamngEarth_autodrive") end; '
      .. string.format('beamngEarth_autodrive.chaseBegin(%q)', mode))
    return
  end
  if auto or mode ~= 'manual' then return end
  veh:queueLuaCommand('if not beamngEarth_autodrive then extensions.load("beamngEarth_autodrive") end; '
    .. 'beamngEarth_autodrive.askTarget()')
end
function M.onAiNeedsTarget(id)
  if auto or idOf(playerVeh()) ~= id then return end
  M.startAutodrive()
end

-- From the car (autodrive.lua): the player took over ('player') or picked another AI mode ('mode'). A path sent before
-- this arrived may have started the AI again: the car is told once more (a no-op when it is off).
function M.onAiEnded(id, why)
  if auto and id ~= autoId then return end
  M.endAutodrive(why)
  local veh = playerVeh()
  if veh and idOf(veh) == id then
    veh:queueLuaCommand('if beamngEarth_autodrive then beamngEarth_autodrive.released() end')
  end
end

-- The game's hooks (core.lua): the player in another car (or on foot), the car deleted, or replaced / reloaded in place.
function M.onVehicleSwitched(_, new, player)
  if auto and autoId and (player == nil or player == 0) and new ~= autoId then M.endAutodrive('car') end
end
function M.onVehicleGone(id)
  if auto and id == autoId then M.endAutodrive('gone') end
end
function M.onTeleport() M.endAutodrive('teleport') end

-- core tells us the deck guard just set the car back (a rescue). The set-back is a teleport watchCar would otherwise
-- read as the player moving the car and end Autodrive; for RESCUE_KEEP_S we keep it instead and re-plan (bug 325 Part 3).
function M.onRescueMove() rescueMoveAt = os.clock() end

-- Pure: was the car moved (not driven) between two checks: `moved` m in `dt` s at no more than `speed` m/s?
function M.jumped(moved, dt, speed)
  return moved > M.JUMP_M + 1.5 * math.max(0, dt) * math.max(0, speed)
end

-- Each check: still the car Autodrive was started on, and where it drove to? In degrees: the origin may have moved.
local function watchCar(player, now)
  local id = idOf(playerVeh())
  if autoId and id ~= autoId then M.endAutodrive('car') return end
  autoId = autoId or id
  local v, was = math.sqrt((player.vx or 0) ^ 2 + (player.vy or 0) ^ 2), autoSeen
  if player.lat and player.lon and autoId then
    autoSeen = { lat = player.lat, lon = player.lon, speed = v, at = now }
    if was then
      local dy = (player.lat - was.lat) * 111320
      local dx = (player.lon - was.lon) * 111320 * math.cos(math.rad(player.lat))
      if M.jumped(math.sqrt(dx * dx + dy * dy), now - was.at, math.max(v, was.speed)) then
        if rescueMoveAt and now - rescueMoveAt <= M.RESCUE_KEEP_S then
          -- the deck guard set the car back (onto solid deck, short of the gap): not the player moving it. Keep
          -- Autodrive and re-plan from where it is now, so it goes on once the guard lets go (bug 325 Part 3).
          rescueMoveAt, autoForce = nil, true
        else
          M.endAutodrive('teleport')
          return
        end
      end
    end
  end
  if not autoBlocked then blockedAt = nil
  elseif blockedAt and now - blockedAt >= M.WAIT_TELL_S then
    blockedAt = false
    if wrongWay then
      tell('navigation.autodriveWrongWay', nil, 'Autodrive waits: the car faces against the traffic. Turn around or cross to the other side.')
    else
      tell('navigation.autodriveWaits', nil, 'Autodrive waits: no loaded road under the car or ahead yet')
    end
  end
end

local function approach(distance)
  if not auto or paused then return end
  local veh = playerVeh()
  if veh then veh:queueLuaCommand(string.format(
    'if beamngEarth_autodrive then beamngEarth_autodrive.approach(%.3f) end', distance)) end
end

local function damage(veh)
  local m = rawget(_G, 'map')
  local o = m and m.objects and m.objects[veh:getId()]
  return o and tonumber(o.damage) or 0
end

-- Autodrive kept going: the path given again when the graph was applied anew or the car stands still; paused while the
-- world server is away, ended when the car is wrecked.
local function autoKeep(nodes, now)
  if not auto then return end
  local veh = playerVeh()
  if not veh then return end
  if damage(veh) > M.AUTO_DAMAGE then
    M.setAutodrive(false)
    if ui_message then pcall(ui_message, i18n.t('navigation.damage', nil, 'Autodrive off: the car is damaged'), 6, 'beamngEarthGps') end
    return
  end
  local c = core()
  local ready = c and (c.autodriveReady or c.serverHealthy)
  local healthy = not ready or ready()
  if not healthy then
    if not paused then holdAutodrive(veh, 'the world server is away or the ground asked for is late') end
    paused, stillSince = true, nil
    progRemaining, progAt, stuckTries = nil, nil, 0 -- waiting for the world is not failed driving
    return
  elseif paused then
    paused, routedTo = false, nil         -- back: the path given again
    autoForce = true
  end
  local v = veh.getVelocity and veh:getVelocity()
  local speed = v and math.sqrt(v.x * v.x + v.y * v.y) or 0
  if speed >= 1 then surfaceGap, signalWaitSince = false, nil end
  if signalWaitAt and now-signalWaitAt<2 and not (signalWaitSince and now-signalWaitSince>M.SIGNAL_WAIT_MAX_S) then
    -- A signal stop is progress through traffic controls, not a stall. Require
    -- a fresh vehicle heartbeat so unloading/cancelling a helper cannot mask a failure.
    stillSince,progRemaining,progAt,stuckTries=nil,nil,nil,0
    creepSince = nil
  elseif speed < 1 then stillSince = stillSince or now else stillSince = nil end
  if speed >= 1 and speed < M.AUTO_CREEP_MS then creepSince = creepSince or now else creepSince = nil end
  local creeping = creepSince ~= nil and now - creepSince > M.AUTO_CREEP_S
  if creeping then
    creepSince, routedTo, autoForce = now, nil, true
    if log then log('I', 'beamngEarth', string.format('autodrive: only %.1f m/s for %d s, the path is given again', speed, M.AUTO_CREEP_S)) end
  end
  if pathWait and M.vehicleHasGraph(veh) then routedTo = nil end     -- the path that waited: given now
  if (autoPath and autoSerial ~= graphSerial()) or (stillSince and now - stillSince > M.AUTO_STALL_S) then
    routedTo = nil
  end
  if autoBlocked then routedTo = nil end
  if stillSince and now - stillSince > M.AUTO_STALL_S then autoForce = true end
end

M.RECOVER_RAY_UP_M = 3.5    -- m over the chosen edge's graph height the recovery's ground ray starts (under a bridge's
                            -- clearance; the graph's height is within ~1.5 m of the drawn road, decks included)
M.DECK_RAY_TOL_M = 1.5      -- m: a submerged ray surface this near the graph edge's height is a tunnel deck (at road
                            -- level), not the harbour floor well below it (bug 364)

-- Pure: the edge a recovery puts the car on near (x, y), the route's point ahead (heading hx2, hy2), the car's route
-- position (rx, ry, heading hx, hy) at height pz, ahead m along the route: of the edges within ON_GRAPH_M drivable that
-- way, one the graph joins to the car's road (its route position's edge in 3D) within ahead + 2 ON_GRAPH_M, the
-- nearest in 3D; none joined: the nearest in 3D. Returns nearestEdge3's.
function M.recoverPick(segs, rx, ry, hx, hy, x, y, hx2, hy2, pz, ahead)
  local within = function(_, dsq) return dsq <= M.ON_GRAPH_M ^ 2 end
  local _, _, here = M.nearestEdge3(segs, rx, ry, pz, hx, hy, within)
  if here and math.abs(here.z - pz) <= 4 then
    local links = M.routeLinks(segs)
    local limit = (ahead or M.AUTO_RECOVER_M) + 2 * M.ON_GRAPH_M
    local d, z, bp = M.nearestEdge3(segs, x, y, pz, hx2, hy2, function(point, dsq)
      return dsq <= M.ON_GRAPH_M ^ 2 and M.routeConnected(links, here, point, limit)
    end)
    if bp then return d, z, bp end
  end
  return M.nearestEdge3(segs, x, y, pz, hx2, hy2, within)
end

-- Pure: centre the body in a legal lane, rather than the road's centre line.
-- Narrow lanes may share the centre line, but the whole body must still fit on the road.
function M.recoveryOffset(nodes, point, halfWidth, rightHandDrive)
  local s = point.segment
  local a, b = nodes[s.a], nodes[s.b]
  local edge = M.edge(nodes, s.a, s.b)
  local ra, rb = edge.inRadius, edge.outRadius
  if edge.inNode == s.b then ra, rb = rb, ra end
  local radius = (ra or a.radius or 0) * (1-point.t) + (rb or b.radius or 0) * point.t
  if radius < halfWidth then return nil end
  local from = (b.pos.x-a.pos.x)*point.dx + (b.pos.y-a.pos.y)*point.dy >= 0 and s.a or s.b
  local lanes = edge.lanes
  if lanes and edge.inNode and edge.inNode ~= from then
    lanes = lanes:reverse():gsub('[+-]', function(c) return c == '+' and '-' or '+' end)
  end
  lanes = lanes or (edge.oneWay and '+' or (rightHandDrive and '+-' or '-+'))
  local best
  for i = 1, #lanes do if lanes:sub(i,i) == '+' then
    local offset = -radius + (i-.5)*2*radius/#lanes
    if not best or math.abs(offset) < math.abs(best) then best = offset end
  end end
  local room = radius-halfWidth
  return best and math.max(-room, math.min(room, best))
end

-- Pure: the route's next ferry not yet behind distance s along the route as drawn: from, to (m along it), name; or nil.
-- ferries: the server's {{from, to, name}...} along its route of dist m; total: the drawn route's length (its
-- simplified points: the spans are scaled to it).
function M.ferryAhead(ferries, dist, total, s)
  if type(ferries) ~= 'table' then return nil end
  local k = (tonumber(dist) or 0) > 0 and total and total > 0 and total / dist or 1
  for _, f in ipairs(ferries) do
    local a, b = tonumber(f[1]), tonumber(f[2])
    if a and b and b * k > s then return a * k, b * k, f[3] end
  end
  return nil
end

-- Pure: should the autodrive stop at distance s (the next ferry's terminal FERRY_STOP_M ahead or nearer, or on it)?
function M.ferryStop(ferries, dist, total, s)
  local a = M.ferryAhead(ferries, dist, total, s)
  return a ~= nil and s >= a - M.FERRY_STOP_M
end

-- Pure: how far ahead of distance s along route e (x, y, cum) it enters one of the tunnel stretches lines, at most reach
-- (0 in one); nil without one. Only a stretch along the route counts, not one crossing under it.
function M.tunnelAhead(e, lines, s, reach)
  if type(lines) ~= 'table' or #lines == 0 then return nil end
  local here = M.routeSlice(e, s, s, 5)[1]
  local x0, y0 = here[1], here[2]
  local near = {}
  for _, l in ipairs(lines) do
    local r = reach + 10
    if math.min(l[1], l[3]) <= x0 + r and math.max(l[1], l[3]) >= x0 - r
      and math.min(l[2], l[4]) <= y0 + r and math.max(l[2], l[4]) >= y0 - r then near[#near + 1] = l end
  end
  if #near == 0 then return nil end
  local pts = M.routeSlice(e, s, s + reach + 5, 5)
  for k = 1, #pts - 1 do
    local x, y = pts[k][1], pts[k][2]
    local hx, hy = pts[k + 1][1] - x, pts[k + 1][2] - y
    local hl = math.sqrt(hx * hx + hy * hy)
    for _, l in ipairs(near) do
      local dx, dy = l[3] - l[1], l[4] - l[2]
      local ll = math.sqrt(dx * dx + dy * dy)
      if ll > 0.1 and hl > 0.1 and math.abs(dx * hx + dy * hy) > 0.9 * ll * hl then
        local t = ((x - l[1]) * dx + (y - l[2]) * dy) / (ll * ll)
        local side = math.abs((x - l[1]) * dy - (y - l[2]) * dx) / ll
        if t >= -2.5 / ll and t <= 1 + 2.5 / ll and side <= 8 then return (k - 1) * 5 end
      end
    end
  end
  return nil
end

-- Pure: the recovery's target distance (want, from here) kept FERRY_STOP_M short of the next ferry; nil when that is
-- not ahead of here (the car at its terminal already: the recovery would set it over the water).
function M.recoverLimit(ferries, dist, total, here, want)
  local a = M.ferryAhead(ferries, dist, total, here)
  if not a then return want end
  local s = math.min(want, a - M.FERRY_STOP_M)
  if s <= here then return nil end
  return s
end

-- Is (x, y) with the ground at groundZ under the sea (its surface more than WET_M over the ground)?
function M.wetAt(x, y, groundZ)
  local ok, sea = pcall(require, 'beamngEarth/sea')
  local surface = ok and sea.surfaceAt and sea.surfaceAt(x, y) or nil
  return surface ~= nil and groundZ ~= nil and surface - groundZ > M.WET_M
end

-- Pure: should a recovery at (x, y) be refused as open water? The recovery's ground ray (castRayStatic) finds the terrain
-- too, not only roads, so a surface under the sea is not itself a road -- on the open harbour floor the ray finds the
-- floor. A harbour tunnel's deck is below the sea yet dry to drive on, so the car may be set down under the sea only onto
-- such a deck: when the ray found a surface (onStatic), the point is inside a tunnel we know (inTunnel, api.inTunnel),
-- AND that surface sits at the graph edge's height (atEdge, within DECK_RAY_TOL_M -- the deck is at road level, the
-- harbour floor well below). Any other point under the sea -- open water, or a tunnel whose deck tile has not come, so
-- the ray finds the ground under or over it -- is refused, as wetAt alone did.
function M.recoverWet(onStatic, inTunnel, atEdge, x, y, groundZ)
  return M.wetAt(x, y, groundZ) and not (onStatic and inTunnel and atEdge)
end

-- The car put back on the road AUTO_RECOVER_M ahead along route e (from segment i, fraction t): on the graph edge nearest
-- that point that may be driven the route's way, facing that way, on the ground. Returns true when it was placed.
recoverAhead = function(e, nodes, i, t)
  local veh = playerVeh()
  -- (never another player's car the camera is on in BeamMP)
  if not veh or not require('beamngEarth/simhold').own(veh) then return false end
  local n = #e.x
  local s = math.min(e.cum[i] + t * (e.cum[i + 1] - e.cum[i]) + M.AUTO_RECOVER_M, e.cum[n])
  -- (never on or past a ferry: short of its terminal, none if the car is there already)
  s = route and M.recoverLimit(route.ferries, route.dist, e.cum[n], e.cum[i] + t * (e.cum[i + 1] - e.cum[i]), s) or nil
  if not s then return false end
  local k = i
  while k < n - 1 and e.cum[k + 1] < s do k = k + 1 end
  local seg = e.cum[k + 1] - e.cum[k]
  local f = seg > 0 and (s - e.cum[k]) / seg or 0
  local x, y = e.x[k] + f * (e.x[k + 1] - e.x[k]), e.y[k] + f * (e.y[k + 1] - e.y[k])
  -- Height-aware (nearestEdge3, from the car's height): in 2D the nearest edge to the route's point can be a road
  -- under a viaduct or over a cutting. Edges the graph joins to the car's own road within the recovery's reach first
  -- (the carriageway it is stuck on, M.recoverPick), the nearest in 3D only when none is.
  local p = veh:getPosition()
  local hx, hy = e.x[i + 1] - e.x[i], e.y[i + 1] - e.y[i]
  local rx, ry = e.x[i] + t * hx, e.y[i] + t * hy
  local d, z, bp = M.recoverPick(M.edgeSegments(nodes), rx, ry, hx, hy, x, y, e.x[k + 1] - e.x[k], e.y[k + 1] - e.y[k],
    p.z, s - (e.cum[i] + t * (e.cum[i + 1] - e.cum[i])))
  if not bp or d > M.ON_GRAPH_M then return false end
  -- (never where the road tile has not come: a bridge there is not built yet, only the ground or water under it)
  local c = core()
  if c and c.roadLoadedAt and not c.roadLoadedAt(bp.x, bp.y) then return false end
  local hl = math.sqrt(bp.dx * bp.dx + bp.dy * bp.dy)
  if hl < 1e-6 then return false end
  local half = veh:getSpawnWorldOOBB():getHalfExtents()
  local rules = require('beamngEarth/navgraph').rules or {}
  local offset = M.recoveryOffset(nodes, bp, math.abs(half.x), rules.rightHandDrive)
  if not offset then return false end
  -- in a legal lane (PR #1282), on the ground under it looked for from just over the chosen edge's height (#1395: from
  -- 40 m up the ray found a bridge over that road first and the car was set down on the bridge instead)
  local pos = vec3(bp.x + bp.dy / hl * offset, bp.y - bp.dx / hl * offset, z + 2)
  local ray = rawget(_G, 'castRayStatic')
  local hit = ray and ray(vec3(pos.x, pos.y, z + M.RECOVER_RAY_UP_M), vec3(0, 0, -1), M.RECOVER_RAY_UP_M + 8)
  local onStatic = hit and hit < M.RECOVER_RAY_UP_M + 8     -- the ray found a surface (the terrain too, not only roads)
  local surface = onStatic and (z + M.RECOVER_RAY_UP_M - hit) or nil
  if onStatic then pos.z = surface + math.abs(half.z) + 0.3 end
  -- under the sea the car may be set down only onto a tunnel's deck: a surface was found, the point is in a tunnel we
  -- know, and that surface is at the graph edge's height (the deck's), not the harbour floor well below it (bug 364)
  local inTunnel = false
  if onStatic then
    local okApi, api = pcall(require, 'beamngEarth/api')
    inTunnel = okApi and type(api.inTunnel) == 'function' and api.inTunnel(pos.x, pos.y, surface + 1) == true
  end
  local atEdge = onStatic and math.abs(surface - z) <= M.DECK_RAY_TOL_M
  if M.recoverWet(onStatic, inTunnel, atEdge, pos.x, pos.y, surface or z) then
    log('W', 'beamngEarth', string.format('autodrive: no recovery into the water at (%.0f, %.0f)', pos.x, pos.y))
    return false
  end
  local core = rawget(_G, 'beamngEarth_core')
  if core and core._resetWhy then core._resetWhy('Autodrive recovery') end
  local ok = pcall(spawn.safeTeleport, veh, pos, quatFromDir(vec3(bp.dx / hl, bp.dy / hl, 0), vec3(0, 0, 1)), nil, nil,
    false, true, true)
  autoSeen = nil          -- (our own move: not a teleport of the player's, watchCar)
  if ok then log('I', 'beamngEarth', string.format('autodrive: no progress, the car put on the route ahead at (%.0f, %.0f)',
    pos.x, pos.y)) end
  return ok
end

-- Ask for the route (again)? route: the planned one, false (the last request failed) or nil (none asked yet); since:
-- s since the last request; fails: requests failed in a row. Pure.
function M.retryRoute(route, since, fails)
  if route == nil then return true end
  if route ~= false then return false end
  return since >= math.min(M.ROUTE_RETRY_MAX_S, M.ROUTE_RETRY_S * 2 ^ math.max(0, (fails or 1) - 1))
end

-- Arrived? dist: straight to the destination; left: the planned route still ahead along it (nil: no route); off: the
-- car's distance from the route. On a route: its end reached (within ROUTE_ARRIVE_M along it, on it), or the
-- destination reached away from the route (driven to across a car park). Pure.
function M.arrived(dist, left, off)
  if left == nil then return dist < M.ARRIVE_M end
  if left < M.ROUTE_ARRIVE_M and off < M.ARRIVE_M then return true end
  return dist < M.ARRIVE_M and off > M.ARRIVE_M
end

-- Driving back along the route? least: the least remaining distance seen (nil: none yet), remaining: now, speed: the
-- car's (m/s). -> backtracking, the least remaining to keep. Pure.
function M.backtracking(least, remaining, speed)
  if not least or remaining < least then return false, remaining end
  return remaining - least > M.BACKTRACK_M and speed > M.BACKTRACK_MPS, least
end

-- A message or an API event, fired after this check (flushEvents): a listener may set or clear the GPS then without
-- pulling the state from under the check, and what it set stays (tq257, Codex r250b P2 #4).
local events = {}
local function defer(kind, a, b) events[#events + 1] = { kind, a, b } end
local function flushEvents()
  if #events == 0 then return end
  local q = events
  events = {}
  for _, ev in ipairs(q) do
    if ev[1] == 'message' then
      if ui_message then pcall(ui_message, ev[2], 5, 'beamngEarthGps') end
    else
      local api = rawget(_G, 'beamngEarth_api')
      if api and api._event then pcall(api._event, ev[2], ev[3]) end
    end
  end
end

-- Every check (anchor: the current geodesy anchor; player: {x, y, lat, lon}): the route kept to the destination.
local function step(anchor, player)
  if not dest or not anchor or not player then return end
  local now = os.clock()
  if now - lastCheck < M.CHECK_S then return end
  lastCheck = now
  if auto then watchCar(player, now) end
  local physicsRunning = not be or ((not be.getPhysicsRunning or be:getPhysicsRunning())
    and (not be.getEnabled or be:getEnabled()))
  if not physicsRunning then
    -- Paused wall time is not a stall; resume with a fresh progress window.
    stillSince, progRemaining, progAt, stuckTries = nil, nil, nil, 0
    if blockedAt then blockedAt = now end
  end
  -- the planned route: asked once (and on re-routes), taken when it arrives
  if pendingId and avoidHighways() ~= routedAvoid then       -- (the setting changed: that answer is the old one's)
    local c = core()
    if c and c.takeRoute then c.takeRoute(pendingId) end
    pendingId = nil
  end
  if pendingId then
    local c = core()
    local r = c and c.takeRoute and c.takeRoute(pendingId)
    if r then
      pendingId = nil
      if r.points and #r.points >= 2 and (tonumber(r.dist) or 0) >= 1 then
        routeVersion = routeVersion + 1
        route = { points = r.points, dist = r.dist, dur = r.dur, version = routeVersion, elev = r.elev, legs = r.legs,
        avoided = r.avoided, steps = r.steps, ferries = type(r.ferries) == 'table' and #r.ferries > 0 and r.ferries or nil }
        if route.ferries then
          local f = route.ferries[1]
          defer('message', i18n.t('navigation.ferry', { name = (f[3] and f[3] ~= '') and f[3] or '-' },
            'The route takes a ferry (' .. ((f[3] and f[3] ~= '') and f[3] or '-') .. '): the autodrive stops at its terminal'))
        end
        routeError, enu, routedTo, leastRemaining, routeFails = nil, nil, nil, nil, 0
        progress, progressS = 1, nil       -- (the car's place on the old route is not one on this one)
        autoForce = true
      else
        routeError = r.error or 'no route'
        routeFails = routeFails + 1
        if not route then route = false end
      end
    elseif now - lastRequest > 30 then
      pendingId = nil                      -- no answer: try again below
    end
  elseif avoidHighways() ~= routedAvoid or M.retryRoute(route, now - lastRequest, routeFails) then
    requestRoute(player)
  end

  -- the next waypoint of a through route reached: passed on (the route through it stays; re-routes leave it out)
  while not chained and vias[1] do
    local wx, wy = anchor:geodeticToEnu(vias[1].lat, vias[1].lon, 0)
    if math.sqrt((wx - player.x) ^ 2 + (wy - player.y) ^ 2) >= M.ARRIVE_M then break end
    local w = table.remove(vias, 1)
    changed()
    defer('message', i18n.t('navigation.waypoint', { name = w.name or i18n.t('navigation.waypointReached', nil, 'reached') }, 'Waypoint: ' .. (w.name or 'reached')))
    defer('event', 'waypointReached', { lat = w.lat, lon = w.lon, name = w.name, left = #vias })
  end
  local stop = chained and vias[1] or nil     -- the maps' queue: its first stop is this leg's end, arrived as a destination
  local goal = stop or dest
  local tx, ty = anchor:geodeticToEnu(goal.lat, goal.lon, 0)
  local dx, dy = tx - player.x, ty - player.y
  local dist = math.sqrt(dx * dx + dy * dy)
  info = { dist = dist, bearing = M.bearing(player.x, player.y, tx, ty), remaining = dist }
  local ahead = not stop and #vias > 0   -- (a through route's waypoint still ahead: not arrived, steered toward it)
  if ahead then tx, ty = anchor:geodeticToEnu(vias[1].lat, vias[1].lon, 0) end
  local function arrive()
    if stop then          -- the queue's stop reached: the one move to the next entry (planned at the next check)
      table.remove(vias, 1)
      chained = #vias > 0
      defer('message', i18n.t('navigation.stopReached', { name = stop.name or i18n.t('navigation.waypointReached', nil, 'reached') }, 'Stop: ' .. (stop.name or 'reached')))
      defer('event', 'waypointReached', { lat = stop.lat, lon = stop.lon, name = stop.name, left = #vias })
      if auto then M.setAutodrive(false, true) end   -- (stopped there with the brakes, as at the destination)
      clearArrows()       -- (its arrows go with it: the next leg may get no plan and no graph node to set new ones)
      newLeg()
      changed()
      return
    end
    defer('message', i18n.t('navigation.arrived', { name = dest.name or i18n.t('navigation.destination', nil, 'destination') }, 'Arrived: ' .. (dest.name or 'destination')))
    defer('event', 'routeArrived', { lat = dest.lat, lon = dest.lon, name = dest.name })   -- (other mods' jobs end here)
    -- Finish with the stock brakes and parking brake rather than releasing the controls and coasting.
    -- Manual cancellation still releases control immediately; a local path ending is not arrival.
    if auto then M.setAutodrive(false, true) end
    M.clear()
  end
  if not route and not ahead and dist < M.ARRIVE_M then arrive() return end
  local m = rawget(_G, 'map') and map.getMap and map.getMap()
  local nodes = m and m.nodes
  if physicsRunning then autoKeep(nodes, now) end

  if route then
    local e = toEnu(anchor)
    local n = #e.x
    local vx, vy = player.vx or 0, player.vy or 0
    local i, t, off = M.routePosition(e.x, e.y, e.cum, player.x, player.y, vx, vy, progressS, progress - 5,
      progress + 400)
    if off > M.OFF_ROUTE_M then
      i, t, off = M.routePosition(e.x, e.y, e.cum, player.x, player.y, vx, vy, progressS, 1, n)
    end
    progress = i
    progressS = e.cum[i] + t * (e.cum[i + 1] - e.cum[i])
    local remaining = e.cum[n] - (e.cum[i] + t * (e.cum[i + 1] - e.cum[i]))
    info.remaining = remaining + off
    info.off = off
    if not ahead and M.arrived(dist, remaining, off) then arrive() return end
    local speed = math.sqrt(vx * vx + vy * vy)
    local back
    back, leastRemaining = M.backtracking(leastRemaining, info.remaining, speed)
    if back and not pendingId and now - lastRequest > M.REROUTE_S then
      leastRemaining = nil
      requestRoute(player)
    end
    if route.dist and route.dist > 0 and route.dur then info.eta = route.dur * remaining / route.dist end
    if off > M.OFF_ROUTE_M and not pendingId and now - lastRequest > M.REROUTE_S then requestRoute(player) end
    local tg
    if auto then
      local differentRoadLoaded, beside
      if nodes then tg, differentRoadLoaded, beside = routeTarget(e, nodes, i, t) end
      -- Standing before a tunnel that is not in the graph, no path past its portal: the player's.
      local before
      if speed < 1 and not paused and physicsRunning and not (signalWaitAt and now - signalWaitAt < 2) then
        local ok, ng = pcall(require, 'beamngEarth/navgraph')
        before = M.tunnelAhead(e, ok and ng.tunnelLines and ng.tunnelLines(), progressS, M.TUNNEL_STOP_M)
        if before and tg and tg.s > progressS + before + M.ON_GRAPH_M then before = nil end
      end
      tunnelSince = before and (tunnelSince or now) or nil
      if tunnelSince and now - tunnelSince >= M.TUNNEL_WAIT_S then M.endAutodrive('tunnel') return end
      -- Beside the route on a road of its own it makes progress, and no path leads back: noticed here only.
      if tg and beside and off >= M.BESIDE_M and speed >= 2 and not paused and physicsRunning then
        besideSince = besideSince or now
        if now - besideSince >= M.BESIDE_S then
          besideSince = nil
          if recoverAhead(e, nodes, i, t) then
            M.autoRecoveries = (M.autoRecoveries or 0) + 1
            routedTo, progRemaining, autoForce = nil, nil, true
            return
          end
        end
      else besideSince = nil end
      if not tg then
        local veh = playerVeh()
        -- bug 200 (S4-11): the car braked to a stop in the middle of a junction with no reason in the log. This is the
        -- silent case - no target ahead on the loaded graph, so often a fork/junction or the next road not loaded yet.
        if veh then holdAutodrive(veh, string.format(
          'no route ahead on the loaded graph (a junction or fork, or the next road not loaded; off %.0f m, %.0f m to go)',
          off or -1, (info and info.remaining) or -1)) end
        heldSince = (speed < 1 and physicsRunning and not paused) and (heldSince or now) or nil
        if heldSince and M.heldReroute(now - heldSince, off, now - lastRequest, pendingId) then
          heldSince = nil
          M.heldReroutes = (M.heldReroutes or 0) + 1
          requestRoute(player)
        end
        -- A graph cut needs time to load. On another road beside an already loaded route, retain recovery.
        if not differentRoadLoaded then
          progRemaining, progAt, stuckTries = nil, nil, 0
          return
        end
      end
    end
    if auto and M.ferryStop(route.ferries, route.dist, e.cum[n], e.cum[i] + t * (e.cum[i + 1] - e.cum[i])) then
      M.setAutodrive(false, true)       -- (at a ferry's terminal: no driving into the water; the player takes it on)
      defer('message', i18n.t('navigation.ferryStop', nil, 'Autodrive off: the route takes a ferry here'))
      return
    end
    if auto and not paused and physicsRunning then
      if not progRemaining or info.remaining < progRemaining - M.AUTO_PROGRESS_M then
        if progRemaining then stuckTries = 0 end
        progRemaining, progAt = info.remaining, now
      -- A completed path waits for streaming, but an unreachable loaded continuation still needs recovery.
      elseif (surfaceGap or not autoFinished or not tg) and now - progAt > M.AUTO_NOPROGRESS_S then
        stuckTries = stuckTries + 1
        if stuckTries >= 2 then         -- the path given again did not help: onto the route ahead
          stuckTries = 0
          if nodes and recoverAhead(e, nodes, i, t) then M.autoRecoveries = (M.autoRecoveries or 0) + 1 end
        end
        routedTo, progRemaining = nil, nil          -- planned and given again at this check
        autoForce = true
        M.noProgressReplans = (M.noProgressReplans or 0) + 1
      end
    end
    if tg then heldSince = nil end
    if auto and not tg then return end -- recovery may retry; never drive a destination-nearest fallback
    local hereS = e.cum[i] + t * (e.cum[i + 1] - e.cum[i])
    if not auto and speed >= M.LINE_MPS and setLineArrows(e, hereS, player.z) then return end
    tg = tg or (nodes and routeTarget(e, nodes, i, t))
    if not tg and not auto and setLineArrows(e, hereS, player.z) then return end
    lineKey = nil                       -- (back on the planner's arrows: set again by setArrows)
    if tg then
      -- set again only when the target moved on by a good stretch (each setPath re-plans the arrows)
      -- only forward (the farthest point on the graph flickered between two 150 m steps, every second a new path
      -- and the AI re-planning: Fells Point 2026-10-14), unless the old target is about reached
      local here = e.cum[i] + t * (e.cum[i + 1] - e.cum[i])
      local keep = targetS and type(routedTo) == 'string' and routedTo:sub(1, 1) == 'r'
        and tg.s < targetS + M.RETARGET_M and targetS > here + 2 * M.RETARGET_M
      local key = tg.final and 'final' or (keep and routedTo) or ('r' .. math.floor(tg.s / M.RETARGET_M))
      local wps = {}
      for _, w in ipairs(tg.via or {}) do wps[#wps + 1] = vec3(w.x, w.y, w.z) end
      wps[#wps + 1] = vec3(tg.x, tg.y, tg.z)
      if setArrows(key, wps, not tg.final and { e = e, s = tg.s, z = tg.z } or nil, nodes, tg) then targetS = tg.s end
      if not ahead and tg.final then approach(remaining) end
      return
    end
  end
  -- no planned route (yet, or offline), or none of it on the local graph: toward the destination
  local id, pos, nd = M.pickNode(nodes, tx, ty)
  if not id then return end
  local final = nd <= M.FINAL_M
  setArrows(final and 'final' or id, final and vec3(tx, ty, pos.z) or vec3(pos.x, pos.y, pos.z), nil, nodes)
  if not ahead and final then approach(dist) end
end

-- The chase the car last reported: its mode, the AI's target id, whether stock would go offroad, and when (os.clock).
local chase = nil
local chaseDriving = false   -- we are routing an AI chase/follow through Autodrive
local chaseSaved = nil       -- the user's GPS { dest, vias, chained } kept while we drive a chase (false: none)
local chaseDestLL = nil      -- { lat, lon } we last routed to (re-plan only when the target moves this far)
M.CHASE_STALE_S = 1.5        -- the car stopped reporting (mode left chase/follow, or the target is gone): stop
M.CHASE_RETARGET_M = 150     -- re-plan to the target once it has moved this far

-- The car's report of its chase: the road facts stock chasePlan would see (onChaseRoad from autodrive.lua each check).
function M.onChaseRoad(id, mode, targetId, d1, r1, w1, d2, r2, w2)
  if idOf(playerVeh()) ~= id then return end
  if mode ~= 'chase' and mode ~= 'follow' then return end
  chase = { mode = mode, targetId = tonumber(targetId), at = os.clock(),
    offroad = M.chaseOffroad(tonumber(d1), tonumber(r1), tonumber(w1), tonumber(d2), tonumber(r2), tonumber(w2)) }
end
function M.onChaseEnded(id)
  if id and idOf(playerVeh()) ~= id then return end
  chase = nil
end

-- The target's place now, in the current anchor frame -> lat, lon (nil: the car is not loaded here).
local function chaseTargetGeo(anchor, targetId)
  local get = rawget(_G, 'getObjectByID')
  local o = get and targetId and get(targetId)
  local p = o and o.getPosition and o:getPosition()
  if not (p and anchor and anchor.worldToGeodetic) then return nil end
  local lat, lon = anchor:worldToGeodetic(p.x, p.y, p.z or 0)
  if type(lat) == 'number' and type(lon) == 'number' then return lat, lon end
end

-- Stop routing a chase: give the user's own GPS route back (or clear), and on a handback tell the car to resume stock
-- Chase on its target for the close pursuit.
local function endChaseDrive(handback)
  if not chaseDriving then return end
  chaseDriving = false
  if auto then M.setAutodrive(false, nil, true) end   -- quiet: no stop command (the handback command follows)
  dest, route, routeError, pendingId, enu, info = nil, nil, nil, nil, nil, nil
  if chaseSaved then dest, vias, chained = chaseSaved.dest, chaseSaved.vias, chaseSaved.chained
  else vias, chained = {}, false end
  chaseSaved, chaseDestLL = nil, nil
  clearArrows(); changed()
  if handback and chase then
    local veh = playerVeh()
    if veh and idOf(veh) == chase.targetId then return end   -- (should not happen: never chase our own car)
    if veh then veh:queueLuaCommand(string.format(
      'ai.setMode(%q); if ai.setTargetObjectID then ai.setTargetObjectID(%d) end', chase.mode, chase.targetId or -1)) end
  end
end

-- Each frame: route our own car along the roads to the chased player, or hand back to stock Chase.
local function updateChase(anchor)
  if not chase or (os.clock() - (chase.at or 0)) > M.CHASE_STALE_S then
    chase = nil
    if chaseDriving then endChaseDrive(false) end
    return
  end
  local action = M.chaseAction(chase.offroad, chaseDriving)
  if action == 'stock' then return end
  if action == 'handback' then endChaseDrive(true) return end
  -- 'start' / 'keep': drive our car to the target along the roads (Autodrive holds for the road and re-plans)
  local lat, lon = anchor and chaseTargetGeo(anchor, chase.targetId)
  if not lat or not playerVeh() then
    if chaseDriving then endChaseDrive(false) end
    return
  end
  if not chaseDriving then
    chaseSaved = dest and { dest = dest, vias = vias, chained = chained } or false
    chaseDriving, chaseDestLL = true, nil
  end
  if not chaseDestLL or M.geoDist(lat, lon, chaseDestLL.lat, chaseDestLL.lon) > M.CHASE_RETARGET_M then
    M.setDestination(lat, lon, '')       -- (re-plans toward the target's new place)
    chaseDestLL = { lat = lat, lon = lon }
  end
  if not auto then M.setAutodrive(true) end
end

function M.update(anchor, player)
  updateChase(anchor)              -- (sets/keeps a chase destination before the per-frame check below)
  if not dest then return end      -- (no destination: nothing per frame; a check's events are flushed by that check)
  step(anchor, player)
  if events[1] ~= nil then flushEvents() end    -- (between checks the queue is empty: one field test, no call)
end

-- The level ended: the arrows went with it (the destination and its route stay for the next level start).
-- Autodrive does not outlive it: the next level's car is the player's.
function M.reset()
  chase, chaseDriving, chaseSaved, chaseDestLL = nil, false, nil, nil
  if auto then pcall(M.setAutodrive, false) end
  signalWaitAt, signalWaitSince = nil, nil
  surfaceGap=false
  routedTo, info, lastCheck, enu, progress, progressS = nil, nil, -math.huge, nil, 1, nil
  lineKey = nil
  autoPath, autoRoadPath, autoSerial, pathWait, vehGraph = nil, nil, nil, nil, {}
  autoForce, autoBlocked = true, false
  autoFinished = nil
end

-- A route carried across a codeswap (codeswap.lua M.GPS: another copy's code loaded at a BeamMP join forgot this module
-- and its destination): the waypoints still ahead and the destination, taken once at load and planned again. Autodrive
-- stays off.
M.CARRY = 'beamngEarthGpsCarry'
do
  local carry = rawget(_G, M.CARRY)
  if carry ~= nil then
    rawset(_G, M.CARRY, nil)
    if type(carry) == 'table' then pcall(carry.queue and M.setQueue or M.setRoute, carry) end   -- (queue: the maps')
  end
end

return M
