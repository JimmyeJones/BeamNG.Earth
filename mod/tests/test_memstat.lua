-- luajit mod/tests/test_memstat.lua (memstat.lua: memory and object counts for the perf minute line)
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
dofile(dir .. '/stubs.lua')
local S = require('beamngEarth/memstat')
local GB, MB = 1024 ^ 3, 1024 ^ 2

T.check(S.format(nil) == '' and S.format({}) == '', 'nothing: no text')
local t = S.format({ proc = 9.8 * GB, sysUsed = 27.1 * GB, sysTotal = 31.9 * GB, pageInMBs = 12.25, vramUsed = 7.1 * GB,
  farLive = 520, farOld = 3, materials = 812 })
T.check(t == 'memory: game RAM 9.8 GB, system 27.1/31.9 GB, paging in 12.2 MB/s, VRAM 7.1 GB, '
  .. 'far tiles 520 live, 3 old, 812 far materials', 'full line: ' .. t)
T.check(S.format({ vramUsed = 2 * GB }) == 'memory: VRAM 2.0 GB', 'a field alone')
T.check(S.format({ proc = 0 / 0 }) == '', 'NaN left out')

-- with the engine: one call a frame, a sample every EVERY_S, the paging rate between samples; the text itself calls
-- nothing; never the graphics card search or the scene's object list (bug 117: up to 3.7 s in one frame)
local calls, paged, slow = 0, 0, 0
local vram = function() calls = calls + 1; return 6 * GB end
local function engine()
  return { Platform = {
    getMemoryInfo = function(detail) calls = calls + 1
      return { processPhysUsed = 4 * GB, osPhysUsed = 20 * GB, osPhysAvailable = 32 * GB, pagingSupported = detail == true,
        pagingReadBytes = paged } end,
    getGPUAdaptersInfo = function() slow = slow + 1; return { { localUsageBytes = 6 * GB, localBudgetBytes = 7 * GB } } end },
    Render = { getVRAMUsage = function() return vram() end } }
end
local tree0 = scenetree
scenetree = { findClassObjects = function() slow = slow + 1; return {} end }
local ff0 = package.loaded['beamngEarth/farfield']
package.loaded['beamngEarth/farfield'] = { brief = function() return { live = 5, old = 1, deleting = 2, materials = 7 } end,
  stats = function() slow = slow + 1; return {} end }
Engine = engine()
S.reset()
local most = 0
local function frames(now, n)
  for i = 1, n do
    local before = calls
    S.step(now + i * 0.01)
    most = math.max(most, calls - before)
  end
end
T.check(S.text() == '' and calls == 0, 'no sample yet: nothing, and the text asks the engine nothing')
frames(100, 10)
local first = S.text()
T.check(first == 'memory: game RAM 4.0 GB, system 20.0/32.0 GB, VRAM 6.0 GB, far tiles 5 live, 3 old, 7 far materials',
  'first sample: ' .. first)
T.check(calls == 2 and most == 1, 'one engine call a frame, each once')
paged = 300 * MB
frames(110, 10)
T.check(S.text() == first and calls == 2, 'nothing asked again within EVERY_S')
frames(130, 10)
T.check(calls == 4 and S.text():find('paging in 10.0 MB/s', 1, true), 'the paging rate between samples: ' .. S.text())
T.check(slow == 0, 'never the graphics card search, the object list or the tile walk')
Engine = { Platform = {}, Render = {} }
S.reset(); frames(0, 5)
T.check(S.text():find('^memory: far tiles') ~= nil, 'missing APIs left out: ' .. S.text())
Engine = nil
S.reset(); frames(0, 5)
T.check(S.text():find('^memory: far tiles') ~= nil, 'no engine: the counts only')

-- a slow engine call is logged by name, and made no more after the second over STOP_MS
do
  local lines, log0, now = {}, log, 0
  local sw = require('beamngEarth/stopwatch')
  local new0 = sw.new
  sw.new = function() local t0 = now; return function() return now - t0 end end
  log = function(_, _, text) lines[#lines + 1] = text end
  local cost, asked = 1.5, 0
  vram = function() asked = asked + 1; now = now + cost; return 6 * GB end
  Engine = engine()
  S.reset()
  frames(0, 5)
  T.check(#lines == 0 and asked == 1, 'a quick one: no line')
  cost = 400
  frames(100, 5)
  T.check(#lines == 1 and lines[1]:find('video memory took 400.0 ms', 1, true) and not lines[1]:find('not read again', 1, true),
    'a slow one: its name and time: ' .. tostring(lines[1]))
  frames(200, 5)
  T.check(#lines == 2 and lines[2]:find('not read again', 1, true), 'slow again: stopped')
  frames(300, 5)
  T.check(asked == 3 and #lines == 2 and not S.text():find('VRAM', 1, true) and S.text():find('game RAM', 1, true),
    'not made any more, the others still are')
  log, sw.new = log0, new0
end
scenetree, package.loaded['beamngEarth/farfield'], Engine = tree0, ff0, nil
T.done('test_memstat')
