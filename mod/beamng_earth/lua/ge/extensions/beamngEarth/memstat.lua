-- Memory and object counts for the performance log's minute line (perflog.lua "perf minute", core.lua's context).
-- The 2026-12-21 two-player test: after ~2.5 h the owner's game fell to 5-7 fps, every hitch in FramePresent (85-93 ms
-- a frame, up to 1.8 s), while the mod's Lua heap (~200 MB), its tree items (capped at 4000) and its far tiles (~500)
-- stayed flat: nothing in the log said whether the game's memory, the video memory or the objects had grown. Now the
-- minute line says, sampled at most every EVERY_S (a few engine calls; cached between):
--   game RAM        the game process's physical memory (Engine.Platform.getMemoryInfo(true).processPhysUsed)
--   system          the machine's used / total physical memory, and the paging-in rate since the last sample
--   VRAM            the adapter's local video memory in use / its budget (getGPUAdaptersInfo, DXGI's numbers) and what
--                   spilled into system memory (nonLocalUsage: textures that no longer fit; the stall's usual cause);
--                   else Engine.Render.getMemoryInfo's total - available
--   objects         far tiles live / left from old anchors, satellite materials, TSStatics in the scene
-- format() is pure (luajit tests: mod/tests/test_memstat.lua); sample() does the engine calls.
local M = {}

M.EVERY_S = 30

local MB = 1024 * 1024
local GB = 1024 * MB

local function num(v) return type(v) == 'number' and v == v and v or nil end

-- Pure: the adapter to report (the one with the largest local budget, else the first with a usage), or nil.
function M.pickAdapter(list)
  if type(list) ~= 'table' then return nil end
  local best, bestB = nil, -1
  for _, a in ipairs(list) do
    if type(a) == 'table' and num(a.localUsageBytes) then
      local b = num(a.localBudgetBytes) or 0
      if b > bestB then best, bestB = a, b end
    end
  end
  return best
end

-- Pure: the text from a sample s = { proc, sysUsed, sysTotal, pageInMBs, vramUsed, vramBudget, vramSpilled,
-- farLive, farOld, materials, statics } (any field nil: left out). '' when there is nothing.
function M.format(s)
  if type(s) ~= 'table' then return '' end
  local p = {}
  if num(s.proc) then p[#p + 1] = string.format('game RAM %.1f GB', s.proc / GB) end
  if num(s.sysUsed) and num(s.sysTotal) then
    p[#p + 1] = string.format('system %.1f/%.1f GB', s.sysUsed / GB, s.sysTotal / GB)
  end
  if num(s.pageInMBs) then p[#p + 1] = string.format('paging in %.1f MB/s', s.pageInMBs) end
  if num(s.vramUsed) then
    local v = string.format('VRAM %.1f', s.vramUsed / GB)
    if num(s.vramBudget) and s.vramBudget > 0 then v = v .. string.format('/%.1f', s.vramBudget / GB) end
    v = v .. ' GB'
    if num(s.vramSpilled) then v = v .. string.format(', spilled %.2f GB', s.vramSpilled / GB) end
    p[#p + 1] = v
  end
  local o = {}
  if num(s.farLive) then o[#o + 1] = string.format('far tiles %d live', s.farLive) end
  if num(s.farOld) and s.farOld > 0 then o[#o + 1] = string.format('%d old', s.farOld) end
  if num(s.materials) then o[#o + 1] = string.format('%d far materials', s.materials) end
  if num(s.statics) then o[#o + 1] = string.format('%d TSStatics', s.statics) end
  if #o > 0 then p[#p + 1] = table.concat(o, ', ') end
  if #p == 0 then return '' end
  return 'memory: ' .. table.concat(p, ', ')
end

local cached, sampledAt, lastPageIn, lastPageAt = '', nil, nil, nil

-- One sample with the engine (every call guarded: an API missing on this game version leaves its fields out).
M.SLOW_MS = 2             -- a sample over this is logged, with the object list's part of it and the count
function M.sample(now)
  local s = {}
  local ms = require('beamngEarth/stopwatch').new()
  local plat = rawget(_G, 'Engine') and Engine.Platform
  if plat and plat.getMemoryInfo then
    local ok, m = pcall(plat.getMemoryInfo, true)
    if ok and type(m) == 'table' then
      s.proc, s.sysUsed, s.sysTotal = num(m.processPhysUsed), num(m.osPhysUsed), num(m.osPhysAvailable)
      local pr = num(m.pagingReadBytes)
      if m.pagingSupported and pr then
        if lastPageIn and lastPageAt and now > lastPageAt and pr >= lastPageIn then
          s.pageInMBs = (pr - lastPageIn) / MB / (now - lastPageAt)
        end
        lastPageIn, lastPageAt = pr, now
      end
    end
  end
  if plat and plat.getGPUAdaptersInfo then
    local ok, list = pcall(plat.getGPUAdaptersInfo)
    local a = ok and M.pickAdapter(list) or nil
    if a then s.vramUsed, s.vramBudget, s.vramSpilled = num(a.localUsageBytes), num(a.localBudgetBytes), num(a.nonLocalUsageBytes) end
  end
  local rend = rawget(_G, 'Engine') and Engine.Render
  if not s.vramUsed and rend and rend.getMemoryInfo then
    local ok, g = pcall(rend.getMemoryInfo)
    if ok and type(g) == 'table' and g.valid then
      local total = (g.isDedicatedMemory and num(g.dedicatedBytes)) or num(g.sharedBytes) or num(g.dedicatedBytes)
        or num(g.budgetBytes)
      if total and num(g.availableBytes) then s.vramUsed, s.vramBudget = math.max(0, total - g.availableBytes), total end
    end
  end
  local okF, ff = pcall(require, 'beamngEarth/farfield')
  if okF and type(ff) == 'table' and ff.stats then
    local ok, fs = pcall(ff.stats)
    if ok and type(fs) == 'table' then
      s.farLive, s.farOld, s.materials = num(fs.live), (num(fs.old) or 0) + (num(fs.deleting) or 0), num(fs.materials)
    end
  end
  local tree = rawget(_G, 'scenetree')
  local before, listed = ms(), nil
  if tree and tree.findClassObjects then
    local ok, names = pcall(tree.findClassObjects, 'TSStatic')
    if ok and type(names) == 'table' then s.statics = #names end
    listed = ms() - before
  end
  local total = ms()
  if total > M.SLOW_MS and log then
    log('I', 'beamngEarth', string.format('memstat: a sample took %.1f ms (listing the objects %.1f ms, %s TSStatics)',
      total, listed or 0, tostring(s.statics or 'no')))
  end
  return s
end

-- The text for the minute line: sampled again once EVERY_S old.
function M.text(now)
  now = tonumber(now) or 0
  if sampledAt == nil or now - sampledAt >= M.EVERY_S or now < sampledAt then
    sampledAt = now
    local ok, s = pcall(M.sample, now)
    cached = ok and M.format(s) or ''
  end
  return cached
end

function M.reset() cached, sampledAt, lastPageIn, lastPageAt = '', nil, nil, nil end

return M
