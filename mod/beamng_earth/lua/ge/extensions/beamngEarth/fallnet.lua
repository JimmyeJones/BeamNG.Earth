-- The last net under the player's car: one that falls through a hole in the world (a tunnel floor, a lake bottom or a
-- piece of ground that is not there) is set back on the last solid place it drove over, at rest, heading kept. In one
-- evening (2026-12-26) four cars fell for good: a lake at Smith Mountain Lake, a taxiway at Roanoke, the Hampton Roads
-- tunnel; the edge guard, the deck guard and the teleport's own guard each know only their kind of gap.
--
-- Every LOOK_S one short ray under the car. Something there: the place is remembered (KEEP of them, SPACE_M apart).
-- Nothing there, falling FALL_MS or faster, DROP_M under the last of them, and nothing at all under the car (a long ray,
-- only then): set back. Never far from them (REACH_M) or long after (AGE_S): an aircraft that left the ground is not one
-- that fell through it.
--
-- A car that never stood here (a jump that set it down right over a hole: beside the Hampton Roads tunnel's mouth it fell
-- for 70 s, to -7525 m, 2026-12-27) has no such place: it goes on the nearest solid ground round where it began to fall
-- (RINGS), at that height or near it (LEVEL_M). So does one whose last such place is too far or too long ago (a landing
-- on Smith Mountain Lake at 274 mph went through the bed, sank and fell for good, 2026-12-26). Pure (mod/tests/test_fallnet.lua); core.lua M._fallNet does the engine calls.
local M = {}

M.LOOK_S = 0.5
M.NEAR_M = 4            -- m under the reference point: standing on it
M.KEEP = 8
M.SPACE_M = 12
M.DROP_M = 25
M.FALL_MS = 12
-- A car one of our guards holds is slowed every frame: its ground gone, it sinks at 3 m/s, never FALL_MS (bug 322: 57 s,
-- 170 m deep under the Fort McHenry Tunnel). Held, this far down with nothing under it is enough.
M.HELD_DROP_M = 3
M.HELD_MS = 0.3
M.REACH_M = 600
M.AGE_S = 90
M.BACK_M = 20           -- m at least from the last solid place, where there is one farther back (not the hole's rim)
M.FAR_RAY_M = 3000
M.RINGS = { 10, 20, 35, 55, 80, 120, 170, 240 }     -- m round it, RING_N directions each
M.RING_N = 12
M.LEVEL_M = 30          -- m above or below where it began to fall
M.REST_MS = 3           -- falling slower: not falling yet (its place is remembered: s.from)
M.TRIES = 3             -- on this ground at most, until it stood somewhere

function M.new() return { spots = {}, nextLook = -math.huge, tries = 0 } end

function M.reset(s) s.spots, s.back, s.anchorId, s.vehId, s.from, s.tries = {}, nil, nil, nil, nil, 0 end

-- The nearest solid ground round s.from: every direction of a ring, the one nearest its height; the next ring only when
-- the whole one is a hole.
local function groundNear(s, inp)
  local f = s.from
  for _, r in ipairs(M.RINGS) do
    local best, off = nil, math.huge
    for i = 0, M.RING_N - 1 do
      local a = 2 * math.pi * i / M.RING_N
      local x, y = f.x + r * math.cos(a), f.y + r * math.sin(a)
      local g = inp.under(x, y, f.z + M.LEVEL_M, 2 * M.LEVEL_M)
      if g and math.abs(g - f.z) < off then best, off = { x = x, y = y, z = g + 0.5, hx = f.hx, hy = f.hy }, math.abs(g - f.z) end
    end
    if best then return best end
  end
end

-- inp = { t (s), x, y, z, vz, hx, hy (heading), anchorId, vehId, held (by a guard of ours), under(x, y, z, len) -> the height of the collision under
-- (x, y, z) within len m, or nil }. Returns the place to set the car back to ({ x, y, z, hx, hy }) or nil.
function M.step(s, inp)
  if s.anchorId ~= inp.anchorId or s.vehId ~= inp.vehId then
    M.reset(s)
    s.anchorId, s.vehId = inp.anchorId, inp.vehId
  end
  if inp.t < s.nextLook then return nil end
  s.nextLook = inp.t + M.LOOK_S
  local spots = s.spots
  local last = spots[#spots]
  local x, y, z = inp.x, inp.y, inp.z
  if not s.from or inp.vz > -M.REST_MS then s.from = { x = x, y = y, z = z, hx = inp.hx, hy = inp.hy, t = inp.t } end
  local fall, drop = M.FALL_MS, M.DROP_M
  if inp.held then fall, drop = M.HELD_MS, M.HELD_DROP_M end
  if inp.under(x, y, z + 1, M.NEAR_M + 1) then
    s.at, s.tries = inp.t, 0
    if not last or (x - last.x) ^ 2 + (y - last.y) ^ 2 >= M.SPACE_M ^ 2 then
      -- (a jump: the places of before are elsewhere)
      if last and (x - last.x) ^ 2 + (y - last.y) ^ 2 > M.REACH_M ^ 2 then spots = {}; s.spots = spots end
      spots[#spots + 1] = { x = x, y = y, z = z, hx = inp.hx, hy = inp.hy }
      if #spots > M.KEEP then table.remove(spots, 1) end
    end
    return nil
  end
  if not last or inp.t - (s.at or -math.huge) > M.AGE_S or (x - last.x) ^ 2 + (y - last.y) ^ 2 > M.REACH_M ^ 2 then
    local f = s.from
    if inp.vz > -fall or z > f.z - drop or inp.t - f.t > M.AGE_S or s.tries >= M.TRIES
      or (x - f.x) ^ 2 + (y - f.y) ^ 2 > M.REACH_M ^ 2 or inp.under(x, y, z + 1, M.FAR_RAY_M) then
      return nil
    end
    s.tries = s.tries + 1
    return groundNear(s, inp)
  end
  if inp.vz > -fall or z > last.z - drop or inp.under(x, y, z + 1, M.FAR_RAY_M) then
    return nil
  end
  -- the newest place BACK_M from the last one that is still solid; else the newest solid one. One it was set back to
  -- already and fell from again is not taken twice.
  local pick, at = nil, nil
  for pass = 1, 2 do
    for i = #spots, 1, -1 do
      local p = spots[i]
      if not p.used and (pass == 2 or (p.x - last.x) ^ 2 + (p.y - last.y) ^ 2 >= M.BACK_M ^ 2)
        and inp.under(p.x, p.y, p.z + 1, M.NEAR_M + 1) then
        pick, at = p, i
        break
      end
    end
    if pick then break end
  end
  if not pick then return nil end
  pick.used = true
  for i = #spots, at + 1, -1 do spots[i] = nil end
  return pick
end

return M
