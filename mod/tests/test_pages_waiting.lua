-- luajit mod/tests/test_pages_waiting.lua  (a page of ours opened before the UI has registered it: settings.lua navigate /
-- waitForPage, map3d.lua enter). index.js compiles and registers the pages tens of seconds after a slow start or a BeamMP
-- join; until then the game's router only logged "Route not found" (2026-12-21 / 22: the welcome page, the map key).
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
dofile(dir .. '/stubs.lua')
function jsonReadFile() return nil end
function jsonWriteFile() return true end
FS = { fileExists = function() return false end }
local settings = require('beamngEarth/settings')
beamngEarth_settings = settings

local clock = 1000
os.clock = function() return clock end
local LEVEL = settings.LEVEL_ID
local level = LEVEL
getCurrentLevelIdentifier = function() return level end

-- the game's router: a route not registered is refused, as in ui/router.lua
local routes, went, toasts, busy = {}, {}, {}, false
local function toast(msg) toasts[#toasts + 1] = msg end
ui_router_routeManager = { getRoute = function(name) return routes[name] end }
ui_router = {
  navigate = function(name)
    if busy then return { success = false, reason = 'active_navigation_not_cancellable' } end
    if name ~= 'play' and name ~= 'menu' and not routes[name] then
      went[#went + 1] = 'NOT FOUND ' .. name
      return { success = false, reason = 'route_not_found' }
    end
    went[#went + 1] = name
    return { success = true }
  end,
  getCurrent = function() return went[#went] and { request = { name = went[#went] } } or nil end,
}
guihooks = { trigger = function(what, msg) if what == 'toastrMsg' then toast(msg) end end }
local function register(...)
  for _, name in ipairs({ ... }) do routes[name] = { name = name } end
end
local function run(seconds)
  for _ = 1, math.ceil(seconds / 0.5) do clock = clock + 0.5; settings.onUpdate(0.5) end
end
local function reset()
  if settings.onClientEndMission then settings.onClientEndMission() end
  routes, went, toasts, busy, level = {}, {}, {}, false, LEVEL
  clock = clock + 100
end
local function list(t) return table.concat(t, ',') end

-- the map key too early: the player is told, nothing is asked of the router, the map opens by itself, once
settings.toggleMap()
T.check(list(went) == '', 'map key too early: no "Route not found" (' .. list(went) .. ')')
T.check(#toasts == 1 and toasts[1].msg:find('still loading', 1, true) ~= nil, 'map key too early: the player is told')
run(5)
T.check(list(went) == '', 'still not registered: nothing')
register('beamngEarthMap')
run(1)
T.check(list(went) == 'beamngEarthMap', 'registered: the map opens (' .. list(went) .. ')')
run(5)
T.check(list(went) == 'beamngEarthMap', 'once')

-- ready long after the key: a message, no map over the road
reset()
settings.toggleMap()
run(35)
register('beamngEarthMap')
run(1)
T.check(list(went) == '' and #toasts == 2 and toasts[2].msg:find('ready', 1, true) ~= nil,
  'ready after 35 s: told, not opened')
settings.toggleMap()
T.check(list(went) == 'beamngEarthMap', 'and the key works then')

-- the welcome page: due 2 s after the level starts, its route a minute later (beamng.3.log: 100 s): shown then, no message
reset()
settings.onClientPostStartMission()
run(60)
T.check(list(went) == '' and #toasts == 0, 'welcome due, no route: quiet (' .. list(went) .. ')')
register('beamngEarthWelcome')
run(1)
T.check(list(went) == 'beamngEarthWelcome', 'the welcome page opens when it is there')

-- the welcome page before the map, and its map button while the map is still compiling
reset()
settings.onClientPostStartMission()
run(3)
settings.toggleMap()
register('beamngEarthWelcome', 'beamngEarthMap')
run(1)
T.check(list(went) == 'beamngEarthWelcome', 'both waiting: the welcome page, one screen at a time (' .. list(went) .. ')')
reset()
register('beamngEarthWelcome')
settings.showWelcome()
settings.navigate('beamngEarthMap')
T.check(list(went) == 'beamngEarthWelcome,play', 'its map button too early: the page closes (' .. list(went) .. ')')
register('beamngEarthMap')
run(1)
T.check(went[#went] == 'beamngEarthMap', 'and the map follows')

-- automation keeps the welcome page away, also the waiting one
reset()
settings.onClientPostStartMission()
run(3)
settings.welcomeSuppressed = true
register('beamngEarthWelcome')
run(1)
T.check(list(went) == '', 'suppressed while waiting: not shown')
settings.welcomeSuppressed = false

-- the settings page from the main menu
reset()
level = ''
settings.openSettings()
register('beamngEarthSettings')
run(1)
T.check(list(went) == 'beamngEarthSettings' and #toasts == 1, 'settings: told, then opened')

-- the level left meanwhile: forgotten
reset()
settings.toggleMap()
if settings.onClientEndMission then settings.onClientEndMission() end
register('beamngEarthMap')
run(1)
T.check(list(went) == '', 'the level left: the map does not open in the menu')

-- a navigation the game protects is under way: ours after it
reset()
register('beamngEarthMap')
busy = true
settings.toggleMap()
run(1)
busy = false
run(1)
T.check(list(went) == 'beamngEarthMap', 'behind a protected navigation: opened after it (' .. list(went) .. ')')

-- other screens and a game without the route manager: as before
reset()
settings.navigate('play')
T.check(list(went) == 'play', 'the game\'s own screens: untouched')
local rm = ui_router_routeManager
ui_router_routeManager = nil
register('beamngEarthMap')
settings.navigate('beamngEarthMap')
T.check(went[#went] == 'beamngEarthMap', 'no route manager to ask: navigates')
ui_router_routeManager = rm

-- the 3D map: no flight up before its screen is there; entered when it is
reset()
local m3 = require('beamngEarth/map3d')
local flights = 0
core_paths = { playPath = function() flights = flights + 1 end }
local realVehicle = { getPosition = function() return vec3(0, 0, 0) end }
local function setUp(fn, name, value)
  for i = 1, 60 do
    local n = debug.getupvalue(fn, i)
    if not n then return false end
    if n == name then debug.setupvalue(fn, i, value) return true end
  end
end
T.check(setUp(m3.enter, 'vehicleFrame', function() return realVehicle, vec3(0, 0, 0), 4 end), '(test setup: a car)')
beamngEarth_map3d = m3
local realEnter, entered = m3.enter, 0
realEnter()
T.check(flights == 0 and settings.pageWaiting ~= nil and settings.pageWaiting('beamngEarthMap3d') and #toasts == 1, '3D map too early: no flight, told')
m3.enter = function() entered = entered + 1 end
register('beamngEarthMap3d')
run(1)
T.check(entered == 1 and list(went) == '', '3D map: entered when its screen is there')
-- its screen lost to a UI reload while it is open: only the screen comes back
reset()
m3.isActive = function() return true end
settings.navigate('beamngEarthMap3d')
run(35)
register('beamngEarthMap3d')
run(1)
T.check(entered == 1 and list(went) == 'beamngEarthMap3d', '3D map open: its screen back, however late (' .. list(went) .. ')')

m3.isActive = function() return false end

-- the player went on meanwhile: no screen over the road or over another screen, a message instead
local speed = 0
getPlayerVehicle = function() return { getVelocity = function() return { length = function() return speed end } end } end
for _, case in ipairs({
  { 'driving', function() speed = 25 end },
  { 'in the pause menu', function() went[#went + 1] = 'menu.pause' end },
}) do
  reset()
  went[1] = 'play'
  settings.toggleMap()
  run(3)
  case[2]()
  local n = #went
  register('beamngEarthMap')
  run(1)
  T.check(#went == n and #toasts == 2 and toasts[2].msg:find('ready', 1, true) ~= nil,
    case[1] .. ' when the map is ready: told, not opened (' .. list(went) .. ', ' .. #toasts .. ' messages)')
  speed = 0
  went[#went + 1] = 'play'
  run(5)
  T.check(went[#went] == 'play' and #toasts == 2, case[1] .. ': nor later')
end

-- the key again while it waits: not wanted any more; a third time: wanted again, and said again
reset()
settings.toggleMap()
run(1)
settings.toggleMap()
T.check(not settings.pageWaiting('beamngEarthMap'), 'the key again: cancelled')
settings.toggleMap()
T.check(settings.pageWaiting('beamngEarthMap') and #toasts == 2, 'a third time: waits again, told again')
settings.toggleMap()
register('beamngEarthMap')
run(1)
T.check(list(went) == '' and #toasts == 2, 'cancelled: neither opened nor announced (' .. list(went) .. ')')
settings.toggleMap()
T.check(list(went) == 'beamngEarthMap', 'and the key opens it at once then')

-- the same with the 3D map as the key's style
reset()
local realGet, realToggle = settings.get, m3.toggle
settings.get = function(k) if k == 'mapStyle' then return '3d' end return realGet(k) end
m3.toggle = realEnter
settings.toggleMap()
T.check(settings.pageWaiting('beamngEarthMap3d'), '3D style: waits')
run(1)
settings.toggleMap()
register('beamngEarthMap3d')
local before = entered
run(1)
T.check(entered == before and flights == 0, '3D style, the key again: cancelled')
settings.get, m3.toggle = realGet, realToggle

-- another page of ours asked for, or a screen of the game's: the first one is not wanted any more
reset()
settings.toggleMap()
settings.openSettings()
register('beamngEarthMap')
run(1)
T.check(list(went) == '', 'the settings asked for after the map: the map does not open')
register('beamngEarthSettings')
run(1)
T.check(list(went) == 'beamngEarthSettings', 'the settings do')
reset()
settings.toggleMap()
settings.navigate('play')
register('beamngEarthMap')
run(1)
T.check(list(went) == 'play', 'back to driving: forgotten')

-- the welcome page (the choices before playing) stays due, but not over the road or another screen
reset()
went[1] = 'play'
settings.onClientPostStartMission()
run(3)
speed = 25
register('beamngEarthWelcome')
run(5)
T.check(list(went) == 'play', 'welcome ready while driving: not over the road')
speed = 0
went[2] = 'menu.pause'
run(5)
T.check(list(went) == 'play,menu.pause', 'nor over the pause menu')
went[3] = 'play'
run(1)
T.check(list(went) == 'play,menu.pause,play,beamngEarthWelcome', 'shown when the car stands (' .. list(went) .. ')')

-- the open 3D map's screen: back once the pause menu over it is closed
reset()
went[1] = 'play'
m3.isActive = function() return true end
settings.navigate('beamngEarthMap3d')
went[2] = 'menu.pause'
register('beamngEarthMap3d')
run(2)
T.check(list(went) == 'play,menu.pause', '3D map open, pause menu over it: left alone')
went[3] = 'play'
run(1)
T.check(went[#went] == 'beamngEarthMap3d', 'then its screen')
-- closed while its screen was missing: not brought back
reset()
settings.navigate('beamngEarthMap3d')
m3.isActive = function() return false end
register('beamngEarthMap3d')
before = entered
run(1)
T.check(list(went) == '' and entered == before, '3D map closed meanwhile: its screen stays away')

T.done('test_pages_waiting')
