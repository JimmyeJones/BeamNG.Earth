-- Terrain-follow: the drivable TerrainBlock is re-centred under the player in the SAME anchor
-- frame (docs/V1_1_SPEC.md 1a, docs/V1_2_DESIGN.md 1.2, 2.3, 12). Pure math + the prepare/commit
-- rule, so it runs under plain luajit.
--
-- The block has N = 1024 samples at squareSize 2.0 m (lattice.lua). Its collidable area is
-- [cx-1024, cx+1022] x [cy-1024, cy+1022] (2046 m, probe P1); it sits on the 8 x 8 L0 far tiles of
-- [cx-1024, cx+1024]^2. Its centre is always a multiple of 256 m.
--
-- Block size (docs/V1_4_SPEC.md 3.5, M4): configure(size) from the server's hello.blockSize picks the
-- table below and sets every active value (M.*) and derived local (REACH, ...). 512²: collidable
-- [c-512, c+510], centres on a 128 m grid, prepare at 128 m, commit at 192 m (hard 320 m), the
-- target 2 s ahead, the player kept >= 250 m inside the edges; fast mode above 150 m/s (target 3 s
-- ahead, >= 90 m inside, the prepare test 0.75 s ahead of the player); and the commit-time re-check:
-- a ready block that the player would leave the prepare box of within RECHECK_S is discarded and
-- re-prepared (two commits 0.3-0.4 s apart otherwise, 134 m/s at 37 deg) - but only while the
-- player stays out of the 150 m edge band for longer than the measured heightmap latency (at least
-- LATENCY_S) + RECHECK_SLACK_S (without that guard the re-check took a 250 m/s car off the block in
-- the offline model), not in fast mode, and never to re-request the same centre. A ready 512² block
-- that would still be no better than the current one at the hard commit distance is dropped too (it
-- blocked every new request until it left the reach). Every constant is flat (`M.X = expr`) so the server's tests read them
-- (server/tests/modsim.py lua_consts).

local lattice = require('beamngEarth/lattice')
local edgeguard = require('beamngEarth/edgeguard')

local M = {}

local floor, ceil, abs, max, min = math.floor, math.ceil, math.abs, math.max, math.min

