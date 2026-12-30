-- luajit mod/tests/test_deckwall377.lua (roads.lua _wallAhead, bug 377: no deck comes solid as a wall in front of the car)
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
dofile(dir .. '/stubs.lua')
local R = require('beamngEarth/roads')

-- the car's way from (0, 0) along x at v m/s, at height z
local function way(v, z)
  local out = {}
  for i = 0, math.ceil(v * R.WALL_S / R.WALL_STEP_M) do out[i + 1] = { x = i * R.WALL_STEP_M, y = 0, z = z } end
  return out
end
local function box(x0, x1, y0, y1, surf) return { x0, y0, surf - R.DECK_BOX_BELOW_M, x1, y1, surf + 1 }, surf end
local function wall(v, z, ...) local b, s = box(...); return R._wallAhead(way(v, z), b, s) end

T.check(wall(16.6, 297.1, 6, 30, -5, 5, 299.7), 'Atlanta: 2.6 m over the car, 6 m ahead at 37 mph: waits')
T.check(not wall(16.6, 297.1, 6, 30, 5, 15, 299.7), 'beside the way: made')
T.check(not wall(16.6, 297.1, -30, -6, -5, 5, 299.7), 'behind: made')
T.check(not wall(16.6, 297.1, 6, 30, -5, 5, 297.2), 'the deck level with the road: made at once')
T.check(not wall(30, 297.1, 60, 90, -5, 5, 300.7), 'a bridge climbing at 6 %: made')
T.check(not wall(16.6, 297.1, 6, 30, -5, 5, 304), 'an overpass, driven under: made')
T.check(not wall(16.6, 299.9, 6, 30, -5, 5, 299.7), 'on the deck: made')
T.done('test_deckwall377')
