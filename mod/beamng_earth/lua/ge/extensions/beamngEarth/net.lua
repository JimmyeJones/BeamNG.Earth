-- Non-blocking TCP client for the companion server (docs/V1_SPEC.md "Transport").
-- luasocket with settimeout(0): nothing here ever blocks the frame. Reconnects every 2 s.
-- update() returns the decoded messages of this frame, plus the pseudo-messages
-- {type='_connected'} / {type='_disconnected'} so the caller can (re)sync its state.
-- Decoding is spread over frames (DECODE_BYTES_PER_FRAME): what does not fit waits as raw payloads, in order, for the
-- next frames; the urgent types (setUrgent) are decoded at once, as the caller handles them at once.
-- attempts() / everConnected(): connection attempts since the last connection (the on-screen
-- banner's "reconnecting (attempt n)") and whether this game ever reached the server.

local framing = require('beamngEarth/framing')

local M = {}

-- Which port: the usual one, or the one the app's server names in our own user folder (M.PORT_FILE: it takes another
-- when the usual one cannot be had, server/serverport.py). Read again at every attempt: the app may start before or
-- after the game, and restart on another port. M.PORT is the one in use or tried now.
-- Whatever answers there is asked who it is before anything else is said (checkServer): only the server whose id is in
-- our file is ours, so another game folder's server on the usual port, or a program that got a dead server's port, is
-- left alone. (One that says no id could not write its file: taken on the usual port only.)
-- One of another folder may still be our app's, started for the wrong folder (the game's user folder was moved, GitHub
-- #770): one that keeps answering is told our folder, in the question only, and says what it makes of it (askFolder).
-- M.problem() says it to the player, and that a server of ours runs but does not answer.
-- A server older than that question is known by its answer to a bare hello, on the usual port only.
local USUAL_PORT = 47613
M.HOST, M.PORT = '127.0.0.1', USUAL_PORT
M.PORT_FILE = '/temp/beamngEarth/server.json'
M.CHECK = true               -- (false: no question, the first program that accepts is the server, as before 2026-12-22)
local pinned = false         -- -bngeport: that port only, any BeamNG.Earth server on it, no file read
-- A second game on one PC (tests: two BeamMP players) talks to its own server: BeamNG.drive.exe -bngeport 47614
do
  local ok, args = pcall(function() return Engine.getStartingArgs() end)
  if ok and type(args) == 'table' then
    for i, a in ipairs(args) do
      if a == '-bngeport' and tonumber(args[i + 1]) then M.PORT, pinned = tonumber(args[i + 1]), true end
    end
  end
