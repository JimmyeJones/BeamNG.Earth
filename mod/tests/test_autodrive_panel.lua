-- luajit mod/tests/test_autodrive_panel.lua
-- The game's AI app while Autodrive drives: what the player sets there (Risk, Route Speed, Mode, In Lane, Awareness) stays
-- over every new path (the user, 2026-12-23: "the risk, speed, and mode keep getting reset"). `ai` is a stub of the stock
-- one: the app's functions on the table, the engine's own use of them local.
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
local V = dir .. '/../beamng_earth/lua/vehicle/extensions/beamngEarth/'
local A, starts

local function graph() return { graph = { a={b={}}, b={a={},c={}}, c={b={},d={}}, d={c={}} } } end
local function game(state)
  starts = {}
  local g = { mode = 'disabled', extAggression = 0.3, driveInLaneFlag = 'off', extAvoidCars = 'auto' }
  for k, v in pairs(state or {}) do g[k] = v end
  local function speed(v) g.routeSpeed = type(v) == 'number' and v or nil end
  local function mode(v) g.speedMode = v end
  local function risk(v) g.extAggression = v or g.extAggression end
  local function lane(v) g.driveInLaneFlag = v == 'on' and 'on' or 'off' end
  g.setSpeed, g.setSpeedMode, g.setAggression, g.driveInLane = speed, mode, risk, lane
  g.setAvoidCars = function(v) g.extAvoidCars = v; g.avoid = v end
  g.setMode = function(m) g.mode = m end
  g.setPath = function() end
  g.setStopPoint = function() end
  g.driveUsingPath = function(a)
    starts[#starts + 1] = a
    g.mode, g.avoid = 'manual', a.avoidCars
    speed(a.routeSpeed); mode(a.routeSpeedMode); risk(a.aggression); lane(a.driveInLane)
  end
  ai = g
  mapmgr = { mapData = graph(), requestMap = function() end }
  A = dofile(V .. 'autodrive.lua')
  beamngEarth_autodrive = A
end
-- a new path as the GPS sends it: the graph rebuilt, our own risk every time
local function newPath() mapmgr.mapData = graph(); return A.drive({ 'b', 'c', 'd' }, 1, false, nil, 0.3) end
local function is(risk, speed, mode, what)
  T.check(ai.extAggression == risk and ai.routeSpeed == speed and ai.speedMode == mode,
    string.format('%s (risk %s, speed %s, mode %s)', what, tostring(ai.extAggression), tostring(ai.routeSpeed), tostring(ai.speedMode)))
end

-- nothing set: as before
game(); newPath()
is(0.3, nil, 'legal', 'nothing set in the app: our defaults')
T.check(ai.driveInLaneFlag == 'on' and ai.avoid == 'on', '... in lane, other cars avoided')

-- set while it drives: kept over rebuilt graphs, holds, resets
ai.setAggression(0.8); ai.setSpeed(89.4); ai.setSpeedMode('set'); ai.driveInLane('off'); ai.setAvoidCars('off')
for i = 1, 5 do newPath() end
is(0.8, 89.4, 'set', 'set while driving: kept over new paths')
T.check(ai.driveInLaneFlag == 'off' and ai.avoid == 'off', '... In Lane and Awareness too')
A.hold(); newPath(); A.onReset(); newPath(); A.stop('disabled'); newPath()
is(0.8, 89.4, 'set', '... over a hold, a car reset and the next trip')
A.approach(100)
T.check(ai.speedMode == 'limit', '"Set" does not drive through the destination')
newPath(); T.check(ai.speedMode == 'set', '... and is back on a path after it')
ai.setSpeedMode('legal'); ai.setAvoidCars('auto'); newPath()
T.check(ai.speedMode == 'legal' and ai.avoid == 'on', 'changed again: the last choice counts')

-- set before Autodrive first ran, a speed without a mode
game({ extAggression = 0.6, routeSpeed = 30 }); newPath()
is(0.6, 30, 'limit', 'set before the start: used; a speed without a mode is a top speed')
game(); newPath(); ai.setSpeed(40)
is(0.3, 40, 'limit', 'a speed typed while driving counts at once')
ai.setSpeed(0); newPath()
is(0.3, nil, 'legal', 'the speed emptied: the legal speed again')
-- our own values are never taken for the player's (another Autodrive in the same car, after a reload of the extension)
game(); newPath(); A.put('setSpeed', 0); A.put('setSpeedMode', 'limit')
A = dofile(V .. 'autodrive.lua'); beamngEarth_autodrive = A; newPath()
is(0.3, nil, 'legal', 'a braking ceiling is not taken for the player\'s speed')

-- an obstacle's ceiling in between (staticObstacles.lua)
game()
local src = assert(io.open(V .. 'staticObstacles.lua', 'rb')):read('*a')
src = src:gsub('return M%s*$', 'M._limit, M._release = limit, release\nreturn M')
local S = assert(loadstring(src))()
newPath(); ai.setSpeed(30); ai.setSpeedMode('set')
S._limit(4); T.check(ai.routeSpeed == 4 and ai.speedMode == 'limit', 'the ceiling holds')
S._release(); is(0.3, 30, 'set', 'after it: the player\'s speed and mode')
S._limit(4); ai.setSpeed(50); S._limit(4)
T.check(ai.routeSpeed == 4, 'a speed typed under a ceiling waits for its end')
S._release(); is(0.3, 50, 'set', '... then counts, with the mode it had')
S._limit(4); ai.setSpeedMode('legal'); S._limit(4); S._release()
T.check(ai.speedMode == 'legal' and ai.routeSpeed ~= 4, 'a mode picked under a ceiling does not keep the ceiling\'s speed')
newPath(); T.check(ai.speedMode == 'legal', '... nor lose the mode')
T.done('test_autodrive_panel')