-- 1024² (v1.3.1)
M.GRID_1024 = 256
M.PREPARE_DIST_1024 = 300
M.COMMIT_DIST_1024 = 450
M.HARD_COMMIT_DIST_1024 = 700
M.EDGE_MARGIN_1024 = 600
M.REACH_1024 = 1020 - M.EDGE_MARGIN_1024     -- 420 m; the collidable east/north edge is at +1022
M.LOOKAHEAD_S_1024 = 4
M.RECHECK_S_1024 = 0                         -- off
M.FAST_V_1024 = 1e9                          -- no fast mode
-- 512² (M4)
M.GRID_512 = 128
M.PREPARE_DIST_512 = 128
M.COMMIT_DIST_512 = 192
-- The next block's centre at least MIN_LEAD ahead of a moving player (M.target): at town speeds LOOKAHEAD_S put it one
-- grid step ahead, a move every 128 m, each a ~50 ms frame and a redraw of the sun's shadow map on a Steam Deck
-- (2026-10-23, 17 of 21 such redraws on a Baltimore drive); 256 m halves the moves at 16-67 mph, the player still
-- >= 229 m inside the edge in the offline model (the user: "you can try letting it get closer to the edge")
M.MIN_LEAD_512 = 256        -- the next block's centre at least this far ahead of a moving player (M.target)
M.MIN_LEAD_1024 = 0
M.MIN_LEAD_V = 2            -- (moving: faster than this, m/s)
M.HARD_COMMIT_DIST_512 = 320
M.EDGE_MARGIN_512 = 250
M.REACH_512 = 510 - M.EDGE_MARGIN_512        -- 260 m; the collidable east/north edge is at +510
M.LOOKAHEAD_S_512 = 5                       -- (was 2: a hop of 128-256 m at road speeds; 5 s hops 256-384 m: each
                                             -- move is a ~50 ms frame, the new block's first draw; 2026-10-15)
M.RECHECK_S_512 = 2
M.RECHECK_SAFE_512 = 510 - 150               -- the re-check waits only while the player stays this close
M.FAST_V_512 = 150
-- 512² fast mode (|v| > FAST_V)
M.FAST_V = 150
M.EDGE_MARGIN_FAST = 90
M.REACH_FAST = 510 - M.EDGE_MARGIN_FAST      -- 420 m
M.LOOKAHEAD_FAST_S = 3
M.PREP_AHEAD_FAST_S = 0.75
M.RECHECK_SLACK_S = 0.5
M.LATENCY_S = 1                              -- heightmap latency assumed until one is measured, and the
                                             -- re-check's minimum (s)

-- Adaptive look-ahead (227 step 2). The next block's centre is placed |v| * LOOKAHEAD_S ahead of the
-- player (M.target), clamped to `reach`. For the centre to stay ahead of the car through the whole
-- build, that lead must exceed |v| * buildTime (the distance the car covers while the block builds). The
-- fixed 5 s covers builds up to ~5 s; the Florida/Baltimore drives saw ~6 s heightmap builds (191, the
-- photo wait; the user drove 105-154 mph there), so the centre fell behind and the edge guard stopped
-- the car. Two parts: (1) the look-ahead time becomes the measured build time + a commit margin, floored
-- at the fixed LOOKAHEAD_S (today's 5 s / 4 s / 3 s) and capped at LEAD_CAP_S; (2) because MIN_LEAD
-- already pins the target near the normal reach, the reach itself is widened toward the fast-mode one
-- (mode()) so the centre can be placed far enough ahead - the car gets nearer the edge (down to the
-- fast-mode 90 m margin; the user: "you can try letting it get closer to the edge"), never past
-- REACH_FAST. buildLeadS is a high quantile of this session's real request->committed times (core
-- measures it at terrain_ready; nil until LEAD_MIN_SAMPLES are in, so this is inert on a cold cache and
-- in every pure test that does not set it). Above |v| * lead = REACH_FAST (about 134 mph at 6 s builds)
-- one 1 km block still cannot keep the car on it - the real lever there is a faster build (191) or a
-- bigger block. ADAPTIVE_LEAD = false = the fixed lead and reach (the A/B baseline).
M.ADAPTIVE_LEAD = true
M.LEAD_MARGIN_S = 1.0        -- added to the measured build time (the commit / block-transfer margin)
M.LEAD_WINDOW = 16           -- recent block times kept
M.LEAD_QUANTILE = 0.8        -- the high quantile of them taken as the build time to cover
M.LEAD_MIN_SAMPLES = 4       -- fewer than this: no measured lead yet, the fixed look-ahead only
M.LEAD_CAP_S_1024 = 10
M.LEAD_CAP_S_512 = 12
M.LEAD_CAP_S = M.LEAD_CAP_S_1024
M.buildLeadS = nil           -- s: the build-time quantile core passes in (nil: use the fixed look-ahead)

-- Push a measured build time onto a ring (newest last, at most LEAD_WINDOW kept). Edits and returns `ring`.
function M.pushBlockTime(ring, v)
  if type(v) ~= 'number' or v ~= v or v < 0 then return ring end
  ring[#ring + 1] = v
  while #ring > M.LEAD_WINDOW do table.remove(ring, 1) end
  return ring
end

-- The q-quantile (0..1, nearest-rank on a sorted copy) of a ring of build times, or nil with fewer than
-- LEAD_MIN_SAMPLES samples. q < 1 so one slow block does not dominate the lead.
function M.quantile(ring, q)
  local n = ring and #ring or 0
  if n < M.LEAD_MIN_SAMPLES then return nil end
  local s = {}
  for i = 1, n do s[i] = ring[i] end
  table.sort(s)
  local rank = ceil(max(1e-9, min(1, q)) * n)
  if rank < 1 then rank = 1 elseif rank > n then rank = n end
  return s[rank]
end

-- The look-ahead time at a base (LOOKAHEAD_S / LOOKAHEAD_FAST_S): the measured build quantile + margin,
-- floored at the base and capped at LEAD_CAP_S. The fixed base when the switch is off or nothing measured.
function M.leadTime(base)
  if not M.ADAPTIVE_LEAD or not M.buildLeadS then return base end
  return min(M.LEAD_CAP_S, max(base, M.buildLeadS + M.LEAD_MARGIN_S))
end

-- the active table (configure; the 1024² one at load)
M.SIZE = lattice.N             -- samples per side
M.SQUARE_SIZE = lattice.SQUARE -- m
M.HALF = lattice.HALF          -- block SW corner = centre - HALF
M.GRID = M.GRID_1024           -- block centres snap to this grid
M.PREPARE_DIST = M.PREPARE_DIST_1024         -- Chebyshev distance player -> centre that requests a new terrain
M.COMMIT_DIST = M.COMMIT_DIST_1024           -- ... that commits a ready one (once its uncovered strip is live)
M.MIN_LEAD = M.MIN_LEAD_1024
M.HARD_COMMIT_DIST = M.HARD_COMMIT_DIST_1024 -- ... that commits a ready one regardless (still >= 320 m from the edge)
M.EDGE_MARGIN = M.EDGE_MARGIN_1024           -- the new centre keeps the player at least this far from every edge
M.LOOKAHEAD_S = M.LOOKAHEAD_S_1024           -- target = snap256(player + velocity * LOOKAHEAD_S)
M.RECHECK_S = M.RECHECK_S_1024
M.RECHECK_SAFE = M.RECHECK_SAFE_512
M.FAST_MODE_V = M.FAST_V_1024
M.RETRY_S = 5                  -- wait after a terrain_error before asking again

-- Max |centre - player| per axis: 1020 - 600 = 420 m (design 1.2; the server's predict_centre uses
-- the same value). The collidable east/north edge is at +1022, so this keeps >= 602 m there.
M.REACH = M.REACH_1024
local REACH = M.REACH

-- The session's block (after lattice.configure), by its width: 2 km the *_1024 table (named for the v1.3.1 1024² at
-- 2 m), 1 km the *_512 one (512² at 2 m, 1024² at 1 m since 2026-11-01); every value derived from the lattice.
-- Returns the size in use.
function M.configure()
  local n = lattice.N
  local t = lattice.WIDTH >= 2048 and '_1024' or '_512'
  M.SQUARE_SIZE = lattice.SQUARE
  M.SIZE, M.HALF = n, n * M.SQUARE_SIZE / 2
  M.GRID, M.PREPARE_DIST, M.COMMIT_DIST = M['GRID' .. t], M['PREPARE_DIST' .. t], M['COMMIT_DIST' .. t]
  M.MIN_LEAD = M['MIN_LEAD' .. t]
  M.HARD_COMMIT_DIST, M.EDGE_MARGIN, M.REACH = M['HARD_COMMIT_DIST' .. t], M['EDGE_MARGIN' .. t], M['REACH' .. t]
  M.LOOKAHEAD_S, M.RECHECK_S, M.FAST_MODE_V = M['LOOKAHEAD_S' .. t], M['RECHECK_S' .. t], M['FAST_V' .. t]
  M.LEAD_CAP_S = M['LEAD_CAP_S' .. t]
  REACH = M.REACH
  return n
end

-- (lookahead s, reach m, prepare-test lead s) at this velocity: the fast mode above FAST_MODE_V.
local function mode(vx, vy)
  vx, vy = vx or 0, vy or 0
  local sp2 = vx * vx + vy * vy
  if sp2 > M.FAST_MODE_V * M.FAST_MODE_V then
    return M.leadTime(M.LOOKAHEAD_FAST_S), M.REACH_FAST, M.PREP_AHEAD_FAST_S
  end
  local lead = M.leadTime(M.LOOKAHEAD_S)
  local reach = REACH
  -- 227 step 2: MIN_LEAD already pins the target near the normal reach, so a longer look-ahead alone
  -- does nothing - the reach itself is the limit. When a slow measured build needs the centre placed
  -- further ahead than the normal reach to stay ahead of the car through the build (|v| * lead > reach),
  -- widen the reach toward the fast-mode one, i.e. let the car get nearer the edge (down to
  -- EDGE_MARGIN_FAST = 90 m; the user: "you can try letting it get closer to the edge"). Never past
  -- REACH_FAST: beyond |v| * lead = REACH_FAST one 1 km block cannot keep the car on it (191 / a bigger block).
  if M.ADAPTIVE_LEAD and M.buildLeadS then
    local need = math.sqrt(sp2) * lead
    if need > reach then reach = min(M.REACH_FAST, need) end
  end
  return lead, reach, 0
end

-- The reach at this velocity (REACH; fast mode: REACH_FAST).
function M.reachFor(vx, vy)
  local _, reach = mode(vx, vy)
  return reach
end

function M.snap(v) return floor(v / M.GRID + 0.5) * M.GRID end

function M.cheb(ax, ay, bx, by) return max(abs(ax - bx), abs(ay - by)) end

-- Snap one axis, then pull it back onto the grid inside [p - reach, p + reach].
-- The interval is 840 m wide (512²: 520 m), so it always holds a multiple of the grid.
local function clampAxis(c, p, reach)
  if c > p + reach then
    c = floor((p + reach) / M.GRID) * M.GRID
  elseif c < p - reach then
    c = ceil((p - reach) / M.GRID) * M.GRID
  end
  return c
end

-- Block centre nearest to (tx, ty) that keeps a player at (px, py) within reach (default: the
-- active REACH) of it on both axes.
function M.centreNear(tx, ty, px, py, reach)
  reach = reach or REACH
  return clampAxis(M.snap(tx), px, reach), clampAxis(M.snap(ty), py, reach)
end

-- Centre of the next block for a player at (px, py) moving at (vx, vy) m/s.
function M.target(px, py, vx, vy)
  local t, reach = mode(vx, vy)
  local lx, ly = (vx or 0) * t, (vy or 0) * t
  -- at town speeds LOOKAHEAD_S puts the next block one grid step ahead: a move every 128 m; at least MIN_LEAD ahead
  -- (while moving), every move goes about twice as far
  local v2 = (vx or 0) * (vx or 0) + (vy or 0) * (vy or 0)
  local l2 = lx * lx + ly * ly
  if M.MIN_LEAD > 0 and v2 > M.MIN_LEAD_V * M.MIN_LEAD_V and l2 < M.MIN_LEAD * M.MIN_LEAD then
    local k = M.MIN_LEAD / math.sqrt(v2)
    lx, ly = vx * k, vy * k
  end
  return M.centreNear(px + lx, py + ly, px, py, reach)
end

-- Seconds until a player at (px, py) moving at (vx, vy) is `dist` (Chebyshev) from (cx, cy)
-- (0 if already past it on an axis it moves along; math.huge at rest).
local function axisTime(p, v, c, dist)
  if abs(v) <= 1e-9 then return math.huge end
  return max(0, ((v > 0 and c + dist or c - dist) - p) / v)
end

function M.timeTo(px, py, vx, vy, cx, cy, dist)
  return min(axisTime(px, vx, cx, dist), axisTime(py, vy, cy, dist))
end

-- Block SW corner for a centre (the TerrainBlock position).
function M.blockOrigin(cx, cy) return lattice.blockOrigin(cx, cy) end

-- True when the target for this pose is not the pending block (a re-request would ask for another one).
local function retargets(px, py, vx, vy, pending)
  -- (a block taken from the server's ready set instead of the target, M.preferReady: never a "better" target, or the
  -- re-check dropped it, the next frame took it again, and so on every 0.1-0.3 s with the block never committed:
  -- nyc_speed.py down Midtown at 200 mph, 2026-11-02)
  if pending.preferred then return false end
  local tx, ty = M.target(px, py, vx, vy)
  return tx ~= pending.cx or ty ~= pending.cy
end

-- The prepare/commit rule.
--   px, py, vx, vy: player position / velocity in the current anchor frame
--   cx, cy: centre of the committed block (nil before the first terrain)
--   pending: nil or { cx, cy, ready } (the terrain request in flight)
--   gate: optional function(ncx, ncy) -> true when every far tile that the move uncovers
--     (old block - new block) is live and the new block's area is split down to L0 (design 2.3
--     "commit gating", farfield.uncoverReady); nil = always true
--   latency: the last measured heightmap latency, s (the 512² re-check; nil = LATENCY_S)
-- Returns 'prepare' (+ new cx, cy), 'commit', 'discard' or nil. 'commit' is a request: the caller
-- runs it in a governor heavy slot (governor.lua), so it may be returned on several frames.
-- Pure: is the block's centre still ahead of a player moving at town speed, the target set by MIN_LEAD (decide)?
function M.centreAhead(px, py, vx, vy, cx, cy)
  vx, vy = vx or 0, vy or 0
  local v2 = vx * vx + vy * vy
  if M.MIN_LEAD <= 0 or v2 <= M.MIN_LEAD_V * M.MIN_LEAD_V or v2 * M.LOOKAHEAD_S * M.LOOKAHEAD_S >= M.MIN_LEAD * M.MIN_LEAD then
    return false
  end
  return (cx - px) * vx + (cy - py) * vy > 0 and M.cheb(px, py, cx, cy) <= M.MIN_LEAD + M.GRID
