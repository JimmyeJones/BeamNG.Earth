-- luajit mod/tests/test_gps_ferry.lua  (a driving route's ferries: the autodrive stops at the terminal, the recovery
-- never sets the car past one or into water; Baltimore's Harbor Connector 2026-12-20: the test car ended in the harbour)
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
dofile(dir .. '/stubs.lua')
local G = require('beamngEarth/gps')
local sea = require('beamngEarth/sea')

-- the server's spans (m along its route, 1200 m long) on the mod's route (here 1188 m: simplified): scaled
local ferries = { { 300, 1000, 'Harbor Connector' } }
local a, b, name = G.ferryAhead(ferries, 1200, 1188, 0)
T.check(a and math.abs(a - 297) < 1e-9 and math.abs(b - 990) < 1e-9 and name == 'Harbor Connector',
  'the next ferry, scaled to the route as drawn (' .. tostring(a) .. ')')
T.check(G.ferryAhead(ferries, 1200, 1188, 995) == nil, 'past it: none')
T.check(G.ferryAhead(ferries, 1200, 1188, 500) ~= nil, 'on it: still that one')
T.check(G.ferryAhead(nil, 1200, 1188, 0) == nil and G.ferryAhead({}, 1200, 1188, 0) == nil, 'no ferries: none')

-- the autodrive stops FERRY_STOP_M before it (and on it), not earlier
T.check(not G.ferryStop(ferries, 1200, 1200, 300 - G.FERRY_STOP_M - 1), 'well before it: drive on')
T.check(G.ferryStop(ferries, 1200, 1200, 300 - G.FERRY_STOP_M + 1), 'at its terminal: stop')
T.check(G.ferryStop(ferries, 1200, 1200, 600), 'on the crossing: stop')
T.check(not G.ferryStop(ferries, 1200, 1200, 1001), 'past it: drive on')

-- the recovery's target stays FERRY_STOP_M short of the next ferry; none left on this side: no recovery
T.check(G.recoverLimit(ferries, 1200, 1200, 0, 150) == 150, 'far from it: as asked')
T.check(G.recoverLimit(ferries, 1200, 1200, 200, 350) == 300 - G.FERRY_STOP_M, 'over it: short of its terminal')
T.check(G.recoverLimit(ferries, 1200, 1200, 280, 430) == nil, 'at its terminal already: no recovery over the water')
T.check(G.recoverLimit(nil, 1200, 1200, 280, 430) == 430, 'no ferries: as asked')

-- water: the sea's surface over the ground there by more than WET_M
sea.onMessage({ type = 'sea', anchorId = 1, tiles = { { 't1', 0, 0, 0.0, 512, 0, 0 } } })
T.check(sea.surfaceAt(10, 10) == 0, 'the surface of the tile there')
T.check(sea.surfaceAt(5000, 10) == nil, 'no tile there: none')
T.check(G.wetAt(10, 10, -10.8), 'the harbour floor 10.8 m under the surface: water')
T.check(not G.wetAt(10, 10, 5.28), 'a quay 5 m over it: dry')
T.check(not G.wetAt(10, 10, -0.2), 'a beach a little under it: dry enough')
T.check(not G.wetAt(5000, 10, -10), 'no sea there: dry')

T.done('test_gps_ferry')
