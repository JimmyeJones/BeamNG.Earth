-- luajit mod/tests/test_sea_groundhold.lua
-- bug 315: at 120 mph while the level loaded, a sea WaterBlock near the player was drawn before the near carved ground
-- under it, so for some seconds open water lay over what would be marsh (NASA Parkway West, 28.5262 -80.6965, 35% loaded,
-- D:/bne-cache/drives/swampdrv/sheet1.jpg). The server carves the water channels into the near TerrainBlock; without it
-- the flat sea tile covers the would-be land. sea.update now holds back a tile near the player (its centre within the
-- near block's reach, blockR) until the near ground is current (groundReady); far tiles, over the far field's own draped
-- imagery, are not held.
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
local S = dofile(dir .. '/stubs.lua')

local realCreate = createObject
createObject = function(class)
  local o = realCreate(class)
  function o:getId() return self.id end
  function o:setScale(s) self.scale = vec3(s.x, s.y, s.z) end
  return o
end
getPlayerVehicle = function() return nil end
quat = quat or function(q) return q end
local sea = require('beamngEarth/sea')

local function blocks()     -- the drawn tiles (not the invisible physics block)
  local r = {}
  for _, o in pairs(S.objects) do if o.class == 'WaterBlock' and o.name ~= sea.PHYS_NAME then r[o.name] = o end end
  return r
end
local function drawn(key) return blocks()[sea.PREFIX .. key] ~= nil end
local function tile(key, x, y, size) return { key, x, y, 0, size, 0, 0 } end

local R = 2048   -- a near block's world reach (terrain.SIZE * terrain.SQUARE_SIZE), as core passes it

-- the pure gate (M._holdForGround)
T.check(sea._holdForGround({ x = 100, y = 100 }, { x = 120, y = 90 }, false, R) == true,
  'a tile over the near block is held while the ground is not current')
T.check(sea._holdForGround({ x = 100, y = 100 }, { x = 120, y = 90 }, true, R) == false,
  'once the ground is current the near tile is let through')
T.check(sea._holdForGround({ x = 9000, y = 9000 }, { x = 120, y = 90 }, false, R) == false,
  'a far tile (over the far field) is never held')
T.check(sea._holdForGround({ x = 100, y = 100 }, { x = 120, y = 90 }, false, nil) == false,
  'no block size known (e.g. the plain update call): nothing is held, the old behaviour')
T.check(sea._holdForGround({ x = 100, y = 100 }, nil, false, R) == false, 'no player: nothing is held')

-- end to end through M.update: a near tile and a far tile wanted at once
local player = { x = 100, y = 100, z = -1, vx = 0, vy = 0, vz = 0 }
sea.onMessage({ type = 'sea', anchorId = 1, tiles = { tile('near', 100, 100, 512), tile('far', 9000, 9000, 8192) } })

for _ = 1, 4 do sea.update(1, player, false, R) end
T.check(not drawn('near') and drawn('far'),
  'ground not current: the near tile is held back, the far tile is drawn')

for _ = 1, 4 do sea.update(1, player, true, R) end
T.check(drawn('near') and drawn('far'),
  'ground now current: the held near tile is drawn (no open water was shown over the marsh first)')

T.done('test_sea_groundhold')
