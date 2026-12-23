-- luajit mod/tests/test_map2d_esc.lua  (Esc on the 2D map with a menu or box open: the game's own back takes the map's
-- screen to 'play' and fires onMenuToggled(false); the map is shown again and its hold on the game stays on meanwhile)
local dir = arg[0]:match('^(.*)[/\\]') or '.'
local T = dofile(dir .. '/testlib.lua')
dofile(dir .. '/stubs.lua')
function jsonReadFile() return nil end
function jsonWriteFile() return true end
local settings = require('beamngEarth/settings')

local now = 1000
os.clock = function() return now end
local hold = { on = false }
function hold.mpSession() return false end
function hold.paused() return hold.on end
function hold.carHeld() return false end
function hold.pause(on) hold.on = on end
package.loaded['beamngEarth/simhold'] = hold
local went = {}
ui_router = { navigate = function(route) went[#went + 1] = route; settings.onUiChangedState(route) return {} end,
  getCurrent = function() return { request = { name = 'x' } } end }
local function step(s) now = now + s; settings.onUpdate(s) end
local function open()
  settings.navigate(settings.MAP_ROUTE)
  settings.mapOpened(true)
  went = {}
end
local function back()          -- (the game's: the screen first, then the hook; the page goes after both)
  settings.onUiChangedState('play')
  settings.onMenuToggled(false)
  settings.mapOpened(false)
end

open()
T.check(hold.on and settings.isMapOpen(), 'the map open (test setup)')
back(); step(1)
T.check(#went == 0 and not settings.isMapOpen() and not hold.on, 'nothing open on the map: the back closes it')

open()
settings.mapBox(true)
back()
settings.mapBox(false)
T.check(settings.isMapOpen() and hold.on, 'a box open: the map counts as open, the game stays paused')
step(settings.MAP_RESHOW_S + 0.05)
T.check(went[1] == settings.MAP_ROUTE and #went == 1, 'its screen is shown again')
settings.mapOpened(true)
step(1)
T.check(#went == 1 and hold.on, 'once')
back(); step(1)
T.check(#went == 1 and not settings.isMapOpen() and not hold.on, 'the next Esc closes the map')

open()
settings.mapBox(true); step(5)
settings.mapBox(false); now = now + 0.1     -- (the page's own Esc closed it just before the hook)
back(); step(settings.MAP_RESHOW_S + 0.05)
T.check(went[1] == settings.MAP_ROUTE, 'the box closed by the same press: the map stays')
settings.mapOpened(true); step(1)

-- the map key, or another screen, in the moment between: the map stays closed and lets the game go
settings.mapBox(true)
back()
settings.toggleMap(); step(1)
T.check(went[#went] == 'play' and not settings.isMapOpen() and not hold.on, 'the map key meanwhile: closed')
open()
settings.mapBox(true)
back()
settings.onUiChangedState('menu.mainmenu')
went = {}
step(1)
T.check(#went == 0 and not settings.isMapOpen() and not hold.on, 'another screen meanwhile: not shown over it')
open()
settings.mapBox(true)
back()
went = {}
settings.onClientEndMission(); step(1)
T.check(#went == 0 and not settings.isMapOpen() and not hold.on, 'the level ended meanwhile: not shown')

open()
settings.mapBox(true)
settings.onUiChangedState('menu.mainmenu')      -- the pause menu over the map: its Esc is not the map's
went = {}
settings.onMenuToggled(false); step(1)
T.check(#went == 0, 'back from the pause menu: nothing of ours')

T.done('test_map2d_esc')
