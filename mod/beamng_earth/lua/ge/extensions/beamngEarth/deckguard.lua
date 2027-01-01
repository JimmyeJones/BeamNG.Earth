-- Deck guard (2026-11-15; the user, playing a BeamMP session in Baltimore: "I've fallen off the road many times because a
-- small bridge didn't generate in time"). A bridge deck is part of its road tile, and the terrain block, which comes
-- first, already has the gap under it (the river, the valley, the road below): when the tile is late (that session:
-- tiles waiting on road plans, median 6.8 s, p90 15.7 s, max 46 s, at 40-160 mph) the car drives into the gap. The edge
-- guard (edgeguard.lua) and the soft slow-down (softdrag.lua) only know the block's edge.
--
-- The server lists the bridges round the car from its map data (server deckspans.py, `deck_spans`): polylines in the
-- anchor's world, each chain of a bridge's mapped pieces joined, with the ends that stand on the ground (abutments).
-- Every LOOK_S (only then; nothing at all while no span comes within reach of the car, and nothing per frame while no
-- gap is ahead) the guard follows the car's path ahead (an arc: its heading and turn rate) for its braking distance and
-- LEAD_S more, and finds the first place on a span the car drives onto (along it, entered at an end at the deck's level,
-- or already on it) whose road tile has not arrived (roads.deckGrid: every tile its line crosses, walked along the span
-- as far as the look reaches) where the block's ground lies DROP_M or more under the deck's level (the abutments'
-- ground heights): the gap. Then, every frame, as softdrag.lua does (the whole vehicle's
-- velocity scaled: in BeamMP too, nothing paused, only our own car):
--   drag    within DRAG_S of the gap a little drag, smoothstep up to K_MAX at FULL_S (no jolt)
--   brake   the speed capped at sqrt(2 A (d - STOP_M)) (the car comes to rest STOP_M short of the gap), at most A_MAX
--           taken off a second; at the line no speed towards it at all
--   hold    a car that cannot stop before the gap even so (the spans came late, a teleport onto the approach): held
--           (simhold.lua: the game's pause in single player, only our own car in BeamMP) HOLD_LEAD_S before it, until the
--           tile is in; the player may resume by hand (no new hold for RESUME_GRACE_S)
--   rescue  it went over anyway and is RESCUE_DROP under the deck's level, in the span's corridor, within RESCUE_WINDOW_S:
--           set back where it last was on the approach (as edgeguard.lua: spawn.safeTeleport, no reset)
--   strip   (bug 320) where it can, deckstrip.lua lays a plain temporary strip over the whole bridge first (inp.strip), for
--           a dip of any depth: once that is solid there is no gap and nothing is braked
-- The tile comes (roads.deckAt 'ready': its content in; making its collider solid in time is roads.lua's own job, its
-- NEED / URGENT rebuilds): the guard lets go at once. A car stopped at the line GIVE_UP_S: let go for that span (the
-- player's choice). While it waits the pose names the tile (pose.deckWait): the server builds it first.
-- Tunnels (2026-12-27, Fort McHenry: a car with its front wheels over the open ground at the mouth): the message's
-- tunnels are spans with sp.tunnel. Their gap is a missing road tile where the block's ground is OPEN (ctx.openAt, a ray;
-- a short "tunnel" with ground is driven on), looked for within MOUTH_M of the end the car enters, or, for a car already
-- under the ground, any missing tile ahead. Their depth is not their ends' line: no rescue by height (fallnet.lua's).
-- The other way round (2026-12-27, Hampton Roads: a car at 68 mph into a wall of ground across its lanes): the tube is in
-- but the block is a provisional one (ctx.roughAt), its ground over the tunnel not cut open yet. Ground that rises WALL_M
-- over the road there within MOUTH_M is a gap too, until the graded block comes.
-- No collision object, no ray but that one, no engine call but the velocity scale while braking. The pure parts (look, brake, fell)
-- are tested under luajit: mod/tests/test_deckguard.lua.
local M = {}

M.PROTO = 1                 -- hello.deckGuard (server deckspans.PROTO)
M.ON = true
M.LOOK_S = 0.25             -- s between two looks along the path
M.STEP_M = 8                -- m between the path's samples
M.LAT_M = 9                 -- m from a span's line the path counts as on it ...
M.COS_MIN = 0.75            -- ... going along it (cos of the angle: ~41 deg)
M.FORK_MARGIN = 0.05        -- the route's branch must beat the next by this much in heading to be picked (bug 325 fork); else all branches must be gapped
M.END_M = 40                -- m from a span's end the path may enter it (farther in: it crosses it or passes under)
M.LEVEL_M = 6               -- m: the car this near the deck's level is at it
M.DECK_RISE_M = 2           -- m: a set-back point is on a deck only if the surface under the car stands this far above the block's own ground (bug 331)
M.BELOW_M = 3.5             -- m (and BELOW_GRADE of the way there) the car is under a deck whose own height is known: it
M.BELOW_GRADE = 0.12        -- passes under it (bug 383)
M.LEVEL_UP_M = 4            -- m more over the abutments' line a car on it may be mid-span (a deck raised over a road)
M.LEVEL_NEAR_M = 80         -- ... tested only this near the end it enters (farther, the road there may climb or fall)
M.DROP_M = 2.0              -- m: the block's ground this far under the deck's level is a gap (less: driven on as ground)
M.A = 4.0                   -- m/s^2: the braking profile (at 4, a tile 600 m ahead, where they arrive on time at
                            -- ~180 mph, slows a car only from ~155 mph up)
M.A_MAX = 7.0               -- m/s^2 at most taken off
M.STOP_M = 12               -- m short of the gap the car comes to rest
M.DRAG_S = 8                -- s to the gap where the drag starts ...
M.FULL_S = 2.5              -- ... and where it is full
M.K_MAX = 0.08              -- of the speed lost per second at full drag
M.LEAD_S = 2                -- s of driving looked at past the braking distance
M.LOOK_MIN_M = 60
M.LOOK_MAX_M = 900          -- (the server lists the spans within 1200 m: deckspans.RADIUS_M)
M.MOVE_MIN = 0.5            -- m/s: slower, the path keeps the last heading (a car at rest at the line keeps its gap)
M.YAW_MAX = 0.35            -- rad/s at most of the path's turn rate
M.HOLD_LEAD_S = 0.4         -- s: held when the gap is this near and the car cannot stop before it
M.HOLD_PAD_M = 2
M.HOLD_MIN_MS = 1.0
M.RESUME_GRACE_S = 5
M.RESCUE_DROP = 3           -- m under the deck's level
M.RESCUE_WINDOW_S = 10
M.RESCUE_GAP_S = 1
M.SURFACE_HOLD_M = 1        -- m: a solid surface this near under the car means it is on something, not falling (bug 339)
M.SAFE_GROUND_M = 3         -- m: the block's ground this near under the car holds it (a place to set it back to) ...
                            -- ... or its road tile is in: a spot over the gap's own water or valley, its tile missing
                            -- too, was set back to and fallen from again every RESCUE_GAP_S for the whole window (the
                            -- Chesapeake Bay trestles, 2026-12-21: 10 set-backs, the player's reset undone meanwhile)
M.RESCUE_AGAIN_M = 15       -- m: found fallen again this near the place it was set back to: the set-back did not hold,
                            -- the episode is let go (one set-back to a place, never a loop)
M.GIVE_UP_S = 120           -- s at rest at the line (or held): let go (45 s, 2026-12-26: a bridge's tile took longer on a
                            -- first visit, and the player drove off its end; the rescue stays armed after it)
M.A_HARD = 15.0             -- m/s^2: harder than A_MAX when only that stops the car before the gap (a gap found late); it
                            -- is held, its speed taken at once, only where that is not enough (144 mph to 0 in 0.1 s)
M.AIR_S = 1.0               -- s held with nothing solid under it: set back on the approach (it hung tilted 18 s)
M.WAIT_MS = 2.0             -- m/s: slower near the line is waiting (pose.deckWait, guardHold, the give-up clock)
M.MAX_DT = 0.1
M.DIAG = true              -- the diagnostic log lines (M._diag*: they never change what the guard does)
M.LOG_GAP_S = 5             -- s at least between two diagnostic lines of one kind
-- Backstop (bug 325, 2026-12-28): a car riding a deck fell off the end because the gap ahead was on a span the look does
-- not reach -- the next deck's tile missing where its span begins on another deck (not abutted: entersAt line 247 only
-- looks at it once the car is on it), past a fork, or the span list late/stale under a server backlog. When no span gap
-- is found but the car rides a deck, the guard scans its own path (the car's heading and turn, so it follows the branch
-- the car takes) for the first missing tile over a drop: the last line, never the only one. Off: M.BACKSTOP = false.
M.BACKSTOP = true
M.DECK_CLEAR_M = 2.0        -- m the car must be over the block's ground to count as on a deck (not a ground road / under a
                            -- bridge): the backstop acts only then
-- Lift onto an arrived deck (bug 345, 2026-12-28): a car the guard held sits at ground level under an elevated deck whose
-- approach was not raised (the ground under a bridge is not graded). When that deck's tile is really in and solid, put the
-- car on it instead of letting it drive on under the deck into the abutment. Needs the server's planned deck heights
-- (sp.dz, deckspans DECK_HEIGHTS); without them nothing is lifted and the guard behaves exactly as before.
M.LIFT = true
M.LIFT_LANE_M = 2.5         -- m: a player is lifted only if the car stood this near the span's line (an Autodrive car: any point under the deck, it follows its route)
M.LIFT_MARGIN_M = 1.0       -- m beyond a deck's half width the held car still counts as under it

