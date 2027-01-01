-- The cars on the ground go up or down with it when a block's newer ground comes in under them (bug 324, 2026-12-28).
-- The first ground of a place is rough (no road graded into it), the graded one replaces it seconds to minutes later,
-- under the car: on I-95 at 39.25615,-76.67593 it lay 1.0 m lower, the car fell at 27 mph, damage 3900; ground that comes
-- higher leaves the car inside it, pushed out slowly. The game adapts to the player: the ground change is not felt.
--
-- before(cars, h): each car that stands on the block's ground, with the ground's height at its middle and corners.
-- after(list, h): by how much each moves: the largest rise (smallest fall) of those points, so that no wheel is in the
-- new ground. Left alone: a car in the air, on a bridge or any other mesh (its own floor did not move), over a hole
-- or off the block, a change under MIN_M or over MAX_M (another place altogether: the fall net's and the guards'), a
-- rise that would take it through what is over it: in the Fort McHenry Tunnel's mouth the newer ground was the hill over
-- the tube, and the car was set on top of it, 9.34 m up (39.26417,-76.58980, bug 349).
-- A corner whose ground rises over SIDE_M more than the middle's is the foot of a wall or a bank beside the car, not
-- its floor: it does not count (bug 387: a parked car 1.5 m from a 7 m bank was set 5 m up and fell, damage 8000).
-- Nor does ground that is a hole there: its height is the hill's over a tunnel's mouth, nothing stands on it, and the car's
-- floor is the road in the cutting (387 again: I-75 in Atlanta, 33.76212,-84.38150, set 5.04 m up and dropped, 5710).
-- core.lua commitTerrain moves them, their speed kept. Pure but for what h asks: mod/tests/test_carride.lua.
local M = {}

M.ON = true
M.MIN_M = 0.04          -- m: less is not felt
M.MAX_M = 15
M.RIDE_M = 1.6          -- m the car's position stands over the ground at most (a lorry's reference node is high)
M.IN_M = 0.6            -- ... and under it (a car the ground came up over)
M.MESH_M = 0.12         -- m: what a ray down meets this far over the ground is a mesh the car stands on
M.HALF_L, M.HALF_W = 2.2, 0.9
M.SIDE_M = 1.0          -- m a corner's ground may rise more than the middle's (a 45 % steeper slope) and still count
M.TALL_M = 1.5          -- m of car over its position kept free under a roof
M.FALL_FRAMES = 2       -- frames a lowered car waits: the old ground still collides in the swap's own frame

local function points(c)
  local hx, hy = c.hx or 1, c.hy or 0
  local l = math.sqrt(hx * hx + hy * hy)
  if l < 1e-6 then hx, hy = 1, 0 else hx, hy = hx / l, hy / l end
  local out = { c.x, c.y }
  for _, s in ipairs({ { 1, 1 }, { 1, -1 }, { -1, 1 }, { -1, -1 } }) do
    out[#out + 1] = c.x + hx * M.HALF_L * s[1] - hy * M.HALF_W * s[2]
    out[#out + 1] = c.y + hy * M.HALF_L * s[1] + hx * M.HALF_W * s[2]
  end
  return out
end

-- cars: { { id, x, y, z, hx, hy }, ... }; h = { groundAt(x, y) -> the block's ground or nil, meshAt(x, y, z) -> the
-- height of the first solid thing under (x, y, z), the ground among them, or nil; roofAt(x, y, z) -> that of the
-- first one over it within MAX_M, or nil; holeAt(x, y) -> whether the new ground is open there, or nil }.
function M.before(cars, h)
  local out = {}
  if not M.ON then return out end
  for _, c in ipairs(cars) do
    local p = points(c)
    local g = h.groundAt(p[1], p[2])
    if g and c.z - g <= M.RIDE_M and c.z - g >= -M.IN_M then
      local solid = h.meshAt(c.x, c.y, math.max(c.z, g) + 0.5)
      -- (nil: a hole in the ground here, a tunnel's mouth)
      if solid and math.abs(solid - g) <= M.MESH_M then
        local gs = {}
        for i = 1, #p, 2 do gs[#gs + 1] = h.groundAt(p[i], p[i + 1]) or false end
        local roof = h.roofAt and h.roofAt(c.x, c.y, c.z + 1) or nil
        out[#out + 1] = { id = c.id, p = p, g = gs, room = roof and math.max(roof - c.z - M.TALL_M, 0) or math.huge }
      end
    end
  end
  return out
end

-- { [id] = m } for the cars that move.
function M.after(list, h)
  local out = {}
  for _, c in ipairs(list) do
    local d, mid = nil, nil
    for i, g in ipairs(c.g) do                  -- (the middle first; without it the car is off the new block)
      local x, y = c.p[2 * i - 1], c.p[2 * i]
      local n = g and not (h.holeAt and h.holeAt(x, y)) and h.groundAt(x, y)
      if i == 1 then
        if not n then break end
        mid = n - g
      end
      local r = n and n - g
      if r and (r <= 0 or r - mid <= M.SIDE_M) then d = d and math.max(d, r) or r end
    end
    if d and math.abs(d) >= M.MIN_M and math.abs(d) <= M.MAX_M and d <= c.room then out[c.id] = d end
  end
  return out
end

return M
