-- luajit mod/tests/test_teleport_mpjoin.lua
-- bug 305 (S3-20): joining a BeamMP server from single player crashed the game. On the join BeamMP reloads our level in
-- place; our reconnect's hello ran the start teleport in the OLD level (rep1228/a beamng.log: "world: replaced: teleport"
-- 3301.3 s, "Anchor #6" at the single-player spot), ~4 s before "*** Level ended" (3305.6 s), and that world rebuild
-- raced the teardown -> crash. core.lua now PUTS OFF the start teleport in a BeamMP session and carries it out only once
-- the join is really over - BeamMP's own post-join (onBeamMPPostJoin; the log's "runPostJoin" 3307.6 s, after the new
-- level is up) - unless a bngeGoTo anchored the world first (a later player goes to the others); a longest wait after the
-- last level start fires it anyway, so the first player on a server, who gets no bngeGoTo, is never left without a world.
-- This checks that decision (M.mpStartAction) and the put-off bookkeeping (M._startTeleportOrDefer / M._stepMpStart) for
-- the first player, a later player, and a join from the main menu. The 'fire' hand-off to the real teleport, and the
-- live join sequence, are verified in-game.
local dir = (arg[0]:match('^(.*)[/\\]') or '.')
local T = dofile(dir .. '/testlib.lua')
dofile(dir .. '/stubs.lua')
function jsonEncode(m) return m end
function jsonDecode(s) return s end
require('beamngEarth/net').CHECK = false
local core = require('beamngEarth/core')
local beammp = require('beamngEarth/beammp')

local WAIT, GRACE = core.MP_START_WAIT_S, core.MP_GOTO_GRACE_S
-- a real event drives "the join is over" (onBeamMPPostJoin); the wait is only the safety net, and it must sit clearly
-- past the reload gap seen in the log (~12 s between our world rebuild and BeamMP reloading the level) so it can never
-- fire inside the teardown.
T.check(type(WAIT) == 'number' and type(GRACE) == 'number' and WAIT > 12 and GRACE > 0,
  'constants: a longest wait clearly past the ~12 s reload gap, and a goTo grace')

-- M.mpStartAction: the pure decision. s = { anchored, postJoinAt, deferredAt, now }.
local function act(s) return core.mpStartAction(s, WAIT, GRACE) end

-- first player: no bngeGoTo ever comes. Once the join is over (post-join) the start waits out a short grace for a goTo,
-- then fires. The grace runs AFTER the post-join, when the new level is already up, so it cannot race the teardown.
T.check(act({ anchored = false, postJoinAt = 100, deferredAt = 90, now = 100 + GRACE - 0.01 }) == 'wait',
  'first player: still inside the goTo grace just after the post-join')
T.check(act({ anchored = false, postJoinAt = 100, deferredAt = 90, now = 100 + GRACE }) == 'fire',
  'first player: the grace passed with no bngeGoTo, the put-off start fires')

-- later player: a bngeGoTo anchors the world (shows up as st.anchor / st.pending). The put-off start is dropped so the
-- player is not teleported a second time, away from the others.
T.check(act({ anchored = true, postJoinAt = 100, deferredAt = 90, now = 100 + GRACE + 5 }) == 'cancel',
  'later player: a bngeGoTo won after the post-join, the put-off start is cancelled')
T.check(act({ anchored = true, postJoinAt = nil, deferredAt = 90, now = 95 }) == 'cancel',
  'later player: a bngeGoTo that wins before the post-join still cancels')

-- join from the main menu / a stuck join: if BeamMP's post-join never reaches us, the longest wait after the last level
-- start fires the start anyway, so nobody is left without a world.
T.check(act({ anchored = false, postJoinAt = nil, deferredAt = 50, now = 50 + WAIT - 0.01 }) == 'wait',
  'no post-join yet: holding until the longest wait')
T.check(act({ anchored = false, postJoinAt = nil, deferredAt = 50, now = 50 + WAIT }) == 'fire',
  'no post-join came: the longest wait fires the start so the player still gets a world')

-- The put-off bookkeeping on the real wiring: M._startTeleportOrDefer puts the start off in a session (no teleport run),
-- M._stepMpStart holds it, cancels it on a goTo, and drops it on leaving the session.
local st = core._state()
local realIn = beammp.inSession
core._mpStart = nil
beammp.inSession = function() return true end
st.clock, st.anchor, st.pending = 1000, nil, nil

local deferred = core._startTeleportOrDefer()
T.check(deferred == true and core._mpStart ~= nil and core._mpStart.deferredAt == 1000,
  'in a BeamMP session the start teleport is put off, not run (deferredAt = this level start)')

st.clock = 1000 + GRACE + 1          -- past the grace, but no post-join yet, and well under the longest wait
core._stepMpStart()
T.check(core._mpStart ~= nil, 'no post-join and no goTo: the put-off start is still held, not fired')

st.pending = { purpose = 'start' }   -- a bngeGoTo anchored the world
core._stepMpStart()
T.check(core._mpStart == nil, 'a bngeGoTo anchored the world: the put-off start is cancelled')

core._mpStart = { deferredAt = st.clock }
beammp.inSession = function() return false end
core._stepMpStart()
T.check(core._mpStart == nil, 'leaving the BeamMP session drops the put-off start')

beammp.inSession = realIn
T.done('test_teleport_mpjoin')