end
local RECONNECT_S = 2.0
-- Off our level (M.setIdle): the retries back off, RECONNECT_S doubling up to IDLE_MAX_S, while no world server
-- answers. The game with the mod installed and the app closed tried every 2 s on every map, its console full of
-- connection attempts (GitHub #741); our level loaded (setIdle(false)): every RECONNECT_S again, at once.
M.IDLE_MAX_S = 30.0
local idle = false
local wait = RECONNECT_S
local CONNECT_TIMEOUT_S = 2.0
-- no answer to 'server_who' this long: a bare hello (an older server?); no answer to that either: not ours
local HELLO_AFTER_S, CHECK_S = 1.0, 4.0
-- ... twice as long after each silence of our own server's port, up to this. A server whose event loop stands (a PC at
-- 100 %) still accepts connections but says nothing for 10-100 s: dropped after CHECK_S each time, the game never got
-- back in although its server ran (in game, 2026-12-22: "not connected" at every place after the first drop)
M.CHECK_MAX_S = 30.0
local FILE_EVERY_S = 2.0     -- (past CHECK_S: is our file still that server's? a new one is not kept waiting)
local TELL_S = 6.0           -- another folder's server seen this long, ours not: told our folder (ours may still start)
local STUCK_N = 2            -- our file's port taken but silent (CHECK_S) this many times in a row: stuck
local CHECK_DT_MAX = 0.25    -- (a long frame, a level loading, is not a silent server)
local RECV_CHUNK = 65536
local MAX_RECV_PER_FRAME = 64 -- chunks; 4 MiB per frame is plenty for JSON control traffic
-- JSON decoded a frame (bytes of payload), at least one message and 1/DECODE_DIV of those waiting (a lasting backlog
-- drains); update(dt, n) n times as much (core: the loading cover after a teleport), update(dt, true) and 0 / nil: no
-- limit. Every message of a frame
-- was decoded in that frame: up to 4 MiB, inline tile JSON up to ~1 MB a message, the game's decoder ~250 MB/s and the
-- collector stopped while it runs (research 2026-11-11). Rollback: net.DECODE_BYTES_PER_FRAME = 0.
M.DECODE_BYTES_PER_FRAME, M.DECODE_DIV = 512 * 1024, 16
M.MAX_SEND_BYTES, M.MAX_SEND_MESSAGES = 8 * 1024 * 1024, 1024
M.SEND_BYTES_PER_FRAME, M.SEND_CALLS_PER_FRAME = 256 * 1024, 32
-- What waits for a server that does not read (its event loop busy for minutes). The pose goes out twice a second whatever
-- the server does: 1024 of them, ~8 minutes of one, dropped the connection (in game, 2026-12-22, "outgoing queue limit
-- exceeded"). So a snapshot still waiting gives way to the newer one of its kind (a pose keeps the slots the older one
-- let go: slotsGone is an event list, as the server's own merge, host/merge.rs), and at the limits above the oldest
-- questions and log lines go first (nobody waits for their answers minutes later; those who asked ask again). Only what
-- must arrive (commits, releases, settings) can still reach the limits: then the connection starts afresh, and the
-- hello's snapshot settles what was lost.
M.REPLACES = { pose = true, peers = true }
M.EXPENDABLE = { perf_log = true, perf_summary = true, ground = true, air_traffic = true, place_previews = true,
  map_tiles = true, preload_place = true, cache_map = true, debug_map = true, places = true, towns = true,
  place_details = true, geocode = true, where = true, server_list = true, plants = true, stations = true,
  space_clouds_req = true, globe_req = true, share_in = true }

-- ... of these a search field, a panel or the station finder waits for the answer by its id: one given up here is told to
-- core as { type = '_dropped', kind, id } (it answers "no answer", so the page says so or asks again). The others ask
-- again by themselves (share_in: server mpshare.ASSEMBLE_S).
M.ANSWERED = { geocode = true, plants = true, stations = true, debug_map = true, cache_map = true }

local socket = nil
local sock = nil
local state = 'disconnected' -- 'disconnected' | 'connecting' | 'checking' | 'connected'
local tryUsual = false       -- the file's port did not answer as ours: the usual one next, in turn (an older app there)
local fileId = nil           -- the id in the file at the last attempt
local known = false          -- the server on M.PORT just answered a bare hello: connect again, without asking
local saidHello = false      -- (this check's bare hello went out)
local clock = 0              -- s of update
local filePort = nil         -- the port in the file at the last attempt
local answered, asked = false, false     -- (this check: anything of ours was said back; our folder was told)
local silent = 0             -- checks in a row without an answer on our file's port
local foreign = {}           -- the other folder's server seen: id, since (clock), verdict (its 'folder')
local trouble = {}           -- by port: 'stuck', 'moved' or 'other', what the last attempt there found
local fileAt = 0             -- (clock: our file read again while a check lasts)
local poked = nil            -- (menuStatus: attempts when it asked for one)
local timer = RECONNECT_S    -- first attempt happens on the first update
local rx = framing.newReassembler()
local outQueue = {}          -- encoded frames waiting to be sent
local outInfo = {}           -- ... each one's {kind, key, slotsGone} (REPLACES, EXPENDABLE), or false
local outDropped, outReplaced = 0, 0     -- (of this connection: profileState)
local outHead, outTail, outPos, outBytes = 1, 0, 1, 0
local outRetained = 0          -- the partial head frame still retains its already-sent prefix
local sendBytes, sendCalls = 0, 0
local leaseSession, leaseId = nil, nil -- server-issued game ownership; survives transport/level resets
local ready = false          -- hello must complete on this transport before world requests/pose acknowledgements
local generation = 0
local receivedOn = setmetatable({}, { __mode = 'k' }) -- metadata follows queued messages without extending their lifetime
local rawQ, rawH, rawT, rawBytes = {}, 1, 0, 0  -- payloads received, not decoded yet (FIFO)
local urgentTypes = nil                       -- types decoded at once (setUrgent)
local events = {}
-- (update: no garbage a frame when nothing came. The previous events table, when empty, is kept as the next one, and
-- the caller gets NONE: one shared empty result, never written to, so a caller keeping it sees no later messages. A
-- caller that writes it anyway (rawset) gets it replaced at the next empty update. Its guard is net's own: a
-- protected metatable (__metatable: getmetatable gives false, setmetatable is refused) kept here, and each
-- replacement made from this one, never from what the old result carries, tq263 r263d.)
local spare = nil
local NONE_MT = { __newindex = function() error('net.update: the empty result is read-only', 2) end,
  __metatable = false }
local NONE = setmetatable({}, NONE_MT)
local profiling = false
local profile = { receivedBytes = 0, sentBytes = 0, errors = 0, connectionAttempts = 0 }
local attempts = 0           -- connection attempts since the last successful connection
local everConnected = false

M.lastError = nil

-- The message type of a payload as the server writes it ({"type":"name",... first: protocol.py json.dumps of dicts
-- that start with it), or nil (then it simply waits its turn).
local function peekType(payload)
  if payload:sub(1, 9) ~= '{"type":"' then return nil end
  local e = payload:find('"', 10, true)
  if not e or e > 80 then return nil end
  return payload:sub(10, e - 1)
end

local function decodeInto(payload, out)
  local msg = jsonDecode(payload, 'beamngEarth/net')
  if type(msg) == 'table' then
    receivedOn[msg] = generation
    out[#out + 1] = msg
  end
end

-- The waiting payloads into out, in order, while within limit bytes (and at least minN of them).
local function decodeWaiting(out, limit, minN)
  local done, bytes = 0, 0
  while rawH <= rawT do
    local p = rawQ[rawH]
    if done >= minN and bytes + #p > limit then break end
    done, bytes = done + 1, bytes + #p
    rawQ[rawH], rawH, rawBytes = nil, rawH + 1, rawBytes - #p
    decodeInto(p, out)
  end
  if rawH > rawT then rawQ, rawH, rawT, rawBytes = {}, 1, 0, 0 end
  return bytes
end

local function closeSocket(err)
  if profiling and err and err ~= 'closed' then profile.errors = profile.errors + 1 end
  -- what this transport received is decoded before its disconnect, in order (as when every frame decoded it all)
  if rawH <= rawT then decodeWaiting(events, math.huge, 0) end
  if sock then pcall(sock.close, sock) end
  local wasConnected = state == 'connected'
  sock, state, timer = nil, 'disconnected', 0
  ready = false
  rx:reset()
  outQueue, outInfo, outHead, outTail, outPos, outBytes = {}, {}, 1, 0, 1, 0
  outRetained = 0
  M.lastError = err
  if wasConnected then
    -- (the transport it ends: queued behind tiles, it can be handled after the next connection began, isCurrent)
    local event = { type = '_disconnected', error = err }
    receivedOn[event] = generation
    events[#events + 1] = event
  end
end

-- The port and id our app's server wrote in our user folder, or nil.
local function portFile()
  local text
  local read = rawget(_G, 'readFile')
  if read then
    local ok, t = pcall(read, M.PORT_FILE)
    if ok and type(t) == 'string' then text = t end
  end
  if not text or text == '' then return nil end
  local port, id = tonumber(text:match('"port"%s*:%s*(%d+)')), text:match('"id"%s*:%s*"(%x+)"')
  if not (port and id and port > 0 and port < 65536 and #id == 32) then return nil end
  return port, id
end

local function choosePort()
  if pinned then return end
  local port, id = portFile()
  if id ~= fileId then fileId, tryUsual, silent, trouble = id, false, 0, {} end
  filePort = port
  M.PORT = (port and not tryUsual) and port or USUAL_PORT
end

-- An attempt that did not end at our server.
local function missed(err, what)
  known = false
  trouble[M.PORT] = what
  tryUsual = not tryUsual
  closeSocket(err)
end

local function connectedEvent()
  generation, ready = generation + 1, false
  outReplaced, outDropped = 0, 0
  local event = { type = '_connected' }
  receivedOn[event] = generation
  events[#events + 1] = event
end

local function connected()
  state = 'connected'
  M.lastError = nil
  attempts, everConnected, wait = 0, true, RECONNECT_S
  tryUsual, known = false, false
  silent, foreign, trouble = 0, {}, {}
  connectedEvent()
end

-- The transport is up: ours at once (known, or no check), else asked who it is.
local function opened()
  pcall(sock.setoption, sock, 'tcp-nodelay', true)
  if known or not M.CHECK then connected(); return end
  -- (Windows: getpeername can succeed before the connection is up, the send then fails: still connecting)
  if not sock:send(framing.encode('{"type":"server_who"}')) then return end
  state, timer, saidHello, answered, asked = 'checking', 0, false, false, false
end

-- One answer while checking: true ours, false not ours, 'again' ours, on a new connection (its bare hello already
-- made this one a game's), nil no answer to the question (an older server's broadcasts).
local function judge(msg)
  local id
  if msg.type == 'server_here' then id = msg.id
  elseif msg.type == 'hello' and type(msg.protocol) == 'number' then id = msg.serverId
  else return nil end
  if not pinned then
    if type(id) == 'string' then
      local _, mine = portFile()
      if id ~= mine then return false end
    elseif M.PORT ~= USUAL_PORT then return false end
  end
  return saidHello and 'again' or true
end

-- The game's own user folder, as core.lua's hello says it.
local function userPath()
  local ok, p = pcall(function() return FS:getUserPath() end)
  return ok and type(p) == 'string' and p ~= '' and p or nil
end

-- Another folder's server answered. Told our folder when it has been the only one for TELL_S: true, its answer is
-- waited for. It keeps its own id: nothing it says makes it ours.
local function askFolder(msg)
  if type(msg.id) ~= 'string' or msg.type ~= 'server_here' then return false end
  if foreign.id ~= msg.id then foreign = { id = msg.id, since = clock } end
  if asked then
    if msg.folder == 'same' then foreign = {}; return false end   -- (our file is being written, or was emptied away)
    -- ('unsaved': as 'moved', but the server could not save our folder: starting it again would not help)
    local unsaved = msg.folder == 'unsaved'
    foreign.verdict = msg.folder == 'moved' and 'moved' or 'other'
    if foreign.verdict == 'moved' or unsaved then
      events[#events + 1] = { type = 'user_dir_mismatch', game = userPath(), server = "another game folder",
        unsaved = unsaved or nil }
    end
    return false
  end
  if foreign.verdict or silent > 0 or clock - foreign.since < TELL_S then return false end
  local path = userPath()
  if not path or not sock:send(framing.encode(jsonEncode({ type = 'server_who', userPath = path }))) then return false end
  asked, timer = true, 0
  return true
end

local function checkServer(dt)
  local data, err, partial = sock:receive(RECV_CHUNK)
  rx:feed(data or partial)
  while true do
    local payload = rx:pop()
    if not payload then break end
    local okD, msg = pcall(jsonDecode, payload, 'beamngEarth/net')
    if not okD or type(msg) ~= 'table' then missed('not a BeamNG.Earth server on port ' .. tostring(M.PORT)); return end
    local v = judge(msg)
    if v ~= nil then answered = true end
    if v == false and askFolder(msg) then return end
    if v == true then connected(); return end    -- (what came behind it stays in rx for receive)
    if v == 'again' then
      closeSocket(nil)
      known, timer = true, math.huge
      return
    end
    if v == false then 
      if M.PORT == filePort then silent = 0 end
      missed("another game folder's BeamNG.Earth server on port " .. tostring(M.PORT),
        foreign.id and (foreign.verdict or 'other') or nil)
      return
    end
  end
  if rx.err or (err and err ~= 'timeout') then
    missed('not a BeamNG.Earth server on port ' .. tostring(M.PORT) .. ' (' .. tostring(rx.err or err) .. ')')
    return
  end
  timer = timer + math.min(dt, CHECK_DT_MAX)
  local own = pinned or M.PORT == filePort
  if own and timer > CHECK_S and clock >= fileAt then
    fileAt = clock + FILE_EVERY_S
    if not pinned then
      local _, id = portFile()
      if id ~= fileId then missed('another BeamNG.Earth server started'); return end
    end
  end
  if timer >= (own and math.min(M.CHECK_MAX_S, CHECK_S * 2 ^ silent) or CHECK_S) then
    local ours = own and not answered
    if ours then silent = silent + 1 end
    missed('no BeamNG.Earth server answers on port ' .. tostring(M.PORT),
      ours and not pinned and silent >= STUCK_N and 'stuck' or nil)
  elseif timer >= HELLO_AFTER_S and not saidHello then
    saidHello = true
    local ok, e = sock:send(framing.encode('{"type":"hello","protocol":4}'))
    if not ok then missed('send: ' .. tostring(e)) end
  end
end

local function startConnect()
  if profiling then profile.connectionAttempts = profile.connectionAttempts + 1 end
  attempts = attempts + 1
  if not known then choosePort() end
  socket = socket or require('socket')
  sock = socket.tcp()
  sock:settimeout(0)
  -- A non-blocking connect returns nil,'timeout' while in progress. luasocket turns the
  -- master into a tcp{client} even then (no second connect() call is possible), so
  -- completion is detected with getpeername() in pollConnect().
  local ok, err = sock:connect(M.HOST, M.PORT)
  if ok then
    state, timer = 'connecting', 0
    opened()
  elseif err == 'timeout' or err == 'Operation already in progress' then
    state, timer = 'connecting', 0
  else
    missed(err)
  end
end

local function pollConnect(dt)
  if sock:getpeername() then
    opened()
    if state ~= 'connecting' then return end
  end
  timer = timer + dt
  if timer >= CONNECT_TIMEOUT_S then
    if pinned or M.PORT == filePort then silent = 0 end
    missed('connect timeout / refused')
  end
end

local function flush()
  while sock and outHead <= outTail and sendBytes > 0 and sendCalls > 0 do
    local data = outQueue[outHead]
    local stop = math.min(#data, outPos + sendBytes - 1)
    local last, err, partialLast = sock:send(data, outPos, stop)
    sendCalls = sendCalls - 1
    local sent = math.max(0, (last or partialLast or (outPos - 1)) - outPos + 1)
    outPos, outBytes, sendBytes = outPos + sent, outBytes - sent, sendBytes - sent
    if profiling then profile.sentBytes = profile.sentBytes + sent end
    if outPos > #data then
      outRetained = outRetained - #data
      outQueue[outHead], outInfo[outHead], outHead, outPos = nil, nil, outHead + 1, 1
      if outHead > outTail then outQueue, outInfo, outHead, outTail = {}, {}, 1, 0 end
    end
    if not last and err ~= 'timeout' then
      closeSocket('send: ' .. tostring(err))
      return
    end
    if not last then return end -- kernel buffer full; preserve the partial frame and FIFO
  end
end

local function receive(out, limit, spent)
  local closeErr = nil
  for _ = 1, MAX_RECV_PER_FRAME do
    local data, err, partial = sock:receive(RECV_CHUNK)
    if profiling then profile.receivedBytes = profile.receivedBytes + #(data or partial or "") end
    rx:feed(data or partial)
    -- 'timeout' = drained for this frame. Anything else ('closed', 'connection reset by
    -- peer', ...) is fatal; luasocket keeps returning it, so the socket must be closed.
    if err and err ~= 'timeout' then closeErr = err; break end
    if not data then break end
  end
  -- decode before closing: closeSocket() resets the reassembler, and the server's last
  -- frames (e.g. an anchor_error) may have arrived together with the close
  local closing = rx.err ~= nil or closeErr ~= nil
  while true do
    local payload = rx:pop()
    if not payload then break end
    if rawH > rawT and (spent == 0 or spent + #payload <= limit) then
      spent = spent + #payload           -- (nothing waits and it fits: decoded now, as always)
      decodeInto(payload, out)
    else
      local ty = peekType(payload)
      if urgentTypes and ty and urgentTypes[ty] then
        decodeInto(payload, out)         -- (the caller handles it at once, ahead of its own queue: decoded at once too)
      else
        rawT = rawT + 1
        rawQ[rawT], rawBytes = payload, rawBytes + #payload
      end
    end
  end
  if closing and rawH <= rawT then decodeWaiting(out, math.huge, 0) end
  if rx.err then
    closeSocket(rx.err)
  elseif closeErr then
    closeSocket(closeErr == 'closed' and 'closed by server' or ('receive: ' .. tostring(closeErr)))
  end
end

-- Off our level (true): the reconnects back off up to IDLE_MAX_S; false: every RECONNECT_S, the next one at once.
function M.setIdle(on)
  on = on and true or false
  if on == idle then return end
  idle = on
  if not on then
    wait = RECONNECT_S
    if state == 'disconnected' then timer = RECONNECT_S end
  end
end

-- The message types decoded at once even while others wait (core: its urgent types, handled ahead of its queue).
function M.setUrgent(types) urgentTypes = types end

-- Payloads received and not decoded yet: count, bytes.
function M.decodeBacklog() return rawT - rawH + 1, rawBytes end

-- Call once per frame. Returns an array of messages (may be empty). unlimited: decode everything received.
function M.update(dt, unlimited)
  sendBytes, sendCalls = M.SEND_BYTES_PER_FRAME, M.SEND_CALLS_PER_FRAME
  clock = clock + dt
  if state == 'disconnected' then
    timer = timer + dt
    if timer >= (idle and wait or RECONNECT_S) then
      if idle then wait = math.min(M.IDLE_MAX_S, wait * 2) end
      startConnect()
    end
  elseif state == 'connecting' then
    pollConnect(dt)
  elseif state == 'checking' then
    checkServer(dt)
  end
  -- connect/disconnect events come before this frame's messages, a disconnect raised
  -- while receiving comes after them
  local out = events
  events, spare = spare or {}, nil
  local limit = M.DECODE_BYTES_PER_FRAME
  if not limit or limit <= 0 or unlimited == true then limit = math.huge
  elseif type(unlimited) == 'number' then limit = limit * unlimited end    -- (core: the loading cover's larger share)
  -- what waits from earlier frames first, in order
  local spent = 0
  if rawH <= rawT then spent = decodeWaiting(out, limit, math.ceil((rawT - rawH + 1) / M.DECODE_DIV)) end
  if state == 'connected' then
    flush()
    if sock then receive(out, limit, spent) end
  end
  if #events > 0 then
    for _, e in ipairs(events) do out[#out + 1] = e end
    events = {}
  end
  if #out == 0 then
    spare = out
    -- (a caller that filled NONE anyway, rawset passing __newindex: a fresh one, so the write never reaches a later
    -- frame's result; one next() a frame, no table)
    if next(NONE) ~= nil then NONE = setmetatable({}, NONE_MT) end
    return NONE
  end
  return out
end

-- Takes frame i out of the queue (never one partly sent).
local function unqueue(i)
  local n = #outQueue[i]
  for k = i, outTail - 1 do outQueue[k], outInfo[k] = outQueue[k + 1], outInfo[k + 1] end
  outQueue[outTail], outInfo[outTail], outTail = nil, nil, outTail - 1
  outBytes, outRetained = outBytes - n, outRetained - n
end

-- Pure: slotsGone `old` then `new`, joined (nil when neither has any).
local function joinSlots(old, new)
  if type(old) ~= 'table' or next(old) == nil then return new end
  local out = {}
  for _, g in ipairs(old) do out[#out + 1] = g end
  for _, g in ipairs(type(new) == 'table' and new or {}) do out[#out + 1] = g end
  return out
end

-- The waiting message of msg's kind (and anchor: another anchor's position is in another frame) goes, msg replacing it.
local function replaceOlder(msg, info)
  for i = outTail, outHead, -1 do
    local q = outInfo[i]
    if q and q.kind == info.kind then
      if q.key == info.key and not (i == outHead and outPos > 1) then
        if q.slots then msg.slotsGone = joinSlots(q.slots, msg.slotsGone) end
        unqueue(i)
        outReplaced = outReplaced + 1
      end
      return
    end
  end
end

local function over(n)
  return outRetained + n > M.MAX_SEND_BYTES or outTail - outHead + 1 >= M.MAX_SEND_MESSAGES
end

-- Room for n bytes more: the oldest expendable frames dropped, down to three quarters of the limits (not one search of
-- the queue a message while the server stands).
local function makeRoom(n)
  local i = outHead + (outPos > 1 and 1 or 0)
  while i <= outTail and (outRetained + n > 0.75 * M.MAX_SEND_BYTES
      or outTail - outHead + 1 >= 0.75 * M.MAX_SEND_MESSAGES) do
    local q = outInfo[i]
    if q and M.EXPENDABLE[q.kind] then
      unqueue(i)
      outDropped = outDropped + 1
      if q.id ~= nil then events[#events + 1] = { type = '_dropped', kind = q.kind, id = q.id } end
    else i = i + 1 end
  end
end

-- Queue a message table; returns false when not connected (the message is dropped).
function M.send(msg)
  if state ~= 'connected' then return false end
  if not ready and msg.type ~= 'hello' then return false end
  local kind, info = msg.type, false
  if M.REPLACES[kind] then
    info = { kind = kind, key = msg.anchorId }
    if outHead <= outTail then replaceOlder(msg, info) end
    info.slots = msg.slotsGone
  elseif M.EXPENDABLE[kind] then info = { kind = kind, id = M.ANSWERED[kind] and msg.id or nil } end
  local data = framing.encode(jsonEncode(msg))
  if over(#data) then makeRoom(#data) end
  if over(#data) then
    if info and M.EXPENDABLE[kind] then outDropped = outDropped + 1; return false end
    closeSocket('outgoing queue limit exceeded')
    return false -- reconnect's complete ownership snapshot reconciles any dropped acknowledgements
  end
  outTail = outTail + 1
  outQueue[outTail], outInfo[outTail], outBytes = data, info, outBytes + #data
  outRetained = outRetained + #data
  flush()
  return state == 'connected'
end

function M.isCurrent(msg) return not receivedOn[msg] or receivedOn[msg] == generation end
function M.serverHello(session, id, msg)
  if msg and not M.isCurrent(msg) then
    -- A hello decoded on the previous transport can still name the lease of its queued objects.
    -- Keep that identity for the next snapshot, but never make a newer transport ready with it.
    if not ready then leaseSession, leaseId = session, id end
    return false
  end
  leaseSession, leaseId, ready = session, id, true
  return true
end
function M.lease() return leaseSession, leaseId end
function M.isReady() return state == 'connected' and ready end

function M.setProfiling(on)
  on = on == true
  if on ~= profiling then profile = { receivedBytes = 0, sentBytes = 0, errors = 0, connectionAttempts = 0 } end
  profiling = on
end

function M.profileState()
  local out = { state = state, endpoint = M.HOST .. ":" .. tostring(M.PORT), enabled = profiling,
    queuedBytes = outBytes, retainedBytes = outRetained, queuedMessages = outTail - outHead + 1,
    replacedMessages = outReplaced, droppedMessages = outDropped }
  for k, v in pairs(profile) do out[k] = v end
  return out
end

function M.state() return state == 'checking' and 'connecting' or state end
-- Why there is no connection though a server runs: 'stuck' (ours, it does not answer), 'moved' (our app's, for another
-- user folder; its next start uses this game's), 'other' (another game's), or nil.
function M.problem()
  if state == 'connected' then return nil end
  local usual, file = trouble[USUAL_PORT], filePort and trouble[filePort]
  if usual == 'stuck' or file == 'stuck' then return 'stuck' end
  return usual or file or nil
end
-- The main menu's tile: 'up', 'down', a problem() or 'checking' (an attempt under way: ask again in a moment). A server not
-- connected is tried at once, not at the backed-off time; never a wait here.
function M.menuStatus()
  if state == 'connected' then poked = nil; return 'up' end
  if state == 'checking' and M.problem() == 'stuck' then return 'stuck' end     -- (a long wait for its answer)
  if state ~= 'disconnected' or known then return 'checking' end
  if poked and attempts > poked then poked = nil; return M.problem() or 'down' end
  if not poked then poked, timer = attempts, math.huge end
  return 'checking'
end
function M.isConnected() return state == 'connected' end
function M.attempts() return attempts end
function M.everConnected() return everConnected end

function M.close()
  closeSocket('closed')
  events = {}
  timer = RECONNECT_S
  tryUsual, known = false, false
  silent, foreign, trouble = 0, {}, {}
end

return M
