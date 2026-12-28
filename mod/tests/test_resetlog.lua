-- resetlog.lua: the player's own car's resets in the log, by the game's action or by code.
package.path = (arg and arg[0] or ''):gsub('[^/\\]*$', '') .. '../beamng_earth/lua/ge/extensions/?.lua;' .. package.path
local R = require('beamngEarth/resetlog')
local n = 0
local function check(ok, what) n = n + 1; if not ok then error('FAILED: ' .. what, 2) end end

local s = R.new()
check(R.line(s, 0, 'x') == nil, 'no reset: no line')
R.reset(s, 1)
local t = R.line(s, 1, '1,2')
check(t and t:find('reset 1 time') and t:find('at 1,2') and t:find('1 by code'), 'a reset nobody asked for: ' .. tostring(t))
-- twice a second for 9 s: one line, all counted
for i = 1, 18 do R.reset(s, 1 + i * 0.5); check(R.line(s, 1 + i * 0.5, 'x') == nil, 'not a line each') end
t = R.line(s, 11, 'x')
check(t and t:find('reset 18 time') and t:find('18 by code'), 'counted: ' .. tostring(t))
-- the recover key
R.asked(s, 30); R.reset(s, 31)
t = R.line(s, 31, 'x')
check(t and t:find('1 after the game') and t:find('used 1 time') and t:find('0 by code'), 'the key: ' .. tostring(t))
-- long after a key: by code again
R.reset(s, 60)
t = R.line(s, 60, 'x')
check(t:find('1 by code') and t:find('used 0 time'), 'an old key does not count: ' .. tostring(t))
-- bug 306: a call stack is logged for a by-code reset, throttled to one per TRACE_GAP_S; never after a key
local s2 = R.new()
R.reset(s2, 100)
check(R.tracesByCode(s2, 100) == true, 'by-code reset: wants a call stack')
R.reset(s2, 100.5)
check(R.tracesByCode(s2, 100.5) == false, 'throttled: no second stack within TRACE_GAP_S')
R.reset(s2, 100 + R.TRACE_GAP_S)
check(R.tracesByCode(s2, 100 + R.TRACE_GAP_S) == true, 'another stack once TRACE_GAP_S has passed')
R.asked(s2, 200); R.reset(s2, 201)
check(R.tracesByCode(s2, 201) == false, 'a reset/recover action: never a by-code call stack')
-- our own placements name themselves (because): the count line says which, and no call stack is logged for them
local s3 = R.new()
R.because(s3, 300, 'deck placement'); R.reset(s3, 300.1)
check(R.tracesByCode(s3, 300.1) == false, 'our own placement: no by-code call stack (the line names it)')
R.because(s3, 300.2, 'fall net'); R.reset(s3, 300.3)
R.because(s3, 300.4, 'deck placement'); R.reset(s3, 300.5)
t = R.line(s3, 310, 'x')
check(t and t:find('3 by code', 1, true) and t:find('3 of those ours', 1, true)
  and t:find('deck placement x2', 1, true) and t:find('fall net x1', 1, true), 'the reasons are named with counts: ' .. tostring(t))
-- a reason older than ASKED_S does not attribute the reset: it reads as unknown by-code (call stack wanted), not ours
local s4 = R.new()
R.because(s4, 400, 'placement'); R.reset(s4, 400 + R.ASKED_S + 1)
check(R.tracesByCode(s4, 400 + R.ASKED_S + 1) == true, 'a stale reason does not attribute the reset')
t = R.line(s4, 400 + R.ASKED_S + 1, 'x')
check(t and t:find('1 by code', 1, true) and not t:find('ours', 1, true), 'and it is not named as ours: ' .. tostring(t))
-- the game's recover action within ASKED_S wins over a reason that happened to be pending
local s5 = R.new()
R.because(s5, 500, 'placement'); R.asked(s5, 500); R.reset(s5, 500.5)
t = R.line(s5, 500.5, 'x')
check(t and t:find('1 after the game', 1, true) and t:find('0 by code', 1, true) and not t:find('ours', 1, true),
  'a held recover action counts as the player, not ours: ' .. tostring(t))
print('resetlog: ' .. n .. ' checks passed')
