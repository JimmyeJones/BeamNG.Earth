-- The last net under the player's car: one that falls through a hole in the world (a tunnel floor, a lake bottom or a
-- piece of ground that is not there) is set back on the last solid place it drove over, at rest, heading kept. In one
-- evening (2026-12-26) four cars fell for good: a lake at Smith Mountain Lake, a taxiway at Roanoke, the Hampton Roads
-- tunnel; the edge guard, the deck guard and the teleport's own guard each know only their kind of gap.
--
-- Every LOOK_S one short ray under the car. Something there: the place is remembered (KEEP of them, SPACE_M apart).
-- Nothing there, falling FALL_MS or faster, DROP_M under the last of them, and nothing at all under the car (a long ray,
-- only then): set back. Never far from them (REACH_M) or long after (AGE_S): an aircraft that left the ground is not one
-- that fell through it. Pure (mod/tests/test_fallnet.lua); core.lua M._fallNet does the engine calls.
local M = {}

M.LOOK_S = 0.5
M.NEAR_M = 4            -- m under the reference point: standing on it
M.KEEP = 8
M.SPACE_M = 12
M.DROP_M = 25
M.FALL_MS = 12
M.REACH_M = 600
M.AGE_S = 90
M.BACK_M = 20           -- m at least from the last solid place, where there is one farther back (not the hole's rim)
M.FAR_RAY_M = 3000

function M.new() return { spots = {}, nextLook = -math.huge } end

function M.reset(s) s.spots, s.back, s.anchorId, s.vehId = {}, nil, nil, nil end

-- inp = { t (s), x, y, z, vz, hx, hy (heading), anchorId, vehId, under(x, y, z, len) -> the height of the collision under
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
  if inp.under(x, y, z + 1, M.NEAR_M + 1) then
    s.at = inp.t
    if not last or (x - last.x) ^ 2 + (y - last.y) ^ 2 >= M.SPACE_M ^ 2 then
      -- (a jump: the places of before are elsewhere)
      if last and (x - last.x) ^ 2 + (y - last.y) ^ 2 > M.REACH_M ^ 2 then spots = {}; s.spots = spots end
      spots[#spots + 1] = { x = x, y = y, z = z, hx = inp.hx, hy = inp.hy }
      if #spots > M.KEEP then table.remove(spots, 1) end
    end
    return nil
  end
  if not last or inp.vz > -M.FALL_MS or z > last.z - M.DROP_M or inp.t - (s.at or -math.huge) > M.AGE_S
    or (x - last.x) ^ 2 + (y - last.y) ^ 2 > M.REACH_M ^ 2 or inp.under(x, y, z + 1, M.FAR_RAY_M) then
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
