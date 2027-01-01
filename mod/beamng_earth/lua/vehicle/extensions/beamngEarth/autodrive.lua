-- Route handoffs through the stock AI API. Keep this state in the vehicle VM: GE's graph acknowledgement can
-- arrive after another rebuild, whereas mapmgr.mapData identifies the graph the AI actually has.
local M = {}
local lastPath, lastMap, lastVersion, lastSpeed, lastAggression
local lastBypass=false
local lastMode          -- the speed mode the AI drives with (approach)

-- The game's AI app (Vehicle AI: Risk, Route Speed and its Mode, In Lane, Awareness) is the player's, also while Autodrive
-- drives: every new path (a rebuilt graph, a hold, a stall: every few hundred metres) set our own values, and what the
-- player had picked was gone (the user, 2026-12-23: "the risk, speed, and mode keep getting reset"). What the player sets
-- is kept in ai.bngePanel (data only: it stays with the AI's own state) and used for every path; ours are the defaults.
-- The app calls these functions of `ai`; stock ai.lua itself uses its local ones, and our own writes go through M.put.
local PANEL = { setAggression = 'aggression', setSpeed = 'speed', setSpeedMode = 'mode', driveInLane = 'lane',
  setAvoidCars = 'avoid' }
local stock = {}
local MODES = { set = true, limit = true, legal = true, off = true }
local want              -- (below)
local function panel()
  if type(ai.bngePanel) ~= 'table' then ai.bngePanel = {} end
  return ai.bngePanel
end
-- An own write to the AI, not a choice of the player.
function M.put(name, ...)
  local f = stock[name] or ai[name]
  if f then return f(...) end
end
-- The speed and its mode the AI is to drive with. A speed without a mode picked: up to that speed, slower where the road
-- asks for it ("limit"). fallback: the tools' own speed (gps.lua speedOverride), a ceiling too: "set" is held through any
-- bend (stock ai.lua), a test drive took the end of a motorway ramp at 63 mph (13th View Street, Norfolk, 2026-12-27).
function M.speedPolicy(fallback)
  local p = ai and panel() or {}
  local speed, mode = p.speed, p.mode
  if not mode then
    if speed and speed > 0 then mode = 'limit'
    elseif fallback then speed, mode = fallback, 'limit'
    else speed, mode = nil, 'legal' end
  end
  return speed, mode
end
local function hookPanel()
  if not ai or stock.hooked then return end
  stock.hooked = true
  if type(ai.bngePanel) ~= 'table' then        -- what was set before Autodrive first ran (the rest is the game's default)
    local p = panel()
    local risk, speed = tonumber(ai.extAggression), tonumber(ai.routeSpeed)
    if risk and math.abs(risk - 0.3) > 1e-6 then p.aggression = risk end
    if speed and speed > 0 then p.speed = speed end
    if MODES[ai.speedMode] then p.mode = ai.speedMode end
    if ai.driveInLaneFlag == 'on' then p.lane = 'on' end
    if ai.extAvoidCars == 'on' or ai.extAvoidCars == 'off' then p.avoid = ai.extAvoidCars end
  end
  for name, key in pairs(PANEL) do
    local f = ai[name]
    if f then
      stock[name] = f
      ai[name] = function(v, ...)
        local p = panel()
        if key == 'aggression' or key == 'speed' then p[key] = tonumber(v)
        elseif key == 'mode' then p.mode = MODES[v] and v or nil
        else p[key] = v end
        local r = f(v, ...)
        if key == 'speed' or key == 'mode' then
          local _, mode = M.speedPolicy(lastSpeed)
          if want == 'manual' then
            lastMode = mode
            if key == 'speed' and not p.mode then M.put('setSpeedMode', mode) end   -- (a speed typed, no mode: used at once)
          end
        end
        return r
      end
    end
  end
end

-- Who drives (updateGFX, every SAMPLE_S and only while the AI drives for us or holds the car): the player taking over, or
-- another AI mode picked in the game's AI app, ends Autodrive at once, here, and GE is told (gps.lua onAiEnded).
M.SAMPLE_S = 0.1
M.PEDAL = 0.15          -- a pedal pressed past this (from under it: one held since before the start does not count)
M.STEER = 0.3           -- the steering moved this much within a sample: a key or a stick. Not a slower move: the AI's own
                        -- steering turns a force feedback wheel, which reports that as input
M.ASK_S = 0.5           -- the AI without a target this long after "manual" was picked: it has none (askTarget)
want = nil              -- the AI mode we set: 'manual' (driving), 'stop' (held), nil (not ours)
local since, asking = 0, nil
local seen = {}         -- the player's inputs at the last sample

-- What the player's own devices last sent (stock input.lua keeps it by source; the AI's is under 'ai').
local function playerInput(name)
  local l = input and input.lastInputs and input.lastInputs['local']
  return l and tonumber(l[name])
end
local INPUTS = { 'throttle', 'brake', 'steering' }
-- The inputs now; was: the sample before (nil: none). One the game has no record of stays as it was: a vehicle reset (R, or
-- Autodrive's own recovery) empties the record, and a wheel or a held pedal then reports the same value again.
local function look(was)
  local now = {}
  for _, k in ipairs(INPUTS) do now[k] = playerInput(k) or was and was[k] or 0 end
  return now
end

-- The parking brake is told apart where it is pulled, not by its value: the car's own controllers pull it under the
-- player's name (on every spawn and reset, with the ignition off, on low air pressure, a loader's pump off, after a
-- crash), and P (parkingbrake_toggle), or Space at a standstill, leaves no record in lastInputs at all. The player's:
--   mainController.smartParkingBrake(value, filter), the parkingbrake action's command (the controllers that call it
--     from outside give a third argument; the main controller's own calls go to its local function, not through here);
--   input.toggleEvent, which only the actions reach;
--   input.event('parkingbrake'), the other action's command, but not with FILTER_DIRECT (the main controller's own
--     calls) and not while the post-crash brake acts.
local hand              -- what the player's parking brake last sent (nil: nothing yet)
local pulled            -- the player pulled it since Autodrive took the car
local toggledTo         -- ... with a toggle: what it is now (it has no release)
local sending = false   -- (giveBack's own events)
local hooked = setmetatable({}, { __mode = 'k' })
local function onHand(v)
  v = tonumber(v) or 0
  -- (nothing heard before: a full press is one, a part way is an analog lever held since before the start)
  if want and v > M.PEDAL and (hand and hand <= M.PEDAL or not hand and v >= 1) then pulled = true end
  hand = v
end
local function hookHand()
  local c = controller and controller.mainController
  if c and c.smartParkingBrake and not hooked[c] then
    hooked[c] = true
    local stock = c.smartParkingBrake
    c.smartParkingBrake = function(v, filter, axis, ...)
      if axis == nil then onHand(v) end
      return stock(v, filter, axis, ...)
    end
  end
  if not input or hooked[input] or not input.event then return end
  hooked[input] = true
  local event, toggle = input.event, input.toggleEvent
  input.event = function(k, v, filter, angle, lock, clock, source, ...)
    if k == 'parkingbrake' and (source == nil or source == 'local') and not sending and filter ~= (FILTER_DIRECT or 2)
        and not (electrics and electrics.values and electrics.values.postCrashBrakeTriggered) then
      onHand(v)
    end
    return event(k, v, filter, angle, lock, clock, source, ...)
  end
  if toggle then
    input.toggleEvent = function(k, ...)
      toggle(k, ...)
      local s = k == 'parkingbrake' and want and input.state and input.state[k]
      if s then pulled, toggledTo = true, s.val end
    end
  end
end

-- Pure: the input the player took over with between two samples, or nil.
function M.takeover(was, now)
  for i = 1, 2 do
    local k = INPUTS[i]
    if now[k] > M.PEDAL and was[k] <= M.PEDAL then return k end
  end
  if math.abs(now.steering) >= M.STEER and math.abs(now.steering - was.steering) >= M.STEER then return 'steering' end
end

-- Rolling at idle (bug 326, I-95, 2026-12-28): the AI wants 40 m/s and the car rolls at 3.5 m/s for minutes with the
-- throttle at 0.02. ai.lua learns a line "acceleration = weight * throttle + bias" from the car (throttleAccModel) and
-- asks it for its throttle; with one point only to learn from (a steady throttle) the line's slope is never corrected.
-- Its own limits for grip and steering were not the cause (switched off in drive b4D: nothing changed). So a car of ours
-- that rolls like that for CREEP_S gets that line back as it was at the start, and again every CREEP_S while it lasts.
-- (A stop for traffic, a light or a bend brakes; this does not.)
M.CREEP_S = 3
M.CREEP_MS = { 0.5, 6 }
M.CREEP_THROTTLE = 0.15
-- Pure: s = { t } (s of rolling); v m/s, the AI's throttle and brake. Returns the state and whether to reset now.
function M.creep(s, v, throttle, brake, dt)
  s = s or { t = 0 }
  if v > M.CREEP_MS[1] and v < M.CREEP_MS[2] and throttle < M.CREEP_THROTTLE and brake <= 0.05 then s.t = s.t + dt else s.t = 0 end
  if s.t >= M.CREEP_S then return { t = 0 }, true end
  return s, false
end
-- The AI's throttle line, a local of ai.lua: found from its update function through the functions it calls (reading
-- upvalues is allowed in the vehicle's sandbox), or nil.
function M.findModel(f)
  local seen = {}
  local function walk(fn, depth)
    if seen[fn] or depth > 6 then return nil end
    seen[fn] = true
    for i = 1, 250 do
      local k, v = debug.getupvalue(fn, i)
      if not k then return nil end
      if k == 'throttleAccModel' and type(v) == 'table' and v.reset and v.weight then return v end
      if type(v) == 'function' then
        local got = walk(v, depth + 1)
        if got then return got end
      end
    end
  end
  local ok, m = pcall(walk, f, 0)
  return ok and m or nil
end
local creepState = nil
local function creepStep(dt)
  if not (obj.getVelocity and want == 'manual' and ai.mode == 'manual') then creepState = nil; return end
  local l = input and input.lastInputs and input.lastInputs.ai or {}
  local v = obj:getVelocity()
  local now
  creepState, now = M.creep(creepState, math.sqrt(v.x * v.x + v.y * v.y), tonumber(l.throttle) or 0, tonumber(l.brake) or 0, dt)
  if not now then return end
  local m = ai.updateGFX and M.findModel(ai.updateGFX)
  local said = m and string.format('throttle line %.3g x %+.3g', m.weight, m.bias) or 'its throttle line not found'
  if m then m:reset() end
  obj:queueGameEngineLua(string.format("log('I', 'beamngEarth', %q)",
    string.format('autodrive: rolling at idle (throttle %.3f), %s%s', tonumber(l.throttle) or 0, said, m and ', learned anew' or '')))
end

-- A held car stands still (bug 361, Chicago: a waiting car crept off an elevated road at 1-4 mph and fell). The stock
-- stop mode brakes only while its update runs: setMode('stop') does not start it, so a hold on a car whose AI was off (not
-- started yet, or its last stop done) braked nothing; and done, it leaves the car on the parking brake and looks no more.
-- So a held car the stock AI is not braking is braked here: the parking brake at rest, the pedal too while it rolls.
M.KEEP_ROLL = { 0.15, 0.05 }  -- m/s: rolling from here on, until slower than this
M.KEEP_MS = 3                 -- m/s: faster, only once held KEEP_AFTER_S (a start whose roads come at once is not braked)
M.KEEP_AFTER_S = 3
M.KEEP_PARK_MS = 1            -- m/s: the parking brake only under this (faster, it would lock the wheels)
M.KEEP_PEDAL = 0.5            -- (the stock stop's)
-- And one the stock stop IS driving but not stopping: with a path still set it only asks for a little less than the
-- present speed, steering on along that path, and at rest is under 0.08 m/s: at idle the car went on at 1.9 m/s with the
-- wheel turned, half a circle off its road, and found no way on from there (bug 378, Atlanta 2026-12-28). Slower than
-- KEEP_MS for KEEP_CRAWL_S it is taken over (a real stop from there takes less).
M.KEEP_CRAWL_S = 1
-- Pure: s = { t (s held), rolling }; v the speed, along the speed forwards (< 0: backwards), arcade: the gearbox mode.
-- Returns throttle, brake, parking brake, or nil (left alone).
function M.keepStill(s, v, along, arcade, dt)
  s.t = s.t + dt
  if v >= M.KEEP_MS and s.t < M.KEEP_AFTER_S then return nil end
  if v > M.KEEP_ROLL[1] then s.rolling = true elseif v < M.KEEP_ROLL[2] then s.rolling = false end
  local park = v < M.KEEP_PARK_MS and 1 or 0
  if not s.rolling then return 0, 0, 1 end
  -- (arcade: the brake pedal drives backwards once the car stands or rolls back; there the throttle brakes)
  if arcade and along < 0 then return M.KEEP_PEDAL, 0, park end
  return 0, M.KEEP_PEDAL, park
end
-- And one the stock stop has no path for (the game drops the AI's route when its road graph is replaced) brakes with the
-- wheel straight: at 15.6 m/s on a ramp's bend it left its lane for the fork's divider (Chicago 41.8716,-87.6446,
-- 2027-01-01). Such a car is taken over at once: braked the same, steered along the path it had last.
M.HOLD_LOOK = { 6, 0.7 }      -- m ahead on the path it steers for: at least, and s of its speed
M.HOLD_OFF_M = 6              -- m beside that path: farther off it is not its path any more
M.HOLD_STEER_MAX = 0.8
-- Pure: the steering (> 0: right, the stock AI's law: the angle to a place ahead) of a car at p heading dir at v m/s along
-- path ({ { x, y, z } ... }), or nil: no path there, or one the other way.
function M.holdSteer(p, dir, path, v)
  local best, at, along
  for i = 1, path and #path - 1 or 0 do
    local a, b = path[i], path[i + 1]
    local dx, dy = b.x - a.x, b.y - a.y
    local l2 = dx * dx + dy * dy
    if l2 > 1e-8 then
      local t = math.max(0, math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / l2))
      local d2 = (p.x - a.x - t * dx) ^ 2 + (p.y - a.y - t * dy) ^ 2
      if d2 <= M.HOLD_OFF_M ^ 2 and math.abs(p.z - a.z - t * (b.z - a.z)) <= 4 and dx * dir.x + dy * dir.y > 0
          and (not best or d2 < best) then best, at, along = d2, i, t end
    end
  end
  if not best then return nil end
  local left, x, y = math.max(M.HOLD_LOOK[1], M.HOLD_LOOK[2] * v), nil, nil
  for i = at, #path - 1 do
    local a, b = path[i], path[i + 1]
    local dx, dy = b.x - a.x, b.y - a.y
    local l = math.sqrt(dx * dx + dy * dy)
    local from = i == at and along * l or 0
    if l > 1e-4 and (l - from >= left or i == #path - 1) then       -- (past the path's end: straight on)
      x, y = a.x + dx / l * (from + left), a.y + dy / l * (from + left)
      break
    end
    left = left - (l - from)
  end
  if not x then return nil end
  local tx, ty = x - p.x, y - p.y
  local n = math.sqrt((tx * tx + ty * ty) * (dir.x * dir.x + dir.y * dir.y))
  if n < 1e-6 or tx * dir.x + ty * dir.y <= 0 then return nil end
  local s = math.asin(math.max(-1, math.min(1, (tx * dir.y - ty * dir.x) / n)))
  return math.max(-M.HOLD_STEER_MAX, math.min(M.HOLD_STEER_MAX, s))
end
local lastPos                 -- the places of lastPath's nodes
local keep = nil              -- keepStill's state while held
local stopDead = false        -- the stock stop mode was set with its update not running
local crawl = 0               -- s the stock stop has had it slow and not standing
local function keepStep(dt)
  if want ~= 'stop' then keep, crawl = nil, 0; return end
  if ai.mode == 'manual' or not (obj.getVelocity and obj.getDirectionVector) then return end
  local vel, dir = obj:getVelocity(), obj:getDirectionVector()
  local v = math.sqrt(vel.x * vel.x + vel.y * vel.y + vel.z * vel.z)
  local function steer()
    if v < M.KEEP_MS or not (lastPos and obj.getPosition) then return nil end
    return M.holdSteer(obj:getPosition(), dir, lastPos, v)
  end
  if ai.mode == 'stop' and not stopDead then
    local lost = false
    if v >= M.KEEP_MS and ai.updateGFX and steer() then
      local route, ego = M.aiState(ai.updateGFX)
      lost = ego ~= nil and route == nil
    end
    crawl = v < M.KEEP_MS and crawl + dt or 0
    if crawl < M.KEEP_CRAWL_S and not lost then return end
    ai.setMode('disabled')      -- (its path goes too: it steers no more; the next one starts it as after any stop)
    keep = lost and { t = M.KEEP_AFTER_S, steers = true } or nil
    if lost then
      obj:queueGameEngineLua(string.format("log('I', 'beamngEarth', %q)", string.format(
        'autodrive: held at %.1f m/s with the AI\'s route gone, braked along the last path', v)))
    end
  end
  crawl = 0
  keep = keep or { t = 0 }
  local e = electrics and electrics.values or {}
  local was = keep.rolling
  local t, b, p = M.keepStill(keep, v, vel.x * dir.x + vel.y * dir.y + vel.z * dir.z, e.gearboxMode ~= 'realistic', dt)
  if not t then return end
  if keep.steers then
    local s = steer()
    if not s then keep.steers = nil end
    input.event('steering', s or 0, 'FILTER_AI', nil, nil, nil, 'ai')
  end
  if keep.rolling and not was and not keep.said then
    keep.said = true
    obj:queueGameEngineLua(string.format("log('I', 'beamngEarth', %q)", string.format('autodrive: the held car rolls at '
      .. '%.2f m/s, braked (AI %s, %s, gear %s, parking brake %s)', v, tostring(ai.mode), tostring(e.gearboxMode),
      tostring(e.gear), tostring(e.parkingbrake))))
  end
  if keep.sent == t * 100 + b * 10 + p and p == (input.state and input.state.parkingbrake and input.state.parkingbrake.val or p) then return end
  keep.sent = t * 100 + b * 10 + p
  for k, x in pairs({ throttle = t, brake = b, parkingbrake = p }) do input.event(k, x, 'FILTER_AI', nil, nil, nil, 'ai') end
end

local function mine(mode)
  if want == nil then
    hookHand()
    seen = look(); since = 0
    pulled, toggledTo = nil, nil
  end
  want = mode
end

local function resetPath()
  lastPath, lastMap, lastVersion, lastSpeed, lastAggression = nil, nil, nil, nil, nil
  if beamngEarth_staticObstacles then beamngEarth_staticObstacles.reset() end
  lastBypass=false
end
function M.reset()
  resetPath()
  if beamngEarth_oncomingPass then beamngEarth_oncomingPass.reset() end
  if beamngEarth_maneuverClearance then beamngEarth_maneuverClearance.onReset() end
end
-- (the car was reset: its path is asked for again at once, not after the 6 s of a stall, bug 364)
M.RESET_ASK_S = 3             -- s at least between two such requests
local resetAskAt = -math.huge
function M.onReset()
  M.reset()
  if want ~= 'manual' or not obj or os.clock() - resetAskAt < M.RESET_ASK_S then return end
  resetAskAt = os.clock()
  obj:queueGameEngineLua(string.format("require('beamngEarth/gps').onCarReset(%d)", obj:getId()))
end
M.onExtensionUnloaded = M.reset

-- The controls the player's again. The AI's last command zeroed them, and a key held down sends nothing new: what the
-- player holds is sent again (the parking brake only when they took over with it: as held now, or as P left it).
local function giveBack(how)
  M.reset()
  want = nil
  ai.setMode('disabled')
  if not (input and input.event) then return end
  for _, k in ipairs(INPUTS) do
    local v = playerInput(k) or 0
    if v ~= 0 then input.event(k, v, math.abs(v) == 1 and (FILTER_KBD or 0) or (FILTER_PAD or 1)) end
  end
  if how == 'parkingbrake' then
    local v = toggledTo or hand or 0
    sending = true
    pcall(input.event, 'parkingbrake', v, v == 1 and (FILTER_KBD or 0) or (FILTER_PAD or 1))
    sending = false
  end
end

local function ended(why)
  obj:queueGameEngineLua(string.format("require('beamngEarth/gps').onAiEnded(%d,%q)", obj:getId(), why))
end

-- GE's answer to onAiEnded: a path it had sent before it knew started the AI again.
function M.released() if want then giveBack() end end

-- "Manual" was picked for this car (gps.lua onAiModeChange): has the AI a target? It writes the controls when it has.
function M.askTarget()
  hookPanel()
  if want or ai.mode ~= 'manual' then return end
  if input and input.lastInputs then input.lastInputs.ai = nil end
  asking = M.ASK_S
end

-- AI Chase / Follow the player picked in the game's AI app. Stock ai.lua chasePlan drives a straight line cross-country
-- ("offroad") to a target that is off its nearest road - which a player 2-4 km away always is - so it never follows the
-- roads to a distant player (bug 65). We watch the AI's target here (in the vehicle VM, where ai/mapmgr live) and report
-- the road facts to GE each check; GE routes our car along the roads toward the target and hands back to stock Chase for
-- the close pursuit once both cars are on the graph.
M.CHASE_S = 0.3               -- recompute/report the chase facts this often (s)
local chasing = nil           -- { mode } while a Chase/Follow is ours to handle
local chaseSince = 0

-- Begin handling a Chase/Follow (gps.lua onAiModeChange); GE drives through onChaseRoad reports.
function M.chaseBegin(mode)
  hookPanel()
  chasing = (mode == 'chase' or mode == 'follow') and { mode = mode } or nil
  chaseSince = 0
end

local function numOrNil(x) return x and string.format('%.3f', x) or 'nil' end

-- The road facts stock chasePlan would see: our car's and the target's distance from their nearest road (nil = none
-- found), that road's larger end-radius, and the two car widths. nil with no valid target or no map yet.
local function chaseFacts()
  if not (ai and mapmgr and obj) then return nil end
  local tid = ai.targetObjectID
  if not tid or tid == -1 or tid == obj:getId() then return nil end
  local objs = mapmgr.objects
  local tgt = objs and objs[tid]
  local md = mapmgr.mapData
  if not (tgt and tgt.pos and md and md.radius and mapmgr.findBestRoad) then return nil end
  local ewp1, ewp2, ed = mapmgr.findBestRoad(obj:getPosition(), obj:getDirectionVector())
  local twp1, twp2, td = mapmgr.findBestRoad(tgt.pos, tgt.vel or tgt.dirVec)
  local function rad(a, b) return math.max(md.radius[a] or 0, md.radius[b] or 0) end
  local ew = (obj.getInitialWidth and obj:getInitialWidth()) or 2
  local tw = (obj.getObjectInitialWidth and obj:getObjectInitialWidth(tid)) or ew
  return { tid = tid,
    d1 = ewp1 and ed or nil, r1 = ewp1 and rad(ewp1, ewp2) or nil, w1 = ew,
    d2 = twp1 and td or nil, r2 = twp1 and rad(twp1, twp2) or nil, w2 = tw }
end

-- Each check while a chase is ours: keep the stored mode current (Chase<->Follow), end if the player left it (any other
-- mode, or a takeover that set 'disabled'), else report the facts to GE. While we route, the AI is in 'manual' (ours).
function M._chaseStep(dt)
  if not chasing then return end
  chaseSince = chaseSince + (dt or 0)
  if chaseSince < M.CHASE_S then return end
  chaseSince = 0
  local m = ai and ai.mode
  if m == 'chase' or m == 'follow' then chasing.mode = m
  elseif m ~= 'manual' then
    local id = obj:getId()
    chasing = nil
    obj:queueGameEngineLua(string.format("require('beamngEarth/gps').onChaseEnded(%d)", id))
    return
  end
  local f = chaseFacts()
  if not f then return end     -- (no target / no map yet: keep the last report; GE times it out after CHASE_STALE_S)
  obj:queueGameEngineLua(string.format(
    "require('beamngEarth/gps').onChaseRoad(%d,%q,%d,%s,%s,%s,%s,%s,%s)",
    obj:getId(), chasing.mode, f.tid, numOrNil(f.d1), numOrNil(f.r1), numOrNil(f.w1),
    numOrNil(f.d2), numOrNil(f.r2), numOrNil(f.w2)))
end

function M.updateGFX(dt)
  if chasing then M._chaseStep(dt) end
  if not want and not asking then return end
  if asking then
    asking = asking - dt
    if want or ai.mode ~= 'manual' or ai.manualTargetName or (input and input.lastInputs and input.lastInputs.ai) then
      asking = nil
    elseif asking <= 0 then
      asking = nil
      obj:queueGameEngineLua(string.format("require('beamngEarth/gps').onAiNeedsTarget(%d)", obj:getId()))
    end
    if not want then return end
  end
  keepStep(dt)
  since = since + dt
  if since < M.SAMPLE_S and not pulled then return end
  creepStep(since)
  since = 0
  local now = look(seen)
  local how = pulled and 'parkingbrake' or M.takeover(seen, now)
  seen, pulled = now, nil
  if how then
    giveBack(how)
    ended('player')
  elseif want == 'manual' and ai.mode ~= 'manual'
      or want == 'stop' and ai.mode ~= 'stop' and ai.mode ~= 'disabled' and ai.mode ~= 'manual' then
    M.reset()             -- (their mode stays)
    want = nil
    ended('mode')
  elseif want == 'stop' and ai.mode == 'manual' then
    stopDead = false
    ai.setMode('stop')    -- ("Manual" picked while held: still held, the path comes when there is a road)
  end
end

-- A remaining suffix of the old path followed by new nodes. setPath appends ONLY when its first node is the
-- old path's last node. Identical remaining paths need no command; forks, loops and shorter endpoints restart.
function M.extension(old, new)
  if not old or #old == 0 or #new == 0 then return nil end
  local start, seen = nil, {}
  for i, id in ipairs(old) do
    if seen[id] then return nil end
    seen[id] = true
    if id == new[1] then start = i end
  end
  if not start then return nil end
  local oldNodes = seen
  seen = {}
  for _, id in ipairs(new) do
    if seen[id] then return nil end
    seen[id] = true
  end
  local overlap = #old - start + 1
  if #new < overlap then return nil end
  for i = 1, overlap do if new[i] ~= old[start + i - 1] then return nil end end
  for i = overlap + 1, #new do if oldNodes[new[i]] then return nil end end
  local suffix = {}
  for i = overlap, #new do suffix[#suffix + 1] = new[i] end
  return suffix
end

local function valid(ids, md)
  -- One forward waypoint is sufficient: the stock waypoint API builds the approach from the car's position.
  if not md or not md.graph or #ids == 0 then return false end
  for i, id in ipairs(ids) do
    if not md.graph[id] then return false end
    if i > 1 then
      local from = ids[i - 1]
      local e = md.graph[from][id]
      if not e or (e.oneWay and e.inNode ~= nil and e.inNode ~= from) then return false end
    end
  end
  return true
end

function M.stop(mode)
  M.reset()
  want = nil
  ai.setMode(mode or 'stop')
end

-- A streamed-route hold can resume the same manoeuvre. User cancellation,
-- physical recovery and arrival still discard it through reset/stop/arrive.
function M.hold()
  resetPath()
  if beamngEarth_oncomingPass then beamngEarth_oncomingPass.suspend() end
  if beamngEarth_maneuverClearance then beamngEarth_maneuverClearance.suspend() end
  stopDead = ai.mode == 'disabled' or ai.mode == 'stop' and stopDead
  ai.setMode('stop')
  mine('stop')
end

-- GE plans from the vehicle reference point; the stock AI drives from obj:getFrontPosition(). A queued restart
-- can therefore target a node already behind the AI. Drop only the passed prefix on its outgoing road: one the car points
-- along, or, in the middle of a turn, any less than a quarter turn off once the node lies behind the car (at
-- 41.87443,-87.64238 the graph was reloaded in a right turn: the car, 70 degrees off its new road, steered for the
-- junction 5 m behind it, went round it at idle and into a kerb, 2027-01-01).
M.TURN_COS = 0.1
function M.forwardStart(ids, md, p, heading)
  if not md.positions then return ids end
  local first = 1
  while first < #ids do
    local a, b = md.positions[ids[first]], md.positions[ids[first + 1]]
    if not a or not b then break end
    local dx, dy = b.x - a.x, b.y - a.y
    local lengthSq = dx * dx + dy * dy
    if lengthSq < 1e-8 then break end
    local along = (dx * heading.x + dy * heading.y) / math.sqrt(lengthSq)
    local behind = (a.x - p.x) * heading.x + (a.y - p.y) * heading.y < 0
    if along <= 0.5 and not (behind and along > M.TURN_COS) then break end
    local t = ((p.x - a.x) * dx + (p.y - a.y) * dy) / lengthSq
    if t < 0 then break end
    local edge = md.graph[ids[first]][ids[first + 1]]
    local ra, rb = edge.inRadius, edge.outRadius
    if edge.inNode == ids[first + 1] then ra, rb = rb, ra end
    ra, rb = ra or (md.radius and md.radius[ids[first]]) or 8, rb or (md.radius and md.radius[ids[first + 1]]) or 8
    local reach = ra + math.min(1, t) * (rb - ra)
    local ex, ey = p.x - a.x - t * dx, p.y - a.y - t * dy
    if ex * ex + ey * ey > reach * reach or math.abs(p.z - a.z - t * (b.z - a.z)) > 2 then break end
    first = first + 1
  end
  if first == 1 then return ids end
  local out = {}
  for i = first, #ids do out[#out + 1] = ids[i] end
  return out
end

-- Use the stock speed planner to brake before the real destination. A user speed setting is a ceiling
-- here: 'set' otherwise overrides the planner's stopping profile, even at the end of the road.
function M.approach(distance)
  if ai.mode ~= 'manual' then return end
  if lastMode == 'set' then M.put('setSpeedMode', 'limit') end
  ai.setStopPoint(nil, math.max(0, distance - 5))
end

function M.arrive()
  M.reset()
  want = nil
  -- Discard the finished target so stop mode cannot turn back toward it after an overshoot. Entering
  -- manual also enables the stock update callback if an earlier local-path stop already disabled it.
  ai.setMode('manual')
  ai.setMode('stop') -- service brakes first; the stock controller applies the parking brake at rest
end

-- A path given to a DRIVING car (bug 366: I-81, 103 mph). ai.driveUsingPath sets the mode anew: the AI's speed control,
-- its parameters and its route start from nothing. The stock AI drops its route when the road graph is replaced
-- (updateGFX), so then a path is needed, but not that: ai.setPath with the route built as its own waypoint start builds
-- it (newManualPath: getPointNodePath, ego.currentSegment for the lane), in the mode it is in.
M.LIVE_MIN_MS = 1             -- m/s: slower, a full start
M.FORCE_KEEP_MS = 10          -- m/s: a forced path (a stall, a crawl) starts afresh under this
M.CONT_M = 8                  -- m from the old path's line the new one's first nodes may lie: it goes on along it
-- ai.lua's own route and ego, read from its update function (as findModel): route (nil: none), ego (nil: not found).
function M.aiState(f)
  local seen = {}
  local function walk(fn, depth)
    if seen[fn] or depth > 6 then return nil end
    seen[fn] = true
    local route, ego, has, subs = nil, nil, false, {}
    for i = 1, 250 do
      local k, v = debug.getupvalue(fn, i)
      if not k then break end
      if k == 'currentRoute' then route, has = v, true
      elseif k == 'ego' and type(v) == 'table' and type(v.currentSegment) == 'table' then ego = v
      elseif type(v) == 'function' then subs[#subs + 1] = v end
    end
    if has and ego then return route, ego end
    for _, s in ipairs(subs) do
      local r, e = walk(s, depth + 1)
      if e then return r, e end
    end
  end
  local ok, route, ego = pcall(walk, f, 0)
  if ok then return route, ego end
end

-- Pure: does the path with the node places new go on along the one with the places old (its first two nodes on that
-- line, in its direction)? By place: a rebuilt graph may name the same nodes anew.
function M.continues(old, new)
  if not old or not old[2] or not new[1] then return false end
  local function on(p, from)
    for i = from, #old - 1 do
      local a, b = old[i], old[i + 1]
      local dx, dy, dz = b.x - a.x, b.y - a.y, b.z - a.z
      local l2 = dx * dx + dy * dy
      local t = l2 > 1e-8 and math.max(0, math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / l2)) or 0
      if (p.x - a.x - t * dx) ^ 2 + (p.y - a.y - t * dy) ^ 2 <= M.CONT_M ^ 2 and math.abs(p.z - a.z - t * dz) <= 4 then
        return i, t
      end
    end
  end
  local i, t = on(new[1], 1)
  if not i then return false end
  if not new[2] or i == #old - 1 and t >= 0.99 then return true end      -- (it begins at the old one's end)
  local j, u = on(new[2], i)
  if j then return j > i or u >= t end
  -- (past the old one's end: the end must lie on the way)
  local e, n1, n2 = old[#old], new[1], new[2]
  local dx, dy = n2.x - n1.x, n2.y - n1.y
  local l2 = dx * dx + dy * dy
  local s = l2 > 1e-8 and ((e.x - n1.x) * dx + (e.y - n1.y) * dy) / l2 or 0
  return s >= 0 and s <= 1 and (n1.x + s * dx - e.x) ^ 2 + (n1.y + s * dy - e.y) ^ 2 <= M.CONT_M ^ 2
end

local function places(ids, md)
  local out = {}
  for i, id in ipairs(ids) do
    local p = md.positions and md.positions[id]
    if not p then return nil end
    out[i] = { x = p.x, y = p.y, z = p.z or 0 }
  end
  return out
end

-- The whole path for a car whose AI has no route (any more), built as the stock waypoint start does; every node and
-- step of it in the graph of now, or nil. Returns it and the segment the car is on.
local function rebuilt(ids, md)
  if not md.getPointNodePath or not vec3 then return nil end
  local f = obj:getFrontPosition()
  local ok, p = pcall(md.getPointNodePath, md, vec3(f.x, f.y, f.z), ids[1], nil, nil, nil, nil, 1)
  if not ok or type(p) ~= 'table' or not p[1] then return nil end
  local a, b = p[1], p[2]
  local out, first = {}, 1
  if b then
    local pa, pb = md.positions[a], md.positions[b]
    if not pa or not pb then return nil end
    local dx, dy, dz = pb.x - pa.x, pb.y - pa.y, (pb.z or 0) - (pa.z or 0)
    local t = ((f.x - pa.x) * dx + (f.y - pa.y) * dy + (f.z - (pa.z or 0)) * dz) / math.max(1e-8, dx * dx + dy * dy + dz * dz)
    if t > 0 and t < 1 then first = 2 end
  end
  for i = first, #p do out[#out + 1] = p[i] end
  if out[#out] ~= ids[1] then return nil end
  for i = 2, #ids do out[#out + 1] = ids[i] end
  if not valid(out, md) then return nil end
  return out, a, b
end

-- Why the path needs a full start (text), or nil and what to do: 'extend' / 'keep' with the suffix, 'path' with the path
-- and its segment.
local function inPlace(ids, md, version, force, speed, aggression, bypass, v)
  if not lastPath then return 'the first path, or the car was reset' end
  if ai.mode ~= 'manual' then return 'the AI in mode ' .. tostring(ai.mode) end
  if v < M.LIVE_MIN_MS then return 'standing' end
  if force and v < M.FORCE_KEEP_MS then return 'forced' end
  if bypass or bypass ~= lastBypass then return 'passing' end
  if speed ~= lastSpeed or aggression ~= lastAggression then return 'another speed' end
  local route, ego = M.aiState(ai.updateGFX)
  if not ego then return 'the AI not readable' end
  if route and md == lastMap then
    local suffix = M.extension(lastPath, ids)
    if not suffix then return 'another way' end
    return nil, #suffix > 1 and 'extend' or 'keep', suffix
  end
  local new = places(ids, md)
  if not new or not M.continues(lastPos, new) then return 'another way' end
  local path, a, b = rebuilt(ids, md)
  if not path then return 'no way from the car to it' end
  ego.currentSegment[1], ego.currentSegment[2] = a, b
  return nil, 'path', path
end

-- The same path given to a standing car again and again (bug 364): after SAME_MAX starts that moved nothing, none for
-- SAME_WAIT_S; what the AI does meanwhile is said.
M.SAME_MAX = 2
M.SAME_WAIT_S = 30
M.SAME_M = 1
local same = nil              -- { path, x, y, n, at }
local function stuckAgain(ids, v)
  local p, now, key = obj:getPosition(), os.clock(), table.concat(ids, ' ')
  if v >= M.LIVE_MIN_MS or not same or same.path ~= key or (p.x - same.x) ^ 2 + (p.y - same.y) ^ 2 > M.SAME_M ^ 2
      or now - same.at > M.SAME_WAIT_S then
    same = { path = key, x = p.x, y = p.y, n = 1, at = now }
    return false
  end
  local route = M.aiState(ai.updateGFX)
  if same.n < M.SAME_MAX or ai.mode ~= 'manual' or not route then same.n, same.at = same.n + 1, now; return false end
  if not same.said then
    same.said = true
    local l, e = input and input.lastInputs and input.lastInputs.ai or {}, electrics and electrics.values or {}
    obj:queueGameEngineLua(string.format("log('W', 'beamngEarth', %q)", string.format('autodrive: the car stands after %d '
      .. 'starts on the same path, not started again for %d s: AI target speed %s, throttle %s, brake %s, parking brake %s '
      .. '(the car\'s %s), gear %s, ignition %s, rpm %s', same.n, M.SAME_WAIT_S, tostring(route.plan and route.plan.targetSpeed),
      tostring(l.throttle), tostring(l.brake), tostring(l.parkingbrake), tostring(e.parkingbrake), tostring(e.gear),
      tostring(e.ignitionLevel), tostring(e.rpm))))
  end
  return true
end

function M.drive(ids, version, force, speed, aggression)
  hookPanel()
  local md = mapmgr.mapData
  if not valid(ids, md) then
    M.hold()
    mapmgr.requestMap()
    return 'waiting'
  end
  if obj and obj.getFrontPosition and obj.getPosition and obj.getDirectionVector then
    local front, ref = obj:getFrontPosition(), obj:getPosition()
    ids = M.forwardStart(ids, md, { x = front.x, y = front.y, z = ref.z }, obj:getDirectionVector())
  end
  local bypass=beamngEarth_oncomingPass and beamngEarth_oncomingPass.offLane() or false
  local suffix = not force and bypass==lastBypass and ai.mode == 'manual' and md == lastMap and version == lastVersion
    and speed == lastSpeed and aggression == lastAggression and M.extension(lastPath, ids)
  local action
  local v, why = 0, nil
  if not suffix and obj and obj.getVelocity and obj.getPosition and obj.getFrontPosition then
    local vel = obj:getVelocity()
    v = math.sqrt(vel.x * vel.x + vel.y * vel.y)
    local how, with
    why, how, with = inPlace(ids, md, version, force, speed, aggression, bypass, v)
    if how == 'path' then ai.setPath(with); action = 'path' elseif how then suffix = with end
    if not action and not suffix and stuckAgain(ids, v) then return 'stuck' end
  end
  if action then
    -- (given in place)
  elseif suffix then
    if #suffix > 1 then ai.setPath(suffix); action = 'extend' else action = 'keep' end
  else
    -- In BeamNG 0.40, explicit path input leaves ego.currentSegment empty. The first plan then aims at the
    -- road centre instead of the occupied lane. Waypoint input runs getPointNodePath and seeds that segment;
    -- every adjacent node remains a waypoint so the local route still follows the GPS's chosen turns.
    local p = panel()
    local top, mode = M.speedPolicy(speed)
    lastMode = mode
    local args={ wpTargetList = ids, driveInLane = p.lane or 'on', avoidCars = p.avoid == 'off' and 'off' or 'on',
      aggression = p.aggression or aggression, routeSpeedMode = mode, routeSpeed = top }
    if bypass then
      args.path=ids;args.wpTargetList=nil;args.driveInLane='off'
      args.routeSpeed=math.min(3,top or 3);args.routeSpeedMode='limit'
    end
    if why then
      local e = electrics and electrics.values or {}
      obj:queueGameEngineLua(string.format("log('I', 'beamngEarth', %q)", string.format('autodrive: full start at %.1f m/s '
        .. '(%s; AI mode %s, gear %s, parking brake %s)', v, why, tostring(ai.mode), tostring(e.gear), tostring(e.parkingbrake))))
    end
    ai.driveUsingPath(args)
    action = 'start'
  end
  -- The engine may extend its own path table in place; retain an independent copy of the requested suffix.
  lastPath = {}
  for i, id in ipairs(ids) do lastPath[i] = id end
  lastPos = places(ids, md)
  lastMap, lastVersion, lastSpeed, lastAggression = md, version, speed, aggression
  if not beamngEarth_staticObstacles and extensions and extensions.load then
    extensions.load('beamngEarth_staticObstacles')
  end
  if beamngEarth_staticObstacles then beamngEarth_staticObstacles.bindPath(lastPath,md,action=='start' or action=='path') end
  if beamngEarth_oncomingPass then beamngEarth_oncomingPass.bindPath(md,action=='start' or action=='path') end
  lastBypass=bypass
  mine('manual')
  return action
end

return M
