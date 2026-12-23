-- luajit mod/tests/test_net_server.lua  (net.lua: which port and whose server, server/serverport.py. The file in our user
-- folder, a stale one, another game folder's server, another program, an older app, -bngeport, the menu's question)
local T = dofile((arg[0]:match('^(.*)[/\\]') or '.') .. '/testlib.lua')
local framing = require('beamngEarth/framing')
local MINE, OTHER = string.rep('a1', 16), string.rep('b2', 16)

jsonEncode = function(m) return '{"type":"' .. m.type .. '"}' end
jsonDecode = function(s)
  local ty = s:match('"type":"([%w_]+)"')
  if not ty then return nil end
  return { type = ty, folder = s:match('"folder":"(%a+)"'), id = s:match('"id":"(%x+)"'), serverId = s:match('"serverId":"(%x+)"'),
    protocol = tonumber(s:match('"protocol":(%d+)') or nil) }
end

-- listeners[port] = function(type, conn) -> bytes to answer or nil; log: every message sent, by port
local listeners, log, file, conns
package.loaded.socket = { tcp = function()
  local c = { inbox = '', said = {} }
  conns[#conns + 1] = c
  function c:settimeout() end
  function c:setoption() end
  function c:close() self.closed = true end
  function c:connect(_, port)
    self.port = port
    if listeners[port] then return 1 end
    return nil, 'connection refused'
  end
  function c:getpeername() return '127.0.0.1', self.port end
  function c:send(d)
    local ty = d:sub(5):match('"type":"([%w_]+)"')
    self.said[#self.said + 1] = ty
    log[#log + 1] = self.port .. ' ' .. ty
    self.inbox = self.inbox .. ((listeners[self.port] or function() end)(ty, self) or '')
    return #d
  end
  function c:receive()
    local d = self.inbox
    self.inbox = ''
    if self.gone then return nil, 'closed', d end
    return nil, 'timeout', d
  end
  return c
end }
readFile = function(p) return p == '/temp/beamngEarth/server.json' and file or nil end

local function F(s) return framing.encode(s) end
local function new(id)
  return function(ty)
    if ty == 'server_who' then return F('{"type":"server_here"' .. (id and ',"id":"' .. id .. '"' or '') .. '}') end
    if ty == 'hello' then return F('{"type":"hello","protocol":4' .. (id and ',"serverId":"' .. id .. '"' or '') .. '}') end
  end
end
local function old(ty) if ty == 'hello' then return F('{"type":"hello","protocol":4}') end end
local function ad(port, id) return '{"port": ' .. port .. ', "id": "' .. id .. '"}' end

local net
local function fresh(args)
  listeners, log, conns, file = {}, {}, {}, nil
  Engine = { getStartingArgs = function() return args or {} end }
  package.loaded['beamngEarth/net'] = nil
  net = require('beamngEarth/net')
end
local function run(s)
  local ev = {}
  for _ = 1, math.floor(s / 0.1 + 0.5) do
    for _, m in ipairs(net.update(0.1)) do ev[#ev + 1] = m.type end
  end
  return table.concat(ev, ' ')
end
local function said(what) for _, l in ipairs(log) do if l == what then return true end end return false end

fresh(); file = ad(47613, MINE); listeners[47613] = new(MINE)
T.check(run(1) == '_connected' and net.isConnected() and net.PORT == 47613, 'our server on the usual port')
T.check(not said('47613 hello'), '... asked first, the real hello is core.lua\'s')

fresh(); file = ad(50123, MINE); listeners[50123], listeners[47613] = new(MINE), new(OTHER)
T.check(run(1) == '_connected' and net.PORT == 50123, 'the port our file names, another folder\'s server on the usual one')
T.check(not said('47613 server_who'), '... which is not even asked')

fresh(); listeners[47613] = new(OTHER)
T.check(run(20) == '' and net.state() ~= 'connected' and not net.everConnected(), 'no file: another folder\'s server is not ours')
T.check(not said('47613 hello') and tostring(net.lastError):find('another game folder', 1, true), '... no hello, and said why')
file = ad(50123, MINE); listeners[50123] = new(MINE)
T.check(run(3) == '_connected' and net.PORT == 50123, 'the app started after the game: found at the next attempt')
conns[#conns].gone = true; listeners[50123] = nil; run(0.2)
file = ad(47613, MINE:reverse()); listeners[47613] = new(MINE:reverse())
T.check(run(3) == '_connected' and net.PORT == 47613, 'the app restarted on another port: followed')

fresh(); file = ad(50123, MINE); listeners[50123] = function() return 'HTTP/1.1 400 Bad Request\r\n\r\n' end
T.check(run(20) == '' and not said('50123 hello') and not net.everConnected(), 'a stale file, another program on its port: left alone')
listeners[47613] = old
T.check(run(8):find('_connected', 1, true) and net.PORT == 47613, '... and an older app on the usual port is still found')

fresh(); file = ad(50123, MINE); listeners[50123] = old
T.check(run(20) == '' and not net.everConnected(), 'an older server is only ever ours on the usual port')

fresh(); listeners[47613] = old
T.check(run(2.5) == '_connected' and net.isConnected(), 'an older app on the usual port')
T.check(#conns == 2 and conns[1].closed and #conns[2].said == 0, '... on a fresh connection, its first hello core.lua\'s')

fresh(); listeners[47613] = function() return nil end
T.check(run(20) == '' and net.state() ~= 'connected', 'a silent program on the usual port is never "connected"')

fresh(); listeners[47613] = new(nil)
T.check(run(1) == '_connected', 'our server that could not write its file: the usual port still works')

fresh(); file = ad(50123, MINE); listeners[50123] = new(nil)
T.check(run(20) == '', '... but only there: no id on another port is not ours')

-- a server too busy to answer in time: its late answers, then a clean connection
fresh(); file = ad(47613, MINE)
local late = {}
listeners[47613] = function(ty, c)
  if late then late[#late + 1] = ty; c.waiting = true; return nil end
  return new(MINE)(ty)
end
run(1.5)
T.check(#late == 2, 'busy: asked, then the bare hello')
late = nil
conns[1].inbox = new(MINE)('server_who') .. new(MINE)('hello')
T.check(run(1) == '_connected' and #conns == 2 and conns[1].closed, '... the late answer leads to a fresh connection')

-- Windows: getpeername answers before the connection is up, the first sends fail
fresh(); file = ad(47613, MINE); listeners[47613] = new(MINE)
do
  local tcp = package.loaded.socket.tcp
  local fails = 3
  package.loaded.socket.tcp = function()
    local c = tcp()
    local send = c.send
    function c:send(d) if fails > 0 then fails = fails - 1; return nil, 'Socket is not connected' end; return send(self, d) end
    return c
  end
  T.check(run(1) == '_connected' and #conns == 1, 'a connection not up yet: waited for, not given up')
  package.loaded.socket.tcp = tcp
end

fresh({ '-bngeport', '47614' }); file = ad(50123, MINE); listeners[47614], listeners[50123] = new(OTHER), new(MINE)
T.check(run(1) == '_connected' and net.PORT == 47614, '-bngeport: that port, whatever the file says')
fresh({ '-bngeport', '47614' }); listeners[47614] = old
T.check(run(2.5) == '_connected', '... an older server there too')

for _, bad in ipairs({ '', 'x', '{"port": 0, "id": "' .. MINE .. '"}', '{"port": 70000, "id": "' .. MINE .. '"}', '{"port": 50123}' }) do
  fresh(); file = bad; run(0.2)
  T.check(net.PORT == 47613, 'a file that says nothing: the usual port: ' .. bad)
end

fresh(); net.setIdle(true); run(100)
T.check(net.menuStatus() == 'checking' and net.menuStatus() == 'checking', 'the menu asks: an attempt now')
run(0.1)
T.check(net.menuStatus() == 'down', '... nobody there')
file = ad(50123, MINE); listeners[50123] = new(MINE)
net.menuStatus(); run(0.3)
T.check(net.menuStatus() == 'up', '... the app started since')

-- another folder's server (GitHub #770): told our folder after a while, once; what it says is shown, never "ours"
local function judged(id, verdict)
  return function(ty)
    if ty == 'server_who' then
      local c = conns[#conns]
      local n = 0
      for _, x in ipairs(c.said) do if x == 'server_who' then n = n + 1 end end
      return F('{"type":"server_here","id":"' .. id .. '"' .. (n > 1 and ',"folder":"' .. verdict .. '"' or '') .. '}')
    end
  end
end
local function count(what) local n = 0; for _, l in ipairs(log) do if l == what then n = n + 1 end end return n end
FS = { getUserPath = function() return 'B:/user/' end }
fresh(); listeners[47613] = judged(OTHER, 'moved')
local ev = run(5)
T.check(ev == '' and count('47613 server_who') == #conns and net.problem() == 'other', 'at first only: it runs, for another folder')
ev = run(20)
T.check(ev == 'user_dir_mismatch' and net.problem() == 'moved' and not net.isConnected(), 'moved: said once, not connected: ' .. ev)
T.check(count('47613 server_who') == #conns + 1 and not said('47613 hello'), '... our folder told once, never a hello')
net.menuStatus(); run(0.3)
T.check(net.menuStatus() == 'moved', '... the menu does not say "not running"')
file = ad(50123, MINE); listeners[50123] = new(MINE)
T.check(run(5) == '_connected' and net.problem() == nil, '... the app started again for our folder: connected')

fresh(); file = nil; listeners[47613] = judged(OTHER, 'unsaved')
ev = run(25)
T.check(ev == 'user_dir_mismatch' and net.problem() == 'other', 'our folder could not be saved: said, never "start it again": ' .. ev)

fresh(); listeners[47613] = judged(OTHER, 'other')
T.check(run(25) == '' and net.problem() == 'other', 'a second game: no message')
listeners[47613] = nil
run(5)
T.check(net.problem() == nil, '... its server gone: not running')

fresh(); listeners[47613] = judged(OTHER, 'same')
T.check(run(25) == '' and not net.isConnected(), 'a program that only says "same folder" is not ours')

fresh(); file = ad(50123, MINE); listeners[50123], listeners[47613] = new(MINE), judged(OTHER, 'moved')
T.check(run(30) == '_connected' and count('47613 server_who') == 0, 'with a server of our own the other one is told nothing')

-- our server's loop standing for a minute (a PC at 100 %): it accepts, and answers all that waits when it is back
for _, stall in ipairs({ 10, 25, 60, 120 }) do
  fresh(); file = ad(50123, MINE)
  local t, open = 0, {}
  listeners[50123] = function(ty, c)
    if t >= stall then return new(MINE)(ty) end
    open[#open + 1] = { c, ty }
    return nil
  end
  while t < stall + 45 and not net.isConnected() do
    run(0.5); t = t + 0.5
    if t >= stall then
      for _, q in ipairs(open) do q[1].inbox = q[1].inbox .. new(MINE)(q[2]) end
      open = {}
    end
  end
  T.check(net.isConnected() and t - stall <= 3, string.format('stood %d s: connected %.1f s after', stall, t - stall))
end

-- slow but alive: every answer 12 s late (longer than one CHECK_S)
do
  fresh(); file = ad(50123, MINE)
  local t, due = 0, {}
  listeners[50123] = function(ty, c) due[#due + 1] = { t + 12, c, ty }; return nil end
  while t < 90 and not net.isConnected() do
    run(0.5); t = t + 0.5
    for i = #due, 1, -1 do
      if t >= due[i][1] then
        if not due[i][2].closed then due[i][2].inbox = due[i][2].inbox .. new(MINE)(due[i][3]) end
        table.remove(due, i)
      end
    end
  end
  T.check(net.isConnected(), 'every answer 12 s late: connected after ' .. t .. ' s')
end

-- another server of ours started while the old one stands: found within seconds, not after its long wait
fresh(); file = ad(50123, MINE); listeners[50123] = function() return nil end
run(40)
file, listeners[50124] = ad(50124, OTHER), new(OTHER)
run(6)
T.check(net.isConnected() and net.PORT == 50124, 'a new server\'s file is followed during a long wait')

for _, port in ipairs({ 47613, 50123 }) do
  fresh(); file = ad(port, MINE); listeners[port] = function() return nil end
  run(4.5)
  T.check(net.problem() == nil, 'silent once: maybe busy')
  run(20)
  T.check(net.problem() == 'stuck' and not net.isConnected(), 'ours, silent again and again: stuck, on ' .. port)
  listeners[port] = nil
  for _, c in ipairs(conns) do c.gone = true end      -- (a process that ends closes its connections)
  run(12)
  T.check(net.problem() == nil, '... ended: not running')
end
fresh(); listeners[47613] = function() return nil end; run(40)
T.check(net.problem() == nil, 'a silent program on the usual port without our file is not called stuck')
fresh(); file = ad(50123, MINE); listeners[50123], listeners[47613] = function() return nil end, judged(OTHER, 'moved'); ev = run(60)
T.check(net.problem() == 'stuck' and ev == ''
  and not said('47613 hello'),
  'ours stuck beside another folder\'s: stuck')
FS = nil

local banner = require('beamngEarth/banner')
for _, p in ipairs({ 'moved', 'other', 'stuck' }) do
  for _, ever in ipairs({ false, true }) do
    local id, level, text = banner.compute({ net = 'disconnected', problem = p, everConnected = ever, attempts = 9 }, 60)
    T.check(id == p and level == 'error' and not text:find('not running', 1, true) and #text > 20, 'the banner: ' .. text)
  end
end
T.check(banner.compute({ net = 'disconnected', attempts = 9 }, 60) == 'noserver', '... and "not running" when none is')
T.done('net_server')
