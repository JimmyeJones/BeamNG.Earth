-- luajit mod/tests/test_autodrive_creep.lua  (a car of Autodrive rolling at idle, vehicle autodrive.lua M.creep, bug 326)
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
local sent, vel, inputs, resets = {}, 3.5, { throttle = 0.02, brake = 0 }, 0
obj = { getId = function() return 7 end, getVelocity = function() return { x = vel, y = 0, z = 0 } end,
  queueGameEngineLua = function(_, s) sent[#sent + 1] = s end }
-- the stock module's shape: the line is a local, reached through the functions updateGFX calls
local throttleAccModel = { weight = 900, bias = -3, reset = function(m) resets = resets + 1; m.weight, m.bias = 0.3, -0.1 end }
local function controller_() return throttleAccModel.weight end
local function driveToTarget() return controller_() end
ai = { mode = 'manual', setMode = function(m) ai.mode = m end, driveUsingPath = function() ai.mode = 'manual' end,
  setPath = function() end, updateGFX = function() return driveToTarget() end }
input = { lastInputs = { ai = inputs, ['local'] = {} } }
mapmgr = { mapData = { graph = { a = { b = {} }, b = { a = {} } }, positions = {} }, requestMap = function() end }
local A = dofile(dir .. '/../beamng_earth/lua/vehicle/extensions/beamngEarth/autodrive.lua')

local function run(s, v, th, br, secs)
  local hits, now = 0, nil
  for _ = 1, math.floor(secs / 0.1 + 0.5) do s, now = A.creep(s, v, th, br, 0.1); if now then hits = hits + 1 end end
  return s, hits
end
local s, n = run(nil, 3.5, 0.02, 0, 2.5)
T.check(n == 0, '2.5 s of rolling: nothing yet')
s, n = run(s, 3.5, 0.02, 0, 0.8)
T.check(n == 1, '3.3 s of rolling at idle: reset once')
s, n = run(nil, 3.5, 0.02, 0, 9.5)
T.check(n == 3, 'again every 3 s while it lasts')
s, n = run(nil, 0.2, 0.02, 0, 10); T.check(n == 0, 'standing: the stall watch\'s, not this')
s, n = run(nil, 3.5, 0.02, 0.2, 10); T.check(n == 0, 'braking for a light: nothing')
s, n = run(nil, 3.5, 0.3, 0, 10); T.check(n == 0, 'slow with the throttle open (a hill): nothing')
s, n = run(nil, 20, 0.02, 0, 10); T.check(n == 0, 'coasting at speed: nothing')

T.check(A.findModel(ai.updateGFX) == throttleAccModel, 'the line is found through the functions')
T.check(A.findModel(function() end) == nil, '... and nil in another module')
for _ = 1, 50 do A.updateGFX(0.11) end
T.check(resets == 0, 'not ours: the AI is left alone')
if pcall(A.drive, { 'a', 'b' }, 1, true, 40, 0.3) and ai.mode == 'manual' then
  for _ = 1, 35 do A.updateGFX(0.11) end
  T.check(resets == 1 and throttleAccModel.weight == 0.3, 'ours, rolling: the line as at the start')
  local k = 0
  for _, q in ipairs(sent) do if q:find('rolling at idle', 1, true) then k = k + 1
    T.check(loadstring(q) ~= nil and q:find('900', 1, true) ~= nil, 'the log says what it had learned') end end
  T.check(k == 1, 'said once a reset')
  vel = 20; for _ = 1, 60 do A.updateGFX(0.11) end
  T.check(resets == 1, 'under way: nothing more')
else T.check(false, 'the drive could not start in this test') end
T.done('test_autodrive_creep')
