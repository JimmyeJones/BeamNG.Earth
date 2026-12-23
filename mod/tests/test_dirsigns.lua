-- Direction signs (dirsigns.lua; server dirsigns.py): a sign tile's board faces make their Materials before the shape,
-- one a name; the setting is off by default.
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
local S = dofile(dir .. '/stubs.lua')
local dirsigns = require('beamngEarth/dirsigns')
local settings = require('beamngEarth/settings')

T.check(settings.defaults().directionSigns == true, 'direction signs are on by default (the user, 2026-11-05)')
T.check(dirsigns.valid({ bne_dir_a = '/t/a.dds' }), 'a name -> path table is valid')
T.check(not dirsigns.valid({ 'x' }) and not dirsigns.valid('x') and not dirsigns.valid({ a = 1 }), 'anything else is not')

T.check(dirsigns.register({ bne_dir_a = '/t/a.dds', bne_dir_b = '/t/b.dds' }) == 2, 'two names taken')
local a = scenetree.findObject('bne_dir_a')
T.check(a ~= nil and a.fields.mapTo == 'bne_dir_a', 'a Material with mapTo = the mesh\'s material name')
T.check(a.fields.colorMap == '/t/a.dds', 'its picture is the colour map')
T.check(a.canSave == false, 'never saved with the level')
local metal = scenetree.findObject('bne_dir_metal')
T.check(metal ~= nil and metal.fields.mapTo == 'bne_dir_metal', 'the metal Material of the backs and posts exists')

local made = dirsigns.count
T.check(dirsigns.register({ bne_dir_a = '/t/a.dds' }) == 0, 'a name seen again is not made again')
T.check(dirsigns.count == made, 'and no Material is created for it')

T.check(dirsigns.register({ bne_dir_a = '/t/new/a.dds' }) == 0, 'a restarted server\'s new file is not a new name')
T.check(scenetree.findObject('bne_dir_a').fields.colorMap == '/t/new/a.dds', 'but the Material takes the new picture')

T.check(dirsigns.register(nil) == 0 and dirsigns.register({ 1, 2 }) == 0, 'garbage is skipped')
T.check(dirsigns.size() == 2, 'two names are kept')
dirsigns.reset()
T.check(dirsigns.size() == 0, 'a new level forgets them (the Materials stay, adopted when seen again)')
T.check(dirsigns.register({ bne_dir_a = '/t/a.dds' }) == 1 and dirsigns.count == made, 'adopted, not made again')

-- a long drive: the boards of the tiles left behind go (one Material and one picture a board, all kept till 2026-12-23)
do
  local clock = 1000
  dirsigns._now = function() return clock end
  dirsigns.reset()
  local function tile(i) return { ['bne_dir_t' .. i] = '/t/t' .. i .. '.dds', bne_dir_shared = '/t/shared.dds' } end
  local most = 0
  for i = 1, 100 do
    dirsigns.register(tile(i)); dirsigns.ref(tile(i))
    if i > 3 then dirsigns.unref(tile(i - 3)) end
    for _ = 1, 100 do clock = clock + 0.2; dirsigns.update() end      -- (20 s a tile)
    most = math.max(most, dirsigns.size())
  end
  T.check(most <= 10, 'a drive through 100 tiles keeps the boards near the car (' .. most .. ' at most)')
  T.check(scenetree.findObject('bne_dir_t1') == nil and scenetree.findObject('bne_dir_t100') ~= nil, 'the Materials too')
  T.check(scenetree.findObject('bne_dir_shared') ~= nil, 'a board other tiles still use stays')
  -- back within KEEP_S: the same Material
  local m = scenetree.findObject('bne_dir_t100')
  dirsigns.unref(tile(100)); clock = clock + 5; dirsigns.update()
  dirsigns.register(tile(100)); dirsigns.ref(tile(100)); clock = clock + 500
  for _ = 1, 20 do clock = clock + 1; dirsigns.update() end
  T.check(scenetree.findObject('bne_dir_t100') == m, 'a tile back soon: its board is still there, and stays')
  -- the level left: unused ones go in the next level; a Material that went with the level is made again
  dirsigns.unrefAll()
  m:delete()
  dirsigns.register(tile(100)); dirsigns.ref(tile(100))
  T.check(scenetree.findObject('bne_dir_t100') ~= nil, 'gone with the level: made again')
  for _ = 1, 200 do clock = clock + 1; dirsigns.update() end
  T.check(dirsigns.size() == 2, 'only the boards in use are left (' .. dirsigns.size() .. ')')
end
T.done('test_dirsigns')