end

-- The hard commit distance at a speed: HARD_COMMIT_DIST, nearer where the edge guard would warn sooner (its warning
-- distance grows with the braking distance; at 116 mph a ready block held by the gate waited past the warning, the
-- user's Baltimore drive 2026-11-01): a ready, better block is taken COMMIT_MARGIN before the warning would show,
-- never nearer than COMMIT_DIST.
M.COMMIT_MARGIN = 10
-- The edge guard's warning distance with a healthy server (edgeguard.warnDistance's cap): the car this far from the
-- edge is WARN_LATE_M past the commit distance, so the next block is late; nearer it is on time, however fast.
M.WARN_LATE_M = 30
function M.warnCap()
  return M.HALF - M.SQUARE_SIZE - M.COMMIT_DIST - M.WARN_LATE_M
end
function M.hardCommitDist(vx, vy)
  local sp = math.sqrt((vx or 0) ^ 2 + (vy or 0) ^ 2)
  local edge = M.HALF - M.SQUARE_SIZE                 -- the collidable edge's distance from the centre (the nearer side)
  return max(M.COMMIT_DIST, min(M.HARD_COMMIT_DIST, edge - edgeguard.warnDistance(sp, M.warnCap()) - M.COMMIT_MARGIN))
end

-- A ready block without its photo waits for it past the hard commit distance too (2026-12-21: at 75 mph the whole ground
-- turned the level's flat brown for 1.6 s, "world randomly unloads"; the server sends a block after 1.5 s without a
-- photo rather than hold the car, and the photo came ~2 s after it), while waiting costs nothing: the car still on the
-- block in use, PHOTO_NEAR_M of it ahead and PHOTO_LEAD_S before the edge guard's stop line (the nearer rule), and the
-- waiting block not yet one that would ask for its own successor (that request would come late by the wait).
M.PHOTO_NEAR_M = 100    -- m of the block in use left ahead at least (the far tiles' ground starts at its edge)
M.PHOTO_LEAD_S = 2.0    -- s before the edge guard's stop line (its pause: PAUSE_LEAD_S)
function M.photoHoldDist(vx, vy)
  local sp = math.sqrt((vx or 0) ^ 2 + (vy or 0) ^ 2)
  local edge = M.HALF - M.SQUARE_SIZE
  return min(edge - M.PHOTO_NEAR_M, edge - edgeguard.STOP_M - M.COMMIT_MARGIN - M.PHOTO_LEAD_S * sp)
end
function M.photoHolds(px, py, vx, vy, d, pending)
  return d <= M.photoHoldDist(vx, vy)
    and (M.cheb(px, py, pending.cx, pending.cy) <= M.PREPARE_DIST or M.centreAhead(px, py, vx, vy, pending.cx, pending.cy))
end

-- Is a ready block's ground fit to take the place of the one in use (block: st.block, blockMsg: the message it came
-- with)? A provisional block (terrain message "rough": the DEM's ground, its roads not graded; the graded one follows as
-- a refresh) is not, over graded ground: swapped in under a car at 30 mph its road stood higher and threw the car up at
-- 1.9 m/s, 1.5 s before the graded block came, with 200 m of the graded one still ahead (Hampton, 2026-12-27). It waits
-- like a block without its photo (photoHolds): taken when the car needs it, whatever its ground.
function M.groundFit(msg, block, blockMsg)
  if type(msg) ~= 'table' or not msg.rough then return true end
  if not block or type(blockMsg) ~= 'table' or blockMsg.cx ~= block.cx or blockMsg.cy ~= block.cy then return true end
  return blockMsg.rough and true or false
