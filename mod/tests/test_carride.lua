-- luajit mod/tests/test_carride.lua  (the cars go up or down with a block's newer ground, carride.lua, bug 324)
local T = dofile((arg[0]:match('^(.*)[/\\]') or '.') .. '/testlib.lua')
local R = require('beamngEarth/carride')

local function world(ground, mesh)
  return { groundAt = ground, meshAt = function(x, y, z)
    local m = mesh and mesh(x, y)
    if m and m <= z then return m end
    local g = ground(x, y)
    return g and g <= z and g or nil
  end }
end
local function flat(z) return function() return z end end
local function move(car, old, new, mesh)
  return R.after(R.before({ car }, world(old, mesh)), world(new, mesh))[car.id]
end
local function car(z) return { id = 7, x = 351.75, y = 683.16, z = z, hx = 0.5, hy = 0.86 } end

-- I-95, 39.25615,-76.67593, game time 416.69: the car at 66.82, the rough ground 66.61, the graded one 65.59
local d = move(car(66.817), flat(66.611), flat(65.590))
T.check(d and math.abs(d + 1.021) < 1e-6, 'I-95: the car goes down 1.02 m with its ground, no fall: ' .. tostring(d))
-- the other way (409.4 s: 65.25 -> 65.92, the car left inside the ground for 3 s)
d = move(car(65.456), flat(65.250), flat(65.919))
T.check(d and math.abs(d - 0.669) < 1e-6, 'I-95 before: up 0.67 m with it: ' .. tostring(d))
T.check(move(car(65.2), flat(65.65), flat(66.0)) ~= nil, 'a car already a little in the ground too')

-- a slope: the highest rise counts, so no wheel ends in the ground
d = move({ id = 1, x = 0, y = 0, z = 10.2, hx = 1, hy = 0 }, flat(10), function(x) return 9 + x * 0.1 end)
T.check(d and math.abs(d - (-1 + 0.1 * R.HALF_L)) < 1e-6, 'a sloping new ground: the front wheels touch it: ' .. tostring(d))

T.check(move(car(66.817), flat(66.611), flat(66.60)) == nil, 'a change of 1 cm: nothing')
T.check(move(car(69.5), flat(66.611), flat(65.6)) == nil, 'in the air: left alone')
T.check(move(car(66.817), flat(66.611), flat(20)) == nil, '46 m lower: not this rule')
T.check(move(car(70.2), flat(69.2), flat(60), flat(70)) == nil, 'on a deck 0.8 m over the ground: its floor stays')
T.check(move(car(70.2), flat(69.95), flat(69), flat(70)) ~= nil, 'a road skin a few cm over the ground: goes with it')
T.check(#R.before({ car(66.8) }, { groundAt = flat(66.6), meshAt = function() return nil end }) == 0, 'over a hole: left alone')
T.check(#R.before({ car(66.8) }, world(function() return nil end)) == 0, 'off the block: left alone')
T.check(move(car(66.817), flat(66.611), function() return nil end) == nil, 'off the new block: left alone')
-- the Fort McHenry Tunnel's mouth (349): the newer ground is the hill over the tube, the tube's ceiling 5 m over the car
local function under(roof, new)
  local w = world(flat(-9.337))
  w.roofAt = function(_, _, z) return roof and roof > z and roof or nil end
  return R.after(R.before({ car(-9.244) }, w), world(flat(new)))[7]
end
T.check(under(-4.2, -0.107) == nil, 'in a tunnel: not lifted through its ceiling')
T.check(under(nil, -0.107) ~= nil, 'the same rise in the open: up with the ground')
T.check(under(-4.2, -9.0) ~= nil, 'a small rise with room under the ceiling: goes with it')
T.check(under(-4.2, -10.0) ~= nil, 'a fall under a ceiling: goes with it')
local two = R.after(R.before({ car(66.8), { id = 8, x = 0, y = 0, z = 90 } }, world(flat(66.6))), world(flat(65.6)))
T.check(two[7] and not two[8], 'each car by itself')
R.ON = false
T.check(move(car(66.817), flat(66.611), flat(65.590)) == nil, 'switched off')
R.ON = true
T.done('test_carride')
