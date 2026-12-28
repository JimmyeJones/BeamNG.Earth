-- luajit mod/tests/test_autodrive_inplace.lua (autodrive.lua, bugs 366 and 364: a path to a driving car given in place,
-- a full start only where one is needed, no endless same start of a standing car)
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
local FILE = dir .. '/../beamng_earth/lua/vehicle/extensions/beamngEarth/autodrive.lua'

local clock, logs, starts, paths = 0, {}, 0, {}
os.clock = function() return clock end
vec3 = function(x, y, z) return { x = x, y = y, z = z, point = true } end
-- nodes 100 m apart along x; prefix: the graph's own names; bend: from there on the road turns off
local function graph(prefix, n, bend)
  local md = { graph = {}, positions = {}, radius = {} }
  for i = 0, n do
    local id = prefix .. i
    md.positions[id] = { x = i * 100, y = bend and i > bend and (i - bend) * 100 or 0, z = 0 }
    md.graph[id], md.radius[id] = {}, 6
  end
  for i = 0, n - 1 do
    local e = {}
    md.graph[prefix .. i][prefix .. (i + 1)], md.graph[prefix .. (i + 1)][prefix .. i] = e, e
  end
  function md:getPointNodePath(p, target)
    local a, b, out = math.floor(p.x / 100), tonumber(target:match('%d+$')), {}
    for i = a, b do out[#out + 1] = prefix .. i end
    return out
  end
  return md
end
local car = { x = 50, v = 40 }
obj = { getId = function() return 1 end, queueGameEngineLua = function(_, s) logs[#logs + 1] = s end,
  getVelocity = function() return { x = car.v, y = 0, z = 0 } end, getPosition = function() return { x = car.x, y = 0, z = 0 } end,
  getFrontPosition = function() return { x = car.x + 2, y = 0, z = 0 } end,
  getDirectionVector = function() return { x = 1, y = 0, z = 0 } end }
input, electrics, controller = { lastInputs = {}, state = {} }, { values = {} }, nil
mapmgr = { requestMap = function() end }
local currentRoute, ego = nil, { currentSegment = {} }
local function plan() return currentRoute, ego end
ai = { mode = 'disabled', updateGFX = function() return plan() end }
function ai.setMode(m) ai.mode = m end
function ai.driveUsingPath() starts = starts + 1; ai.mode = 'manual'; currentRoute = { plan = { targetSpeed = 0 } } end
function ai.setPath(p) paths[#paths + 1] = p; currentRoute = currentRoute or { plan = {} } end
local function ids(prefix, a, b) local o = {} for i = a, b do o[#o + 1] = prefix .. i end return o end
local function said(t) for i = #logs, 1, -1 do if logs[i]:find(t, 1, true) then return true end end return false end

local A = dofile(FILE)
mapmgr.mapData = graph('n', 20)
T.check(A.drive(ids('n', 1, 6), 1, false) == 'start' and starts == 1 and said('first path'), 'the first path: a full start, said')
-- a new graph (its nodes named anew): the AI drops its route; the path in place, the car's segment seeded
mapmgr.mapData, currentRoute = graph('m', 20), nil
car.x = 150
T.check(A.drive(ids('m', 2, 9), 2, false) == 'path' and starts == 1, 'a new graph at 40 m/s: the path in place')
local p = paths[#paths]
T.check(p[1] == 'm2' and p[#p] == 'm9' and #p == 8, 'from the node ahead: ' .. table.concat(p, ' '))
T.check(ego.currentSegment[1] == 'm1' and ego.currentSegment[2] == 'm2', 'the lane from the segment it is on')
-- only the version is new: extended / kept
T.check(A.drive(ids('m', 3, 11), 3, false) == 'extend' and starts == 1, 'a new version of the same way: extended')
T.check(A.drive(ids('m', 3, 11), 4, true) == 'keep' and starts == 1, 'forced at 40 m/s, nothing new: kept')
-- where a full start stays
car.v = 4
T.check(A.drive(ids('m', 3, 11), 4, true) == 'start' and said('forced'), 'forced while it crawls: afresh')
car.v = 40
mapmgr.mapData, currentRoute = graph('k', 20, 2), nil
T.check(A.drive(ids('k', 3, 9), 5, false) == 'start' and said('another way'), 'another way: a full start')
A.reset()
T.check(A.drive(ids('k', 3, 9), 5, false) == 'start', 'the car reset: a full start')
ai.mode = 'disabled'
T.check(A.drive(ids('k', 3, 9), 6, false) == 'start' and said('mode disabled'), 'the AI not driving: a full start')
local real = ai.updateGFX
ai.updateGFX = function() end
T.check(A.drive(ids('k', 3, 9), 7, false) == 'start' and said('not readable'), 'an AI that cannot be read: a full start')
ai.updateGFX = real
-- no way from the car, or a step of it not in the graph: never given to the AI
A.reset(); mapmgr.mapData = graph('n', 20); A.drive(ids('n', 2, 6), 8, false)
local g = graph('q', 20); currentRoute = nil; mapmgr.mapData = g
g.getPointNodePath = function() return { 'q1', 'gone', 'q2' } end
local n = #paths
T.check(A.drive(ids('q', 2, 6), 9, false) == 'start' and #paths == n, 'a node not in the graph: a full start')

-- 364: a standing car, the same path every 7 s, a reset with each
A = dofile(FILE)
mapmgr.mapData, car.v, starts, logs = graph('n', 20), 0, 0, {}
local got = {}
for i = 1, 4 do clock = clock + 7; got[i] = A.drive(ids('n', 2, 6), 1, true); A.onReset() end
T.check(got[1] == 'start' and got[2] == 'start' and got[3] == 'stuck' and got[4] == 'stuck' and starts == 2,
  'two starts, no third: ' .. table.concat(got, ' '))
T.check(said('target speed 0') and said('onCarReset(1)'), 'why it stands is said; the path asked for after a reset')
clock = clock + 31
T.check(A.drive(ids('n', 2, 6), 1, true) == 'start', 'tried again after a while')
clock = clock + 7
T.check(A.drive(ids('n', 2, 7), 1, true) == 'start', 'another path: at once')

-- resetlog: who moved the car
package.path = dir .. '/../beamng_earth/lua/ge/extensions/?.lua;' .. package.path
local R = require('beamngEarth/resetlog')
local s, moved = R.new(), 0
local stockT = function(who, x) moved = moved + x; return 'ret' end
spawn = { safeTeleport = stockT }
R.watch(s, function() return clock end, function(id) return id == 1 end)
T.check(spawn.safeTeleport(2, 1) == 'ret' and s.caller == nil, "another car's teleport: passed on, not noted")
T.check(spawn.safeTeleport(obj, 1) == 'ret' and moved == 2, 'ours: passed on')
T.check(R.callerText(s, clock + 1):find('test_autodrive_inplace', 1, true) ~= nil, 'and noted with its caller')
T.check(R.callerText(s, clock + 3):find('no teleport call', 1, true) ~= nil, 'an old one is not named')
R.unwatch()
T.check(spawn.safeTeleport == stockT, 'taken off again')
T.done('test_autodrive_inplace')