-- Joint (bug 371, Atlanta 2026-12-28): a missing tile over ground NEAR the deck's level is no gap (under DROP_M), but the
-- car leaves the last tile's deck for that ground at a kink: 3.3 m/s up at 73 mph broke it. There the guard does not stop
-- the car, it slows it to the speed at which the hit stays under JOINT_HIT_MS.
M.JOINT = true
M.JOINT_HIT_MS = 1.5        -- m/s: the car's vertical speed changed upwards within JOINT_WIN steps, at most
M.JOINT_WIN = 3             -- steps of SCAN_M one hit is summed over
M.JOINT_OUT_M = 12          -- m before and after the missing stretch looked at too
M.JOINT_MIN_MS = 5          -- m/s: never slowed below this for a joint (it is driven over, not waited at)
M.JOINT_TEST_MS = 45        -- m/s: the joint judged at this speed at least (not the car's: slowed, it would be let go)

-- A missing tile's deck over ground the ends' line says is level with it (bug 377, Atlanta 2026-12-28: the car drove on
-- the bare ground where the bridge belongs, the deck came solid in front of it, +63000). The line is no deck: where the
-- planned height is known (sp.dz) it stands DECK_OVER_M over the ground or is none; where it is not (the server sends it
-- only once the tile is drawn) a bridge of UNKNOWN_LEN_M or more is waited for.
M.DECK_OVER_M = 0.5
M.BESIDE_M = 1.5            -- m over the block's ground: the car stands on it, not on a deck
M.UNKNOWN_LEN_M = 30        -- m (a shorter one: a culvert, the road goes on over it: the joint's slowing only)

local sqrt, min, max, abs, floor = math.sqrt, math.min, math.max, math.abs, math.floor
local cos, sin, atan2, pi = math.cos, math.sin, math.atan2 or math.atan, math.pi

-- The settings page's "Slow down before bridges still loading" (settings.lua deckGuard, on by default).
function M.setEnabled(on) M.ON = on ~= false end

function M.new()
  return { spans = {}, aid = nil, riding = {}, released = {}, nextLook = -math.huge, danger = nil, ep = nil,
    px = {}, py = {}, pdx = {}, pdy = {}, mode = 'clear', diag = { t = {} },
    stats = { looks = 0, dangers = 0, frames = 0, lost = 0, holds = 0, rescues = 0, giveUps = 0, spans = 0 } }
end

local DECK_NONE_MIN = -9000     -- a deck point at or below this is the server's "no deck here" (deckspans.DECK_NONE)

-- A span from the message: pts { x1, y1, x2, y2, ... } (>= 2 points), abut bits (1 first end, 2 last end on the ground),
-- deck (optional) { z1, hw1, z2, hw2, ... }: the planned deck height and half width at each point (deckspans DECK_HEIGHTS).
local function makeSpan(flat, bits, deck)
  if type(flat) ~= 'table' then return nil end
  local n = floor(#flat / 2)
  if n < 2 then return nil end
  local pts, cum = {}, { 0 }
  local x0, y0, x1, y1 = math.huge, math.huge, -math.huge, -math.huge
  for i = 1, 2 * n do
    local v = tonumber(flat[i])
    if not v or v ~= v or abs(v) > 1e7 then return nil end
    pts[i] = v
  end
  for k = 1, n do
    local x, y = pts[2 * k - 1], pts[2 * k]
    x0, y0, x1, y1 = min(x0, x), min(y0, y), max(x1, x), max(y1, y)
    if k > 1 then
      local dx, dy = x - pts[2 * k - 3], y - pts[2 * k - 2]
      cum[k] = cum[k - 1] + sqrt(dx * dx + dy * dy)
    end
  end
  bits = tonumber(bits) or 0
  local sp = { pts = pts, n = n, cum = cum, len = cum[n], box = { x0, y0, x1, y1 },
    abut0 = bits % 2 == 1, abut1 = floor(bits / 2) % 2 == 1,
    id = string.format('%.0f_%.0f_%.0f_%.0f', pts[1], pts[2], pts[2 * n - 1], pts[2 * n]) }
  -- Planned deck heights + half widths per point (server deckspans DECK_HEIGHTS): sp.dz[k] / sp.hw[k], nil where no deck
  -- is published under that point. Absent (an old server, the switch off, or no plan yet) -> nil, and levelAt's straight
  -- abutment chord stands, exactly as before.
  if type(deck) == 'table' and #deck >= 2 * n then
    local dz, hw, any = {}, {}, false
    for k = 1, n do
      local z, w = tonumber(deck[2 * k - 1]), tonumber(deck[2 * k])
      if z and z == z and z > DECK_NONE_MIN and abs(z) < 1e7 then
        dz[k] = z
        if w and w == w then hw[k] = w end
        any = true
      end
    end
    if any then sp.dz, sp.hw = dz, hw end
  end
  return sp
end
M._makeSpan = makeSpan

-- Server message `deck_spans` {anchorId, cx, cy, r, spans, abut}: the bridges round the car (deckspans.py).
function M.onSpans(g, msg, currentAnchor)
  if type(msg) ~= 'table' or msg.anchorId ~= currentAnchor or type(msg.spans) ~= 'table' then return false end
  local out, abut = {}, type(msg.abut) == 'table' and msg.abut or {}
  local decks = type(msg.decks) == 'table' and msg.decks or {}
  for i, flat in ipairs(msg.spans) do
    local sp = makeSpan(flat, abut[i], decks[i])
    if sp then out[#out + 1] = sp end
  end
  local tabut = type(msg.tunnelAbut) == 'table' and msg.tunnelAbut or {}
  for i, flat in ipairs(type(msg.tunnels) == 'table' and msg.tunnels or {}) do
    local sp = makeSpan(flat, tabut[i])
    if sp then sp.tunnel, sp.id = true, 't' .. sp.id; out[#out + 1] = sp end
  end
  g.spans, g.aid = out, msg.anchorId
  g.stats.spans = #out
  return true
end

-- A new frame (a rebase, a teleport): the spans are the old frame's, the car's history too.
function M.newFrame(g)
  g.onPath = nil
  g.spans, g.aid, g.riding, g.released, g.danger, g.ep, g.theta, g.thetaT = {}, nil, {}, {}, nil, nil, nil, nil
  if g.diag then g.diag.fid = nil end        -- (the diagnostics' last look: the old frame's)
end

-- (span, x, y) -> distance to its line, the along-span m of the nearest point, the segment's unit direction, the point.
local function nearest(sp, x, y)
  local p, best, bu, bsx, bsy, bqx, bqy = sp.pts, math.huge, 0, 1, 0, x, y
  for k = 1, sp.n - 1 do
    local ax, ay, bx, by = p[2 * k - 1], p[2 * k], p[2 * k + 1], p[2 * k + 2]
    local dx, dy = bx - ax, by - ay
    local l2 = dx * dx + dy * dy
    local t = l2 > 1e-9 and ((x - ax) * dx + (y - ay) * dy) / l2 or 0
    if t < 0 then t = 0 elseif t > 1 then t = 1 end
    local qx, qy = ax + t * dx, ay + t * dy
    local ex, ey = x - qx, y - qy
    local d2 = ex * ex + ey * ey
    if d2 < best then
      local l = sqrt(l2)
      best, bu, bqx, bqy = d2, sp.cum[k] + t * l, qx, qy
      if l > 1e-6 then bsx, bsy = dx / l, dy / l end
    end
  end
  return sqrt(best), bu, bsx, bsy, bqx, bqy
end
M._nearest = nearest

-- The planned deck level (m) and half width at u along the span, from the server's per-point sp.dz / sp.hw (deckspans
-- DECK_HEIGHTS). nil where the two points around u are not both on a published deck, or the span carries no heights at
-- all (an old server, the switch off, no plan yet) -- then there is nothing to lift onto and the chord stands.
local function deckLevelAt(sp, u)
  local dz, hw, cum, n = sp.dz, sp.hw, sp.cum, sp.n
  if not dz then return nil end
  local u2 = min(max(u, cum[1]), cum[n])
  for k = 1, n - 1 do
    if u2 <= cum[k + 1] then
      if not (dz[k] and dz[k + 1]) then return nil end
      local seg = cum[k + 1] - cum[k]
      local f = seg > 1e-6 and (u2 - cum[k]) / seg or 0
      local z = dz[k] + (dz[k + 1] - dz[k]) * f
      local w = (hw and hw[k] and hw[k + 1]) and (hw[k] + (hw[k + 1] - hw[k]) * f) or nil
      return z, w
    end
  end
  return nil
end
M._deckLevelAt = deckLevelAt


-- The point m metres straight out of span sp's first (or last) end.
local function outside(sp, first, m)
  local p, n = sp.pts, sp.n
  local i, j = first and 1 or n, first and 2 or n - 1
  local ex, ey = p[2 * i - 1], p[2 * i]
  local dx, dy = ex - p[2 * j - 1], ey - p[2 * j]
  local l = sqrt(dx * dx + dy * dy)
  if l < 1e-6 then return ex, ey end
  return ex + dx / l * m, ey + dy / l * m
end
M._outside = outside

-- The ground's height at an end. A tunnel's: MOUTH_OUT_M before it, where the road is in the open: at the end itself a
-- provisional block has the top of the hill (Hampton Roads: 3 m, the road at -4), and no car seemed to come in there.
local function endLevel(sp, first, groundAt)
  return groundAt(outside(sp, first, sp.tunnel and M.MOUTH_OUT_M or 0))
end

-- The deck's level (m) at u along the span: its abutments' ground (groundAt, once known), between two of them a straight
-- line; nil while none is known.
local function levelAt(sp, u, groundAt)
  if sp.abut0 and sp.z0 == nil then sp.z0 = endLevel(sp, true, groundAt) end
  if sp.abut1 and sp.z1 == nil then sp.z1 = endLevel(sp, false, groundAt) end
  local a, b = sp.z0, sp.z1
  if a and b then
    local f = sp.len > 1e-6 and min(1, max(0, u / sp.len)) or 0
    return a + (b - a) * f
  end
  return a or b
end

local function inBox(b, x, y, m)
  return x >= b[1] - m and x <= b[3] + m and y >= b[2] - m and y <= b[4] + m
end

-- The unit direction leaving a fork node into one of its branches: along span e.sp in the travel sense e.dir, from the
-- entry end toward the next point on the span. Used to tell which branch a route takes out of the fork.
local function branchDir(e)
  local sp, nn = e.sp, e.sp.n
  local i1 = (e.dir > 0) and 1 or nn
  local i2 = (e.dir > 0) and 2 or (nn - 1)
  local dx, dy = sp.pts[2 * i2 - 1] - sp.pts[2 * i1 - 1], sp.pts[2 * i2] - sp.pts[2 * i1]
  local l = sqrt(dx * dx + dy * dy)
  if l < 1e-6 then return nil end
  return dx / l, dy / l
end

-- Pure: the way (a unit vector) the line xs, ys (n points) goes on from where it passes (x, y), within 20 m; nil: it does
-- not. From the line, not from its points alone: on a straight freeway they lie far apart, no point was near a tunnel's
-- end, and the car was not braked for the tunnel's missing floor (Atlanta, Piedmont Avenue, 2027-01-01).
M.DIR_NEAR_M = 20
function M.dirAt(xs, ys, n, x, y)
  local at, best = nil, M.DIR_NEAR_M * M.DIR_NEAR_M
  for j = 1, n - 1 do
    local ax, ay, dx, dy = xs[j], ys[j], xs[j + 1] - xs[j], ys[j + 1] - ys[j]
    local l2 = dx * dx + dy * dy
    local t = l2 > 1e-9 and min(1, max(0, ((x - ax) * dx + (y - ay) * dy) / l2)) or 0
    local ex, ey = ax + t * dx - x, ay + t * dy - y
    local d2 = ex * ex + ey * ey
    if d2 <= best then at, best = j, d2 end             -- (a tie at a shared point: the piece that leaves it)
  end
  if not at then return nil end
  for j = at + 1, n do                                  -- (the first point clearly past it)
    local dx, dy = xs[j] - x, ys[j] - y
    local l2 = dx * dx + dy * dy
    if l2 >= 25 then local l = sqrt(l2); return dx / l, dy / l end
  end
  return nil
end

-- Pure: whether the line xs, ys (n points) passes (x, y) by: farther than OFF_LINE_M from it, or there another way than
-- the unit vector (ux, uy). cx, cy: the car, when it must be on the line itself (within ON_LINE_M, else false).
M.OFF_LINE_M, M.OFF_LINE_COS, M.ON_LINE_M = 12, 0.85, 25
function M.offLine(xs, ys, n, x, y, ux, uy, cx, cy)
  local best, bx, by, car = math.huge, 0, 0, math.huge
  for i = 2, n do
    local ax, ay = xs[i - 1], ys[i - 1]
    local dx, dy = xs[i] - ax, ys[i] - ay
    local l2 = dx * dx + dy * dy
    if l2 > 1e-6 then
      local t = max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / l2))
      local d = (ax + t * dx - x) ^ 2 + (ay + t * dy - y) ^ 2
      if d < best then local l = sqrt(l2); best, bx, by = d, dx / l, dy / l end
      if cx then
        t = max(0, min(1, ((cx - ax) * dx + (cy - ay) * dy) / l2))
        car = min(car, (ax + t * dx - cx) ^ 2 + (ay + t * dy - cy) ^ 2)
      end
    end
  end
  if best == math.huge or cx and car > M.ON_LINE_M ^ 2 then return false end
  return best > M.OFF_LINE_M ^ 2 or bx * ux + by * uy < M.OFF_LINE_COS
end

-- Which branch of a fork a route takes: the entry whose heading out of the node (branchDir) aligns best with the route's
-- own direction there -- routeDir(nx, ny) -> a world unit vector along the route toward the destination, or nil -- and
-- clearly beats the next branch (COS_MIN and FORK_MARGIN). nil without a route, where the route does not pass the node,
-- or when the pick is unclear: then every branch must have the gap, as before. So a car on a route brakes for the branch
-- it will take even when the other branch is loaded, while a free car keeps the old all-branches rule.
local function routeBranch(entries, routeDir, nx, ny)
  if not routeDir then return nil end
  local gx, gy = routeDir(nx, ny)
  if not gx then return nil end
  local best, bestc, second = nil, -1, -2
  for _, e in ipairs(entries) do
    local bx, by = branchDir(e)
    if bx then
      local c = bx * gx + by * gy
      if c > bestc then second, bestc, best = bestc, c, e elseif c > second then second = c end
    end
  end
  if best and bestc >= M.COS_MIN and (bestc - second) >= M.FORK_MARGIN then return best end
  return nil
end

local entersAt, scanSpan

-- The point at u m along the span.
local function pointAt(sp, u)
  local p, cum = sp.pts, sp.cum
  if u <= 0 then return p[1], p[2] end
  for k = 2, sp.n do
    if cum[k] >= u then
      local l = cum[k] - cum[k - 1]
      local f = l > 1e-9 and (u - cum[k - 1]) / l or 0
      return p[2 * k - 3] + (p[2 * k - 1] - p[2 * k - 3]) * f, p[2 * k - 2] + (p[2 * k] - p[2 * k - 2]) * f
    end
  end
  return p[2 * sp.n - 1], p[2 * sp.n]
end
M._pointAt = pointAt

-- Does the path drive onto span sp at its sample k (going d along it, u m along it there)? On it now (k == 1): entered
-- at its level before (riding), or at its known level (LEVEL_M under to LEVEL_M + LEVEL_UP_M over the abutments' line;
-- Codex review round 3: a higher road in the corridor), or, with no abutment height known, off a deck it was riding.
-- Ahead (k > 1): at an abutted end with that end's height known, the path's own ground just short of it at that height
-- (a road under the bridge stays low there: Codex review round 4, a road below braked from far off) and, near it, the
-- car too; OR (bug 325, 2026-12-28) at an end on another deck while the car rides a deck -- the road carries on from the
-- deck it is on onto the span that begins there, so the look follows the deck ahead for as many spans in a row as the
-- braking distance needs. A fork's branches all pass here; the scan (atFork) then brakes for one only when a route picks
-- it, or, with no route, when every branch in the corridor has the gap.
entersAt = function(g, sp, k, d, u, x, y, z, groundAt, px, py)
  local fromEnd = d > 0 and u or (sp.len - u)
  if k == 1 and g.riding[sp.id] then return true end
  -- (bug 383: Atlanta's Connector goes under Memorial Drive at 41 deg, inside COS_MIN, 40 m from an end that joins another
  -- bridge: the car, a deck list's span still its own, was held at 56 mph for a tile of the street 8.4 m over it)
  local dz = not sp.tunnel and deckLevelAt(sp, u)
  if dz then
    local off = sqrt((px[k] - x) ^ 2 + (py[k] - y) ^ 2)
    if dz - z > M.BELOW_M + M.BELOW_GRADE * off then return false end
  end
  local abutted = (d > 0 and sp.abut0) or (d < 0 and sp.abut1)
  local ez = abutted and levelAt(sp, d > 0 and 0 or sp.len, groundAt) or nil
  if fromEnd <= M.END_M then
    local ex, ey = (d > 0) and sp.pts[1] or sp.pts[2 * sp.n - 1], (d > 0) and sp.pts[2] or sp.pts[2 * sp.n]
    local near = (ex - x) ^ 2 + (ey - y) ^ 2 <= M.LEVEL_NEAR_M * M.LEVEL_NEAR_M
    if ez then
      if near and abs(z - ez) > M.LEVEL_M then return false end     -- (rejected: nothing overrides it)
      if k > 1 then
        local gb = groundAt(px[k - 1], py[k - 1])
        return gb ~= nil and abs(gb - ez) <= M.LEVEL_M
      end
      return true
    end
    if not abutted then return next(g.riding) ~= nil end   -- (a deck it rides carries on here: on it now, or a span ahead that begins on that deck -- several in a row; atFork sorts a fork's branches)
    if k > 1 then return false end                            -- (its height not known yet: no braking for it yet)
  elseif k > 1 then
    return false                                              -- (into its middle: it is crossed or passed under)
  end
  local lz = levelAt(sp, u, groundAt)
  return lz ~= nil and z >= lz - M.LEVEL_M and z <= lz + M.LEVEL_M + M.LEVEL_UP_M
end

M.MOUTH_M = 80              -- m from a tunnel's end its open ground is looked for
M.WALL_M = 1.5              -- m a provisional block's ground rises within WALL_RUN steps of SCAN_M on the way into a
M.WALL_RUN = 5              -- tunnel: shut (a road's own slope stays under it: 15 %)
M.MOUTH_OUT_M = 10          -- m before a tunnel's end its road's height is looked up
M.UNDER_M = 3               -- m under the block's ground: the car is in the tunnel
M.CUT_M = 0.5               -- #303: m under the block's ground that puts the car in the tunnel's cut (not merely on a
                            -- road over it): deep enough to exclude a street at grade (z ~ ground), shallow enough to
                            -- start the floor scan the moment the descent begins. The Fort McHenry car fell at z -39/-42,
                            -- tens of m under; it had to be guarded well before that, as soon as it dropped into the cut.
M.SCAN_M = 2                -- m between the span's points looked at for a drop
M.PIECE_M = 64              -- m: a span's segments cut into pieces at most this long for the tile grid's walk

-- The cells of the tile grid a straight piece crosses, in order, from fractional grid point (f0x, f0y) to (f1x, f1y)
-- (Amanatides-Woo): visit(ix, iy, t0, t1) for each, t the piece's share; stops when visit returns true. Every cell the
-- piece passes through is visited (one passed at a corner exactly too, with no length).
local function cellsAlong(f0x, f0y, f1x, f1y, visit)
  local ix, iy = floor(f0x), floor(f0y)
  local dx, dy = f1x - f0x, f1y - f0y
  local sx = dx > 0 and 1 or (dx < 0 and -1 or 0)
  local sy = dy > 0 and 1 or (dy < 0 and -1 or 0)
  local inf = math.huge
  local tmx = sx > 0 and (ix + 1 - f0x) / dx or (sx < 0 and (f0x - ix) / -dx or inf)
  local tmy = sy > 0 and (iy + 1 - f0y) / dy or (sy < 0 and (f0y - iy) / -dy or inf)
  local tdx = sx ~= 0 and 1 / abs(dx) or inf
  local tdy = sy ~= 0 and 1 / abs(dy) or inf
  local t = 0
  for _ = 1, 100000 do
    local tn = min(tmx, tmy, 1)
    if visit(ix, iy, t, tn) then return true end
    if tn >= 1 then return false end
    if tmx < tmy then ix, t, tmx = ix + sx, tmx, tmx + tdx else iy, t, tmy = iy + sy, tmy, tmy + tdy end
  end
  return false
end
M._cellsAlong = cellsAlong

-- The first gap on span sp from a to b m along it (going dir): every road tile its line crosses on the way (walked over
-- the tile grid: grid.xy(x, y) -> fractional cell, grid.at(ix, iy) -> 'missing' | 'ready', key), and in each one whose
-- tile is missing, the block's ground at its entry, every SCAN_M and at its exit, DROP_M or more under the deck's level
-- there (or either unknown). Codex review rounds 4 / 5: the path's 8 m samples skipped an 8 m bridge, and 32 m probes a
-- missing tile's corner clipped between two ready ones. { u, x, y, key, level } or nil.
-- A tunnel (sp.tunnel): under (the car is in it): a missing tile is a gap; else where openAt(x, y, ground) says so.
-- solidAt(x, y) -> false where a present tile's deck collider is not solid yet (bug 325: roads.deckSolidAt); nil (tests,
-- tools, tunnels, the old callers) keeps the presence-only test, so nothing changes without it.
-- `under` is the initial commit (bug 351, Fort McHenry): true where the car is already in the tunnel's cut, or a routed
-- car is committed to entering it. A committed tunnel is scanned to the full braking distance like a bridge; an
-- approaching one scans on to its portal (openAt true, found ANYWHERE within reach -- not only within the old MOUTH_M)
-- and, behind the portal, counts every missing floor tile, so a deep tile missing after a loaded mouth is caught while
-- the car can still brake, not at 0 m as it drops into the cut.
-- beside: the car is on the ground in the span's middle and never drove onto it: a deck not known yet is no gap for it.
scanSpan = function(sp, dir, a, b, grid, groundAt, openAt, under, solidAt, beside)
  if sp.tunnel and not under and not openAt then return nil end   -- no way to tell a tunnel is open (tests, tools)
  if (b - a) * dir < 0 then return nil end
  local committed = under or false
  -- the stretch's points: its ends and the span's points between them, pieces at most PIECE_M long
  local us = { a }
  local cum = sp.cum
  if dir > 0 then
    for k = 1, sp.n do if cum[k] > a and cum[k] < b then us[#us + 1] = cum[k] end end
  else
    for k = sp.n, 1, -1 do if cum[k] < a and cum[k] > b then us[#us + 1] = cum[k] end end
  end
  us[#us + 1] = b
  local found = nil
  local walk = {}       -- (a tunnel: the ground's height at the last WALL_RUN points looked at)
  local function cell(u0, u1, ix, iy)
    local st, key = grid.at(ix, iy)
    local missing = st == 'missing'
    -- bug 325 (I-95, a car riding a long deck at 100 mph): the next tile's content was in (roads.deckAt 'ready') 4 s
    -- before the car but its deck collider was not solid yet, so the presence-only test found no gap and the car drove
    -- off the solid end into a parapet. A present 'ready' tile whose deck is not solid (solidAt false) is a gap too, on a
    -- non-tunnel span -- the car would drop through it to the ground below. The ground-drop test below is unchanged, so a
    -- not-yet-solid deck over ground at its own level (a shallow dip, driven on) is still no gap, and no stretch roads
    -- keeps solid ahead of the car is ever braked for.
    if sp.tunnel then
      -- bug 351: walk every tile (the present ones too) to the portal; openAt true anywhere commits (the block's ground
      -- opens into the cut on the path), and behind the portal every missing floor tile is a gap. So a deep tile missing
      -- after a loaded mouth is caught while the car is still far enough to brake. `committed` carries across the scan.
      local len = abs(u1 - u0)
      local m = max(1, math.ceil(len / M.SCAN_M))
      for j = 0, m do
        local u = u0 + (u1 - u0) * j / m
        local qx, qy = pointAt(sp, u)
        if not committed and openAt then
          local gz = groundAt(qx, qy)
          if gz ~= nil and openAt(qx, qy, gz) then committed = true end
          -- (the road lies in an open cut, and where its cover begins the floor is missing: the ground stands there like
          -- a wall, closed, and the car dropped through under it: Atlanta, Piedmont Avenue, 2027-01-01)
          if gz ~= nil and j > 0 then
            if missing then
              for i = 1, #walk do if gz > walk[i] + M.WALL_M then committed = true end end
            end
            walk[#walk + 1] = gz
            if #walk > M.WALL_RUN then table.remove(walk, 1) end
          end
        end
        if missing and committed then
          found = { u = u, x = qx, y = qy, key = key, level = levelAt(sp, u, groundAt) }
          return true
        end
      end
      return false
    end
    local soft = not missing and solidAt ~= nil and st == 'ready'
    if not missing and not soft then return false end
    local len = abs(u1 - u0)
    local m = max(1, math.ceil(len / M.SCAN_M))
    for j = 0, m do
      local u = u0 + (u1 - u0) * j / m
      local qx, qy = pointAt(sp, u)
      local here = missing or (soft and solidAt(qx, qy) == false)
      if here then
        local lz = levelAt(sp, u, groundAt)
        local gz = lz and groundAt(qx, qy)
        local gap = not (lz and gz) or gz < lz - M.DROP_M
        if missing then
          local pz = deckLevelAt(sp, u)
          if pz then gap = gap or pz - gz > M.DECK_OVER_M; lz = pz
          else gap = gap or (sp.len >= M.UNKNOWN_LEN_M and not beside) end
        end
        if gap then
          found = { u = u, x = qx, y = qy, key = key, level = lz }
          return true
        end
      end
    end
    return false
  end
  local lastU, lfx, lfy = nil, nil, nil
  for i = 1, #us - 1 do
    local u0, u1 = us[i], us[i + 1]
    local pieces = max(1, math.ceil(abs(u1 - u0) / M.PIECE_M))
    for j = 1, pieces do
      local pa = u0 + (u1 - u0) * (j - 1) / pieces
      local pb = u0 + (u1 - u0) * j / pieces
      local f0x, f0y
      if lastU == pa then f0x, f0y = lfx, lfy else f0x, f0y = grid.xy(pointAt(sp, pa)) end
      local f1x, f1y = grid.xy(pointAt(sp, pb))
      lastU, lfx, lfy = pb, f1x, f1y
      if cellsAlong(f0x, f0y, f1x, f1y, function(ix, iy, t0, t1)
        return cell(pa + (pb - pa) * t0, pa + (pb - pa) * t1, ix, iy)
      end) then return found end
    end
  end
  return nil
end

-- Pure: the hardest hit (m/s upwards, summed over JOINT_WIN steps) of a car at v m/s on the surface hs (its heights every
-- SCAN_M, false where unknown: started anew there), and the first step of a hit over JOINT_HIT_MS. In the air it falls.
local function rideHit(hs, v)
  local dt = M.SCAN_M / v
  local h, w, worst, first, air = nil, nil, 0, nil, false
  local last = {}
  for i = 1, #hs do
    local p, hit = hs[i], 0
    if not p then h, w, air = nil, nil, false
    elseif not h then h = p
    else
      local slope = (p - h) / dt
      if not w then w = slope; h = p
      else
        local fall = w - 9.81 * dt
        local fz = h + (w + fall) / 2 * dt
        if fz > p + 0.01 then h, w, air = fz, fall, true
        else
          if air then
            -- (landing: the surface's own slope, not the way down to it)
            local q = hs[i - 1]
            slope = q and (p - q) / dt or 0
          end
          hit = max(0, slope - (air and fall or w))
          h, w, air = p, slope, false
        end
      end
    end
    last[i] = hit
    local sum = 0
    for k = max(1, i - M.JOINT_WIN + 1), i do sum = sum + last[k] end
    if sum > M.JOINT_HIT_MS and not first then first = i end
    worst = max(worst, sum)
  end
  return worst, first
end
M._rideHit = rideHit

-- The joint on span sp from a to b m along it (going dir): the surface the car will drive on -- a tile that is in: its
-- deck (the planned height, else the solid surface, else the ends' line); a missing one, or off an end that lies on the
-- ground: the block's ground -- and the speed it can be driven at. { u, v, key } or nil (none, or no slower than v).
local function jointScan(sp, dir, a, b, grid, groundAt, surfaceAt, v)
  local n = floor(abs(b - a) / M.SCAN_M)
  local lo, hi, key = nil, nil, nil
  for j = 0, n do
    local fx, fy = grid.xy(pointAt(sp, a + dir * j * M.SCAN_M))
    local st, k = grid.at(floor(fx), floor(fy))
    if st == 'missing' then lo, hi, key = lo or j, j, key or k end
  end
  if not lo then return nil end
  local m = floor(M.JOINT_OUT_M / M.SCAN_M)
  -- (never behind the car: a is where it is, or the end it drives onto, whose approach counts)
  local from = lo - m
  if a > 0 and a < sp.len then from = max(0, from) end
  local hs = {}
  for j = from, hi + m do
    local u = a + dir * j * M.SCAN_M
    local h = nil
    if u < 0 or u > sp.len then
      local first = u < 0
      if first and sp.abut0 or not first and sp.abut1 then
        h = groundAt(outside(sp, first, first and -u or u - sp.len))
      end
    else
      local x, y = pointAt(sp, u)
      local fx, fy = grid.xy(x, y)
      if grid.at(floor(fx), floor(fy)) == 'missing' then h = groundAt(x, y)
      else
        h = deckLevelAt(sp, u)
        if not h then
          h = levelAt(sp, u, groundAt)
          local z = h and surfaceAt and surfaceAt(x, y, h + M.LEVEL_UP_M)
          if z and abs(z - h) <= M.LEVEL_M then h = z end
        end
      end
    end
    hs[#hs + 1] = h or false
  end
  local top = max(M.JOINT_TEST_MS, v)
  local worst, first = rideHit(hs, top)
  if worst <= M.JOINT_HIT_MS then return nil end
  local l, h = M.JOINT_MIN_MS, top
  for _ = 1, 7 do
    local mid = (l + h) / 2
    if rideHit(hs, mid) <= M.JOINT_HIT_MS then l = mid else h = mid end
  end
  return { u = a + dir * max(0, from + first - 1 - M.JOINT_WIN) * M.SCAN_M, v = l, key = key }
end

-- Backstop scan (bug 325). The path arc (px, py; the car's heading and turn rate, so it follows the branch the car takes)
-- is walked along the span the car rides until it leaves every span of the list. The road really goes on past that edge
-- only where the span it left ends NOT abutted (its deck carries on in the air onto another deck); where the span lands
-- abutted on the ground, or the arc leaves it by its side (the car steered off a deck on purpose), the road has ended and
-- the backstop keeps out. Past a non-abutted end it brakes for the first tile that is missing -- or present but its deck
-- collider not solid yet (solidAt) -- over a drop (the block's ground DROP_M or more under the deck), as long as no span
-- of the list has reached that point first (a fork, a next deck in the list: the span machinery and its fork rule own
-- those; the backstop is the last line, not the only one). { d, x, y, key, level } or nil.
local function backstopScan(px, py, n, grid, groundAt, solidAt, z, cands)
  local level = z - 0.5
  -- walk to the first point no span reaches; remember the span the arc was on just before (the one it left)
  local leftK, leftSp = nil, nil
  for k = 1, n do
    local onSp = nil
    for _, sp in ipairs(cands) do
      if (nearest(sp, px[k], py[k])) <= M.LAT_M then onSp = sp; break end
    end
    if onSp then leftSp = onSp else leftK = k; break end
  end
  if not leftK or not leftSp then return nil end       -- never left a span (or left with none behind): nothing to add
  -- the span was left at an end (not its side) and that end is not abutted: only then does the road carry on in the air
  local _, bu = nearest(leftSp, px[leftK], py[leftK])
  local atStart = bu <= M.END_M
  local atFar = bu >= leftSp.len - M.END_M
  if not atStart and not atFar then return nil end     -- left by the side: the car steered off a deck
  if (atStart and leftSp.abut0) or (atFar and leftSp.abut1) then return nil end   -- landed abutted on the ground
  -- past that non-abutted end: the first missing / not-solid tile over a drop, while still no span reaches it
  for k = leftK, n do
    local qx, qy = px[k], py[k]
    for _, sp in ipairs(cands) do
      if (nearest(sp, qx, qy)) <= M.LAT_M then return nil end   -- a span of the list carries the road on: it owns it
    end
    local fx, fy = grid.xy(qx, qy)
    local st, key = grid.at(floor(fx), floor(fy))
    local miss = st == 'missing' or (solidAt ~= nil and st == 'ready' and solidAt(qx, qy) == false)
    if miss then
      local gz = groundAt(qx, qy)
      if gz ~= nil and gz < level - M.DROP_M then
        return { d = (k - 1) * M.STEP_M, x = qx, y = qy, key = key, level = level, backstop = true }
      end
    end
  end
  return nil
end

-- Where a provisional block's ground stands across the way into tunnel sp entered at along-span m a (dir): its first
-- point WALL_M over the ground of the WALL_RUN steps before it. As scanSpan's.
local function shutMouth(sp, dir, a, b, groundAt, roughAt)
  if dir > 0 then b = min(b, M.MOUTH_M) else b = max(b, sp.len - M.MOUTH_M) end
  if (b - a) * dir < 0 then return nil end
  -- (from WALL_RUN steps before its end on, straight out: the ground is often up right at the end)
  local before = ((dir > 0 and a <= 0) or (dir < 0 and a >= sp.len)) and M.WALL_RUN or 0
  local last = {}
  for j = -before, math.ceil(abs(b - a) / M.SCAN_M) do
    local u, x, y = a + dir * min(abs(b - a), j * M.SCAN_M), nil, nil
    if j < 0 then x, y = outside(sp, dir > 0, -j * M.SCAN_M) else x, y = pointAt(sp, u) end
    if not roughAt(x, y) then return nil end
    local gz = groundAt(x, y)
    if gz == nil then return nil end
    local low = gz
    for i = max(-before, j - M.WALL_RUN), j - 1 do low = min(low, last[i]) end
    if gz > low + M.WALL_M then return { u = u, x = x, y = y, level = low } end
    last[j] = gz
  end
  return nil
end

-- The road tile (its key, or true) of a tunnel's floor that is still missing within HOLE_NEAR_M of (x, y) along a tunnel
-- that near, else nil. The graded block has the tunnel's opening: swapped in under a car before the floor was there,
-- the ground went from under a car this guard had stopped at the Fort McHenry Tunnel, and it sank 170 m (bug 322,
-- 2026-12-28). core.lua M._refreshGround keeps the ground it has until then.
M.HOLE_NEAR_M = 60
local function noGround() return nil end
function M.holeNear(g, grid, x, y)
  if not M.ON or not g or not grid then return nil end
  for _, sp in ipairs(g.spans) do
    if sp.tunnel and inBox(sp.box, x, y, M.HOLE_NEAR_M) then
      local d, u = nearest(sp, x, y)
      if d <= M.HOLE_NEAR_M then
        local gap = scanSpan(sp, 1, max(0, u - M.HOLE_NEAR_M), min(sp.len, u + M.HOLE_NEAR_M), grid, noGround, nil, true)
        if gap then return gap.key or true end
      end
    end
  end
  return nil
end

-- A tile grid from a point question deckAt(x, y) -> state, key (tests, tools): cells POINT_CELL_M square, each asked at
-- its centre.
M.POINT_CELL_M = 2
function M.pointGrid(deckAt)
  local c = M.POINT_CELL_M
  return {
    xy = function(x, y) return x / c, y / c end,
    at = function(ix, iy) return deckAt((ix + 0.5) * c, (iy + 0.5) * c) end,
  }
end

-- Pure: one look along the path. inp = { clock, x, y, z, vx, vy, vehId, grid (the road tiles: xy(x, y) -> fractional
-- cell, at(ix, iy) -> 'missing' | 'ready', key; roads.deckGrid) or deckAt(x, y) -> 'missing' | 'ready', key (pointGrid);
-- groundAt(x, y) -> the block's ground height there or nil; surfaceAt(x, y, z) -> the solid surface right under a point
-- or nil, used only to keep a set-back point that has the deck under the wheels, bug 331; routeDir(nx, ny) -> a world
-- unit vector along the planned route toward the destination where it passes a fork node, or nil, used only to pick which
-- branch of a fork a routed car takes }. Sets g.danger = { d (m along the path to the gap), x, y
-- (its place on the span), id (the span's), span, key (the tile), level (the deck's level there), at } or nil; returns it.
function M.look(g, inp)
  g.stats.looks = g.stats.looks + 1
  g.joint = nil
  local spans = g.spans
  local x, y, z, vx, vy = inp.x, inp.y, inp.z, inp.vx, inp.vy
  local v = sqrt(vx * vx + vy * vy)
  local th = nil
  if v >= M.MOVE_MIN then th = atan2(vy, vx) else th = g.theta end
  local w = 0
  if v >= M.MOVE_MIN and g.theta and g.thetaT and inp.clock > g.thetaT and inp.clock - g.thetaT <= 1 then
    local d = th - g.theta
    if d > pi then d = d - 2 * pi elseif d < -pi then d = d + 2 * pi end
    w = min(M.YAW_MAX, max(-M.YAW_MAX, d / (inp.clock - g.thetaT)))
  end
  if v >= M.MOVE_MIN then g.theta, g.thetaT = th, inp.clock end
  if not th or #spans == 0 then g.danger, g.dNow, g.riding = nil, nil, {}; return nil end
  local L = min(M.LOOK_MAX_M, max(M.LOOK_MIN_M, v * v / (2 * M.A) + M.STOP_M + v * M.LEAD_S))
  -- the spans that come within reach (none: nothing else done)
  local cands = nil
  local r = L + M.LAT_M
  for i = 1, #spans do
    local b = spans[i].box
    local dx, dy = max(b[1] - x, x - b[3], 0), max(b[2] - y, y - b[4], 0)
    if dx * dx + dy * dy <= r * r then cands = cands or {}; cands[#cands + 1] = spans[i] end
  end
  if not cands then g.danger, g.dNow, g.riding, g.released, g.onPath = nil, nil, {}, {}, nil; return nil end    -- (off them all)
  -- the path's samples: an arc at the car's turn rate
  local px, py, pdx, pdy = g.px, g.py, g.pdx, g.pdy
  local kappa = w / max(v, M.MOVE_MIN)
  local n = floor(L / M.STEP_M) + 1
  local cx, cy, a, step = x, y, th, M.STEP_M
  for k = 1, n do
    px[k], py[k], pdx[k], pdy[k] = cx, cy, cos(a), sin(a)
    local am = a + kappa * step * 0.5
    cx, cy = cx + cos(am) * step, cy + sin(am) * step
    a = a + kappa * step
  end
  -- riding: the spans the car is on now, entered at their level (kept to the next look: no level asked again on them);
  -- onPath: every span the path drives onto, a predicted entry too (its level asked again at every look, near it the
  -- abutment's height decides: Codex review 2026-11-15, a road under a bridge once taken far off kept for good)
  local riding, onPath, best = {}, {}, nil
  local groundAt, grid = inp.groundAt, inp.grid or M.pointGrid(inp.deckAt)
  local gcar = groundAt(x, y)
  local under = gcar ~= nil and z < gcar - M.UNDER_M
  -- #303: the car is in a tunnel's cut (floor below, walls either side) -- no ground under it, or below the block's
  -- ground by CUT_M. Merely riding a tunnel span is not enough: entersAt keeps riding[sp] true once set (line 229), so a
  -- car that entered by the portal and then drove onto a street OVER the tunnel still counts as riding; that car is at
  -- grade (z ~ ground), not in the cut, and must not be stopped for a road tile late above the tunnel.
  local inCut = gcar == nil or z < gcar - M.CUT_M
  -- where the path drives onto span sp: its sample kin, direction, along-span m there; nil if it does not
  local function enter(sp)
    for k = 1, n do
      local hx, hy = px[k], py[k]
      if inBox(sp.box, hx, hy, M.LAT_M) then
        local dist, u, sx, sy = nearest(sp, hx, hy)
        local c = pdx[k] * sx + pdy[k] * sy
        if dist <= M.LAT_M and abs(c) >= M.COS_MIN then
          local d = c > 0 and 1 or -1
          if not entersAt(g, sp, k, d, u, x, y, z, groundAt, px, py) then return nil end
          -- (off: how far beside the span's line the path runs; dist counts the way still to go to its end too)
          local qx, qy = pointAt(sp, u)
          return { sp = sp, kin = k, dir = d, uin = u, off = abs((hx - qx) * sy - (hy - qy) * sx) }
        end
      end
    end
    return nil
  end
  local ins = {}
  for _, sp in ipairs(cands) do
    local e = enter(sp)
    if e then
      ins[#ins + 1] = e
      onPath[sp.id] = true
      -- (377: a street beside a bridge, within LAT_M of its line and at its level: the car is on the ground far past the
      -- end it would have come from, and no look had it on the span. 'beside' stays till it leaves. Not a car on a
      -- route: one set down there is held till the deck is in, then lifted onto it)
      if e.kin == 1 then
        local was = g.riding[sp.id]
        local far = (e.dir > 0 and e.uin or sp.len - e.uin) > M.END_M
        riding[sp.id] = was or (far and not sp.tunnel and not inp.routeDir and not (g.onPath and g.onPath[sp.id])
          and gcar ~= nil and z - gcar < M.BESIDE_M and 'beside') or true
      end
    end
  end
  -- a fork's branches (spans entered from an end on another deck): round the fork the car is in the corridors of all of
  -- them (a shallow one for a long way), and which one it takes cannot be told from its path; such a branch is scanned
  -- only when it is the one round the car from that end, else none of them (Codex review rounds 6 / 7: the branch not
  -- taken, its tile missing, braked and held the car on the one taken; a gap just past a fork is not guarded)
  local atFork = {}
  for _, e in ipairs(ins) do
    local sp = e.sp
    e.forkEnd = not ((e.dir > 0 and sp.abut0) or (e.dir < 0 and sp.abut1))
    if e.forkEnd then
      local ex, ey = (e.dir > 0) and sp.pts[1] or sp.pts[2 * sp.n - 1], (e.dir > 0) and sp.pts[2] or sp.pts[2 * sp.n]
      e.node, e.nx, e.ny = string.format('%.0f_%.0f', ex, ey), ex, ey
      -- count only branches still guarded here: a released one (given up, GIVE_UP_S) is not scanned below, so counting it
      -- would stop a fork with one released branch from ever reaching 'every branch has the gap' (f.gapped < f.total)
      if g.released[sp.id] == nil then atFork[e.node] = (atFork[e.node] or 0) + 1 end
    end
  end
  -- the gap on one entry (nil if none): from where the path drives onto the span (its end, when that is ahead) along it
  -- as far as the look reaches -- a car on a bridge follows the bridge (the path's arc may leave its corridor on a curved
  -- one). #303 (Fort McHenry): a car genuinely in the tunnel's cut (inCut) scans the whole look-ahead for any missing
  -- floor tile; before, only a car UNDER_M = 3 m below the ground did, and a car descending past the mouth fell back to
  -- the mouth-only openAt scan (stops at MOUTH_M) and drove into the next piece's gap. Approaching cars (kin > 1) keep
  -- the mouth / openAt entry test.
  local function scanAt(e)
    local sp, kin, dir, uin = e.sp, e.kin, e.dir, e.uin
    local fromEnd = dir > 0 and uin or (sp.len - uin)
    local a = (kin > 1 and fromEnd <= M.END_M) and (dir > 0 and 0 or sp.len) or uin
    local rem = max(0, L - (kin - 1) * step)
    local b = dir > 0 and min(sp.len, uin + rem) or max(0, uin - rem)
    local laid = inp.strip and not sp.tunnel and kin > 1
      and inp.strip.want(sp, (kin - 1) * step, v, inp.stripCtx, e.off, dir) or inp.strip and inp.strip.solid(sp.id)
    local committed = inCut and e.kin == 1
    if sp.tunnel and not committed and inp.routeDir then
      -- bug 351: a routed car heading along the tunnel is committed to it even before its mouth tile (or the block ground
      -- there) has loaded, so a missing mouth is braked for; entersAt has already judged this entry leads onto the span.
      local ex, ey = pointAt(sp, a)
      local rx, ry = inp.routeDir(ex, ey)
      if rx then
        local fx, fy = pointAt(sp, a + dir * M.SCAN_M)
        local sx, sy = fx - ex, fy - ey
        local sl = sqrt(sx * sx + sy * sy)
        if sl > 1e-6 and (rx * sx + ry * sy) / sl >= M.COS_MIN then committed = true end
      end
    end
    local gap = not laid and scanSpan(sp, dir, a, b, grid, groundAt, inp.openAt, committed, inp.solidAt,
      kin == 1 and riding[sp.id] == 'beside' and not inp.routeDir) or nil
    if sp.tunnel and inp.roughAt and not (under and e.kin == 1) then
      local shut = shutMouth(sp, dir, a, b, groundAt, inp.roughAt)
      if shut and (not gap or (shut.u - gap.u) * dir < 0) then gap = shut end
    end
    if not gap then
      if M.JOINT and not laid and not sp.tunnel then
        local jt = jointScan(sp, dir, a, b, grid, groundAt, inp.surfaceAt, v)
        if jt then e.joint = { d = max(0, (kin - 1) * step + (jt.u - uin) * dir), v = jt.v, key = jt.key, span = sp } end
      end
      return nil
    end
    return { d = max(0, (kin - 1) * step + (gap.u - uin) * dir), x = gap.x, y = gap.y, id = sp.id, span = sp,
      key = gap.key, level = gap.level or (z - 0.5), at = inp.clock }
  end
  -- A span entered at its own end counts on its own (bug 325: a following deck chained onto from the one the car rides is
  -- tagged 'ahead'). A fork's branches (2+ still-guarded branches entered from the same end on another deck) are all
  -- scanned and then decided together: when a route is passed in and it clearly takes one branch, the guard brakes for
  -- THAT branch when it is gapped, even if the other branch is loaded (bug 325: a car on a route fell when its own branch
  -- was missing and the other loaded); otherwise -- no route, or an unclear pick -- it brakes only when EVERY branch in
  -- the corridor has the gap, since which way a free car goes cannot be told and a branch it does not take must not hold
  -- it. A single still-guarded branch is not a fork (atFork counts only the guarded ones): it falls through to 'ahead'.
  -- (a joint on the car's own way: the one that asks for the lowest speed now)
  local function joint(e)
    local jt = e.joint
    if jt and (not g.joint or jt.v * jt.v + 2 * M.A * jt.d < g.joint.v * g.joint.v + 2 * M.A * g.joint.d) then g.joint = jt end
  end
  local forks = {}
  for _, e in ipairs(ins) do
    if g.released[e.sp.id] == nil then
      if e.forkEnd and (atFork[e.node] or 0) > 1 then
        local f = forks[e.node]
        if not f then f = { total = atFork[e.node], gapped = 0, best = nil, entries = {}, nx = e.nx, ny = e.ny }; forks[e.node] = f end
        f.entries[#f.entries + 1] = e
        local gp = scanAt(e)
        if gp then e.gap = gp; f.gapped = f.gapped + 1; if not f.best or gp.d < f.best.d then f.best = gp end end
      else
        local gp = scanAt(e)
        joint(e)
        if gp then
          gp.rule = (e.forkEnd and e.kin > 1) and 'ahead' or 'span'
          if not best or gp.d < best.d then best = gp end
        end
      end
    end
  end
  for _, f in pairs(forks) do
    local pick = routeBranch(f.entries, inp.routeDir, f.nx, f.ny)
    if pick then
      joint(pick)
      if pick.gap then                                   -- the route's own branch is gapped: brake for it (even if the other is loaded)
        pick.gap.rule = 'fork-route'
        if not best or pick.gap.d < best.d then best = pick.gap end
      end
    elseif f.best and f.gapped >= f.total then           -- no route pick: brake only when every guarded branch has the gap
      f.best.rule = 'fork'
      if not best or f.best.d < best.d then best = f.best end
    end
  end
  -- a span let go (GIVE_UP_S) is the guard's again once the car is off it
  for id in pairs(g.released) do
    if not onPath[id] then g.released[id] = nil end
  end
  g.riding, g.onPath = riding, onPath
  -- backstop (bug 325): no span gap found, but the car rides a deck and its own path runs onto a missing tile over a drop
  -- that the look did not reach as a span (the next deck's span begins on another deck and is only looked at once the car
  -- is on it, is past a fork, or came late/stale). Only on a deck (ground well under the car, no tunnel), so a ground
  -- road, a road under a bridge and a car in a tunnel's cut are left alone; the drop test keeps a road going on at grade
  -- from counting, and a ready tile reads 'ready', so a normal drive over a loaded bridge is never braked for.
  if not best and M.BACKSTOP and not under and not inCut and gcar ~= nil and z > gcar + M.DECK_CLEAR_M then
    local rsp = nil
    for _, sp in ipairs(cands) do if riding[sp.id] and not sp.tunnel then rsp = sp; break end end
    if rsp then
      local bg = backstopScan(px, py, n, grid, groundAt, inp.solidAt, z, cands)
      if bg then bg.id, bg.span, bg.at, bg.rule = rsp.id, rsp, inp.clock, 'backstop'; best = bg end
    end
  end
  if best then
    local old = g.danger
    if old and old.id == best.id then best.since = old.since or old.at else best.since = inp.clock end
    if not old or old.id ~= best.id then g.stats.dangers = g.stats.dangers + 1 end
    -- the episode the rescue looks back on: the gap's span, its level, where the car last was on the approach
    local ep = g.ep
    if not ep or ep.id ~= best.id or ep.vehId ~= inp.vehId then
      ep = { id = best.id, span = best.span, vehId = inp.vehId }
      g.ep = ep
    end
    ep.level, ep.untilT = best.level, inp.clock + M.RESCUE_WINDOW_S
    if riding[best.id] then ep.confirmed = true end
    -- (on the approach, ON the solid deck at its level: well short of the gap, or, found late, the nearest place short
    -- of it. 331: a set-back must land on the deck, not on the ground under a viaduct -- onSolidDeck, not holds, which
    -- took the ground within SAFE_GROUND_M under the car, so a car only ~5 m up recorded a ground point and was set back
    -- below the deck. The deck must be solid there too, deckSolidAt: never a set-back onto a piece not solid yet.
    -- But onSolidDeck answers for the TILE at (x, y), not for what is under the wheels: a car on the GROUND under a
    -- finished viaduct, with the viaduct's own tile ready and solid overhead, passes it, and within LEVEL_M (6) the loose
    -- level test too. So where a ray is to be had and the car is on this span, keep the point only when the surface right
    -- under the wheels (one ray, only here) stands clearly above the block's OWN ground there (DECK_RISE_M) -- a deck, not
    -- the ground under it. Compared with the ground, not with the straight abutment line (best.level): a real deck sags
    -- 3 m and more below that line, so the line rejected most good places on a viaduct and a real fall found none. Off the
    -- span, on the approach, the car stands on the road's own ground, which counts. No ray (tests, no engine): the tile
    -- check stands alone, as before.)
    local onDeck = true
    if inp.surfaceAt and riding[best.id] then
      local surf, gnd = inp.surfaceAt(x, y, z), groundAt and groundAt(x, y)
      onDeck = surf ~= nil and gnd ~= nil and (surf - gnd) >= M.DECK_RISE_M
    end
    if best.d >= 3 and z >= best.level - M.LEVEL_M and (not ep.safe or best.d >= M.STOP_M + 3)
      and M.onSolidDeck(grid, inp.solidAt, x, y) and onDeck then
      ep.safe = { x, y, z, th }
    end
  end
  -- the rescue's episode: confirmed once the car is on its span, entered at the deck's level; one only predicted from
  -- the path is dropped as soon as a look no longer drives onto that span (its level check rejected it: a road falling
  -- away under the bridge, Codex review 2026-11-15 round 2)
  local ep = g.ep
  if ep and riding[ep.id] then ep.confirmed = true end
  if ep and not ep.confirmed and not onPath[ep.id] then g.ep = nil end
  g.danger = best
  g.dNow = best and best.d or nil
  return best
end

-- Pure: this frame's velocity scale (1: none) and whether to hold. inp = { v (m/s towards the gap: the velocity along
-- the heading the gap was found on; negative backing away, never braked), dt (s of simulation) }. g.dNow: m to the gap,
-- less what the car drove towards it since the look.
function M.brake(g, inp)
  local dg = g.danger
  if not dg or not g.dNow then return 1, false end
  local v, dt = inp.v, min(max(inp.dt or 0, 0), M.MAX_DT)
  if v <= 0 then return 1, false end
  g.dNow = g.dNow - v * dt
  local d = g.dNow
  local scale = 1
  if v > 1e-3 then
    local t = max(0, d) / v
    if t < M.DRAG_S then
      local u = min(1, max(0, (M.DRAG_S - t) / (M.DRAG_S - M.FULL_S)))
      scale = 1 - M.K_MAX * u * u * (3 - 2 * u) * dt
    end
    local cap = sqrt(2 * M.A * max(0, d - M.STOP_M))
    if v > cap then
      -- (no more than A_MAX unless the gap is too near for it)
      local need = v * v / (2 * max(0.1, d - M.HOLD_PAD_M))
      local target = max(cap, v - (need > M.A_MAX and min(need, M.A_HARD) or M.A_MAX) * dt)
      scale = min(scale, target / v)
    end
  end
  local hold = v > M.HOLD_MIN_MS and d - M.HOLD_PAD_M <= v * M.HOLD_LEAD_S
    and v * v / (2 * M.A_HARD) > d - M.HOLD_PAD_M
  return scale, hold
end

-- Pure: this frame's velocity scale for the joint ahead (1: none), as brake's: down to its speed where it begins.
function M.jointScale(g, v, dt)
  local jt = g.joint
  if not jt or v <= 0 then return 1 end
  dt = min(max(dt or 0, 0), M.MAX_DT)
  jt.d = jt.d - v * dt
  local cap = sqrt(jt.v * jt.v + 2 * M.A * max(0, jt.d))
  if v <= cap then return 1 end
  local need = (v * v - jt.v * jt.v) / (2 * max(0.1, jt.d))
  return max(cap, v - (need > M.A_MAX and min(need, M.A_HARD) or M.A_MAX) * dt) / v
end

-- (update) slow the car for the joint ahead, no gap acting. Returns the mode.
local function jointStep(g, ctx)
  local jt, pl = g.joint, ctx.pl
  if not jt then return 'clear' end
  local v = sqrt((pl.vx or 0) ^ 2 + (pl.vy or 0) ^ 2)
  local d = jt.d
  local scale = M.jointScale(g, v, ctx.dtSim)
  local veh = scale < 1 and ctx.getVeh and ctx.getVeh()
  if not veh then return 'clear' end
  if g.mode ~= 'slow' and M.DIAG and M._diagOk(g, 'joint', ctx.clock) then
    log('I', 'beamngEarth', string.format('deck guard: slowing for the joint at a bridge\'s missing road tile %s, its ground '
      .. 'near the deck\'s level (%.0f m ahead, %.0f m/s, to %.0f m/s)', tostring(jt.key), d, v, jt.v))
  end
  veh:applyClusterVelocityScaleAdd(-1, scale, 0, 0, 0)
  g.stats.frames = g.stats.frames + 1
  g.stats.lost = g.stats.lost + v * (1 - scale)
  return 'slow'
end

-- Pure: does something hold a car at (x, y, z) (a place to set it back to)? The block's ground within SAFE_GROUND_M
-- under it, or the road tile there in (grid as look's).
function M.holds(grid, groundAt, x, y, z)
  local gz = groundAt and groundAt(x, y)
  if gz and gz >= z - M.SAFE_GROUND_M then return true end
  if not grid then return false end
  local fx, fy = grid.xy(x, y)
  return (grid.at(floor(fx), floor(fy))) == 'ready'
end

-- Pure (bug 325 / 331): is (x, y) on a SOLID deck -- the road tile there in ('ready') AND its deck collider solid
-- (solidAt(x, y) == false means present but not solid yet; nil keeps the presence-only test for tunnels/tests/old
-- callers)? A rescue set-back point must be here, at the deck's height, never on the ground under a viaduct.
function M.onSolidDeck(grid, solidAt, x, y)
  if not grid then return false end
  local fx, fy = grid.xy(x, y)
  if (grid.at(floor(fx), floor(fy))) ~= 'ready' then return false end
  return solidAt == nil or solidAt(x, y) ~= false
end

-- Pure: the place to set the car back to ({ x, y, z, heading }) when it went into the gap anyway, or nil.
-- inp = { clock, x, y, z, vx, vy, groundAt, surfaceAt (x,y,z -> the solid surface height right under a point, nil if
-- none: bug 339), vehId (the car's: only the one that came up to the gap is set back) }: RESCUE_DROP under the deck's
-- level where it is (its abutments' line), in the span's corridor going along it, within RESCUE_WINDOW_S of the last gap
-- seen on that span, which the car entered at the deck's level (ep.confirmed: a look had it on the span, riding), AND
-- with nothing solid within SURFACE_HOLD_M under it (339: a real deck sags below the straight abutment line the drop
-- test uses, so a car driving fast on a solid deck read as fallen and was set back; a car on a surface never is).
function M.fell(g, inp)
  local ep = g.ep
  if not ep or not ep.safe or inp.clock > (ep.untilT or -math.huge) then return nil end
  if ep.vehId ~= inp.vehId then return nil end      -- (another car than the one that drove up to it)
  if not ep.confirmed then return nil end           -- (never on the span at its level: only predicted)
  if inp.clock - (g.lastRescue or -math.huge) < M.RESCUE_GAP_S then return nil end
  local sp = ep.span
  if sp.tunnel then return nil end
  if not inBox(sp.box, inp.x, inp.y, M.LAT_M + 4) then return nil end
  local dist, u, sx, sy = nearest(sp, inp.x, inp.y)
  if dist > M.LAT_M + 4 then return nil end
  local lz = inp.groundAt and levelAt(sp, u, inp.groundAt) or ep.level
  if inp.z >= (lz or ep.level) - M.RESCUE_DROP then return nil end
  local v = sqrt(inp.vx * inp.vx + inp.vy * inp.vy)
  if v >= M.MOVE_MIN and abs((inp.vx * sx + inp.vy * sy) / v) < M.COS_MIN then return nil end   -- (a road under it)
  -- (339: a solid surface within SURFACE_HOLD_M under the car -- it is on something, not falling. One ray, only here,
  -- where every cheaper test already says "fell". The drop test above is the straight line between the abutments; a real
  -- deck sags below it, so a car driving the solid deck at speed was below the line by RESCUE_DROP and wrongly set back.)
  if inp.surfaceAt then
    local sz = inp.surfaceAt(inp.x, inp.y, inp.z)
    if sz and sz >= inp.z - M.SURFACE_HOLD_M then return nil end
  end
  local back = ep.back
  if back and (inp.x - back[1]) ^ 2 + (inp.y - back[2]) ^ 2 <= M.RESCUE_AGAIN_M * M.RESCUE_AGAIN_M then
    g.ep = nil                                      -- (fallen again where it was set back: let go, no loop)
    g.stats.rescueLoops = (g.stats.rescueLoops or 0) + 1
    return nil
  end
  ep.back = ep.safe
  g.released[ep.id] = nil                           -- (let go of it before: guarded again)
  g.lastRescue = inp.clock
  g.stats.rescues = g.stats.rescues + 1
  return ep.safe
end

-- The road geotile keys the guard waits on now (pose.deckWait), or nil.
function M.waitKeys(g)
  local dg = g.danger or g.joint
  if not dg or type(dg.key) ~= 'string' or not dg.key:match('^g%d+_') then return nil end
  return { dg.key }
end

-- Is the guard holding the car or has it at rest at a gap (pose.guardHold: the server on every core meanwhile)?
function M.waiting(g) return g.held == true or g.mode == 'wait' end

-- Diagnostic lines (tq280; M.DIAG, on by default): info lines at the moments the guard acts, so that a player's log
-- tells a late bridge tile from a fall the guard never saw. They never change what the guard does: they read its state
-- and never write it (their own state is g.diag only: the limiter's times and the last look's below-line candidate),
-- ask the terrain nothing (levelAt fills the guard's height cache: never called here), make no engine call but the
-- road-tile lookup of a line going out, and every call is pcall'd (an error in one is never the guard's). No episode, no
-- pairing: each line stands alone. A line goes out only when the limiter admits it (one per kind every LOG_GAP_S),
-- asked before any text is made. Never a position: the tile key (the server's log has it too), metres, seconds, the
-- speed. test_deckguard.lua walks two guards in lockstep, diagnostics on and off: the same modes, engine calls and state.
function M._diagOk(g, kind, clock)
  local t = g.diag.t
  local last = t[kind]
  if last and clock >= last and clock - last < M.LOG_GAP_S then return false end
  t[kind] = clock
  return true
end

-- (update, after the hold branch, the guard acting on the gap ahead: braking or wanting to hold) braking starts (the
-- last frame's mode m0 was none of the acting ones), and a hold the guard wanted and did not make: its test failed, so
-- without a pause control, in the grace after a resume by hand, or else the game already paused (told apart from the
-- values the hold branch used; h.paused() is not asked again).
function M._diagActing(g, clock, m0, hold, v, h)
  local dg = g.danger
  if m0 ~= 'slow' and m0 ~= 'wait' and m0 ~= 'hold' and M._diagOk(g, 'brake', clock) then
    if dg.backstop then
      log('I', 'beamngEarth', string.format('deck guard: backstop braking -- on a deck, the drawn road ends %.0f m ahead '
        .. '(tile %s) and no span of the list reached it: the span list is behind the car (%.0f m/s)',
        g.dNow or -1, tostring(dg.key), v))
    else
      local by = dg.rule == 'ahead' and ' (a deck ahead chained onto from the one it rides)'
        or dg.rule == 'fork' and ' (a fork: every branch in the corridor has the gap)' or ''
      log('I', 'beamngEarth', string.format('deck guard: braking%s for a bridge whose road tile %s is missing (span %.0f m '
        .. 'long, %.0f m ahead, %.0f m/s)', by, tostring(dg.key), dg.span and dg.span.len or -1, g.dNow or -1, v))
    end
  end
  if hold and not g.held and M._diagOk(g, 'nohold', clock) then
    local why = not h and 'no pause control'
      or (clock - (g.resumedAt or -math.huge) < M.RESUME_GRACE_S and 'resumed by hand' or 'the game already paused')
    log('I', 'beamngEarth', string.format('deck guard: could not hold the car before a bridge whose road tile %s is '
      .. 'missing (%s)', tostring(dg.key), why))
  end
end

-- (update, just before it lets go of a hold it made, or the player resumed) how long the car waited there (the
-- give-up clock, g.waitS) and why. The give-up and the set-back have their own lines.
function M._diagEnded(g, clock, why)
  if M._diagOk(g, 'ended', clock) then
    log('I', 'beamngEarth', string.format('deck guard: hold ended after %.0f s waiting (%s)', g.waitS or 0, why))
  end
end

-- (update, when the guard lets go of a car it was braking -- not holding -- because the gap cleared) which tile. A hold
-- let go has its own line (_diagEnded); the give-up and the set-back theirs. Bug 351: a brake let go used to be silent,
-- so a drive log showed braking start and then nothing until the next, closer gap -- no way to see the first tile came.
function M._diagLetGo(g, clock, was)
  if M._diagOk(g, 'letgo', clock) then
    log('I', 'beamngEarth', string.format('deck guard: let go of the brake for tile %s (the tile came or the car left)',
      tostring(was and was.key)))
  end
end

-- (update, after each look) the car under the deck line of a mapped span it rides, the guard idle (no gap ahead, no
-- rescue armed): a fall the guard did not see, or only a dip of the deck or a lower ramp in its corridor (the line is
-- the abutments' straight line, not the deck: the text claims no fall). The line from the heights the guard already
-- cached (sp.z0, sp.z1, both ends known; read, never asked), riding and released as the look left them. The edge: at
-- the last look RESCUE_DROP or less under the line (or over it), now more, on the same span, at most 1 s later.
-- (bug 325) the list's spans round the car, once, when the car has just left a deck whose road carried on (an open,
-- non-abutted end) and the guard is clear: the moment a silent fall off a deck's end begins, so the log shows whether the
-- next deck's span was in the list at all. No engine call (reads g.spans only).
function M._diagSpans(g, clock, pl)
  local parts, near = {}, 0
  for i = 1, #g.spans do
    local sp = g.spans[i]
    if inBox(sp.box, pl.x, pl.y, M.LOOK_MAX_M) then
      near = near + 1
      if #parts < 12 then
        local hstr = ''
        if sp.dz then                                     -- server deck heights (DECK_HEIGHTS): how many arrived
          local h = 0
          for k = 1, sp.n do if sp.dz[k] then h = h + 1 end end
          hstr = string.format(' h%d/%d', h, sp.n)
        end
        parts[#parts + 1] = string.format('%s[%.0f,%.0f->%.0f,%.0f len%.0f abut%d%d%s%s]', tostring(sp.id),
          sp.pts[1], sp.pts[2], sp.pts[2 * sp.n - 1], sp.pts[2 * sp.n], sp.len,
          sp.abut0 and 1 or 0, sp.abut1 and 1 or 0, sp.tunnel and ' tun' or '', hstr)
      end
    end
  end
  log('I', 'beamngEarth', string.format('deck guard: car left a deck end, guard clear; %d span(s) of the list round the '
    .. 'car: %s', near, table.concat(parts, ' ')))
end

function M._diagLook(g, clock, pl, ctx)
  local d = g.diag
  local was, wasRel, wasT, rodeOpen = d.fid, d.frel, d.ft, d.rodeOpen
  d.fid = nil
  if next(g.riding) == nil then
    d.rodeOpen = false
    if rodeOpen and not g.danger and M._diagOk(g, 'leftdeck', clock) then pcall(M._diagSpans, g, clock, pl) end
    return
  end
  local x, y, z = pl.x, pl.y, pl.z
  local spans = g.spans
  local open = false
  for i = 1, #spans do
    local sp = spans[i]
    if g.riding[sp.id] and not sp.tunnel and not (sp.abut0 and sp.abut1) then open = true end
    local a, b = sp.z0, sp.z1
    if a and b and not sp.tunnel and g.riding[sp.id] and g.released[sp.id] == nil and inBox(sp.box, x, y, M.LAT_M) then
      local dist, u = nearest(sp, x, y)
      if dist <= M.LAT_M then
        local rel = z - (a + (b - a) * (sp.len > 1e-6 and min(1, max(0, u / sp.len)) or 0))
        if rel >= -M.RESCUE_DROP then
          if not d.fid then d.fid, d.frel, d.ft = sp.id, rel, clock end
        elseif was == sp.id and clock >= wasT and clock - wasT <= 1 and not g.danger
            and not (g.ep and g.ep.confirmed and clock <= (g.ep.untilT or -math.huge)) and M._diagOk(g, 'below', clock) then
          local grid = ctx.grid or (ctx.deckAt and M.pointGrid(ctx.deckAt))
          local st, key = 'unknown', nil
          if grid then
            local fx, fy = grid.xy(x, y)
            st, key = grid.at(floor(fx), floor(fy))
          end
          log('I', 'beamngEarth', string.format('deck guard: car below the deck line by %.0f m on a mapped bridge span '
            .. '(guard idle; %.0f m lower than %.2f s before; road tile under the car %s%s)', -rel, wasRel - rel,
            clock - wasT, tostring(st), key and (' ' .. tostring(key)) or ''))
        end
      end
    end
  end
  d.rodeOpen = open
end

-- The car set back to place p ({ x, y, z, heading }) on the approach, at rest.
local function setBack(g, ctx, veh, p, why)
  M.release(g, ctx.hold)
  log('W', 'beamngEarth', string.format('deck guard: %s: set back to (%.1f, %.1f)', why, p[1], p[2]))
  local th = p[4] or 0
  spawn.safeTeleport(veh, vec3(p[1], p[2], p[3] + 1), quatFromDir(vec3(cos(th), sin(th), 0)), nil, nil, nil, nil, false)
  veh:applyClusterVelocityScaleAdd(-1, 0, 0, 0, 0)
  g.danger, g.dNow, g.nextLook, g.mode, g.heldSafe, g.airS = nil, nil, ctx.clock + 0.5, 'rescue', nil, 0
  g.lastRescue = ctx.clock
  g.stats.setBacks = (g.stats.setBacks or 0) + 1
  return g.mode
end

-- Is the held car in the air (nothing solid under it), with a place to set it back to? Never let go there: it hung over
-- the end of a bridge until the gap was no longer seen ahead of it, and fell 19 m (I-695 Baltimore, 2026-12-27).
local function hanging(g, ctx, pl)
  return g.held and g.heldSafe ~= nil
    and not M.holds(ctx.grid or (ctx.deckAt and M.pointGrid(ctx.deckAt)), ctx.groundAt, pl.x, pl.y, pl.z)
end

-- Is the deck tile really in and solid at (x, y)? (A merely-planned height, sp.dz, exists before the tile loads -- the
-- lift must never drop the car onto one.) solidAt where the core gives it (bug 325: a present tile not solid yet is still
-- a gap), else deckAt 'ready'.
local function deckInAt(ctx, x, y)
  if ctx.solidAt then return ctx.solidAt(x, y) and true or false end
  if ctx.deckAt then return ctx.deckAt(x, y) == 'ready' end
  return false
end

-- bug 345: a car the guard HELD now has a deck arrived above it (the approach was not raised to the deck). Put it on the
-- deck, in its lane, facing along its way, rather than let it drive on under the deck into the abutment. Only: a held car;
-- a deck whose tile is in and solid at the car (deckInAt -- never a planned-only height); a deck DECK_RISE_M clearly above
-- the car; exactly one such deck (a stacked overpass is left alone); and the car's own route (Autodrive: ctx.routeDir) or
-- a span the car stood on the line of (a player: within LIFT_LANE_M). Returns the set-back mode on a lift, else nil.
local function liftUp(g, ctx, veh, pl)
  if not (M.LIFT and veh) then return nil end
  local x, y, z = pl.x, pl.y, pl.z
  local best, bu, bdx, bdy, bdz, bdist
  for _, sp in ipairs(g.spans) do
    if sp.dz and not sp.tunnel then
      local dist, u, sx, sy = nearest(sp, x, y)
      local dz, hw = deckLevelAt(sp, u)
      if dz and u >= 0 and u <= sp.len and dist <= (hw or M.LAT_M) + M.LIFT_MARGIN_M
        and dz - z >= M.DECK_RISE_M and deckInAt(ctx, x, y) then
        if not best then
          best, bu, bdx, bdy, bdz, bdist = sp, u, sx, sy, dz, dist
        elseif abs(dz - bdz) <= M.DECK_RISE_M then
          if dz < bdz then best, bu, bdx, bdy, bdz, bdist = sp, u, sx, sy, dz, dist end   -- the nearer face of one deck
        else
          return nil                                  -- a second deck at another height: a stack, do not guess
        end
      end
    end
  end
  if not best then return nil end
  -- (a car in a tunnel, or on a road that goes under the deck at an angle: a street over it, not its way. Atlanta,
  -- 2027-01-01: held in the Connector's cut for its late floor, put onto Piedmont Avenue over it, fell 5 m)
  local riding = g.riding or {}
  if not riding[best.id] then
    if g.danger and g.danger.span and g.danger.span.tunnel then return nil end
    for _, sp in ipairs(g.spans) do if sp.tunnel and riding[sp.id] then return nil end end
    local wx, wy = nil, nil
    if ctx.routeDir then wx, wy = ctx.routeDir(x, y) end
    if not wx and g.theta then wx, wy = cos(g.theta), sin(g.theta) end
    if wx and abs(wx * bdx + wy * bdy) < M.COS_MIN then return nil end
  end
  if not (ctx.routeDir ~= nil or bdist <= M.LIFT_LANE_M) then return nil end   -- a player must have stood on the line
  local dirx, diry = bdx or 1, bdy or 0
  if ctx.routeDir then
    local gx, gy = ctx.routeDir(x, y)
    if gx and (gx * gx + gy * gy) > 1e-6 then dirx, diry = gx, gy end
  elseif (dirx * cos(g.theta or 0) + diry * sin(g.theta or 0)) < 0 then
    dirx, diry = -dirx, -diry                          -- turn the span's line to agree with the car's heading
  end
  return setBack(g, ctx, veh, { x, y, bdz, atan2(diry, dirx) }, 'put on the deck that arrived above it')
end
M._liftUp = liftUp

-- With the engine. ctx = { clock, dtSim, dtReal, pl (core st.player: x y z vx vy), anchorId, getVeh() (the player's
-- vehicle or nil: called only with a gap ahead), force (guard also with the setting off: Autodrive), grid (roads.deckGrid) or deckAt, groundAt, solidAt (roads.deckSolidAt: a present tile not solid yet is still a gap, bug 325), hold (simhold) }. Returns the mode: 'off' | 'clear' | 'slow' | 'wait' | 'hold'.
function M.update(g, ctx)
  local pl = ctx.pl
  if not (M.ON or ctx.force) or not pl or pl.camera or g.aid == nil or g.aid ~= ctx.anchorId then
    if g.held and M.DIAG then pcall(M._diagEnded, g, ctx.clock, 'the guard off, a free camera or another area') end
    M.release(g, ctx.hold)
    g.danger, g.joint, g.mode = nil, nil, 'off'
    return g.mode
  end
  local clock = ctx.clock
  local wasDanger = g.danger    -- bug 351: to log the brake being let go when this look clears the gap (not a hold: that has its own line)
  if pl.vehicleId ~= g.vehId then M.switched(g, ctx.hold, pl.vehicleId) end    -- (another car: nothing of the old one's)
  if clock >= g.nextLook then
    g.nextLook = clock + M.LOOK_S
    M.look(g, { clock = clock, x = pl.x, y = pl.y, z = pl.z, vx = pl.vx or 0, vy = pl.vy or 0, vehId = pl.vehicleId,
      grid = ctx.grid, deckAt = ctx.deckAt, groundAt = ctx.groundAt, openAt = ctx.openAt, solidAt = ctx.solidAt,
      surfaceAt = ctx.surfaceAt, routeDir = ctx.routeDir, roughAt = ctx.roughAt, strip = ctx.strip, stripCtx = ctx.stripCtx })
    if M.DIAG then pcall(M._diagLook, g, clock, pl, ctx) end
  end
  -- bug 345: a car held under a deck that has now arrived above it -> put it on the deck (not let it drive on under it).
  -- liftUp fires only for a held car with the deck really in and solid above it, so a car merely being braked is untouched.
  if g.held then
    local veh = ctx.getVeh and ctx.getVeh()
    local lifted = veh and liftUp(g, ctx, veh, pl)
    if lifted then return lifted end
  end
  -- (nothing ahead and no gap just passed: no engine call at all)
  if not g.danger and not (g.ep and g.ep.confirmed and clock <= (g.ep.untilT or -math.huge)) then
    if hanging(g, ctx, pl) then
      local veh = ctx.getVeh and ctx.getVeh()
      if veh then return setBack(g, ctx, veh, g.heldSafe, 'the held car has nothing under it') end
    end
    if g.held and M.DIAG then pcall(M._diagEnded, g, clock, 'no gap ahead any more: the tile came or the car left') end
    if wasDanger and not g.held and M.DIAG then pcall(M._diagLetGo, g, clock, wasDanger) end
    M.release(g, ctx.hold, true)
    g.mode = jointStep(g, ctx)
    return g.mode
  end
  local veh = ctx.getVeh and ctx.getVeh()
  if not veh then g.mode = 'clear'; return g.mode end
  local vx, vy = pl.vx or 0, pl.vy or 0
  -- (the speed towards the gap: along the heading it was found on; backing away from it is never braked)
  local th = g.theta or 0
  local v = vx * cos(th) + vy * sin(th)
  local rescue = M.fell(g, { clock = clock, x = pl.x, y = pl.y, z = pl.z, vx = vx, vy = vy, groundAt = ctx.groundAt,
    surfaceAt = ctx.surfaceAt, vehId = pl.vehicleId })
  if rescue then
    return setBack(g, ctx, veh, rescue, 'the car went into the gap of a bridge not loaded yet')
  end
  if hanging(g, ctx, pl) then
    g.airS = (g.airS or 0) + (ctx.dtReal or ctx.dtSim or 0)
    if g.airS >= M.AIR_S or not g.danger then
      return setBack(g, ctx, veh, g.heldSafe, 'the held car has nothing under it')
    end
  else
    g.airS = 0
  end
  if not g.danger then
    if g.held and M.DIAG then pcall(M._diagEnded, g, clock, 'no gap ahead any more: the tile came or the car left') end
    if wasDanger and not g.held and M.DIAG then pcall(M._diagLetGo, g, clock, wasDanger) end
    M.release(g, ctx.hold, true); g.mode = jointStep(g, ctx); return g.mode
  end
  local h = ctx.hold
  if g.held then
    if h and not h.paused() then              -- (the player resumed by hand: no new hold for a while)
      if M.DIAG then pcall(M._diagEnded, g, clock, 'resumed by hand') end
      g.held, g.resumedAt = nil, clock
    end
  end
  local scale, hold = M.brake(g, { v = v, dt = ctx.dtSim })
  scale = min(scale, M.jointScale(g, v, ctx.dtSim))
  -- waiting at the line (or held): the give-up clock runs
  local atLine = (g.dNow or math.huge) <= M.STOP_M + 10 and abs(v) < M.WAIT_MS
  if atLine or g.held then
    g.waitS = (g.waitS or 0) + (ctx.dtReal or ctx.dtSim or 0)
    if g.waitS >= M.GIVE_UP_S then
      g.released[g.danger.id] = clock
      g.stats.giveUps = g.stats.giveUps + 1
      -- (driven on into the gap after all: set back, whenever that is)
      if g.ep and g.ep.id == g.danger.id then g.ep.confirmed, g.ep.untilT = true, math.huge end
      log('W', 'beamngEarth', string.format('deck guard: the road tile %s of a bridge ahead not loaded after %.0f s: '
        .. 'let go', tostring(g.danger.key), g.waitS))
      M.release(g, h)
      g.danger, g.dNow, g.waitS, g.mode = nil, nil, 0, 'clear'
      return g.mode
    end
  else
    g.waitS = 0
  end
  if hold and not g.held and h and not h.paused() and clock - (g.resumedAt or -math.huge) >= M.RESUME_GRACE_S then
    -- (BeamMP: gravity kept where something is under the car, as edgeguard.lua: without it the car rose off the road)
    h.pause(true, M.holds(ctx.grid or (ctx.deckAt and M.pointGrid(ctx.deckAt)), ctx.groundAt, pl.x, pl.y, pl.z))
    g.held = true
    g.heldSafe, g.airS = g.ep and g.ep.id == g.danger.id and g.ep.vehId == pl.vehicleId and g.ep.safe or nil, 0
    g.stats.holds = g.stats.holds + 1
    log('I', 'beamngEarth', string.format('deck guard: held %.0f m before a bridge whose road tile %s is not loaded',
      g.dNow or -1, tostring(g.danger.key)))
  end
  if M.DIAG and (scale < 1 or hold) then
    local m0 = g.mode                         -- (the last frame's: g.mode is set only on the way out)
    if (m0 ~= 'slow' and m0 ~= 'wait' and m0 ~= 'hold') or (hold and not g.held) then
      pcall(M._diagActing, g, clock, m0, hold, v, h)
    end
  end
  if g.held then g.mode = 'hold'; return g.mode end
  if scale < 1 then
    veh:applyClusterVelocityScaleAdd(-1, scale, 0, 0, 0)
    g.stats.frames = g.stats.frames + 1
    g.stats.lost = g.stats.lost + v * (1 - scale)
  end
  g.mode = atLine and 'wait' or (scale < 1 and 'slow' or 'clear')
  return g.mode
end

-- The player's car is another one (a vehicle switch, a new car; Codex review 2026-11-15): the old one's hold let go, its
-- gap, approach (the rescue's), riding and heading forgotten; the next look is the new car's.
function M.switched(g, h, vehId)
  M.release(g, h)
  g.joint = nil
  g.onPath = nil
  g.vehId, g.danger, g.dNow, g.ep, g.riding, g.released, g.theta, g.thetaT = vehId, nil, nil, nil, {}, {}, nil, nil
  g.waitS, g.resumedAt, g.nextLook = 0, nil, -math.huge
  if g.diag then g.diag.fid = nil end        -- (the diagnostics' last look: the old car's)
end

-- Let go of a hold the guard made (the tile came, the guard off, a new frame). giveBack: the tile came, the car goes on
-- at the speed the hold took (BeamMP; simhold.pause).
function M.release(g, h, giveBack)
  if g.held and h and h.paused() then h.pause(false, nil, giveBack) end
  g.held, g.heldSafe = nil, nil
end

return M
