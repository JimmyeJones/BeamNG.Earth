-- luajit mod/tests/test_gps_fork.lua
-- Bug 332: at a fork whose own branch is not loaded yet, Autodrive took the other one (I-95 at I-395, 2026-12-28: the
-- ramp lay 2-8 m from the route's simplified line and reached further into the loaded graph than the motorway).
-- The real navgraph.lua toNodes clips a small road graph; the real gps.lua plans on it. A road runs east (node m<x>),
-- an exit (r<x>) leaves it at x = 500 to the right.
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
local LUA = dir .. '/../beamng_earth/lua'
package.path = LUA .. '/ge/extensions/?.lua;' .. package.path
local saved = {}
for _, name in ipairs({ 'getPlayerVehicle', 'beamngEarth_core', 'map', 'core_groundMarkers', 'vec3', 'log' }) do
  saved[name] = rawget(_G, name)
end
local savedClock = os.clock
local module = '/lua/ge/extensions/gameplay/route/route'
vec3 = function(x, y, z) return { x = x, y = y, z = z } end
log = function() end
local NG = dofile(LUA .. '/ge/extensions/beamngEarth/navgraph.lua')

-- The exit's line: 2 m aside after 30 m, 8 m after 110 m, 20 m after 250 m.
local function exitY(x)
  local d = x - 500
  if d <= 110 then return -8 * d / 110 end
  return -8 - (d - 110) * 12 / 140
end

local function world()
  local g = { nodes = {}, edges = {}, signals = {} }
  local function road(prefix, from, to, step, y, lanes, half, first)
    local last = first
    for x = from, to, step do
      local id = prefix .. x
      g.nodes[id] = { x, y(x), 0, half }
      if last then g.edges[#g.edges + 1] = { last, id, 1, lanes, 0, 25, 1, half } end
      last = id
    end
  end
  road('m', 0, 500, 50, function() return 0 end, 4, 8)
  road('m', 575, 1400, 75, function() return 0 end, 3, 6, 'm500')
  road('r', 530, 1280, 30, exitY, 2, 4.8, 'm500')
  return g
end

-- The graph as the game has it: the server's window (its nodes up to x = reach) and the ground block's box.
local function graph(reach, box)
  local g = world()
  g.cx, g.cy = reach - 1100, 0
  for id, n in pairs(g.nodes) do if n[1] > reach then g.nodes[id] = nil end end
  local edges = {}
  for _, e in ipairs(g.edges) do if g.nodes[e[1]] and g.nodes[e[2]] then edges[#edges + 1] = e end end
  g.edges = edges
  local nodes, _, _, _, ends = NG.toNodes(g, box or { -5000, -5000, 5000, 5000 }, NG.EDGE_M, false, nil, 0, 0)
  return nodes, ends
end

local function plan(nodes, from, to)       -- (the stock planner's work: the shortest way over the links)
  local cost, back, open = { [from] = 0 }, {}, { [from] = 0 }
  while next(open) do
    local id, d = nil, math.huge
    for k, v in pairs(open) do if v < d then id, d = k, v end end
    open[id] = nil
    for o, e in pairs(nodes[id].links) do
      if nodes[o] and not (e.oneWay and e.inNode ~= id) then
        local a, b = nodes[id].pos, nodes[o].pos
        local c = d + math.sqrt((a.x - b.x)^2 + (a.y - b.y)^2)
        if c < (cost[o] or math.huge) then cost[o], back[o], open[o] = c, id, c end
      end
    end
  end
  if not cost[to] then return {} end
  local out = { to }
  while out[1] ~= from do table.insert(out, 1, back[out[1]]) end
  return out
end

-- line: the route's points { x, y }. Returns the drive: f.path = the last path the AI got (ids), nil once held.
local function drive(line, x, y)
  local G = dofile(LUA .. '/ge/extensions/beamngEarth/gps.lua')
  G.JUMP_M = math.huge
  local f = { now = 0, serial = 0, x = x, y = y or 0, speed = 25, held = 0, map = { nodes = {}, buildSerial = 0 } }
  os.clock = function() return f.now end
  package.loaded['beamngEarth/navgraph'] = { applies = function() return f.serial end, changes = function() return f.serial end,
    ends = function() return f.ends end, tunnelLines = function() return f.lines end, setAutodrive = function() end }
  package.loaded[module] = function()
    return { path = {}, setupPathMultiWaypoints = function(self, pins)
      self.path = { { wp = pins[1], pos = f.map.nodes[pins[1]].pos } }
      for i = 2, #pins do
        local leg = plan(f.map.nodes, pins[i - 1], pins[i])
        for j = 2, #leg do self.path[#self.path + 1] = { wp = leg[j], pos = f.map.nodes[leg[j]].pos } end
      end
    end }
  end
  map = { getMap = function() return f.map end }
  core_groundMarkers = { routePlanner = { path = {} }, setPath = function() end }
  getPlayerVehicle = function() return { getId = function() return 1 end,
    getPosition = function() return { x = f.x, y = f.y, z = 0 } end,
    getDirectionVector = function() return { x = 1, y = 0, z = 0 } end,
    getVelocity = function() return { x = f.speed, y = 0, z = 0 } end,
    queueLuaCommand = function(_, command)
      local ids = command:match('%.drive%({(.-)}')
      if ids then
        f.path = {}
        for id in ids:gmatch('"(.-)"') do f.path[#f.path + 1] = id end
      elseif command:find('.hold', 1, true) then f.path, f.held = nil, f.held + 1 end
    end } end
  local points, dist = {}, 0
  for i, p in ipairs(line) do
    points[i] = { p[2] / 1e5, p[1] / 1e5 }
    if i > 1 then dist = dist + math.sqrt((p[1] - line[i - 1][1])^2 + (p[2] - line[i - 1][2])^2) end
  end
  local answer
  beamngEarth_core = { serverHealthy = function() return true end, autodriveReady = function() return true end,
    requestRoute = function() answer = { points = points, dist = dist, dur = 60 }; return true end,
    takeRoute = function() local r = answer; answer = nil; return r end }
  local anchor = { geodeticToEnu = function(_, lat, lon) return lon * 1e5, lat * 1e5, 0 end }
  function f:step(count)
    for _ = 1, count or 1 do
      self.now = self.now + 1
      G.update(anchor, { x = self.x, y = self.y, z = 0, lat = self.y / 1e5, lon = self.x / 1e5, vx = self.speed, vy = 0 })
    end
  end
  function f:load(nodes, ends)
    self.serial = self.serial + 1
    self.map, self.ends = { nodes = nodes, buildSerial = self.serial }, ends
    G.onVehicleMapmgrUpdate(1)
  end
  function f:has(prefix, past)         -- does the path use a node of this road past x?
    for _, id in ipairs(self.path or {}) do
      local p, at = id:match('^(%a)(%d+)$')
      if p == prefix and tonumber(at) > past then return true end
    end
    return false
  end
  f.gps = G
  G.setDestination(points[#points][1], points[#points][2], 'test')
  G.setAutodrive(true)
  return f
end

-- The window's numbers are the server's (server/navgraph.py), the longest edge a little over its own.
do
  local h = assert(io.open(dir .. '/../../server/navgraph.py', 'rb'))
  local text = h:read('*a'); h:close()
  local window, edge = tonumber(text:match('\nWINDOW_M = ([%d.]+)')), tonumber(text:match('\nMAX_EDGE_M = ([%d.]+)'))
  T.check(window == NG.WINDOW_M and NG.MAX_EDGE_M > edge and NG.MAX_EDGE_M < edge + 10, 'the window and the longest edge as the server has them')
end

local straight = { { 0, 0 }, { 3000, 0 } }
-- The server drops the line's points nearer than 4 m to it: past the fork it lies nearer the exit for a while.
local simplified = { { 0, 0 }, { 480, -0.5 }, { 560, -3.5 }, { 700, -3.5 }, { 900, 0 }, { 3000, 0 } }
local exit = { { 0, 0 }, { 500, 0 }, { 610, -8 }, { 1280, exitY(1280) } }

-- The graph ends in every place round the fork: whatever is loaded, the path never enters the exit.
for name, line in pairs({ straight = straight, simplified = simplified }) do
  for reach = 505, 1000, 5 do
    for _, x in ipairs({ 250, 380, 470 }) do
      local f = drive(line, x)
      f:load(graph(reach)); f:step(3)
      T.check(not f:has('r', 500), string.format('%s line, the graph ends at %d, the car at %d: no path into the exit', name, reach, x))
    end
  end
end

-- An exit whose ramp comes back beside the road right at the graph's rim (I-81, 37.31295,-80.05817, 2027-01-01): it lies
-- 50 m off the line in between, so it is not the route's own, and the car does not wait at the exit for the next graph
-- (the server sends that one only once the car has driven on).
do
  local function back(x)
    local d = x - 500
    if d <= 300 then return -50 * d / 300 end
    return math.min(-2.8, -50 + (d - 300) * 47.2 / 250)
  end
  for _, rim in ipairs({ 1060, 1100, 1140 }) do
    local g = { nodes = {}, edges = {}, signals = {}, cx = rim - 1100, cy = 0 }
    local function road(prefix, from, step, y, lanes, half, last)
      for x = from, rim, step do
        local id = prefix .. x
        g.nodes[id] = { x, y(x), 0, half }
        if last then g.edges[#g.edges + 1] = { last, id, 1, lanes, 0, 27, 1, half } end
        last = id
      end
    end
    road('m', 0, 50, function() return 0 end, 2, 4)
    road('r', 525, 25, back, 1, 2.4, 'm500')
    local nodes, _, _, _, ends = NG.toNodes(g, { -5000, -5000, 5000, 5000 }, NG.EDGE_M, false, nil, 0, 0)
    for _, line in ipairs({ straight, { { 0, 0 }, { 700, 0 }, { 1100, -2 }, { 3000, 0 } } }) do
      for _, x in ipairs({ 300, 490 }) do
        local f = drive(line, x)
        f:load(nodes, ends); f:step(3)
        T.check(f:has('m', 900) and not f:has('r', 500), string.format(
          'a ramp back beside the road at the rim %d, the car at %d: on past the exit (%s)', rim, x, tostring(f.path and f.path[#f.path])))
      end
    end
  end
end

-- The road's own next piece is left out by the ground block's box, not by the server.
do
  local f = drive(simplified, 380)
  f:load(graph(1600, { -5000, -5000, 635, 5000 })); f:step(3)
  T.check(f.path ~= nil and not f:has('r', 500), 'the block ends past the fork: the path stops at it')
end

-- The continuation comes later: up to then the car has the road to the fork, after it the route goes on by itself.
do
  local f = drive(simplified, 380)
  f:load(graph(560)); f:step(3)
  T.check(f.path and f.path[#f.path] == 'm500', 'the path ends at the fork: ' .. tostring(f.path and f.path[#f.path]))
  f.x, f.speed = 485, 0; f:step(4)
  T.check(f.gps.autodrive() and not f:has('r', 500), 'waiting before the fork')
  f:load(graph(1600)); f:step(2)
  T.check(f:has('m', 1000) and not f:has('r', 500) and f.gps.autodrive(), 'the road came: the car goes on along it')
end

-- Where the loaded road ends at a junction (bug 340): the route's next sample lay within 25 m of the side road there, and
-- the path ended a little way up it. A way back over the junction is not its way on.
do
  local f = drive(straight, 380)
  local g = world()
  g.cx, g.cy = 400, 0
  g.nodes.x1, g.nodes.x2 = { 880, 14, 0, 4 }, { 890, 60, 0, 4 }
  g.edges[#g.edges + 1] = { 'm875', 'x1', 0, 1, 1, 7, 1, 4 }
  g.edges[#g.edges + 1] = { 'x1', 'x2', 0, 1, 1, 7, 1, 4 }
  local nodes, _, _, _, ends = NG.toNodes(g, { -5000, -5000, 960, 5000 }, NG.EDGE_M, false, nil, 0, 0)
  f:load(nodes, ends); f:step(3)
  local last = f.path and f.path[#f.path]
  T.check(nodes.x1 ~= nil and nodes.m950 == nil and last == 'm875', 'the path ends on the road, not up the side road: ' .. tostring(last))
end

-- pathAhead: the branch itself for other modules, from the car on; it says when it ends for want of the route's own road.
do
  local f = drive(simplified, 380)
  T.check(f.gps.pathAhead() == nil, 'no path yet')
  f:load(graph(560)); f:step(3)
  local a = f.gps.pathAhead()
  T.check(a and a.fork and a[#a].id == 'm500' and a[1].id == 'm400' and a[1].x == 400 and a[1].y == 0,
    'up to the fork, from the car on, and why it ends there: ' .. tostring(a and a.fork) .. ' ' .. tostring(a and a[1].id) .. ' ' .. tostring(a and a[#a].id))
  f:load(graph(1600)); f:step(2)
  f.x = 590
  a = f.gps.pathAhead()
  T.check(a and not a.fork and a[1].id == 'm650', 'the road came: past the fork along it: ' .. tostring(a and a[1].id))
  for _, n in ipairs(a or {}) do T.check(n.id:sub(1, 1) == 'm', 'no node of the exit') end
  f.map.nodes = {}
  T.check(f.gps.pathAhead() == nil, 'its nodes gone from the graph: none')
  f:load(graph(1600)); f:step(2)
  f.gps.setAutodrive(false)
  T.check(f.gps.pathAhead() == nil, 'Autodrive off: none')
end

-- Everything loaded: the simplified line nearer the exit does not lead into it; a route that takes the exit does.
do
  local f = drive(simplified, 380)
  f:load(graph(1600)); f:step(3)
  T.check(f:has('m', 1000) and not f:has('r', 500), 'the road, though the line lies nearer the exit past the fork')
  f = drive(exit, 380)
  f:load(graph(1600)); f:step(3)
  T.check(f:has('r', 700) and not f:has('m', 500), 'a route that leaves at the exit takes it')
end

-- Just past the fork both roads lie under the car: it goes on along the route's, though it stands nearer the other.
do
  local f = drive(straight, 530, -2)
  f:load(graph(1600)); f:step(3)
  T.check(f:has('m', 1000) and not f:has('r', 500), 'past the fork, nearer the exit: on along the road')
  f = drive(exit, 530, -0.5)
  f:load(graph(1600)); f:step(3)
  T.check(f:has('r', 700) and not f:has('m', 500), 'past the fork, nearer the road: on along the exit')
end

-- A tunnel the graph leaves out (navgraph.tunnelLines; Fort McHenry, 2026-12-28): the path ends at the last node before
-- its portal. The car stops there, the player is told and gets it, still short of the portal; before that it drove on.
do
  local function closed(lines, reach, x)
    local f = drive(straight, 380)
    f.lines = lines
    local nodes = graph(reach)
    f:load(nodes, nil); f:step(3)
    local before = f.path and f.path[#f.path]
    f.x, f.speed = x, 0
    f:step(3)
    local early = f.gps.autodrive()
    f:step(6)
    return f, before, early
  end
  -- (the edge over the portal at 940 and the tube's own)
  local tube = { { 875, 0, 950, 0, 1, 25 }, { 950, 0, 1025, 0, 1, 25 } }
  local f, before, early = closed(tube, 900, 870)
  T.check(before == 'm875', 'the path ends before the portal: ' .. tostring(before))
  T.check(early, 'a moment to load first')
  T.check(not f.gps.autodrive() and f.gps.status() ~= nil, 'handed back, the route stays')
  T.check(closed(nil, 900, 870).gps.autodrive(), 'no tunnel: it waits for the road')
  T.check(closed(tube, 900, 700).gps.autodrive(), 'far from the portal: it waits')
  T.check(closed({ { 890, -40, 890, 40, 1, 25 } }, 900, 870).gps.autodrive(), 'a tunnel crossing under the road: not the route\'s')
  T.check(closed(tube, 1600, 870).gps.autodrive(), 'a road over the tunnel, loaded: a stop there is not the end')
end

os.clock = savedClock
package.loaded['beamngEarth/navgraph'], package.loaded[module] = nil, nil
for name, v in pairs(saved) do rawset(_G, name, v) end
for _, name in ipairs({ 'getPlayerVehicle', 'beamngEarth_core', 'map', 'core_groundMarkers', 'vec3', 'log' }) do
  if saved[name] == nil then rawset(_G, name, nil) end
end
T.done('test_gps_fork')
