-- luajit mod/tests/test_autodrive_creep.lua  (a car of Autodrive rolling at idle, vehicle autodrive.lua M.creep, bug 326)
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
local sent, params, vel, inputs = {}, {}, 3.5, { throttle = 0.02, brake = 0 }
obj = { getId = function() return 7 end, getVelocity = function() return { x = vel, y = 0, z = 0 } end,
  queueGameEngineLua = function(_, s) sent[#sent + 1] = s end }
ai = { mode = 'manual', setMode = function(m) ai.mode = m end, driveUsingPath = function() ai.mode = 'manual' end,
  setPath = function() end, setParameters = function(t) for k, v in pairs(t) do params[k] = v end end }
input = { lastInputs = { ai = inputs, ['local'] = {} } }
mapmgr = { mapData = { graph = { a = { b = {} }, b = { a = {} } }, positions = {} }, requestMap = function() end }
local A = dofile(dir .. '/../beamng_earth/lua/vehicle/extensions/beamngEarth/autodrive.lua')

local function run(s, v, th, br, secs)
  local off
  for _ = 1, math.floor(secs / 0.1 + 0.5) do s, off = A.creep(s, v, th, br, 0.1) end
  return s, off
end
local s, off = run(nil, 3.5, 0.02, 0, 2.5)
T.check(not off, '2.5 s of rolling: nothing yet')
s, off = run(s, 3.5, 0.02, 0, 0.8)
T.check(off, '3.3 s of rolling at idle: the limits off')
s, off = run(s, 8, 0.6, 0, 1)
T.check(off, 'still off while it gets going')
s, off = run(s, 12.5, 0.6, 0, 0.1)
T.check(not off, 'under way: back on')
s, off = run(nil, 3.5, 0.02, 0, 3.2); s, off = run(s, 3.5, 0.5, 0, 8)
T.check(not off, 'pushed 8 s at most')
s, off = run(nil, 3.5, 0.02, 0, 3.2); s, off = run(s, 5, 0.3, 0.4, 0.1)
T.check(not off, 'the AI brakes: back on at once')
s, off = run(nil, 0.2, 0.02, 0, 10)
T.check(not off, 'standing: the stall watch\'s, not this')
s, off = run(nil, 3.5, 0.02, 0.2, 10)
T.check(not off, 'braking for a light: nothing')
s, off = run(nil, 3.5, 0.3, 0, 10)
T.check(not off, 'slow with the throttle open (a hill, a queue): nothing')

-- the whole way: only while Autodrive drives
for _ = 1, 50 do A.updateGFX(0.1) end
T.check(next(params) == nil, 'not ours: the AI\'s settings are left alone')
if pcall(A.drive, { 'a', 'b' }, 1, true, 40, 0.3) and ai.mode == 'manual' then
  for _ = 1, 35 do A.updateGFX(0.11) end
  T.check(params.throttleTcs == 'off' and params.understeerThrottleControl == 'off', 'ours, rolling: off')
  vel = 13; for _ = 1, 3 do A.updateGFX(0.11) end
  T.check(params.throttleTcs == 'on' and params.oversteerThrottleControl == 'on', '... and on again under way')
  local n = 0; for _, q in ipairs(sent) do if q:find('rolling at idle', 1, true) then n = n + 1; T.check(loadstring(q) ~= nil, 'the log line is Lua') end end
  T.check(n == 1, 'said once')
else T.check(false, 'the drive could not start in this test') end
T.done('test_autodrive_creep')