end

-- An Autodrive car that waits for its road takes a ready block at once, graded or not (core.lua's gate), but its graded
-- ground is often right behind: near 33.75624,-84.37828 the car sank 9.5 m with the stand-in's ground and was back up
-- 0.7 s later (2027-01-01). It gives that ground ROUGH_WAIT_S, while it has the block in use under it to spare.
-- tp: the pending block (gets roughAt); d: m from the middle of the block in use. Is the commit put off this frame?
M.ROUGH_WAIT_S = 4.0
M.ROUGH_STILL_MS = 1.0
function M.roughWaits(tp, block, blockMsg, waiting, d, speed, now)
  if not tp or not tp.ready or M.groundFit(tp.msg, block, blockMsg) then return false end
  -- (a standing car too, and a wait begun is kept: a road came while the car stood, it waited no more and sank 6.8 m
  -- with the stand-in 0.1 s later, 2.9 s before the graded ground: 33.75401,-84.37849)
  if not (waiting or tp.roughAt or (speed or 0) < M.ROUGH_STILL_MS) then return false end
  tp.roughAt = tp.roughAt or now
  return now - tp.roughAt < M.ROUGH_WAIT_S
    and d + (speed or 0) * M.PHOTO_LEAD_S <= M.HALF - M.SQUARE_SIZE - edgeguard.STOP_M - M.COMMIT_MARGIN
end

-- photo: function() -> false while the ready block has no photo and the one in use shows one (nil: never waits for it)
function M.decide(px, py, vx, vy, cx, cy, pending, now, retryAt, gate, latency, photo)
  if not cx then return nil end
  local _, reach, ahead = mode(vx, vy)
  local d = M.cheb(px, py, cx, cy)
  if pending then
    local pd = M.cheb(px, py, pending.cx, pending.cy)
    -- past the commit distance a ready block is taken whenever it is better than the current one,
    -- even if it no longer keeps the full 600 m margin (late answer): the next request follows at once
    if pending.ready and pd < d and d > M.COMMIT_DIST then
      -- 512² commit-time re-check (see the top): a block the player would soon need to replace is
      -- re-prepared instead, while there is time for that
      -- (the latency is at least LATENCY_S: the last measured one says little about the next request)
      -- (not where MIN_LEAD sets the target: the block is then that far ahead by design, and the box test, symmetric,
      -- took it for one the player would soon leave: ready blocks thrown away and asked again at town speeds)
      local r = M.RECHECK_S
      local lt = M.LOOKAHEAD_S
      local leadSet = M.MIN_LEAD > 0 and ((vx or 0) ^ 2 + (vy or 0) ^ 2) * lt * lt < M.MIN_LEAD * M.MIN_LEAD
      if r > 0 and ahead == 0 and not leadSet and d <= M.HARD_COMMIT_DIST
        and M.cheb(px + (vx or 0) * r, py + (vy or 0) * r, pending.cx, pending.cy) > M.PREPARE_DIST
        and M.timeTo(px, py, vx or 0, vy or 0, cx, cy, M.RECHECK_SAFE)
          > max(latency or M.LATENCY_S, M.LATENCY_S) + M.RECHECK_SLACK_S
        and retargets(px, py, vx, vy, pending) then
        return 'discard'
      end
      if d > M.hardCommitDist(vx, vy) then
        if photo and not photo() and M.photoHolds(px, py, vx, vy, d, pending) then return nil end
        return 'commit'
      end
      if not gate or gate(pending.cx, pending.cy) then return 'commit' end
      return nil -- better than the current block: wait for the uncovered strip's tiles, keep it
    end
    -- 512²: a ready block that is still no better than the current one where the
    -- player reaches the hard commit distance (straight on) is never committed, and it blocks every
    -- new request until it leaves the reach, which is only 250 m (fast mode 90 m) from the edge: drop
    -- it, and the next frame asks for the current target. (A block prepared while the player was
    -- behind the centre, one grid step to the side of the way it goes, took the player off the block
    -- at 200 m/s in the offline model.)
    if pending.ready and M.RECHECK_S > 0 and pd >= d then
      local t = M.timeTo(px, py, vx or 0, vy or 0, cx, cy, M.HARD_COMMIT_DIST)
      if t < math.huge then
        local qx, qy = px + (vx or 0) * t, py + (vy or 0) * t
        if M.cheb(qx, qy, pending.cx, pending.cy) >= M.cheb(qx, qy, cx, cy) and retargets(px, py, vx, vy, pending) then
          return 'discard'
        end
      end
    end
    -- a prepared centre that would no longer keep the player 600 m inside its edges is useless
    if pd > reach then return 'discard' end
    return nil
  end
  -- the prepare test point: the player (fast mode: PREP_AHEAD_FAST_S ahead)
  if M.cheb(px + (vx or 0) * ahead, py + (vy or 0) * ahead, cx, cy) <= M.PREPARE_DIST or now < (retryAt or 0) then
    return nil
  end
  -- (MIN_LEAD: the block just committed is centred ahead of the player; the box test, symmetric, asked for the next one
  -- at once, and a prediction made then was overtaken by the bend: the next one once the player is past this centre)
  if M.centreAhead(px, py, vx, vy, cx, cy) then return nil end
  local tx, ty = M.target(px, py, vx, vy)
  if tx == cx and ty == cy then return nil end -- heading back towards the centre: nothing to gain
  local r = M.preferReady(px, py, vx, vy, tx, ty, cx, cy, reach)
  if r then return 'prepare', r[1], r[2], true end      -- (preferred: see retargets)
  return 'prepare', tx, ty
end

-- Blocks the server has built already ('terrain_ready_set': its cache round the player, prefetched): { ["cx_cy"] = {cx,
-- cy} }. A request may take one of them instead of its own target (M.preferReady): at 500 mph the server's guess of the
-- next request missed by a grid step or two half the time, and the block asked for was built from scratch (the game
-- held the car for its ground, Indianapolis 2026-10-30).
M.ready = {}
M.READY_STEPS = 2       -- grid steps a ready block may be from the target (Chebyshev)
function M.setReady(list)
  local r = {}
  for _, c in ipairs(list or {}) do
    if type(c) == 'table' and tonumber(c[1]) and tonumber(c[2]) then r[c[1] .. '_' .. c[2]] = { tonumber(c[1]), tonumber(c[2]) } end
  end
  M.ready = r
end
-- Pure (but for M.ready): the ready centre to ask for instead of the target (tx, ty), or nil: within READY_STEPS grid
-- steps of it, keeping the player within reach, not the current centre; the nearest to the target, then the one
-- furthest along the way the player goes.
function M.preferReady(px, py, vx, vy, tx, ty, cx, cy, reach)
  local best, bd, ba = nil, math.huge, -math.huge
  for _, c in pairs(M.ready) do
    local d = M.cheb(c[1], c[2], tx, ty)
    if d <= M.READY_STEPS * M.GRID and M.cheb(px, py, c[1], c[2]) <= reach and not (c[1] == cx and c[2] == cy) then
      local along = (c[1] - px) * (vx or 0) + (c[2] - py) * (vy or 0)
      if d < bd or (d == bd and along > ba) then best, bd, ba = c, d, along end
    end
  end
  return best
end

-- Distances for the UI: to the prepare threshold and to the commit threshold (<= 0 = passed).
-- Altitude rule (the user, 2026-10-13: "at high flying altitude we can stop the block following but bring it
-- back at low altitude"). High above the ground nothing needs the physics block, and at 300 m/s its builds
-- cannot keep up (~1 s per answer). The ground is the server's ground_ahead (the highest ground near the
-- straight path for the next 10 s; the far tiles do not collide, so the mod cannot measure it). Holds above
-- HOLD_AGL; follows again once the height, less what HOLD_LEAD_S of the current descent takes, is below
-- RESUME_AGL, so the block is under the player before it gets low. groundZ nil (no answer, a stale one):
-- never holds.
M.HOLD_AGL = 300        -- m (~1,000 ft)
M.RESUME_AGL = 150      -- m
M.HOLD_LEAD_S = 8       -- s of descent looked ahead
M.GROUND_STALE_S = 3    -- s: an older ground_ahead does not count

function M.altitudeHold(holding, z, vz, groundZ)
  if not groundZ then return false end
  local agl = z - groundZ + min(0, vz or 0) * M.HOLD_LEAD_S
  if holding then return agl > M.RESUME_AGL end
  return agl > M.HOLD_AGL
end

function M.thresholds(px, py, cx, cy)
  if not cx then return nil end
  local d = M.cheb(px, py, cx, cy)
  return M.PREPARE_DIST - d, M.COMMIT_DIST - d, d
end

M.configure()      -- (the default block, lattice's: 1024 x 1 m, the 1 km table)

return M
