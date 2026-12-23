-- Controlled non-blocking socket backpressure; no engine or live network.
local T = dofile((arg[0]:match('^(.*)[/\\]') or '.') .. '/testlib.lua')
local framing = require('beamngEarth/framing')
jsonEncode = function(msg) return msg.payload end
jsonDecode = function() return {} end

local mode, peers
package.preload.socket = function()
  return { tcp = function()
    local c = { wire = '', calls = 0 }
    peers[#peers + 1] = c
    function c:settimeout() end
    function c:setoption() end
    function c:connect() return 1 end
    function c:getpeername() return '127.0.0.1', 47613 end
    function c:close() self.closed = true end
    function c:receive()
      local data = mode.incoming or ''
      mode.incoming = nil
      return nil, 'timeout', data
    end
    function c:send(data, first, last)
      self.calls = self.calls + 1
      first, last = first or 1, last or #data
      if mode.error then return nil, mode.error, first - 1 end
      local n = math.min(last - first + 1, mode.allow)
      if mode.allow ~= math.huge then mode.allow = mode.allow - n end
      self.wire = self.wire .. data:sub(first, first + n - 1)
      if first + n - 1 == last then return last end
      return nil, 'timeout', first + n - 1
    end
    return c
  end }
end

local function fresh(allow, beforeHello)
  mode, peers = { allow = allow }, {}
  package.loaded['beamngEarth/net'] = nil
  local net = require('beamngEarth/net')
  net.CHECK = false      -- (test_net_server.lua: the question before the hello)
  local events = net.update(0)
  T.check(net.isConnected(), 'fixture connects')
  if not beforeHello then net.serverHello(nil, nil) end
  return net, events[1]
end

do
  local net, oldEvent = fresh(math.huge, true)
  mode.incoming = framing.encode('old hello')
  local oldHello = net.update(0)[1]
  net.close()
  local newEvent = net.update(0)[1]
  T.check(not net.isCurrent(oldEvent) and net.isCurrent(newEvent), 'queued connect event belongs to its transport')
  net.serverHello('server-A', 'old-owner', oldHello)
  local session, id = net.lease()
  T.check(not net.isReady() and session == 'server-A' and id == 'old-owner', 'delayed old hello retains ownership without unlocking new transport')
  mode.incoming = framing.encode('new hello')
  local newHello = net.update(0)[1]
  net.serverHello('server-A', 'current-owner', newHello)
  T.check(net.isReady(), 'current transport hello unlocks world requests')
  net.serverHello('server-A', 'stale-owner', oldHello)
  session, id = net.lease()
  T.check(id == 'current-owner', 'old hello cannot overwrite an established replacement')
  net.close()
end

do
  local net = fresh(math.huge, true)
  T.check(not net.isReady() and not net.send({type='pose',payload='premature'}), 'pose blocked before hello')
  T.check(net.send({type='hello',payload='hello'}), 'hello allowed before handshake completes')
  net.serverHello('server-A', 'ownership-token')
  T.check(net.isReady() and net.send({type='pose',payload='ready'}), 'world traffic follows server hello')
  net.close()
  net.update(0)
  T.check(not net.isReady() and not net.send({type='pose',payload='premature again'}), 'reconnect needs a fresh handshake')
  net.close()
end

do
  local net = fresh(3)
  net.setProfiling(true)
  local a, b = 'first payload', 'second payload'
  T.check(net.send({payload=a}), 'partial frame accepted')
  T.check(net.send({payload=b}), 'later frame queued behind partial frame')
  T.check(net.profileState().queuedBytes == #a + #b + 8 - 3, 'unsent bytes include partial head')
  T.check(net.profileState().retainedBytes == #a + #b + 8, 'retained bytes include sent prefix')
  mode.allow = math.huge
  net.update(0)
  T.check(peers[1].wire == framing.encode(a) .. framing.encode(b), 'partial writes preserve exact FIFO framing')
  T.check(net.profileState().queuedMessages == 0 and net.profileState().retainedBytes == 0, 'drained frames released')
  T.check(net.profileState().sentBytes == #a + #b + 8, 'partial send accounting')
  net.close()
end

do
  local net = fresh(30)
  net.serverHello('server-A', 'ownership-token')
  net.MAX_SEND_BYTES = 64
  net.send({payload=string.rep('a', 40)})
  T.check(not net.send({payload=string.rep('b', 20)}), 'cap counts retained prefix, not only unsent bytes')
  T.check(not net.isConnected(), 'overflow closes transport')
  T.check(net.profileState().retainedBytes == 0, 'overflow releases queue strings')
  local events = net.update(0)
  T.check(#events == 1 and events[1].type == '_disconnected', 'one disconnect event')
  mode.allow = math.huge
  net.update(2)
  local session, id = net.lease()
  T.check(session == 'server-A' and id == 'ownership-token', 'ownership survives reconnect')
  T.check(#peers == 2 and peers[2].wire == '', 'new stream receives no previous partial-frame tail')
  net.close()
end

do
  local net = fresh(0)
  net.MAX_SEND_MESSAGES = 2
  T.check(net.send({payload='one'}) and net.send({payload='two'}), 'bounded queue accepts two')
  T.check(not net.send({payload='three'}), 'message count bounded independently of bytes')
  T.check(not net.isConnected(), 'message cap closes blocked transport')
  net.close()
end

do
  local net = fresh(math.huge)
  net.SEND_BYTES_PER_FRAME, net.SEND_CALLS_PER_FRAME = 16, 2
  net.update(0)
  local payload = string.rep('x', 96)
  net.send({payload=payload})
  local initial = #peers[1].wire
  net.send({payload='end'})
  T.check(initial == 16 and #peers[1].wire == initial, 'send calls share one frame byte budget')
  for _ = 1, 10 do
    local bytes, calls = #peers[1].wire, peers[1].calls
    net.update(0)
    T.check(#peers[1].wire - bytes <= 16 and peers[1].calls - calls <= 2, 'bounded work per update')
  end
  T.check(peers[1].wire == framing.encode(payload) .. framing.encode('end'), 'frame budgeting does not truncate data')
  net.close()
end

do
  local net = fresh(0)
  local a, b = net.send({payload='blocked'}), nil
  mode.error = 'closed'
  b = net.send({payload='next'})
  T.check(a and not b, 'send reports a transport failure')
  T.check(net.profileState().retainedBytes == 0, 'fatal send clears backlog')
  net.close()
end

do
  local net = fresh(math.huge)
  local frames = framing.newReassembler()
  local accepted = true
  for i = 1, 10000 do
    if i % 20 == 0 then net.update(0) end
    accepted = net.send({payload=tostring(i)}) and accepted
  end
  net.update(0)
  frames:feed(peers[1].wire)
  local ordered = true
  for i = 1, 10000 do ordered = frames:pop() == tostring(i) and ordered end
  T.check(accepted and ordered and frames:pop() == nil, '10,000 frames delivered in order')
  T.check(net.profileState().queuedBytes == 0 and net.profileState().retainedBytes == 0, 'no queue retained after soak')
  net.close()
end

-- a server that does not read for hours: the poses and questions do not pile up, what must arrive does, in order
do
  local enc = jsonEncode
  jsonEncode = function(m)
    local g = {}
    for _, s in ipairs(m.slotsGone or {}) do g[#g + 1] = s end
    return m.type .. ':' .. tostring(m.anchorId) .. ':' .. tostring(m.n) .. ':' .. table.concat(g, ',')
  end
  local net = fresh(5)                     -- (5 bytes of the first pose go out, then nothing)
  net.send({ type = 'pose', anchorId = 1, n = 0, slotsGone = { 'a' } })
  net.update(0)
  local peak = 0
  for i = 1, 20000 do
    net.send({ type = 'pose', anchorId = i <= 10000 and 1 or 2, n = i, slotsGone = i % 5000 == 0 and { 's' .. i } or nil })
    net.send({ type = 'perf_log', n = i })
    if i % 4000 == 0 then net.send({ type = 'commit_anchor', n = i }) end
    if i % 100 == 0 then net.update(0) end
    peak = math.max(peak, net.profileState().queuedMessages)
  end
  T.check(net.isConnected() and #peers == 1, '2.8 hours of poses unread: still the same connection')
  T.check(peak <= net.MAX_SEND_MESSAGES and net.profileState().droppedMessages > 0, 'the queue stays bounded: ' .. peak)
  mode.allow = math.huge
  for _ = 1, 100 do net.update(0) end
  local frames, got = framing.newReassembler(), {}
  frames:feed(peers[1].wire)
  while true do local p = frames:pop(); if not p then break end; if not p:find('^perf') then got[#got + 1] = p end end
  T.check(table.concat(got, ' ') == 'pose:1:0:a commit_anchor:nil:4000: commit_anchor:nil:8000: pose:1:10000:s5000,s10000 '
    .. 'commit_anchor:nil:12000: commit_anchor:nil:16000: pose:2:20000:s15000,s20000 commit_anchor:nil:20000:'
    , 'what must arrive did, the newest pose of each origin, no slot lost: ' .. table.concat(got, ' '))
  T.check(not frames.err and net.profileState().retainedBytes == 0, 'the partly sent frame stayed whole')
  net.close()
  jsonEncode = enc
end

-- a question given up before it went out is told to whoever waits for its id (a search field, the map's layers, Nearest)
do
  local enc = jsonEncode
  jsonEncode = function(m) return m.type .. ':' .. tostring(m.id) end
  local net = fresh(0)
  for _, kind in ipairs({ 'geocode', 'plants', 'stations', 'debug_map', 'cache_map' }) do net.send({ type = kind, id = 7 }) end
  net.send({ type = 'where', id = 8 })
  for i = 1, net.MAX_SEND_MESSAGES do net.send({ type = 'commit_anchor', id = i }); if net.profileState().droppedMessages > 0 then break end end
  local told = {}
  for _, e in ipairs(net.update(0)) do if e.type == '_dropped' then told[#told + 1] = e.kind .. e.id end end
  T.check(table.concat(told, ' ') == 'geocode7 plants7 stations7 debug_map7 cache_map7', 'given up: told by kind and id: '
    .. table.concat(told, ' '))
  net.close()
  jsonEncode = enc
end

T.done('test_net_backpressure')
