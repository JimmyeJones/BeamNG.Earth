-- luajit mod/tests/test_autodrive_hold.lua (autodrive.lua keepStill, bug 361: a held car stands still)
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
local FILE = dir .. '/../beamng_earth/lua/vehicle/extensions/beamngEarth/autodrive.lua'

-- A car on a slope (a: m/s^2 along its nose, + forwards), its brakes as strong as said; the stock stop mode as in ai.lua:
-- it brakes only while its update runs, setMode('stop') does not start it, and it ends itself at rest.
local function run(o)
  local c = { v = o.v or 0, x = 0, inp = { throttle = 0, brake = 0, parkingbrake = 0 }, logs = {}, far = 0 }
  local live = o.mode == 'manual'
  local function ev(k, v) c.inp[k] = v; input.state[k] = { val = v } end
  FILTER_DIRECT, FILTER_KBD, FILTER_PAD = 2, 0, 1
  input = { state = {}, lastInputs = {}, event = ev }
  controller, mapmgr = nil, { mapData = nil, requestMap = function() end }
  electrics = { values = { gearboxMode = o.box or 'arcade' } }
  obj = { getId = function() return 1 end, queueGameEngineLua = function(_, s) c.logs[#c.logs + 1] = s end,
    getVelocity = function() return { x = c.v, y = 0, z = 0 } end,
    getDirectionVector = function() return { x = 1, y = 0, z = 0 } end }
  ai = { mode = o.mode or 'disabled' }
  function ai.setMode(m)
    ai.mode = m
    if m == 'manual' then live = true elseif m == 'disabled' then live = false; ev('throttle', 0); ev('brake', 0); ev('parkingbrake', 0) end
  end
  local A = dofile(FILE)
  A.hold()
  local dt = 0.02
  for i = 1, math.floor((o.s or 60) / dt) do
    if live and ai.mode == 'stop' then
      -- (with its path still set: a little less than the present speed asked for, no more brake than the idle's push)
      if o.path and c.v < 2.5 then ev('throttle', 0.1); ev('brake', c.v > 1.9 and 0.1 or 0); c.steered = (c.steered or 0) + dt
      elseif c.v > 0 then ev('throttle', 0); ev('brake', 0.5) else ev('throttle', 1); ev('brake', 0) end
      if math.abs(c.v) < 0.08 then ev('throttle', 0); ev('brake', 0); ev('parkingbrake', 1); ai.mode, live = 'disabled', false end
    end
    if o.each then o.each(c, i * dt, ev) end
    A.updateGFX(dt)
    local arcade = electrics.values.gearboxMode == 'arcade'
    local drive, br = 0, c.inp.parkingbrake * (o.park or 3)
    if arcade and c.v <= 0.02 and c.inp.brake > 0 then drive = -c.inp.brake * 4 else br = br + c.inp.brake * 8 end
    if arcade and c.v < -0.02 then br = br + c.inp.throttle * 8 else drive = drive + c.inp.throttle * 4 end
    local a = (o.a or 0) + drive
    local v1 = c.v + a * dt
    local cut = br * dt
    c.v = math.abs(v1) <= cut and 0 or v1 - (v1 > 0 and cut or -cut)
    c.x = c.x + c.v * dt
  end
  return c, A
end

for _, box in ipairs({ 'arcade', 'realistic' }) do
  for _, a in ipairs({ -1.5, -0.4, 0, 0.4, 1.5 }) do
    local n = string.format('%s, slope %.1f: ', box, a)
    local c = run({ box = box, a = a })
    T.check(math.abs(c.x) < 0.3 and c.v == 0, n .. 'held with the AI never started: ' .. c.x)
    c = run({ box = box, a = a, v = 1.5 })
    T.check(math.abs(c.x) < 2 and c.v == 0, n .. 'rolling as the hold begins: ' .. c.x)
    -- the parking brake let go by something later (a car reset, a controller)
    c = run({ box = box, a = a, mode = 'manual', v = 8, each = function(_, t, ev) if math.abs(t - 20) < 0.01 then ev('parkingbrake', 0) end end })
    T.check(c.v == 0, n .. 'the parking brake let go later')
  end
end
do
  -- a parking brake too weak for the slope: the pedal holds it to a crawl
  local c = run({ a = 1.5, park = 1, box = 'realistic' })
  T.check(c.x < 60 * 0.15, 'a weak parking brake: ' .. c.x)
  T.check(#c.logs == 1 and c.logs[1]:find('held car rolls', 1, true), 'said once: ' .. #c.logs)
  -- a start at speed whose roads come soon is not braked; a long wait is
  c = run({ v = 25, s = 2 })
  T.check(c.v == 25 and c.inp.brake == 0 and c.inp.parkingbrake == 0, 'a start at speed, at first: let roll')
  c = run({ v = 25, s = 30 })
  T.check(c.v == 0, 'a long wait: stopped')
  -- the stock stop with a path creeps on for good, steering along it (bug 378): taken over after a second
  c = run({ v = 8, mode = 'manual', path = true, s = 30 })
  T.check(c.v == 0 and ai.mode == 'disabled', 'a creeping stock stop: stopped, ' .. c.v)
  T.check(c.steered < 1.6, 'and steered no further: ' .. tostring(c.steered))
  T.check(#c.logs == 1, 'said once: ' .. #c.logs)
  -- the stock stop mode at work is left alone
  local own = 0
  c = run({ v = 20, mode = 'manual', s = 2, each = function(q) if q.inp.brake ~= 0.5 then own = own + 1 end end })
  T.check(own == 0, 'the stock stop brakes itself')
end
T.done('test_autodrive_hold')
