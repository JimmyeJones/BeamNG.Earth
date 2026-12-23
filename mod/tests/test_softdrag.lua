-- luajit mod/tests/test_softdrag.lua (softdrag.lua: a braking curve only while the next block is late)
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
dofile(dir .. '/stubs.lua')
local D = require('beamngEarth/softdrag')
local E = require('beamngEarth/edgeguard')

local box = { -1000, -1000, 1000, 1000 }
local function tgt(x, vx, cap) return D.target({ x = x, y = 0, vx = vx, vy = 0, box = box, warnCap = cap }) end
T.check(tgt(900, 45, nil) == 0, 'no healthy server (no cap): no braking')
T.check(tgt(0, 45, 800) == 0, 'far from the edge: none')
T.check(tgt(900, 45, 50) == 0, 'as near as an on-time block lets it get: none')
T.check(tgt(900, 3, 1000) == 0, 'slow: none')
T.check(tgt(900, -45, 1000) == 0, 'driving away from the edge: none')
T.check(tgt(900, 45, 1000) == D.A_MAX, 'over the curve near the edge: the most')
T.check(tgt(700, 20, 1000) == 0, 'under the curve: none (a slow car is left alone until it nears the line)')
T.check(tgt(-900, -45, 1000) == D.A_MAX and D.target({ x = 0, y = 900, vx = 0, vy = 45, box = box, warnCap = 1000 })
  == D.A_MAX, 'every edge')

-- the ramp: no jolt, and it lets go once the block comes
local g = { a = 0 }
local s1 = D.step({ x = 900, y = 0, vx = 45, vy = 0, box = box, warnCap = 1000, dt = 1 / 60 }, g)
T.near(g.a, D.JERK / 60, 1e-9, 'ramped in at JERK')
T.check(s1 < 1 and s1 > 0.999, 'the first frame takes almost nothing')
for _ = 1, 120 do D.step({ x = 900, y = 0, vx = 45, vy = 0, box = box, warnCap = 1000, dt = 1 / 60 }, g) end
T.near(g.a, D.A_MAX, 1e-9, 'at most A_MAX')
D.step({ x = 900, y = 0, vx = 45, vy = 0, box = box, warnCap = nil, dt = 1 / 60 }, g)
T.near(g.a, D.A_MAX - D.RELEASE / 60, 1e-9, 'the block came: released at RELEASE')
T.check(D.step({ x = 900, y = 0, vx = 5, vy = 0, box = box, warnCap = 1000, dt = 1 / 60 }, { a = D.A_MAX }) >= D.MIN_SPEED / 5,
  'never below MIN_SPEED')

-- A drive at 100 mph towards the edge of a late block (the 2026-12-21 stops): from where an on-time block would have
-- moved on (follow.warnCap, ~289 m with 1 km blocks) the car is braked smoothly; the guard's pause catches it only
-- crawling, and it buys several seconds for the block.
local function drive(v0, cap, lateS, on)
  local x, v, t, dt = 1000 - cap + 1, v0, 0, 1 / 60
  local st = { a = 0 }
  local maxA = 0
  while t < 60 do
    local d = 1000 - x
    local late = t < lateS
    if not late then return { arrived = true, v = v, t = t, maxA = maxA } end
    local scale = on and D.step({ x = x, y = 0, vx = v, vy = 0, box = box, warnCap = cap, dt = dt }, st) or 1
    local nv = v * scale
    maxA = math.max(maxA, (v - nv) / dt)
    v = nv
    -- the edge guard's pause rule (edgeguard soon(): the stop line within PAUSE_LEAD_S)
    if v > E.PAUSE_MIN_SPEED and d - E.STOP_M <= v * E.PAUSE_LEAD_S + 1 then
      return { paused = true, t = t, v = v, maxA = maxA }
    end
    x, t = x + v * dt, t + dt
  end
  return { t = t, v = v, maxA = maxA }
end
local off = drive(45, 289, 99, false)
local on = drive(45, 289, 99, true)
T.check(off.paused and off.v > 44, 'without it: stopped dead from 100 mph (' .. string.format('%.1f', off.v) .. ' m/s)')
T.check(on.paused and on.v <= D.MIN_SPEED + 0.01, 'with it: the pause meets a crawling car (' ..
  string.format('%.1f m/s', on.v or -1) .. ')')
T.check(on.t > off.t + 4, string.format('it buys time for the block: paused after %.1f s, not %.1f s', on.t, off.t))
T.check(on.maxA <= D.A_MAX + 1e-6, 'never harder than A_MAX')
local short = drive(45, 289, 1.0, true)
T.check(short.arrived and short.v > 38, string.format('a block 1 s late costs a little speed (%.1f m/s left)', short.v))
local mid = drive(45, 289, 4.0, true)
T.check(mid.arrived and mid.v > 20, string.format('one 4 s late: slowed, never stopped (%.1f m/s left)', mid.v))
print(string.format('  100 mph, block never comes: paused after %.1f s at %.1f m/s (without: %.1f s at %.1f m/s);'
  .. ' 1 s late: %.1f m/s left, 4 s late: %.1f m/s left', on.t, on.v, off.t, off.v, short.v, mid.v))

-- on: the setting, or a BeamMP session whatever the setting
D.setEnabled(false)
T.check(not D.enabled(), 'single player, setting off: off')
MPCoreNetwork = { isMPSession = function() return true end }
T.check(D.enabled(), 'BeamMP: on whatever the setting (the hold there is an instant stop)')
-- ... our own car only: while the camera follows another player's car (their game drives it), it is never braked
local braked = 0
local function car(id)
  return { getID = function() return id end, getPosition = function() return { x = 900, y = 0, z = 0 } end,
    getVelocity = function() return { x = 45, y = 0, z = 0 } end,
    applyClusterVelocityScaleAdd = function() braked = braked + 1 end }
end
MPVehicleGE = { isOwn = function(id) return id == 1 end }
D.reset()
for i = 1, 30 do D.update(car(1), box, 1000, i / 60) end
T.check(braked > 0 and D.active(), 'BeamMP: our own car is braked')
braked = 0
for i = 31, 60 do D.update(car(2), box, 1000, i / 60) end
T.check(braked == 0 and not D.active(), 'BeamMP: another player\'s car is left alone, no slow-down line')
-- BeamMP's mod loaded, no session joined: isOwn is false for every car (its onVehicleSpawned does nothing then)
MPVehicleGE = { isOwn = function() return false end, getVehicles = function() return {} end }
MPCoreNetwork = { isMPSession = function() return false end }
D.setEnabled(true); D.reset()
for i = 1, 30 do D.update(car(1), box, 1000, i / 60) end
T.check(braked > 0 and D.active(), 'single player with BeamMP loaded: our car is braked')
D.setEnabled(false)
MPVehicleGE = nil
D.reset()
MPCoreNetwork = nil
D.setEnabled(true)
T.check(D.enabled(), 'the setting on: on')
D.setEnabled(false)
T.done('test_softdrag')
