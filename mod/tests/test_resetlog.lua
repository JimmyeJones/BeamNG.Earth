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
print('resetlog: ' .. n .. ' checks passed')
