-- Every reset of the player's own car goes into the log, with what asked for it. 2026-12-26, the Hampton Roads tunnel:
-- a tester's car was reset on the spot about twice a second for minutes, no key pressed, and no log said by what.
-- The game's own reset and recover actions (keys, controller, radial menu) call the hook trackVehReset first; a
-- reset without one within ASKED_S came from code (this mod's placements log their own line beside it).
-- Pure but for the clock the caller passes (tests: mod/tests/test_resetlog.lua); core.lua calls asked / reset / line.
local M = {}

M.ASKED_S = 10          -- s a recover action may be held before the reset comes
M.GAP_S = 10            -- s between two lines while resets go on: the ones between are counted

function M.new() return { askedAt = -math.huge, asks = 0, lineAt = -math.huge, n = 0, byPlayer = 0 } end

-- The game's reset or recover action was used.
function M.asked(s, t) s.askedAt = t; s.asks = s.asks + 1 end

-- The player's own car was reset.
function M.reset(s, t)
  s.n = s.n + 1
  if t - s.askedAt <= M.ASKED_S then s.byPlayer = s.byPlayer + 1 end
end

-- The log's text when one is due, or nil. where: the place as text.
function M.line(s, t, where)
  if s.n == 0 or t - s.lineAt < M.GAP_S then return nil end
  local text = string.format('own car reset %d time(s) at %s: %d after the game\'s reset/recover action (used %d time(s)), %d by code',
    s.n, where, s.byPlayer, s.asks, s.n - s.byPlayer)
  s.lineAt, s.n, s.byPlayer, s.asks = t, 0, 0, 0
  return text
end

return M
