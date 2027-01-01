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
-- Held at speed in a bend with the AI's route gone (Chicago 41.8716,-87.6446): braked along the path it had last.
do
  local A = dofile(FILE)
  local path = {}
  for i = 0, 30 do local q = i / 20; path[#path + 1] = { x = 60 * math.sin(q), y = 60 - 60 * math.cos(q), z = 0 } end   -- (left, 60 m)
  T.check(A.holdSteer({ x = 0, y = 0, z = 0 }, { x = 1, y = 0 }, path, 15) < -0.05, 'a left bend: to the left')
  local mirror = {}
  for i, q in ipairs(path) do mirror[i] = { x = q.x, y = -q.y, z = 0 } end
  T.check(A.holdSteer({ x = 0, y = 0, z = 0 }, { x = 1, y = 0 }, mirror, 15) > 0.05, 'a right bend: to the right')
  local line = { { x = 0, y = 0, z = 0 }, { x = 50, y = 0, z = 0 } }
  T.check(math.abs(A.holdSteer({ x = 5, y = 0, z = 0 }, { x = 1, y = 0 }, line, 15)) < 1e-9, 'straight on')
  T.check(A.holdSteer({ x = 5, y = 2, z = 0 }, { x = 1, y = 0 }, line, 15) > 0.05, 'left of it: back to the right')
  T.check(math.abs(A.holdSteer({ x = 48, y = 0, z = 0 }, { x = 1, y = 0 }, line, 15)) < 1e-9, 'past its end: straight on')
  T.check(A.holdSteer({ x = 5, y = 9, z = 0 }, { x = 1, y = 0 }, line, 15) == nil, 'too far beside it')
  T.check(A.holdSteer({ x = 5, y = 0, z = 7 }, { x = 1, y = 0 }, line, 15) == nil, 'on another level')
  T.check(A.holdSteer({ x = 5, y = 0, z = 0 }, { x = -1, y = 0 }, line, 15) == nil, 'the other way')
  T.check(A.holdSteer({ x = 5, y = 0, z = 0 }, { x = 1, y = 0 }, nil, 15) == nil, 'no path')

  -- the car itself: o.route: the stock AI has its route still; o.pathless: no path was ever given
  local function bend(o)
    local c = { v = 15.6, x = 0, y = 0, h = 0, off = 0, inp = { steering = 0, throttle = 0, brake = 0, parkingbrake = 0 }, logs = {} }
    local live = true
    local function ev(k, v) c.inp[k] = v; input.state[k] = { val = v } end
    input = { state = {}, lastInputs = {}, event = ev }
    electrics = { values = { gearboxMode = 'arcade' } }
    local md = { positions = {}, graph = {}, radius = {} }
    local ids = {}
    for i, q in ipairs(path) do ids[i] = 'n' .. i; md.positions[ids[i]] = q; md.radius[ids[i]] = 4; md.graph[ids[i]] = {} end
    for i = 1, #ids - 1 do
      local e = { drivability = 1, inNode = ids[i], inRadius = 4, outRadius = 4 }
      md.graph[ids[i]][ids[i + 1]] = e; md.graph[ids[i + 1]][ids[i]] = e
    end
    mapmgr = { mapData = md, requestMap = function() end }
    local function at() return { x = c.x, y = c.y, z = 0 } end
    obj = { getId = function() return 1 end, queueGameEngineLua = function(_, s) c.logs[#c.logs + 1] = s end,
      getVelocity = function() return { x = c.v * math.cos(c.h), y = c.v * math.sin(c.h), z = 0 } end,
      getDirectionVector = function() return { x = math.cos(c.h), y = math.sin(c.h), z = 0 } end,
      getPosition = at, getFrontPosition = at }
    local currentRoute, ego = nil, { currentSegment = {} }
    ai = { mode = 'disabled', driveUsingPath = function() ai.mode, currentRoute = 'manual', {} end,
      updateGFX = function() return currentRoute, ego end }
    function ai.setMode(m)
      ai.mode = m
      if m == 'disabled' then live = false; ev('throttle', 0); ev('brake', 0); ev('parkingbrake', 0); ev('steering', 0) end
    end
    local M = dofile(FILE)
    if not o.pathless then M.drive(ids, 1, false, 20, 0.5) end
    if not o.route then currentRoute = nil end      -- (the graph replaced)
    M.hold()
    local dt = 0.02
    for _ = 1, 400 do
      if live and ai.mode == 'stop' then ev('steering', 0); ev('brake', 0.5) end
      M.updateGFX(dt)
      c.v = math.max(0, c.v - (c.inp.brake * 8 + c.inp.parkingbrake * 3) * dt)
      c.h = c.h - c.v * math.tan(c.inp.steering * 0.6) / 2.8 * dt
      c.x, c.y = c.x + c.v * math.cos(c.h) * dt, c.y + c.v * math.sin(c.h) * dt
      c.off = math.max(c.off, math.abs(math.sqrt(c.x ^ 2 + (c.y - 60) ^ 2) - 60))
    end
    return c
  end
  local c = bend({})
  T.check(c.v == 0 and c.off < 1, 'the route gone: stopped on the path, off it at most ' .. c.off)
  T.check(#c.logs >= 1 and table.concat(c.logs):find('route gone', 1, true), 'and said')
  local straight = bend({ pathless = true })
  T.check(straight.v == 0 and straight.off > 3, 'no path known: straight on, as before: ' .. straight.off)
  c = bend({ route = true })
  T.check(not table.concat(c.logs):find('route gone', 1, true), 'its route there: the stock stop steers')
end
T.done('test_autodrive_hold')
