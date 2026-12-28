-- luajit mod/tests/test_chase.lua  (bug 65: Chase/Follow must route along the roads to a distant player, not drive a
-- straight line cross-country). The pure decision cores in gps.lua: whether stock ai.lua chasePlan would go "offroad",
-- what to do about it, and the ground distance used to re-plan as the target moves.
local T = dofile((arg[0]:match('^(.*)[/\\]') or '.') .. '/testlib.lua')
local G = require('beamngEarth/gps')

-- chaseOffroad mirrors lua/vehicle/ai.lua chasePlan: offroad when either car has no nearest road (nil distance), or
-- BOTH are farther than their road's radius + the car's width from it.
T.check(G.chaseOffroad(2, 6, 2, 3, 6, 2) == false, 'both cars on their road: not offroad (stock Chase routes)')
T.check(G.chaseOffroad(nil, nil, 2, 3, 6, 2) == true, 'our car has no road (e.g. just after a teleport): offroad')
T.check(G.chaseOffroad(2, 6, 2, nil, nil, 2) == true, 'target has no road (2-4 km away, outside the graph): offroad')
T.check(G.chaseOffroad(20, 6, 2, 30, 6, 2) == true, 'both cars well off their nearest road: offroad')
T.check(G.chaseOffroad(2, 6, 2, 30, 6, 2) == false,
  'our car on a road, target off it: not offroad (stock needs BOTH off), so stock Chase handles it')
-- exactly at the radius+width boundary is still "on" (strict >, as in the game)
T.check(G.chaseOffroad(8, 6, 2, 8, 6, 2) == false, 'right at radius+width: on the road (strict >)')
T.check(G.chaseOffroad(8.1, 6, 2, 8.1, 6, 2) == true, 'just past radius+width on both: offroad')

-- chaseAction: given "stock would go offroad" and whether we are already routing the chase.
T.check(G.chaseAction(true, false) == 'start', 'offroad, not yet driving: take over and route')
T.check(G.chaseAction(true, true) == 'keep', 'offroad, already driving: keep routing (re-target)')
T.check(G.chaseAction(false, true) == 'handback', 'on the graph again while driving: hand back to stock Chase')
T.check(G.chaseAction(false, false) == 'stock', 'on the graph, not driving: leave stock Chase alone')

-- geoDist: metres between two lat/lon (equirectangular). ~111.32 km per degree of latitude.
T.near(G.geoDist(0, 0, 0.001, 0), 111.32, 0.5, 'a milli-degree of latitude is ~111.3 m')
T.near(G.geoDist(0, 0, 0, 0.001), 111.32, 0.5, 'a milli-degree of longitude at the equator is ~111.3 m')
T.near(G.geoDist(60, 0, 60, 0.001), 55.66, 0.5, 'a milli-degree of longitude at 60 deg N is ~55.7 m (cos 60)')
T.check(G.geoDist(37.1013, -79.8188, 37.1013, -79.8188) == 0, 'the same point is 0 m')
-- the re-plan threshold: a target that has moved far triggers a new plan; a tiny jitter does not
T.check(G.geoDist(37.100, -79.820, 37.120, -79.800) > G.CHASE_RETARGET_M,
  'a target that moved ~2.7 km is past the re-plan threshold')
T.check(G.geoDist(37.1013, -79.8188, 37.10135, -79.8188) < G.CHASE_RETARGET_M,
  'a ~5 m jitter is within the threshold (no re-plan)')

T.done('test_chase')
