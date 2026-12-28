-- Every reset of the player's own car goes into the log, with what asked for it. 2026-12-26, the Hampton Roads tunnel:
-- a tester's car was reset on the spot about twice a second for minutes, no key pressed, and no log said by what.
-- The game's own reset and recover actions (keys, controller, radial menu) call the hook trackVehReset first; a
-- reset without one within ASKED_S came from code (this mod's placements log their own line beside it).
-- Pure but for the clock the caller passes (tests: mod/tests/test_resetlog.lua); core.lua calls asked / reset / line.
local M = {}

M.ASKED_S = 10          -- s a recover action may be held before the reset comes
M.GAP_S = 10            -- s between two lines while resets go on: the ones between are counted
M.TRACE_GAP_S = 10      -- s between call-stack lines for by-code resets (bug 306; they can come ~2/s)

function M.new() return { askedAt = -math.huge, asks = 0, lineAt = -math.huge, n = 0, byPlayer = 0, traceAt = -math.huge,
  reason = nil, reasonAt = -math.huge, reasons = {}, lastOurs = false } end

-- The game's reset or recover action was used.
function M.asked(s, t) s.askedAt = t; s.asks = s.asks + 1 end

-- Our own code is about to reset the car (a placement, the fall net or the fall guard: core's functions). The reason is
-- kept for the reset that follows -- onVehicleResetted comes a frame or two later, on the engine's own stack, so a
-- traceback there cannot name us -- and the count line reports it, instead of lumping our placements in with the game's
-- and BeamMP's resets. Call right before the teleport.
function M.because(s, t, reason) s.reason, s.reasonAt = reason, t end

-- The player's own car was reset.
function M.reset(s, t)
  s.n = s.n + 1
  s.lastOurs = false
  if t - s.askedAt <= M.ASKED_S then s.byPlayer = s.byPlayer + 1
  elseif s.reason and t - s.reasonAt <= M.ASKED_S then
    s.reasons[s.reason] = (s.reasons[s.reason] or 0) + 1       -- a code reset of ours: name it in the count line
    s.lastOurs = true
  end
  s.reason = nil
end

-- Who moved the car (bug 364): onVehicleResetted comes on the engine's own stack, so the calls that lead to a reset are
-- wrapped, and the last one's stack for our own car is kept. watch(s, now, isOwn): now() the clock reset uses, isOwn(id).
M.CALLER_S = 2
local wrapped = {}
function M.watch(s, now, isOwn)
  M.unwatch()
  local function wrap(t, name, label)
    local f = type(t) == 'table' and rawget(t, name)
    if type(f) ~= 'function' then return end
    local function w(who, ...)
      pcall(function()
        local id = who
        if type(who) ~= 'number' then id = who.getID and who:getID() or who:getId() end
        if isOwn(id) then s.caller, s.callerAt = label .. '\n' .. debug.traceback('', 3), now() end
      end)
      return f(who, ...)
    end
    rawset(t, name, w)
    wrapped[#wrapped + 1] = { t = t, name = name, f = f, w = w }
  end
  wrap(rawget(_G, 'spawn'), 'safeTeleport', 'spawn.safeTeleport')
  wrap(rawget(_G, 'map'), 'safeTeleport', 'safeTeleport (map)')
  wrap(_G, 'vehicleSetPositionRotation', 'vehicleSetPositionRotation')
end
-- (one wrapped again by someone else since stays: it only notes)
function M.unwatch()
  for _, x in ipairs(wrapped) do if rawget(x.t, x.name) == x.w then rawset(x.t, x.name, x.f) end end
  wrapped = {}
end
-- The call that moved the car just before the reset, as text.
function M.callerText(s, t)
  if s.caller and t - s.callerAt <= M.CALLER_S then
    return string.format('%.2f s before it, by %s', t - s.callerAt, s.caller)
  end
  return 'no teleport call of our car in the last ' .. M.CALLER_S .. ' s'
end

-- True when the reset just recorded (M.reset) came from code (no reset/recover action within ASKED_S)
-- and no call stack has been logged within TRACE_GAP_S: core logs debug.traceback() then, to find what
-- in the mod, the game or BeamMP is resetting the car (bug 306; the count line says only how many). The
-- throttle keeps a ~2/s burst (the Hampton tunnel) to one stack every TRACE_GAP_S. Call after M.reset.
function M.tracesByCode(s, t)
  if t - s.askedAt <= M.ASKED_S then return false end        -- a reset/recover action was held: not by code
  if s.lastOurs then return false end                        -- our own placement named it in the count line: no stack
  if t - s.traceAt < M.TRACE_GAP_S then return false end
  s.traceAt = t
  return true
end

-- The log's text when one is due, or nil. where: the place as text.
function M.line(s, t, where)
  if s.n == 0 or t - s.lineAt < M.GAP_S then return nil end
  local ours, parts = 0, {}
  for r, c in pairs(s.reasons) do ours = ours + c; parts[#parts + 1] = string.format('%s x%d', r, c) end
  table.sort(parts)
  local detail = ours > 0 and string.format(' (%d of those ours: %s)', ours, table.concat(parts, ', ')) or ''
  local text = string.format('own car reset %d time(s) at %s: %d after the game\'s reset/recover action (used %d time(s)), %d by code%s',
    s.n, where, s.byPlayer, s.asks, s.n - s.byPlayer, detail)
  s.lineAt, s.n, s.byPlayer, s.asks, s.reasons = t, 0, 0, 0, {}
  return text
end

return M
