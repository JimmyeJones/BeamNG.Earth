-- Players of a BeamMP session travelling together (bug 33, 2026-12-23: "teleport us to the burj khalifa" could not be
-- done: the session's go-to, bngeGoTo, worked once a join): a player goes to another player, or asks the others to come
-- along to a place or to them, any number of times.
--
-- Three ways in: the chat (/goto, /bring, /yes, /no: the server plugin hands the text to this player's own game, which
-- knows the places), the map's Players list and its right-click menu (settings.uiGoToPlayer / uiBring). Going to a
-- player needs nothing of the server (bngeAnchors has everyone's place); asking goes through the plugin (bngeTogether,
-- JSON each way), which asks each player: a dialog whose default is No, and no answer is a no. Only the server's own
-- bngeGoTo (a join, the host) moves a player without asking.
--
-- Each player lands on a spot of their own (M.landing): the same count on every game, by the order of the session's
-- player ids, so nobody has to be told where. What comes from other players (names, places, numbers) is checked here
-- again although the plugin did.
local i18n = require('beamngEarth/i18n')
local M = {}

M.SLOT_M = 12           -- between two arrivals (m)
M.TAKEN_M = 8           -- another player this near a spot: it is taken
M.TRIES = 10
M.WAIT_S = 150          -- a trip waits this long for a teleport under way or ground still loading (core.GO_WAIT_MAX_S: 120)
M.RETRY_S = 2           -- ... and is asked again this often when core refused it (the world server away)
M.JOIN_S = 30           -- the join's own go-to replaces the level start's teleport, as ever: not after this long
M.AGAIN_S = 5           -- the same place from the server again within this: the same order
M.FIND_S = 25           -- the place search's answer is waited for this long
M.NAME_MAX, M.QUERY_MAX = 80, 100    -- bytes
M.MAX_BYTES = 1024      -- (a message; as the plugin's G.TOGETHER_MAX_BYTES)

local clock = 0
local trip = nil        -- { lat, lon, name, at (the player gone to), exact, record, now, left, retry }
local going = false     -- (our own teleport call under way: onTeleport)
local question = nil    -- { id, text, left }: asked of this player
local texts = {}        -- question id -> its text (a dialog of the same text is not opened twice: popup.js)
local find = nil        -- { id, q, bring, left }: a place search under way
local findId = 0
local offered = false   -- the plugin knows bngeTogether (bngeConfig's together)
local lastServer = nil  -- { lat, lon, t }: the server's last go-to

local function session() return require('beamngEarth/mpsession') end
local function core() return rawget(_G, 'beamngEarth_core') end
local function coordinates(lat, lon) return require('beamngEarth/mpanchor').coordinates(lat, lon) end

-- Pure: another player's text as one line of at most max bytes: no control or direction marks, only whole UTF-8
-- characters; nil when nothing is left. (The plugin's G.cleanText is the same.)
function M.cleanText(s, max)
  if type(s) ~= 'string' then return nil end
  local out, n = {}, 0
  for ch in s:sub(1, 4 * max):gsub('%c', ' '):gmatch('[\1-\127\194-\244][\128-\191]*') do
    local b = ch:byte()
    local len = b < 128 and 1 or b < 224 and 2 or b < 240 and 3 or 4
    ch = ch:sub(1, len)
    if #ch == len and not ch:match('^\226\128[\139-\143\168-\174]$') and not ch:match('^\226\129[\160-\175]$') then
      if n + len > max then break end
      out[#out + 1], n = ch, n + len
    end
  end
  local text = table.concat(out):gsub('%s+', ' '):match('^%s*(.-)%s*$')
  return text ~= '' and text or nil
end

------------------------------------------------------------------------------------------
-- where each one lands

-- Pure: spot k's place along the line through the middle, in SLOT_M: 0, then three behind, three ahead, three farther
-- behind ... (each k another).
function M.step(k)
  if k < 1 then return 0 end
  local j, i = math.floor((k - 1) / 6), (k - 1) % 6
  return (3 * j + i % 3 + 1) * (i < 3 and -1 or 1)
end

-- Pure: the latitude and longitude of spot k at (lat, lon): along heading h (behind first, where a car that drives has
-- just been: still on the road, on the bridge); without one along east-west, spot 1 M.SLOT_M to the east.
function M.spotAt(lat, lon, h, k)
  local a, d = math.rad(tonumber(h) or 270), M.step(k) * M.SLOT_M
  local la = math.max(-90, math.min(90, lat + d * math.cos(a) / 111320))
  local lo = lon + d * math.sin(a) / (111320 * math.max(0.01, math.cos(math.rad(lat))))
  return la, (lo + 180) % 360 - 180
end

-- Pure: this player's spot at (lat, lon): others { { pid, lat, lon } }, me: our id (nil unknown), at: the player the
-- trip goes to (left out of the count), exact: nobody is at the place itself (spot 0 is one to land on).
-- Every game counts the same ids in the same order, so each has its own spot; one with another player on it is passed
-- over by the number of players, which stays everyone's own. With someone at the place, spot 1 is left to a player
-- whose mod does not count (it always lands there).
-- -> lat, lon, the spot, the number of players
function M.landing(lat, lon, h, others, me, at, exact)
  local rank, n = me and 1 or nil, 1
  for _, o in ipairs(others) do
    if o.pid ~= at then
      n = n + 1
      if me and (tonumber(o.pid) or 0) < (tonumber(me) or 0) then rank = rank + 1 end
    end
  end
  local first = exact and (rank or 1) - 1 or (rank and rank + 1 or 1)
  local la, lo, k
  for try = 0, M.TRIES - 1 do
    k = first + try * n
    la, lo = M.spotAt(lat, lon, h, k)
    local taken = false
    for _, o in ipairs(others) do
      if session().dist(la, lo, o.lat, o.lon) < M.TAKEN_M then taken = true break end
    end
    if not taken then return la, lo, k, n end
  end
  return la, lo, k, n
end

------------------------------------------------------------------------------------------
-- telling the player

local function notice(kind, text)
  local gh = rawget(_G, 'guihooks')
  if not (gh and gh.trigger) then return end
  pcall(gh.trigger, 'toastrMsg', { type = kind, title = i18n.literal(i18n.t('multiplayer.together.title', nil, 'BeamNG.Earth: travel together')),
    msg = i18n.literal(text), config = { timeOut = 8000 } })
end
local function toast(kind, key, params, fallback) notice(kind, i18n.t(key, params, fallback)) end

local function send(t)
  if not rawget(_G, 'TriggerServerEvent') then return false end
  local ok, text = pcall(jsonEncode, t)
  if not ok or type(text) ~= 'string' or #text > M.MAX_BYTES then return false end
  TriggerServerEvent('bngeTogether', text)
  return true
end

------------------------------------------------------------------------------------------
-- a trip: once nothing else is under way

local function depart()
  local t, c = trip, core()
  if not t or not c or not c.teleport or (t.retry or 0) > 0 then return false end
  if not t.now and c.groundReady and not c.groundReady() then return false end
  local ms = session()
  local others = ms.others()
  local lat, lon, h = t.lat, t.lon, nil
  for _, o in ipairs(others) do
    if o.pid == t.at then lat, lon, h = o.lat, o.lon, o.h end      -- (where they are now)
  end
  local la, lo, k, n = M.landing(lat, lon, h, others, ms.me(), t.at, t.exact)
  log('I', 'beamngEarth', string.format('BeamMP: to %s at %.5f, %.5f (spot %d)', t.what, la, lo, k))
  going = true
  local ok, sent = pcall(c.teleport, la, lo, t.name, t.record and { heading = h,
    group = { lat = lat, lon = lon, k = k, n = n } } or { record = false })
  going = false
  if not ok or sent == false then t.retry = M.RETRY_S; return false end
  trip = nil
  return true
end

-- A new trip replaces one that waits.
local function travel(t)
  t.left = M.WAIT_S
  trip = t
  if depart() then return true end
  toast('info', 'multiplayer.together.waiting', nil, 'You go as soon as the world around you has loaded.')
  return false
end

-- The server's go-to (mpsession's bngeGoTo): a join's (fresh: right after our first pose) or the host's, for everyone
-- and as often as it likes; nobody is asked.
function M.fromServer(lat, lon, fresh)
  local l = lastServer
  if l and l.lat == lat and l.lon == lon and clock - l.t < M.AGAIN_S then return end
  lastServer = { lat = lat, lon = lon, t = clock }
  travel({ lat = lat, lon = lon, now = fresh, what = 'the other players' })
end

-- To player pid, beside them. -> ok, why
function M.goToPlayer(pid)
  pid = tostring(pid)
  for _, o in ipairs(session().others()) do
    if o.pid == pid then
      local name = M.cleanText(o.name, M.NAME_MAX) or ('player ' .. pid)
      toast('info', 'multiplayer.together.goingTo', { place = name }, 'Going to ' .. name)
      travel({ at = pid, lat = o.lat, lon = o.lon, name = name, record = true, what = name })
      return true
    end
  end
  return false, i18n.t('map.playerLeft', nil, 'That player is no longer on the map')
end

-- A teleport asked of core that is not ours (the player's own, another place): a trip that still waits is dropped.
function M.onTeleport()
  if not going then trip = nil end
end

------------------------------------------------------------------------------------------
-- asking the others

function M.canBring() return offered end
-- (bngeConfig: an older plugin has none of this)
function M.onConfig(d) offered = type(d) == 'table' and d.together == true end

-- Everyone asked to come to (lat, lon), where we go too; no coordinates: to us. -> ok, why
function M.bring(lat, lon, name)
  if not offered then
    return false, i18n.t('multiplayer.together.oldServer', nil, 'This server cannot ask players to travel together.')
  end
  if lat == nil and lon == nil then
    local c = core()
    if trip or (c and c.groundReady and not c.groundReady()) then
      return false, i18n.t('map.error.groundLoading', nil, 'Loading the ground: wait a moment')
    end
    return send({ t = 'bring', here = true })
  end
  lat, lon = coordinates(lat, lon)
  if not lat then return false, i18n.t('map.error.locationRange', nil, 'latitude must be -90..90 and longitude -180..180') end
  return send({ t = 'bring', lat = lat, lon = lon, name = M.cleanText(name, M.NAME_MAX) })
end

-- Pure: the player text names among others: the whole name, else the only one it begins (case ignored). nil: none.
function M.playerNamed(others, text, whole)
  text = text:lower()
  local found, count = nil, 0
  for _, o in ipairs(others) do
    local name = tostring(o.name):lower()
    if name == text then return o.pid end
    if not whole and #text >= 2 and name:sub(1, #text) == text then found, count = o.pid, count + 1 end
  end
  return count == 1 and found or nil
end

local function toPlace(lat, lon, name, bring)
  if bring then
    local ok, why = M.bring(lat, lon, name)
    if not ok and why then notice('warning', why) end
    return
  end
  toast('info', 'multiplayer.together.goingTo', { place = name }, 'Going to ' .. name)
  travel({ lat = lat, lon = lon, name = name, exact = true, record = true, what = name })
end

local function notFound(q)
  toast('warning', 'multiplayer.together.notFound', { query = q }, 'No player or place found: ' .. q)
end

-- What this player typed after /goto or /bring: a player, coordinates, or a place for the map's own search.
function M.lookFor(q, bring)
  q = M.cleanText(q, M.QUERY_MAX) or ''
  if bring and (q == '' or q:lower() == 'here' or q:lower() == 'me') then
    local ok, why = M.bring()
    if not ok and why then notice('warning', why) end
    return
  end
  if q == '' then return end
  local others = session().others()
  local pid = not bring and M.playerNamed(others, q, true)
  if pid then M.goToPlayer(pid) return end
  local lat, lon = require('beamngEarth/places').parseLatLon(q)
  lat, lon = coordinates(lat, lon)
  if lat then toPlace(lat, lon, string.format('%.5f, %.5f', lat, lon), bring) return end
  pid = not bring and M.playerNamed(others, q)
  if pid then M.goToPlayer(pid) return end
  local c = core()
  local me = c and c._state and c._state()
  me = me and me.player
  findId = findId + 1
  local id = 'together' .. findId
  if c and c.requestGeocode and c.requestGeocode(id, q, me and me.lat, me and me.lon, true) then
    find = { id = id, q = q, bring = bring, left = M.FIND_S }
  else
    notFound(q)
  end
end

local function stepFind(dt)
  local f, c = find, core()
  if not f then return end
  f.left = f.left - dt
  local r = c and c.takeGeocode and c.takeGeocode(f.id)
  if not r and f.left > 0 then return end
  find = nil
  local hit = r and type(r.results) == 'table' and r.results[1]
  local lat, lon = nil, nil
  if type(hit) == 'table' then lat, lon = coordinates(hit.lat, hit.lon) end
  if not lat then notFound(f.q) return end
  local name = type(hit.name) == 'string' and hit.name or f.q
  if type(hit.detail) == 'string' and hit.detail ~= '' then name = name .. ', ' .. hit.detail end
  toPlace(lat, lon, M.cleanText(name, M.NAME_MAX) or f.q, f.bring)
end

------------------------------------------------------------------------------------------
-- being asked

local CALL = "local m = package.loaded['beamngEarth/mptogether'] if m then m.answer(%d, %s) end"

-- Pure: the game's dialog for a question (popup.js showConfirmationDialog): No is the default and what Esc does.
function M.dialog(id, text)
  return { title = i18n.critical('multiplayer.together.title', nil, 'BeamNG.Earth: travel together'), text = i18n.literal(text), buttons = {
    { label = i18n.critical('multiplayer.together.no', nil, 'Stay here'), luaCallback = string.format(CALL, id, 'false'),
      default = true, isCancel = true },
    { label = i18n.critical('multiplayer.together.yes', nil, 'Go there'), luaCallback = string.format(CALL, id, 'true'),
      isConfirm = true },
  } }
end

local function late()
  question = nil
  toast('info', 'multiplayer.together.late', nil, 'That question is over: you stay where you are.')
end

-- A button of the dialog. The game cannot close a dialog for us: one answered after its time says so.
function M.answer(id, yes)
  local q = question
  if not q or (q.id ~= id and texts[id] ~= q.text) then
    if yes then late() end
    return
  end
  question = nil
  send({ t = yes and 'yes' or 'no', id = q.id })
end

local function onAsk(d)
  local id, s = tonumber(d.id), tonumber(d.s)
  local lat, lon = coordinates(d.lat, d.lon)
  if not id or id % 1 ~= 0 or id < 1 or id > 2 ^ 31 or not lat then return end
  if question then send({ t = 'no', id = id }) return end
  s = math.floor(math.max(5, math.min(60, s and s == s and s or 30)))
  local who = M.cleanText(d.who, M.NAME_MAX) or '?'
  local text
  if d.here == true then
    text = i18n.critical('multiplayer.together.askHere', { player = who, seconds = s }, who .. ' asks you to come to them. '
      .. 'Answer here, or with /yes or /no in the chat. With no answer in ' .. s .. ' s you stay.')
  else
    local place = M.cleanText(d.name, M.NAME_MAX) or string.format('%.5f, %.5f', lat, lon)
    text = i18n.critical('multiplayer.together.ask', { player = who, place = place, seconds = s }, who
      .. ' asks you to come along to ' .. place .. '. Answer here, or with /yes or /no in the chat. With no answer in '
      .. s .. ' s you stay.')
  end
  question = { id = id, text = text, left = s }
  texts[id] = text
  local gh = rawget(_G, 'guihooks')
  if gh and gh.trigger then pcall(gh.trigger, 'showConfirmationDialog', M.dialog(id, text)) end
end

------------------------------------------------------------------------------------------
-- the plugin's messages (bngeTogether)

local on = { ask = onAsk, late = late }

-- (typed in the chat)
function on.find(d) M.lookFor(d.q, d.bring == true) end

-- our yes: off we go
function on.go(d)
  local lat, lon = coordinates(d.lat, d.lon)
  if not lat then return end
  question = nil
  local at = tonumber(d.at) and tostring(tonumber(d.at)) or nil
  local name = M.cleanText(at and d.who or d.name, M.NAME_MAX) or string.format('%.5f, %.5f', lat, lon)
  toast('info', 'multiplayer.together.goingTo', { place = name }, 'Going to ' .. name)
  travel({ at = at, lat = lat, lon = lon, name = name, exact = at == nil, record = true, what = name })
end

local function tellOld(d)
  local old = M.cleanText(d.old, 200)
  if old then
    toast('warning', 'multiplayer.together.oldPlayers', { players = old }, 'Not asked, their BeamNG.Earth is too old: ' .. old)
  end
end

-- the others are being asked: to a place, we go there ourselves
function on.asked(d)
  local n = tonumber(d.n) or 0
  toast('info', 'multiplayer.together.asked', { number = n }, 'Players asked: ' .. n .. '. Each decides for themselves.')
  tellOld(d)
  local lat, lon = coordinates(d.lat, d.lon)
  if d.here == true or not lat then return end
  local name = M.cleanText(d.name, M.NAME_MAX) or string.format('%.5f, %.5f', lat, lon)
  travel({ lat = lat, lon = lon, name = name, exact = true, record = true, what = name })
end

function on.nobody(d)
  toast('warning', 'multiplayer.together.nobody', nil,
    'Nobody to ask: the others are there already, are being asked, or said no a short while ago.')
  tellOld(d)
end

function on.wait(d)
  local s = math.floor(math.max(1, math.min(600, tonumber(d.s) or 1)))
  toast('warning', 'multiplayer.together.wait', { seconds = s }, 'Wait ' .. s .. ' s before asking again.')
end

function on.said(d)
  local who = M.cleanText(d.who, M.NAME_MAX) or '?'
  if d.yes == true then toast('info', 'multiplayer.together.saidYes', { player = who }, who .. ' is coming')
  else toast('info', 'multiplayer.together.saidNo', { player = who }, who .. ' stays') end
end

function M.onEvent(data)
  if type(data) ~= 'string' or #data > 2 * M.MAX_BYTES then return end
  local ok, d = pcall(jsonDecode, data)
  if not ok or type(d) ~= 'table' or type(d.t) ~= 'string' then return end
  local fn = on[d.t]
  if fn then fn(d) end
end

-- Each frame of a session (mpsession.update).
function M.update(dt)
  dt = dt or 0
  clock = clock + dt
  if question then
    question.left = question.left - dt
    if question.left <= 0 then question = nil end       -- (the plugin counts too: a no)
  end
  if find then stepFind(dt) end
  local t = trip
  if not t then return end
  if t.retry then t.retry = t.retry > dt and t.retry - dt or nil end
  if not depart() and trip == t then
    t.left = t.left - dt
    if t.left <= 0 then
      trip = nil
      log('W', 'beamngEarth', 'BeamMP: the trip to ' .. t.what .. ' is off: the world did not get ready')
    end
  end
end

function M.reset()
  trip, question, texts, find, offered, lastServer = nil, nil, {}, nil, false, nil
end

-- (tests, the dev tools)
function M.state() return { trip = trip, question = question, find = find } end

return M
