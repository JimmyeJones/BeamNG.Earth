-- Soft slow-down when the world is behind (the settings page's "Soft slow-down when the world is behind", the user
-- 2026-11-11: "add it as a setting and ill test it myself later"; always on in a BeamMP session). GTA III's trick (its
-- streamer slowed the player when it fell behind instead of stopping him): when the next terrain block is late and the
-- car nears the edge of the collidable ground, the car is braked smoothly so it reaches the edge later, and slowly; the
-- edge guard's hold (edgeguard.lua) stays the last resort, for a slow car.
--
-- Why it is on in BeamMP (2026-12-21 two-player test): there the hold cannot pause the game, it zeroes our car's velocity
-- (simhold.lua), so a late block stopped the car dead from 60-100 mph, six times in one evening ("WOAH it just stopped
-- me"), with no slowing first. Of the 11 holds on the owner's PC, 8 lasted under 1.1 s: the block was nearly there.
-- The first version took at most 4 % of the speed a second (~2 mph/s at 100 mph), which bought almost no time before
-- the pause. Now a braking curve:
--   on      only with a healthy server whose block is late: the car nearer the edge than an on-time block lets it get
--           (edgeguard's warnCap, follow.warnCap), driving towards it faster than MIN_SPEED
--   curve   the speed towards each edge kept under sqrt(2 * A_CURVE * (d - STOP_M - PAD_M)): a car following it stops
--           PAD_M before the stop line; a late block typically comes in < 2 s, the car then still well above a crawl
--   brake   decel = (excess over the curve) / TAU, at most A_MAX (~0.4 g, a firm but ordinary stop), ramped in at JERK
--           (no jolt) and out at RELEASE once the block comes (the cap lifts: the car is inside the new block)
--   applied the whole vehicle's velocity scaled (applyClusterVelocityScaleAdd(-1, scale, 0, 0, 0): every node, so the
--           car's own motion stays as it is), once a frame; never below MIN_SPEED (the guard's hold takes over there)
-- step() is pure (luajit tests: mod/tests/test_softdrag.lua); update() does the engine call.
local M = {}

M.ON = false            -- the setting (single player)
M.MP_ON = true          -- in a BeamMP session whatever the setting: there the hold is an instant stop (simhold.lua)
M.A_CURVE = 3.0         -- m/s^2: the braking curve's deceleration
M.A_MAX = 4.0           -- m/s^2: the most applied
M.JERK = 6.0            -- m/s^3: how fast the braking ramps in
M.RELEASE = 12.0        -- m/s^3: ... and out
M.TAU = 0.5             -- s: the excess over the curve taken off in this long (before A_MAX)
M.MIN_SPEED = 4.0       -- m/s (9 mph): slower, never braked (the edge guard holds a car this slow gently)
M.STOP_M = 15           -- m inside the edge (edgeguard.STOP_M)
M.PAD_M = 5             -- m before the stop line where the curve reaches 0
M.MAX_DT = 0.1          -- s: a longer frame applies this much at most
M.ACTIVE_A = 0.05       -- m/s^2: braking at least this much counts as active (the banner)

M.stats = { frames = 0, lost = 0 }      -- frames braked, m/s taken in all (the status / tests)

local min, max, sqrt = math.min, math.max, math.sqrt

function M.setEnabled(on) M.ON = on == true end

local function mpSession()
  local ok, sh = pcall(require, 'beamngEarth/simhold')
  return ok and type(sh) == 'table' and sh.mpSession and sh.mpSession() or false
end

-- Is it on (the setting, or a BeamMP session)?
function M.enabled()
  return M.ON or (M.MP_ON and mpSession()) or false
end

-- The highest speed towards an edge `dist` m away on the curve.
function M.curve(dist)
  return sqrt(2 * M.A_CURVE * max(0, dist - M.STOP_M - M.PAD_M))
end

-- Pure: the deceleration wanted (m/s^2, before the ramp). inp = { x, y, vx, vy, box = { x0, y0, x1, y1 }, warnCap (m:
-- how near the edge an on-time block lets the car get; nil: no healthy server: none) }.
function M.target(inp)
  local cap = inp.warnCap
  if not cap then return 0 end
  local x, y, vx, vy, b = inp.x, inp.y, inp.vx, inp.vy, inp.box
  if sqrt(vx * vx + vy * vy) < M.MIN_SPEED then return 0 end
  local d = min(x - b[1], b[3] - x, y - b[2], b[4] - y)
  if d >= cap then return 0 end         -- (as near as an on-time block lets it get: not late)
  local over = 0
  if vx > 0 then over = max(over, vx - M.curve(b[3] - x)) end
  if vx < 0 then over = max(over, -vx - M.curve(x - b[1])) end
  if vy > 0 then over = max(over, vy - M.curve(b[4] - y)) end
  if vy < 0 then over = max(over, -vy - M.curve(y - b[2])) end
  return min(M.A_MAX, over / M.TAU)
end

-- Pure: one frame. g: the state ({ a = the deceleration applied }, kept between frames; a fresh one if nil), inp as
-- target's plus dt. Returns the scale to apply to the velocity (1: none).
function M.step(inp, g)
  g = g or {}
  local dt = min(max(inp.dt or 0, 0), M.MAX_DT)
  local want = M.target(inp)
  local a = g.a or 0
  if want > a then a = min(want, a + M.JERK * dt) else a = max(want, a - M.RELEASE * dt) end
  g.a = a
  if a <= 0 or dt <= 0 then return 1 end
  local v = sqrt(inp.vx * inp.vx + inp.vy * inp.vy)
  if v <= M.MIN_SPEED then return 1 end
  return max(M.MIN_SPEED / v, 1 - a * dt / v)
end

local state = { a = 0 }
local last = nil
-- Is it braking the car now (the banner's "slowing down" line)?
function M.active() return (state.a or 0) >= M.ACTIVE_A end
function M.reset() state.a, last = 0, nil end

-- Is the vehicle this player's own (single player: yes; BeamMP: MPVehicleGE.isOwn)? The camera may be on another
-- player's car: their game drives and brakes it, scaling our copy's velocity here only fights the sync.
local function own(veh)
  local mp = rawget(_G, 'MPVehicleGE')
  if type(mp) == 'table' and type(mp.isOwn) == 'function' then
    local ok, v = pcall(mp.isOwn, veh:getID())
    return ok and v == true
  end
  return true
end

-- One frame: veh the player's vehicle, box the collidable area, warnCap as step's, clock (s).
function M.update(veh, box, warnCap, clock)
  if not veh or not box or not M.enabled() or not own(veh) then M.reset(); return 1 end
  local dt = last and (clock - last) or 0
  last = clock
  local p, v = veh:getPosition(), veh:getVelocity()
  local scale = M.step({ x = p.x, y = p.y, vx = v.x, vy = v.y, box = box, warnCap = warnCap, dt = dt }, state)
  if scale < 1 then
    veh:applyClusterVelocityScaleAdd(-1, scale, 0, 0, 0)
    M.stats.frames = M.stats.frames + 1
    M.stats.lost = M.stats.lost + sqrt(v.x * v.x + v.y * v.y) * (1 - scale)
  end
  return scale
end

return M
