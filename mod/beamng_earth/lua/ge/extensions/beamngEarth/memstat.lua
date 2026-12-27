-- Memory and object counts for the performance log's minute line (perflog.lua "perf minute", core.lua's context).
-- The 2026-12-21 two-player test: after ~2.5 h the owner's game fell to 5-7 fps, every hitch in FramePresent (85-93 ms
-- a frame, up to 1.8 s), while the mod's Lua heap (~200 MB), its tree items (capped at 4000) and its far tiles (~500)
-- stayed flat: nothing in the log said whether the game's memory, the video memory or the objects had grown. Now the
-- minute line says, sampled every EVERY_S by step(), one engine call a frame, never in the frame that writes the line:
--   game RAM        the game process's physical memory (Engine.Platform.getMemoryInfo(true).processPhysUsed)
--   system          the machine's used / total physical memory, and the paging-in rate since the last sample
--   VRAM            the video memory in use (Engine.Render.getVRAMUsage)
--   objects         far tiles live / left from old anchors, satellite materials (farfield.brief: counters)
-- NOT Engine.Platform.getGPUAdaptersInfo (the VRAM budget and what spilled, until 2026-12-27): it looks for the graphics
-- cards anew on every call (the game's log: "gfx.gpuInfo| Loading optional GPU type detector ... dxcore.dll") and held
-- the game's thread 0.3-0.7 s, up to 3.7 s, in each of 206 samples (bug 117). Nor the scene's list of TSStatics (2-8 ms
-- and growing with the world).
-- format() is pure (luajit tests: mod/tests/test_memstat.lua); step() does the engine calls.
local M = {}

M.EVERY_S = 30

local MB = 1024 * 1024
local GB = 1024 * MB

local function num(v) return type(v) == 'number' and v == v and v or nil end

-- Pure: the text from a sample s = { proc, sysUsed, sysTotal, pageInMBs, vramUsed, farLive, farOld,
-- materials } (any field nil: left out). '' when there is nothing.
function M.format(s)
  if type(s) ~= 'table' then return '' end
  local p = {}
  if num(s.proc) then p[#p + 1] = string.format('game RAM %.1f GB', s.proc / GB) end
  if num(s.sysUsed) and num(s.sysTotal) then
    p[#p + 1] = string.format('system %.1f/%.1f GB', s.sysUsed / GB, s.sysTotal / GB)
  end
  if num(s.pageInMBs) then p[#p + 1] = string.format('paging in %.1f MB/s', s.pageInMBs) end
  if num(s.vramUsed) then p[#p + 1] = string.format('VRAM %.1f GB', s.vramUsed / GB) end
  local o = {}
  if num(s.farLive) then o[#o + 1] = string.format('far tiles %d live', s.farLive) end
  if num(s.farOld) and s.farOld > 0 then o[#o + 1] = string.format('%d old', s.farOld) end
  if num(s.materials) then o[#o + 1] = string.format('%d far materials', s.materials) end
  if #o > 0 then p[#p + 1] = table.concat(o, ', ') end
  if #p == 0 then return '' end
  return 'memory: ' .. table.concat(p, ', ')
end

M.SLOW_MS = 5              -- an engine call over this is logged by name
M.STOP_MS = 50             -- one over this twice (the system can stall once) is not made again this session
M.STOP_AFTER = 2

local cached, sampledAt, lastPageIn, lastPageAt = '', nil, nil, nil
local sample, at = nil, nil          -- the sample being taken and its next probe
local strikes = {}                   -- [probe name] = calls over STOP_MS

-- The probes, one a frame (an API missing on this game version leaves its fields out).
local PROBES = {
  { 'system memory', function(s, now)
    local plat = rawget(_G, 'Engine') and Engine.Platform
    local m = plat and plat.getMemoryInfo and plat.getMemoryInfo(true)
    if type(m) ~= 'table' then return end
    s.proc, s.sysUsed, s.sysTotal = num(m.processPhysUsed), num(m.osPhysUsed), num(m.osPhysAvailable)
    local pr = num(m.pagingReadBytes)
    if m.pagingSupported and pr then
      if lastPageIn and lastPageAt and now > lastPageAt and pr >= lastPageIn then
        s.pageInMBs = (pr - lastPageIn) / MB / (now - lastPageAt)
      end
      lastPageIn, lastPageAt = pr, now
    end
  end },
  { 'video memory', function(s)
    local rend = rawget(_G, 'Engine') and Engine.Render
    local v = rend and rend.getVRAMUsage and num(rend.getVRAMUsage())
    if v and v > 0 then s.vramUsed = v end
  end },
  { 'far tiles', function(s)
    local ff = package.loaded['beamngEarth/farfield']
    local fs = type(ff) == 'table' and ff.brief and ff.brief(true)
    if type(fs) ~= 'table' then return end
    s.farLive, s.farOld, s.materials = num(fs.live), (num(fs.old) or 0) + (num(fs.deleting) or 0), num(fs.materials)
  end },
}

-- Each frame (core's perfFrame): the next probe of a sample due, at most one a frame.
function M.step(now)
  now = tonumber(now) or 0
  if not at then
    if sampledAt and now - sampledAt < M.EVERY_S and now >= sampledAt then return end
    sampledAt, sample, at = now, {}, 1
  end
  local name, fn = PROBES[at][1], PROBES[at][2]
  if (strikes[name] or 0) < M.STOP_AFTER then
    local ms = require('beamngEarth/stopwatch').new()
    pcall(fn, sample, now)
    local took = ms()
    if took > M.STOP_MS then strikes[name] = (strikes[name] or 0) + 1 end
    if took > M.SLOW_MS and log then
      log('I', 'beamngEarth', string.format('memstat: reading the %s took %.1f ms%s', name, took,
        (strikes[name] or 0) >= M.STOP_AFTER and ': not read again this session' or ''))
    end
  end
  at = at + 1
  if at > #PROBES then cached, sample, at = M.format(sample), nil, nil end
end

-- The last whole sample's text for the minute line (no engine call).
function M.text() return cached end

function M.reset()
  cached, sampledAt, lastPageIn, lastPageAt, sample, at, strikes = '', nil, nil, nil, nil, nil, {}
end

return M
