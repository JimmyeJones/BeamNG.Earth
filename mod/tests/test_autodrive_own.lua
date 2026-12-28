-- luajit mod/tests/test_autodrive_own.lua
-- Autodrive's start and end: the ways in (the map, the radial menu, "Manual" in the game's AI app), whose car it is,
-- and that the player always gets the controls back. gps.lua and the car's autodrive.lua run together here, over stubs of
-- the stock ai.lua / input.lua that keep the parts used: input.lastInputs by source, the AI writing the controls every
-- frame while it has a route, onAiModeChange on a mode change only, commands between the two queued.
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
local MOD = dir .. '/../beamng_earth/lua/'

local function world()
  local w = { now = 0, cars = {}, player = 1, msgs = {}, x = 40, lat0 = 0, speed = 20 }
  local G = dofile(MOD .. 'ge/extensions/beamngEarth/gps.lua')
  w.gps = G
  package.loaded['beamngEarth/gps'] = G
  package.loaded['beamngEarth/navgraph'] = { applies = function() return 1 end, rules = {} }
  os.clock = function() return w.now end
  ui_message = function(m) w.msgs[#w.msgs + 1] = m end
  vec3 = function(x, y, z) return { x = x, y = y, z = z } end
  local function n(x, links) return { pos = { x = x, y = 0, z = 0 }, links = links, radius = 6 } end
  local nodes = { a = n(0, { b = {} }), b = n(200, { c = {} }), c = n(1000, { d = {} }), d = n(3000, {}) }
  local gm = { nodes = nodes, buildSerial = 1 }
  map = { getMap = function() return gm end, objects = {} }
  core_groundMarkers = { routePlanner = {}, setPath = function(t)
    core_groundMarkers.routePlanner.path = t and { { wp = 'b' }, { wp = 'c' }, { wp = 'd' } } or {}
  end }
  beamngEarth_core = { requestRoute = function(id) w.asked = id return true end,
    takeRoute = function() local r = w.asked and { points = { { 0, 0 }, { 0, 0.05 } }, dist = 5000, dur = 300 }
      w.asked = nil return r end,
    autodriveReady = function() return w.ready ~= false end }
  local queue = {}                 -- (car to GE)
  local GE = setmetatable({ onAiModeChange = G.onAiModeChange }, { __index = _G })
  function w.car(id)
    local c = { id = id, cmds = {}, sent = {} }
    local env = setmetatable({}, { __index = _G })
    c.env = env
    local route = false
    env.obj = { getId = function() return id end,
      queueGameEngineLua = function(_, s) queue[#queue + 1] = s end }
    local state = { steering = 0, throttle = 0, brake = 0, parkingbrake = 0 }
    env.FILTER_KBD, env.FILTER_PAD, env.FILTER_DIRECT = 0, 1, 2
    env.input = { state = { parkingbrake = { val = 0 } }, lastInputs = {}, event = function(k, v, _, _, _, _, source)
      source = source or 'local'
      if k == 'parkingbrake' then env.input.state.parkingbrake.val = v end
      env.input.lastInputs[source] = env.input.lastInputs[source] or {}
      env.input.lastInputs[source][k] = v
      state[k] = v
    end }
    -- (stock input.lua: no word of it in lastInputs)
    env.input.toggleEvent = function(k)
      local s = env.input.state[k]
      s.val = s.val > 0.5 and 0 or 1
      state[k] = s.val
    end
    -- (stock vehicleController.lua's smartParkingBrake: its own calls go to the local function, as there)
    local function smart(v, filter, axis)
      filter = filter or 2
      local isAxis = filter == 2 or filter == 1
      if axis ~= nil then isAxis = axis end
      if math.abs(w.speed) > 2.8 or isAxis then env.input.event('parkingbrake', v, filter)
      elseif v > 0.5 then env.input.toggleEvent('parkingbrake') end
    end
    env.controller = { mainController = { smartParkingBrake = smart } }
    c.state = state
    function c.space(v) env.controller.mainController.smartParkingBrake(v, 0) end      -- (the action's command)
    function c.p() env.input.toggleEvent('parkingbrake') end
    -- (main.lua onVehicleReset: the extensions, input.reset, then the parking brake on by the controller itself)
    function c.reset()
      if env.beamngEarth_autodrive then env.beamngEarth_autodrive.onReset() end
      env.input.lastInputs = {}
      smart(1)
    end
    function c.press(k, v) env.input.event(k, v) end
    local function drive(s, t, b, p)
      for k, v in pairs({ steering = s, throttle = t, brake = b, parkingbrake = p }) do
        env.input.event(k, v, 'FILTER_AI', nil, nil, nil, 'ai')
      end
    end
    local ai = { mode = 'disabled' }
    env.ai = ai
    function ai.setMode(m)
      if m and m ~= ai.mode then
        queue[#queue + 1] = string.format('onAiModeChange(%d,%q)', id, m)
        ai.mode = m
      end
      if m ~= 'stop' then route = false end
      if ai.mode == 'disabled' then drive(0, 0, 0, 0) end
    end
    function ai.driveUsingPath(args) ai.setMode('manual'); route = true; c.path = args.wpTargetList or args.path end
    function ai.setPath() end
    function ai.setSpeedMode() end
    function ai.setStopPoint() end
    local g = {}
    for a, node in pairs(nodes) do g[a] = g[a] or {}
      for b, e in pairs(node.links) do g[a][b] = e; g[b] = g[b] or {}; g[b][a] = e end end
    env.mapmgr = { mapData = { graph = g }, requestMap = function() end }
    env.extensions = { load = function(name)
      if name ~= 'beamngEarth_autodrive' then return end
      env[name] = setfenv(assert(loadfile(MOD .. 'vehicle/extensions/beamngEarth/autodrive.lua')), env)()
    end }
    function c.frame(dt)
      local cmds = c.cmds
      c.cmds = {}
      for _, s in ipairs(cmds) do setfenv(assert(loadstring(s)), env)() end
      if ai.mode == 'manual' and route then drive(0.1, 0.4, 0, 0) elseif ai.mode == 'stop' then drive(0, 0, 0.5, 0) end
      if env.beamngEarth_autodrive then env.beamngEarth_autodrive.updateGFX(dt) end
    end
    c.veh = { getId = function() return id end, getID = function() return id end,
      getPosition = function() return { x = w.x, y = -2, z = 0 } end,
      getDirectionVector = function() return { x = 1, y = 0, z = 0 } end,
      getVelocity = function() return { x = w.speed, y = 0, z = 0 } end,
      queueLuaCommand = function(_, s) c.cmds[#c.cmds + 1] = s; c.sent[#c.sent + 1] = s end }
    w.cars[id] = c
    G.onVehicleMapmgrUpdate(id)
    return c
  end
  getPlayerVehicle = function() local c = w.cars[w.player] return c and c.veh end
  getObjectByID = function(id) local c = w.cars[id] return c and c.veh end
  w.anchor = { geodeticToEnu = function(_, lat, lon) return lon * 100000 - (w.shift or 0), lat * 100000, 0 end }
  -- One second of the game: frames of 50 ms, the GPS each frame, the car's messages delivered after it.
  function w.run(s)
    for _ = 1, math.floor((s or 1) / 0.05 + 0.5) do
      w.now = w.now + 0.05
      w.x = w.x + (w.moving == false and 0 or w.speed * 0.05)
      local q = queue
      queue = {}
      for _, cmd in ipairs(q) do setfenv(assert(loadstring(cmd)), GE)() end
      G.update(w.anchor, { x = w.x, y = -2, z = 0, lat = 0, lon = (w.x + (w.shift or 0)) / 111320, vx = w.speed, vy = 0 })
      for _, c in pairs(w.cars) do c.frame(0.05) end
    end
  end
  function w.said(text)
    for _, m in ipairs(w.msgs) do if m:find(text, 1, true) then return true end end
    return false
  end
  return w
end

local function driving(name)
  local w = world()
  local c = w.car(1)
  w.gps.setDestination(0, 0.05, name or 'Town hall')
  w.gps.startAutodrive()
  w.run(3)
  T.check(w.gps.autodrive() and c.env.ai.mode == 'manual' and c.state.throttle == 0.4 and #c.path > 0, 'driving to the destination')
  return w, c
end

-- the ways in: what is missing is said, the destination's name is
do
  local w = world()
  local c = w.car(1)
  T.check(w.gps.startAutodrive() == false and not w.gps.autodrive() and w.said('needs a GPS destination'), 'no destination: said, not on')
  w.gps.setDestination(0, 0.05, 'Town hall')
  T.check(w.gps.toggleAutodrive() == true and w.said('driving to Town hall'), 'on: where it drives to is said')
  T.check(w.gps.toggleAutodrive() == false and w.said('Autodrive off'), 'toggled off again')
  w.run(1)
  T.check(c.env.ai.mode == 'disabled', 'the AI is off')
  w.cars[1] = nil
  T.check(w.gps.startAutodrive() == false and w.said('car of your own'), 'no car: said')
end

-- the game's AI app: "Manual" with no target
do
  local w = world()
  local c = w.car(1)
  w.gps.setDestination(0, 0.05, 'Town hall')
  w.run(2)
  c.env.ai.setMode('manual')         -- (what the app's mode list does)
  w.run(3)
  T.check(w.gps.autodrive() and c.state.throttle == 0.4 and w.said('driving to Town hall'), '"Manual" in the AI app drives to the GPS destination')
  c.env.ai.setMode('random')
  w.run(3)
  T.check(not w.gps.autodrive() and c.env.ai.mode == 'random' and w.said('another AI mode'), 'another mode picked there ends Autodrive and stays')
  w = world(); c = w.car(1)
  c.env.ai.setMode('manual'); w.run(2)
  T.check(not w.gps.autodrive() and w.said('needs a GPS destination'), '"Manual" without a GPS destination: says what to do')
  -- another mod's path, a target picked by hand: left alone
  w = world(); c = w.car(1)
  w.gps.setDestination(0, 0.05, 'Town hall')
  c.env.ai.driveUsingPath({ path = { 'x' } }); w.run(3)
  T.check(not w.gps.autodrive() and #w.msgs == 0, "another mod's drive is not taken over")
  c.env.ai.setMode('disabled'); w.run(1)
  c.env.ai.setMode('manual'); c.env.ai.manualTargetName = 'n1'; w.run(3)
  T.check(not w.gps.autodrive(), 'a target of its own: left alone')
  -- another car's AI is not ours
  local other = w.car(2)
  other.env.ai.setMode('manual'); w.run(3)
  T.check(not w.gps.autodrive() and not other.env.beamngEarth_autodrive, "another car's AI mode does nothing")
end

-- the player takes over: at once, with what they hold down
for _, k in ipairs({ 'brake', 'throttle', 'parkingbrake' }) do
  local w, c = driving()
  c.press(k, 1)
  w.run(0.2)
  T.check(c.env.ai.mode == 'disabled' and c.state[k] == 1, k .. ': the AI off within 0.2 s, the held control in force')
  w.run(3)
  T.check(not w.gps.autodrive() and c.env.ai.mode == 'disabled' and c.state[k] == 1 and w.said('you are driving'),
    k .. ': it stays off and says so')
end
do
  local w, c = driving()
  c.press('steering', -1)
  w.run(0.3)
  T.check(c.env.ai.mode == 'disabled' and c.state.steering == -1, 'a steering key takes over')
  w, c = driving()
  for i = 1, 40 do c.press('steering', i / 40); w.run(0.05) end
  T.check(w.gps.autodrive() and c.env.ai.mode == 'manual', 'a wheel the AI turns through its force feedback does not')
  -- held since before the start: not a takeover, until pressed anew
  w = world(); c = w.car(1)
  c.press('throttle', 1)
  w.gps.setDestination(0, 0.05); w.gps.startAutodrive(); w.run(4)
  T.check(w.gps.autodrive(), 'a pedal held since before the start does not end it')
  c.press('throttle', 0); w.run(0.3); c.press('throttle', 1); w.run(1)
  T.check(not w.gps.autodrive() and c.state.throttle == 1, '... pressed anew it does')
  -- a path that crossed the take-over on the way
  w, c = driving()
  c.press('brake', 1)
  c.frame(0.1)
  c.veh:queueLuaCommand("beamngEarth_autodrive.drive({'b','c','d'}, 1, true, nil, 0.3)")
  w.run(2)
  T.check(not w.gps.autodrive() and c.env.ai.mode == 'disabled' and c.state.brake == 1, 'a path sent meanwhile does not take the car back')
end

-- a vehicle reset (R, or Autodrive's own recovery) empties the game's record of the player's inputs: the same wheel angle
-- or held pedal reported again afterwards is nothing new
do
  for _, k in ipairs({ 'steering', 'throttle' }) do
    local w = world()
    local c = w.car(1)
    c.press(k, 0.5)
    w.gps.setDestination(0, 0.05); w.gps.startAutodrive(); w.run(3)
    c.reset()
    w.run(1)
    c.press(k, 0.51); w.run(1)
    T.check(w.gps.autodrive() and c.env.ai.mode == 'manual', k .. ' held through a reset: not a takeover')
    c.press(k, 0); w.run(0.3); c.press(k, 1); w.run(1)
    T.check(not w.gps.autodrive(), k .. ' ... moved anew it is')
  end
  -- an earlier drive's inputs are not kept for the next one
  local w, c = driving()
  c.press('brake', 1); w.run(1)
  c.env.input.lastInputs = {}
  w.gps.startAutodrive(); w.run(1)
  T.check(w.gps.autodrive(), 'started again after a reset')
  c.press('brake', 1); w.run(1)
  T.check(not w.gps.autodrive(), '... the brake takes over at the first press')
end

-- the parking brake: the player's keys take over (Space, P: a toggle the game keeps no record of), the car's own
-- controllers do not (each spawn and reset, the ignition off, low air pressure, a loader's pump off)
do
  local w, c = driving()
  c.p(); w.run(0.2)
  T.check(c.env.ai.mode == 'disabled' and c.state.parkingbrake == 1, 'P: the AI off, the parking brake on')
  w.run(2)
  T.check(not w.gps.autodrive() and c.state.parkingbrake == 1 and w.said('you are driving'), 'P: stays on, said')
  c.p(); T.check(c.state.parkingbrake == 0, '... P again lets it go')
  w.gps.startAutodrive(); w.run(2)
  T.check(w.gps.autodrive(), '... started again')
  c.space(1); w.run(0.2)
  T.check(c.env.ai.mode == 'disabled' and c.state.parkingbrake == 1, '... Space takes over too')
  c.space(0); w.run(1)
  T.check(not w.gps.autodrive() and c.state.parkingbrake == 0, '... let go')
  w, c = driving()
  w.moving, w.speed = false, 0
  c.space(1); w.run(0.2); c.space(0); w.run(1)
  T.check(not w.gps.autodrive() and c.state.parkingbrake == 1, 'Space at a standstill: a toggle, stays on')
  w, c = driving()
  w.ready = false; w.run(1)
  c.p(); w.run(1)
  T.check(not w.gps.autodrive() and c.state.parkingbrake == 1, 'P while held')
  w, c = driving()
  c.space(1); c.space(0); w.run(1)
  T.check(not w.gps.autodrive() and c.state.parkingbrake == 0, 'a tap within a frame: taken over, not left on')
  w, c = driving()
  c.reset(); w.run(1)
  T.check(w.gps.autodrive() and not w.said('you are driving'), 'a reset puts the parking brake on: not the player')
  c.p(); w.run(1)
  T.check(not w.gps.autodrive(), '... P after it is')
  w, c = driving()
  for _ = 1, 40 do c.env.controller.mainController.smartParkingBrake(1, 2, true); w.run(0.05) end
  T.check(w.gps.autodrive() and not w.said('you are driving'), 'low air pressure (airbrakes.lua, hydraulicPumpBrake.lua): not the player')
  c.env.controller.mainController.smartParkingBrake(0, 2, false); w.run(1)
  T.check(w.gps.autodrive() and c.env.ai.mode == 'manual', '... pressure back: Autodrive drives on')
  c.space(1); w.run(1)
  T.check(not w.gps.autodrive(), '... Space then takes over')
  -- held since before the start (an analog handbrake): not a takeover until pulled anew
  w, c = driving(); w.gps.setAutodrive(false); w.run(1)
  c.env.controller.mainController.smartParkingBrake(0.6, 2); w.run(0.2)
  w.gps.startAutodrive(); w.run(1)
  c.env.controller.mainController.smartParkingBrake(0.61, 2); w.run(1)
  T.check(w.gps.autodrive(), 'an analog handbrake held since before the start')
  c.env.controller.mainController.smartParkingBrake(0, 2); c.env.controller.mainController.smartParkingBrake(0.7, 2); w.run(1)
  T.check(not w.gps.autodrive() and c.state.parkingbrake == 0.7, '... pulled anew')
end

-- the car's own post-crash brake (stock controller) pulls the parking brake as if the player had
do
  local w, c = driving()
  c.env.electrics = { values = { postCrashBrakeTriggered = 1 } }
  c.press('parkingbrake', 1); w.run(1)
  T.check(w.gps.autodrive() and not w.said('you are driving'), "the car's post-crash brake is not the player")
  c.press('parkingbrake', 0); c.env.electrics.values.postCrashBrakeTriggered = nil; w.run(1)
  T.check(w.gps.autodrive() and c.env.ai.mode == 'manual', '... let go: Autodrive drives on')
  c.press('parkingbrake', 1); w.run(1)
  T.check(not w.gps.autodrive() and w.said('you are driving'), '... the player pulls it: taken over')
end

-- the game paused for a while (the 3D map) with no loaded road: that time is no wait to tell about
do
  local w = driving()
  w.ready = false; w.run(1)
  be = { getPhysicsRunning = function() return false end }
  w.moving, w.speed = false, 0
  w.run(12)
  T.check(w.gps.autodrive() and not w.said('Autodrive waits'), 'paused: no "Autodrive waits"')
  be = nil
  w.run(9)
  T.check(w.said('Autodrive waits'), '... said once the game has run on that long')
end

-- held while the world is late: said once; the player can still take over; it goes on by itself
do
  local w, c = driving()
  T.check(not w.gps.waitsForRoad(), 'driving: the next ground block may wait for the far scenery')
  w.ready = false
  w.run(8)
  T.check(w.gps.autodrive() and c.env.ai.mode == 'stop', 'held: brakes')
  T.check(w.gps.waitsForRoad(), 'held: the next ground block does not wait (core.lua gate)')
  local n = 0
  for _, m in ipairs(w.msgs) do if m:find('Autodrive waits', 1, true) then n = n + 1 end end
  T.check(n == 1, 'the wait is said once: ' .. n)
  c.env.ai.setMode('manual'); w.run(0.5)
  T.check(c.env.ai.mode == 'stop', '"Manual" picked while held: still held')
  w.ready = nil
  w.run(3)
  T.check(w.gps.autodrive() and c.env.ai.mode == 'manual' and c.state.throttle == 0.4, 'the world is back: it drives on')
  w.ready = false; w.run(2)
  c.press('throttle', 1); w.run(1)
  T.check(not w.gps.autodrive() and c.state.throttle == 1 and c.state.brake == 0, 'taken over while held')
end

-- another car, the car deleted or replaced
do
  local w, c = driving()
  local d = w.car(2)
  w.player = 2
  w.gps.onVehicleSwitched(1, 2, 0)
  w.run(2)
  T.check(not w.gps.autodrive() and c.env.ai.mode == 'stop' and #d.sent == 0 and w.said('car was changed'),
    'another car: the first one brakes to a stop, the new one is left alone')
  w, c = driving()
  w.car(2); w.player = 2           -- (the hook missed: the next check sees it)
  w.run(2)
  T.check(not w.gps.autodrive() and c.env.ai.mode == 'stop' and #w.cars[2].sent == 0, 'also without the hook')
  w, c = driving()
  w.gps.onVehicleSwitched(5, 6, 1)
  T.check(w.gps.autodrive(), "a second local player's switch is not ours")
  w.gps.onVehicleGone(7)
  T.check(w.gps.autodrive(), 'another car deleted: goes on')
  local sent = #c.sent
  w.cars[1] = nil
  w.gps.onVehicleGone(1)
  T.check(not w.gps.autodrive() and #c.sent == sent, 'the car deleted: off')
  w.car(1); w.run(3)
  T.check(#w.cars[1].sent == 0, 'the next car is not driven')
end

-- a teleport, told or seen; the world's origin moving is none
do
  local w, c = driving()
  w.gps.onTeleport(); w.run(1)
  T.check(not w.gps.autodrive() and c.env.ai.mode == 'disabled' and w.said('car was moved'), 'a teleport ends it')
  w, c = driving()
  w.x = w.x + 400; w.run(2)
  T.check(not w.gps.autodrive() and c.env.ai.mode == 'disabled', 'the car put 400 m away (the game\'s own teleport) ends it')
  w, c = driving()
  w.x, w.shift = w.x - 5000, 5000
  w.run(0.05)
  T.check(w.gps.autodrive() and not w.said('car was moved'), "the world's origin moved: not a teleport")
  T.check(not w.gps.jumped(100, 1, 40) and w.gps.jumped(130, 1, 40) and not w.gps.jumped(600, 10, 40), 'the speed explains the way')
end

-- a deck-guard rescue set the car back: that jump keeps Autodrive going (bug 325 Part 3), unlike the player's teleport
do
  local w, c = driving()
  w.gps.onRescueMove()              -- (core calls this when the guard sets the car back)
  w.x = w.x + 400; w.run(0.1)       -- the set-back's teleport, within RESCUE_KEEP_S
  T.check(w.gps.autodrive() and not w.said('car was moved'), 'a rescue set-back keeps Autodrive on')
  w.run(3)
  T.check(w.gps.autodrive() and c.env.ai.mode == 'manual' and c.state.throttle == 0.4, '... and it drives on from where it was set back')
  -- after RESCUE_KEEP_S a jump is the player again
  w, c = driving()
  w.gps.onRescueMove()
  w.now = w.now + w.gps.RESCUE_KEEP_S + 1
  w.x = w.x + 400; w.run(0.1)
  T.check(not w.gps.autodrive() and w.said('car was moved'), 'past the rescue window a jump ends it as before')
end

-- the route cleared, a bridge given up, the level's end
do
  local w, c = driving()
  w.gps.clear(); w.run(1)
  T.check(not w.gps.autodrive() and c.env.ai.mode == 'disabled' and c.state.throttle == 0, 'the route cleared: the player\'s')
  w, c = driving()
  w.gps.endAutodrive('bridge'); w.run(0.2)
  T.check(not w.gps.autodrive() and c.env.ai.mode == 'stop' and w.said('bridge ahead has not loaded'), 'a bridge that never came: braked, off')
  w, c = driving()
  w.gps.reset(); w.run(0.2)
  T.check(not w.gps.autodrive() and c.env.ai.mode == 'disabled', "the level's end: off")
end

-- BeamMP: the camera on another player's car
do
  local w = world()
  local mine, theirs = w.car(1), w.car(2)
  MPVehicleGE = { isOwn = function(id) return id == 1 end, getVehicles = function()
    return { { gameVehicleID = 2, ownerID = 9 }, { gameVehicleID = 1, ownerID = 3 } } end }
  w.gps.setDestination(0, 0.05, 'Town hall')
  w.player = 2
  T.check(w.gps.startAutodrive() == false and w.said('car of your own'), "another player's car: not started")
  theirs.env.ai.setMode('manual'); w.run(3)
  T.check(not w.gps.autodrive() and #theirs.sent == 0, "... nor by its AI")
  w.player = 1
  w.gps.startAutodrive(); w.run(3)
  T.check(mine.env.ai.mode == 'manual', 'their own car: driven')
  w.player = 2; w.gps.onVehicleSwitched(1, 2, 0); w.run(3)
  T.check(not w.gps.autodrive() and mine.env.ai.mode == 'stop' and #theirs.sent == 0, 'watching another player: ours stops, theirs gets nothing')
  MPVehicleGE = nil
end

-- a destination without a name; the car on a road that only goes the other way
do
  local w = world()
  w.car(1)
  w.gps.setDestination(0, 0.05, '')
  w.gps.startAutodrive()
  T.check(w.said('driving to destination'), 'a point on the map without a name: "destination"')
  w = world()
  local c = w.car(1)
  local nodes = map.getMap().nodes
  for from, n in pairs(nodes) do for to, e in pairs(n.links) do e.oneWay, e.inNode = true, from end end
  c.veh.getDirectionVector = function() return { x = -1, y = 0, z = 0 } end
  w.speed, w.moving = 0, false
  w.gps.setDestination(0, 0.05, 'Town hall')
  w.gps.startAutodrive(); w.run(8)
  T.check(w.gps.autodrive() and c.env.ai.mode ~= 'manual' and w.said('against the traffic'), 'facing against a one-way road: held, and told why')
end

-- off: nothing done per frame in the car, nothing sent
do
  local w, c = driving()
  w.gps.setAutodrive(false); w.run(1)
  local sent, reads = #c.sent, 0
  c.env.input.lastInputs = setmetatable({}, { __index = function() reads = reads + 1 end })
  w.run(5)
  T.check(#c.sent == sent and reads == 0, 'off: the car reads no input and gets no command')
end

T.done('test_autodrive_own')
