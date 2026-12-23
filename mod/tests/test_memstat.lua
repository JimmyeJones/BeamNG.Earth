-- luajit mod/tests/test_memstat.lua (memstat.lua: memory and object counts for the perf minute line)
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
dofile(dir .. '/stubs.lua')
local S = require('beamngEarth/memstat')
local GB, MB = 1024 ^ 3, 1024 ^ 2

T.check(S.format(nil) == '' and S.format({}) == '', 'nothing: no text')
local t = S.format({ proc = 9.8 * GB, sysUsed = 27.1 * GB, sysTotal = 31.9 * GB, pageInMBs = 12.25, vramUsed = 7.1 * GB,
  vramBudget = 7.6 * GB, vramSpilled = 0.4 * GB, farLive = 520, farOld = 3, materials = 812, statics = 4210 })
T.check(t == 'memory: game RAM 9.8 GB, system 27.1/31.9 GB, paging in 12.2 MB/s, VRAM 7.1/7.6 GB, spilled 0.40 GB, '
  .. 'far tiles 520 live, 3 old, 812 far materials, 4210 TSStatics', 'full line: ' .. t)
T.check(S.format({ vramUsed = 2 * GB }) == 'memory: VRAM 2.0 GB', 'a field alone')
T.check(S.format({ proc = 0 / 0 }) == '', 'NaN left out')

local a = S.pickAdapter({ { localUsageBytes = 1, localBudgetBytes = 2 * GB }, { name = 'x' },
  { localUsageBytes = 3, localBudgetBytes = 8 * GB } })
T.check(a and a.localUsageBytes == 3, 'the adapter with the largest budget')
T.check(S.pickAdapter(nil) == nil and S.pickAdapter({ {} }) == nil, 'no usage: none')

-- with the engine: sampled at most every EVERY_S, the paging rate between samples, missing APIs left out
local calls, paged = 0, 0
Engine = { Platform = {
  getMemoryInfo = function(detail) calls = calls + 1
    return { processPhysUsed = 4 * GB, osPhysUsed = 20 * GB, osPhysAvailable = 32 * GB, pagingSupported = detail == true,
      pagingReadBytes = paged } end,
  getGPUAdaptersInfo = function() return { { localUsageBytes = 6 * GB, localBudgetBytes = 7 * GB, nonLocalUsageBytes = 0 } } end } }
S.reset()
local first = S.text(100)
T.check(first:find('game RAM 4.0 GB', 1, true) and first:find('VRAM 6.0/7.0 GB, spilled 0.00 GB', 1, true)
  and not first:find('paging', 1, true), 'first sample: ' .. first)
paged = 300 * MB
T.check(S.text(110) == first and calls == 1, 'cached within EVERY_S')
local second = S.text(130)
T.check(calls == 2 and second:find('paging in 10.0 MB/s', 1, true), 'the paging rate between samples: ' .. second)
Engine = { Platform = {}, Render = { getMemoryInfo = function()
  return { valid = true, isDedicatedMemory = true, dedicatedBytes = 8 * GB, availableBytes = 3 * GB } end } }
S.reset()
T.check(S.text(0):find('VRAM 5.0/8.0 GB', 1, true) ~= nil, 'no adapter info: the render device\'s numbers')
Engine = nil
S.reset()
T.check(S.text(0) == '' or S.text(0):find('memory:', 1, true) == 1, 'no engine: nothing or the counts only')
-- a slow sample says so in the log, with the objects it listed; a quick one says nothing
do
  local lines, log0, tree0, now = {}, log, scenetree, 0
  local sw = require('beamngEarth/stopwatch')
  local new0 = sw.new
  sw.new = function() local t0 = now; return function() return now - t0 end end
  log = function(_, _, text) lines[#lines + 1] = text end
  local cost = 1.5
  scenetree = { findClassObjects = function() now = now + cost; return { 'a', 'b', 'c' } end }
  S.sample(1)
  T.check(#lines == 0, 'under 2 ms: no line')
  cost = 7.25
  S.sample(2)
  T.check(#lines == 1 and lines[1]:find('7.2 ms', 1, true) and lines[1]:find('3 TSStatics', 1, true),
    'over 2 ms: its time and the count: ' .. tostring(lines[1]))
  log, scenetree, sw.new = log0, tree0, new0
end
T.done('test_memstat')
