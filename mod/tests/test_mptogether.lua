-- luajit mod/tests/test_mptogether.lua
-- Players of a BeamMP session travelling together (mptogether.lua with the server plugin's bngeTogether), several games
-- against the one plugin: /goto and /bring any number of times, each player asked, yes / no / no answer, the limits,
-- an older mod, hostile input, waiting for a teleport under way, a spot for each; and the cars' places after everyone
-- has jumped far, one after another (mpanchor).
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
local S = dofile(dir .. '/stubs.lua')
local LUA = dir .. '/../beamng_earth/lua/ge/extensions/beamngEarth/'
local anchorMod = require('beamngEarth/mpanchor')
local ms = require('beamngEarth/mpsession')
local BURJ = { name = 'Burj Khalifa', detail = 'Dubai', lat = 25.1972, lon = 55.2744 }

-- JSON by reference (what crosses is a copy: a client never shares a table with the plugin)
local wire, wireN = {}, 0
local function copy(t)
  if type(t) ~= 'table' then return t end
  local o = {}
  for k, v in pairs(t) do o[k] = copy(v) end
  return o
end
local function enc(t) wireN = wireN + 1; wire['j' .. wireN] = copy(t); return 'j' .. wireN end
local function dec(s) if not wire[s] then error('bad json') end return copy(wire[s]) end

local G, games, chat
local function deliver(list) for _, e in ipairs(list) do if games[e[1]] then games[e[1]].m.onEvent(enc(e[2])) end end end

-- a player's game: its own copy of the module, a core that stands where it teleports
local function game(pid, name, lat, lon, old)
  local g = { pid = pid, name = name, lat = lat, lon = lon, ready = true, up = true, went = {}, toasts = {}, dialogs = {}, tg = not old }
  local env = setmetatable({}, { __index = _G })
  env._G = env
  env.jsonEncode, env.jsonDecode = enc, dec
  env.log = function() end
  env.TriggerServerEvent = function(ev, text)
    T.check(ev == 'bngeTogether', 'only our event')
    deliver(G.onTogether(pid, dec(text)))
  end
  env.guihooks = { trigger = function(what, d)
    if what == 'toastrMsg' then g.toasts[#g.toasts + 1] = d.msg else g.dialogs[#g.dialogs + 1] = d end
  end }
  env.beamngEarth_core = { groundReady = function() return g.ready end,
    _state = function() return { player = { lat = g.lat, lon = g.lon } } end,
    teleport = function(la, lo, nm, opts)
      if not g.up then return false end
      g.m.onTeleport()
      g.went[#g.went + 1] = { lat = la, lon = lo, name = nm, opts = opts }
      g.lat, g.lon = la, lo
      return true
    end,
    requestGeocode = function(id, q) g.asked = { id = id, q = q } return true end,
    takeGeocode = function(id)
      local r = g.answer
      if r and g.asked and g.asked.id == id then g.answer = nil return r end
    end }
  local session = { dist = ms.dist, me = function() return tostring(pid) end, others = function()
    local out = {}
    for id, a in pairs(G.anchors(G.live())) do
      if id ~= tostring(pid) then out[#out + 1] = { pid = id, name = a.name, lat = a.lat, lon = a.lon, h = a.h } end
    end
    table.sort(out, function(a, b) return a.name < b.name end)
    return out
  end }
  env.require = function(m) if m == 'beamngEarth/mpsession' then return session end return require(m) end
  g.m = setfenv(assert(loadfile(LUA .. 'mptogether.lua')), env)()
  if not old then g.m.onConfig(G.config(pid)) else g.m = { onEvent = function() error('an old mod was sent bngeTogether') end } end
  games[pid] = g
  return g
end
local function pose(g)
  G.onPose(g.pid, { v = G.PROTO, aLat = g.lat, aLon = g.lon, lat = g.lat, lon = g.lon, h = g.h, tg = g.tg and 1 or nil }, g.name)
end
local function pass(s)
  for _ = 1, math.ceil(s / 2) do
    for _, g in pairs(games) do
      pose(g)
      if g.tg then g.m.update(2) end
    end
    G.tick(2)
    deliver(G.togetherTick())
  end
end
local function say(g, text)
  local ours, list, reply = G.onChat(g.pid, text)
  deliver(list)
  chat = reply
  return ours
end
local function press(g, yes)      -- (the newest dialog's button, as popup.js runs it)
  local d = table.remove(g.dialogs)
  for _, b in ipairs(d.buttons) do
    if (b.isConfirm == true) == yes then
      local id, v = b.luaCallback:match('m%.answer%((%d+), (%a+)%)')
      g.m.answer(tonumber(id), v == 'true')
    end
  end
end
local function last(g) return g.went[#g.went] end
local function start()
  G = dofile(dir .. '/../../beammp/Server/BeamNGEarth/main.lua')
  games = {}
end

------------------------------------------------------------------------------------------
-- the spots: another for each, on every game the same count
do
  local m, seen = require('beamngEarth/mptogether'), {}
  for k = 0, 60 do
    T.check(not seen[m.step(k)], 'step: spot ' .. k .. ' is its own')
    seen[m.step(k)] = true
  end
  local la, lo = m.spotAt(36.7, -118.3, nil, 1)
  T.check(la == 36.7 and math.abs(ms.dist(36.7, -118.3, la, lo) - 12) < 0.1 and lo > -118.3, 'spot 1: 12 m east, as a join always was')
  la, lo = m.spotAt(10, 20, 0, 1)
  T.check(la < 10 and math.abs(lo - 20) < 1e-9, 'with a heading: behind first')
  la, lo = m.spotAt(0, 179.99999, 90, 4)
  T.check(lo < -179.99 and lo >= -180, 'across the date line')
  for _, exact in ipairs({ true, false }) do
    for _, n in ipairs({ 2, 3, 8, 20 }) do
      local spots = {}
      for me = 0, n - 1 do
        local others = {}
        for p = 0, n - 1 do if p ~= me then others[#others + 1] = { pid = tostring(p), lat = 0, lon = 0 } end end
        local a, b = m.landing(48, 11, 30, others, tostring(me), nil, exact)
        for _, s in ipairs(spots) do T.check(ms.dist(a, b, s[1], s[2]) > 11, 'landing: apart, ' .. n .. ' players') end
        T.check(exact or ms.dist(a, b, 48, 11) > 11, 'landing: not on the one who is there')
        spots[#spots + 1] = { a, b }
      end
    end
  end
  la, lo = m.landing(48, 11, nil, { { pid = '2', lat = 48, lon = 11 } }, '1', nil, true)
  T.check(ms.dist(la, lo, 48, 11) > 11, 'landing: a spot with a player on it is passed over')
end

-- names and places of others: one line, whole characters, no direction marks
for _, clean in ipairs({ require('beamngEarth/mptogether').cleanText,
    dofile(dir .. '/../../beammp/Server/BeamNGEarth/main.lua').cleanText }) do
  T.check(clean('  a\n\tb\0c ', 80) == 'a b c', 'cleanText: one line')
  T.check(clean('x\226\128\174y\226\129\166z', 80) == 'xyz', 'cleanText: no direction marks')
  T.check(clean('\195\188\195\188\195\188', 5) == '\195\188\195\188', 'cleanText: cut between characters')
  T.check(clean('a\255\195b', 80) == 'ab', 'cleanText: broken bytes left out')
  T.check(clean(5, 80) == nil and clean('  ', 80) == nil and #clean(('w'):rep(1e5), 80) == 80, 'cleanText: other types, empty, long')
end

------------------------------------------------------------------------------------------
-- "teleport us to the burj khalifa", twice and back
start()
local ann, bob, cat = game(0, 'Ann', 37.2582, -79.9879), game(1, 'Bob', 37.2583, -79.9890), game(2, 'Cat', 37.26, -79.98)
pass(4)
T.check(say(ann, ' /bring burj khalifa') and ann.asked.q == 'burj khalifa', '/bring <place>: looked up by the asker\'s own game')
T.check(#bob.dialogs == 0 and #ann.went == 0, 'nobody moves before the place is known')
ann.answer = { results = { BURJ } }
pass(2)
T.check(#bob.dialogs == 1 and #cat.dialogs == 1 and #ann.dialogs == 0, 'the others are asked')
local d = bob.dialogs[1]
T.check(d.text:find('Ann', 1, true) and d.text:find('Burj Khalifa, Dubai', 1, true) and d.text:find('30', 1, true), 'who, where, how long: ' .. d.text)
T.check(d.buttons[1].default and d.buttons[1].isCancel and not d.buttons[2].default, 'No is the default')
T.check(#ann.went == 1 and #bob.went == 0 and #cat.went == 0, 'the asker goes; the others only with a yes')
press(bob, true)
T.check(say(cat, '/yes') and #bob.went == 1 and #cat.went == 1, 'a yes by the dialog, a yes in the chat')
for _, pr in ipairs({ { ann, bob }, { ann, cat }, { bob, cat } }) do
  local m = ms.dist(pr[1].lat, pr[1].lon, pr[2].lat, pr[2].lon)
  T.check(m > 11 and m < 40, 'they stand beside each other, apart: ' .. m)
end
T.check(last(bob).opts.group and last(bob).opts.group.k ~= last(cat).opts.group.k and last(bob).opts.record == nil,
  'placed on the road each at their own place (carplace)')
pass(4)
press(cat, true)
T.check(#cat.went == 1, 'the dialog left open after /yes: nothing more happens')
T.check(say(ann, '/bring') and ann.toasts[#ann.toasts]:find('Wait', 1, true), 'asking again at once: wait')
pass(32)
T.check(say(ann, '/bring 48.8584, 2.2945') and #bob.dialogs == 1, 'coordinates, a second time')
press(bob, true)
press(cat, true)
T.check(ms.dist(bob.lat, bob.lon, 48.8584, 2.2945) < 40 and #bob.went == 2 and #cat.went == 2, 'any number of times')

-- to a player, as often as wanted; a player typed by the start of the name
pass(4)
ann.lat, ann.lon, ann.h = 60, 10, 0
pass(2)
for i = 1, 3 do
  T.check(say(bob, '/goto an') and ms.dist(bob.lat, bob.lon, 60, 10) > 11 and ms.dist(bob.lat, bob.lon, 60, 10) < 40, '/goto a player, time ' .. i)
  T.check(bob.lat < 60 and last(bob).opts.heading == 0, 'behind them, facing their way')
  bob.lat, bob.lon = 50 + i, 5
  pass(4)
end
T.check(#ann.dialogs == 0, 'going to a player asks nobody')
T.check(say(bob, '/goto nowhere at all') and bob.asked.q == 'nowhere at all', 'no such player: a place')
local n = #bob.went
bob.answer = { results = {} }
pass(2)
T.check(#bob.went == n and bob.toasts[#bob.toasts]:find('nowhere at all', 1, true), 'no such place: said, nobody moves')
T.check(say(bob, '/goto') and chat:find('/bring', 1, true), '/goto alone: how to use it')
T.check(not say(bob, 'yes') and not say(bob, '/gotoo x') and not say(bob, 'see /goto'), 'other chat passes')

-- /bring to me: where the asker is when the yes comes; no; no answer
pass(40)
T.check(say(ann, '/bring here') and #bob.dialogs == 1 and bob.dialogs[1].text:find('come to them', 1, true), '/bring here')
local annWent = #ann.went
ann.lat = 60.01
pass(2)
n = #cat.went
press(bob, true)
press(cat, false)
T.check(ms.dist(bob.lat, bob.lon, 60.01, 10) < 40 and #ann.went == annWent, 'to where the asker is now; the asker stays')
T.check(#cat.went == n and ann.toasts[#ann.toasts]:find('Cat', 1, true), 'a no: stays, the asker is told')
bob.lat = 10
pass(34)
cat.dialogs, bob.dialogs = {}, {}
say(ann, '/bring')
T.check(#cat.dialogs == 0 and #bob.dialogs == 1, 'who said no is left alone for a while')
n = #bob.went
pass(40)
T.check(G.tg.asks[1] == nil and #bob.went == n and ann.toasts[#ann.toasts]:find('Bob', 1, true), 'no answer: a no')
press(bob, true)
T.check(#bob.went == n and bob.toasts[#bob.toasts]:find('over', 1, true), 'a yes too late: stays, and is told')
T.check(say(bob, '/yes') and #bob.went == n, '... in the chat too')
say(ann, '/bring')
T.check(ann.toasts[#ann.toasts]:find('Nobody', 1, true), 'nobody left to ask')
pass(G.REFUSED_S + 4)
say(ann, '/bring')
T.check(#bob.dialogs == 1 and #cat.dialogs == 1, 'after that while: asked again')
G.onLeave(0)
games[0] = nil
n = #bob.went
press(bob, true)
T.check(#bob.went == n and next(G.tg.asks) == nil, 'the asker left: the question is gone')

------------------------------------------------------------------------------------------
-- a teleport under way: the trip waits, goes once, is dropped for the player's own; the world server away: again
start()
ann, bob = game(0, 'Ann', 40, 10), game(1, 'Bob', 41, 11)
pass(4)
bob.ready = false
say(bob, '/goto Ann')
pass(6)
T.check(#bob.went == 0 and bob.m.state().trip, 'loading: waits')
bob.ready = true
pass(6)
T.check(#bob.went == 1 and not bob.m.state().trip, 'loaded: goes, once')
bob.ready = false
say(bob, '/goto Ann')
bob.m.onTeleport()
bob.ready = true
pass(6)
T.check(#bob.went == 1, 'the player\'s own teleport meanwhile: the trip is dropped')
bob.up = false
say(bob, '/goto Ann')
pass(4)
bob.up = true
pass(6)
T.check(#bob.went == 2, 'refused (the world server away): tried again')
bob.ready = false
say(bob, '/goto Ann')
pass(bob.m.WAIT_S + 4)
bob.ready = true
pass(4)
T.check(#bob.went == 2, 'never for good')
local ok = ann.m.bring()
T.check(ok, 'the map\'s button')
ann.ready = false
T.check(ann.m.bring() == false, 'not while our own ground loads: where we are is not known')

-- the host's go-to: everyone, as often as it likes, nobody asked
bob.dialogs = {}
for i = 1, 3 do
  bob.m.fromServer(20 + i, 30, false)
  bob.m.fromServer(20 + i, 30, false)
  T.check(#bob.went == 2 + i and #bob.dialogs == 0 and last(bob).opts.record == false, 'the host\'s go-to, time ' .. i)
  pass(8)
end

------------------------------------------------------------------------------------------
-- older versions: a player's mod is never sent what it does not know; an older plugin offers none of it
start()
ann, bob = game(0, 'Ann', 40, 10), game(1, 'Bob', 41, 11, true)
pass(4)
say(ann, '/bring')
T.check(ann.toasts[#ann.toasts]:find('Bob', 1, true), 'an older mod: not asked, the asker is told')
T.check(say(bob, '/goto Ann') and chat:find('too old', 1, true), 'an older mod\'s /goto: told to update')
ann.m.onConfig({})
T.check(not ann.m.canBring() and ann.m.bring(1, 2) == false, 'an older plugin: no asking')
T.check(ann.m.goToPlayer('1') == true and #ann.went == 1, '... going to a player works')
T.check(ann.m.goToPlayer('7') == false, 'a player who is not there')
G.TOGETHER = false
T.check(not say(ann, '/goto Bob') and G.config(0).together == false and #G.onTogether(0, { t = 'bring', here = true }) == 0, 'the host can turn it off')

-- hostile input, to the plugin and to a client
start()
ann, bob = game(0, 'Ann', 40, 10), game(1, 'Bob', 41, 11)
pass(4)
for _, bad in ipairs({ 0 / 0, math.huge, -math.huge, 86, 'x', {}, false }) do
  T.check(#G.onTogether(0, { t = 'bring', lat = bad, lon = 0 }) == 0, 'a bad latitude: nothing')
  bob.m.onEvent(enc({ t = 'go', lat = 0, lon = type(bad) == 'number' and bad == 86 and 181 or bad }))
  bob.m.onEvent(enc({ t = 'ask', id = bad == 86 and 0 or bad, lat = 1, lon = 1, who = {} }))
end
for _, m in ipairs({ 5, 'x', {}, { t = {} }, { t = 'yes' }, { t = 'yes', id = {} }, { t = 'no', id = 'x' }, { t = 'zz' } }) do
  G.onTogether(0, m)
  bob.m.onEvent(enc(m))
end
bob.m.onEvent('not json')
bob.m.onEvent(nil)
T.check(#bob.went == 0 and #bob.dialogs == 0, 'nothing of it moves or asks anyone')
T.check(#G.onTogether(9, { t = 'bring', here = true }) == 0, 'a player with no place: nothing')
deliver(G.onTogether(0, { t = 'bring', lat = 1, lon = 2, name = '<b>[url]\n' .. ('x'):rep(5000), who = 'Bob' }))
d = bob.dialogs[1]
T.check(d and #d.text < 700 and not d.text:find('<b>', 1, true) and d.text:find('Ann', 1, true), 'a place\'s name: short, shown as written; the name is the server\'s')
local id = G.tg.asks[1].id
deliver(G.onTogether(1, { t = 'yes', id = id + 1 }))
T.check(#bob.went == 0 and G.tg.asks[1], 'an answer to another question: nothing')
deliver(G.onTogether(0, { t = 'yes', id = id }))
T.check(#bob.went == 0 and G.tg.asks[1], 'nobody answers for another player')
G.players[0].name = 'Ann'
G.onLeave(0)
pose(ann)
G.tick(2)
T.check(G.onTogether(0, { t = 'bring', here = true })[1][2].t == 'wait', 'a rejoin does not clear the limit')

------------------------------------------------------------------------------------------
-- the origins: two players at one place, both jump far, one after the other. Bob's game: Ann's car is dropped as far
-- while Bob is still behind, and placed where she stands once he has jumped too
do
  local geodesy = require('beamngEarth/geodesy')
  local now, placed = 100, nil
  anchorMod.clock = function() return now end
  MPCoreNetwork = { isMPSession = function() return true end }
  positionGE = { handle = function() end }
  local got = nil
  jsonDecode = function() return copy(got) end
  jsonEncode = function(t) placed = t return 'x' end
  anchorMod.install()
  local function origin(lat, lon) return geodesy.newAnchor(geodesy.snapAnchor(lat, lon)) end
  local function packet(a, lat, lon)      -- (Ann's car in her own frame)
    local x, y, z = a:geodeticToWorld(lat, lon, 5)
    got, placed = { pos = { x, y, z }, vel = { 0, 0, 0 }, rot = { 0, 0, 0, 1 } }, nil
    positionGE.handle('p:0-0:{}')
  end
  local home, dubai = origin(37.2582, -79.9879), origin(25.1972, 55.2744)
  anchorMod.announceOwn(home.lat, home.lon)
  anchorMod.setRemote(0, home.lat, home.lon)
  packet(home, 37.2583, -79.9879)
  T.check(not anchorMod.isFar('0-0'), 'both at home: placed')
  anchorMod.setRemote(0, dubai.lat, dubai.lon)
  now = now + 5
  packet(dubai, 25.1972, 55.2744)
  T.check(anchorMod.isFar('0-0') and not placed, 'she has gone: far, not placed')
  anchorMod.announceOwn(dubai.lat, dubai.lon)
  now = now + 5
  packet(dubai, 25.1972, 55.2744)
  local x, y = anchorMod.lastPos('0-0')
  local wx, wy = dubai:geodeticToWorld(25.1972, 55.2744, 5)
  T.check(not anchorMod.isFar('0-0') and x and math.abs(x - wx) < 0.01 and math.abs(y - wy) < 0.01, 'he has followed: her car where she stands')
  -- (an origin of another cell, as after a drive: converted, still the same place)
  local other = geodesy.newAnchor(25.25, 55.30)
  anchorMod.setRemote(0, other.lat, other.lon)
  now = now + 5
  packet(other, 25.1972, 55.2744)
  x, y = anchorMod.lastPos('0-0')
  T.check(x and math.abs(x - wx) < 0.05 and math.abs(y - wy) < 0.05, 'her origin another one: the same place')
end
T.done('test_mptogether')
