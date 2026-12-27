"""Bug 149 (2026-12-26, block -384,-1152): a single pose's velocity read 270 then 268 mph at a real 90, and that lone
glitch alone sent the block with a stand-in instead of its photo (over the ~89 mph FAST_BASE_V / 123 mph PHOTO_SKIP_V
gates). The decision is in class Server and reads self.speed / self.fast, which the native kernel (host/pose.rs motion)
sets from the REPORTED velocity. earthd.Connection._vel_sane flags a pose whose reported speed far outran the distance
really DRIVEN since the last pose, and Connection._despike rolls the Server's speed -- and the FAST_KEEP_S fast latch --
back to the driven speed right after the kernel call. pl.vel, the prefetch direction and the CPU lend keep the raw.

Part A tests the detection, Part B the Server-value correction (the latch), Part C drives the REAL kernel through the
real Connection.on_pose against a Server object: a spike then good poses leave server.fast false throughout; sustained
real fast leaves it true. The four photo-decision tests (test_standin_ahead, test_ground_standin, test_livelate294,
test_base_photo_revisit) exercise the Server decision sites themselves."""
import math
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import earthd  # noqa: E402


# ---------------------------------------------------------------------------------------------------------------------
# Part A: _vel_sane -- returns the driven speed when this pose's velocity is a glitch, else None.
# ---------------------------------------------------------------------------------------------------------------------
class VelSaneTest(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        p = mock.patch.object(earthd.time, "monotonic", lambda: self.now)
        p.start()
        self.addCleanup(p.stop)
        self.c = types.SimpleNamespace()
        self.c._vel_sane = earthd.Connection._vel_sane.__get__(self.c)

    def sane(self, aid, x, y, vx, vy, t):
        self.now = t
        return self.c._vel_sane({"anchorId": aid, "x": x, "y": y, "vx": vx, "vy": vy})

    def test_spike_returns_the_driven_speed(self):
        # real ~90 mph (40 m/s): 2 m in a 0.05 s frame; the next pose's velocity reads 121 m/s (270 mph)
        self.assertIsNone(self.sane(1, 0.0, 0.0, 40.0, 0.0, 0.00))     # first pose: trusted
        self.assertAlmostEqual(self.sane(1, 2.0, 0.0, 121.0, 0.0, 0.05), 40.0, places=6)

    def test_sustained_fast_is_not_a_spike(self):
        self.sane(1, 0.0, 0.0, 60.0, 0.0, 0.00)
        self.assertIsNone(self.sane(1, 3.0, 0.0, 60.0, 0.0, 0.05))     # 60 driven == 60 reported

    def test_hard_acceleration_is_not_a_spike(self):
        self.sane(1, 0.0, 0.0, 10.0, 0.0, 0.00)
        self.assertIsNone(self.sane(1, 0.75, 0.0, 20.0, 0.0, 0.05))    # avg 15 m/s * 0.05 = 0.75 m driven
        self.assertIsNone(self.sane(1, 2.00, 0.0, 30.0, 0.0, 0.10))    # avg 25 m/s * 0.05 = 1.25 m driven

    def test_teleport_to_a_new_anchor_is_trusted(self):
        self.sane(1, 0.0, 0.0, 60.0, 0.0, 0.00)
        self.assertIsNone(self.sane(2, 0.0, 0.0, 121.0, 0.0, 0.05))    # a new anchorId

    def test_rebase_jump_in_the_same_anchor_is_trusted(self):
        self.sane(1, 0.0, 0.0, 60.0, 0.0, 0.00)
        self.assertIsNone(self.sane(1, 3000.0, 0.0, 121.0, 0.0, 0.05))  # the origin shifted: driven is huge

    def test_a_long_gap_is_not_bounded(self):
        self.sane(1, 0.0, 0.0, 40.0, 0.0, 0.00)
        self.assertIsNone(self.sane(1, 2.0, 0.0, 121.0, 0.0, 5.00))    # > VEL_SANE_MAX_DT since the last pose

    def test_first_pose_is_trusted(self):
        self.assertIsNone(self.sane(1, 0.0, 0.0, 121.0, 0.0, 0.00))

    def test_an_incomplete_pose_is_trusted_and_resets(self):
        self.sane(1, 0.0, 0.0, 40.0, 0.0, 0.00)
        self.now = 0.05
        self.assertIsNone(self.c._vel_sane({"anchorId": 1, "x": 2.0}))   # no vx/vy
        self.assertIsNone(self.sane(1, 4.0, 0.0, 121.0, 0.0, 0.10))      # next pose has no prev to bound it


# ---------------------------------------------------------------------------------------------------------------------
# Part B: _despike -- after the kernel set the Server's speed/fast/fast_at from the reported value, roll them back.
# The kernel (host/pose.rs motion): s.speed = reported; if reported > FAST_BASE_V: s.fast_at = now;
# s.fast = (now - s.fast_at) < FAST_KEEP_S.
# ---------------------------------------------------------------------------------------------------------------------
class DespikeTest(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        p = mock.patch.object(earthd.time, "monotonic", lambda: self.now)
        p.start()
        self.addCleanup(p.stop)

    def kernel_then_despike(self, reported, driven, was_fast_at):
        """Reproduce the kernel's latch on a Server from the reported speed, then apply the real _despike(driven)."""
        s = types.SimpleNamespace(speed=0.0, fast=False, fast_at=was_fast_at)
        c = types.SimpleNamespace(s=s)
        c._despike = earthd.Connection._despike.__get__(c)
        # the kernel, from the reported speed:
        s.speed = reported
        if reported > earthd.FAST_BASE_V:
            s.fast_at = self.now
        s.fast = (self.now - s.fast_at) < earthd.FAST_KEEP_S
        c._despike(driven, was_fast_at)
        return s

    def test_spike_from_a_cold_start_leaves_speed_driven_and_fast_false(self):
        # no earlier fast: a 121 m/s spike at a real 40 must not leave the car "fast"
        s = self.kernel_then_despike(reported=121.0, driven=40.0, was_fast_at=-1e9)
        self.assertEqual(s.speed, 40.0)
        self.assertFalse(s.fast)
        self.assertEqual(s.fast_at, -1e9)

    def test_spike_does_not_extend_a_stale_latch(self):
        # the car was fast long ago (fast_at 100 s back, FAST_KEEP_S is 20): the spike must not relatch it
        s = self.kernel_then_despike(reported=121.0, driven=40.0, was_fast_at=self.now - 100.0)
        self.assertEqual(s.speed, 40.0)
        self.assertFalse(s.fast)

    def test_a_recent_real_fast_latch_survives_a_spike(self):
        # genuinely fast 5 s ago (within FAST_KEEP_S), now a spike while really slowing to 10 m/s: fast still holds
        s = self.kernel_then_despike(reported=121.0, driven=10.0, was_fast_at=self.now - 5.0)
        self.assertEqual(s.speed, 10.0)
        self.assertTrue(s.fast)

    def test_a_spike_whose_driven_speed_is_itself_fast_stays_fast(self):
        # reported 200, really 60: 60 is over FAST_BASE_V, so the car is fast -- the kernel's latch stands
        s = self.kernel_then_despike(reported=200.0, driven=60.0, was_fast_at=-1e9)
        self.assertEqual(s.speed, 60.0)
        self.assertTrue(s.fast)
        self.assertEqual(s.fast_at, self.now)


# ---------------------------------------------------------------------------------------------------------------------
# Part C: the REAL kernel through Connection.on_pose against a Server object.
# ---------------------------------------------------------------------------------------------------------------------
class OnPoseIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        for p in (mock.patch.object(earthd.time, "monotonic", lambda: self.now),):
            p.start()
            self.addCleanup(p.stop)

    def conn(self):
        """A connection whose on_pose runs the real kernel and returns at far() (teleport_pending), after motion() has
        set the Server's speed/fast/fast_at. _vel_sane and _despike are the real methods under test."""
        s = types.SimpleNamespace(speed=0.0, fast=False, boost_on=False, mapdata=None, horizon=False,
                                  anchors={1: None}, surface=None)
        s.claim_sessions = lambda *a: None
        c = types.SimpleNamespace(
            s=s, active=1, following=True, map_view=False, teleport_pending=True, teleport_t0=self.now,
            focus=(0.0, 0.0), focus_hint=None, cam=None, foci=(), view_at=None,
            intent=types.SimpleNamespace(feed=lambda *a: None), intent_aid=1, boost_t0=0.0, catchup=False,
            caught_up_at=None, pending_at=self.now - 5.0)
        c.behind = lambda: False
        c.slots_gone = lambda *a: None
        c.weather = types.SimpleNamespace(on_pose=lambda *a: None)
        c._pose_ground = lambda *a: None
        c._pose_blocks = lambda *a: None
        c._far = lambda: types.SimpleNamespace(pose=lambda *a: None)
        c.refresh_status = lambda *a: None
        for f in ("on_pose", "_vel_sane", "_despike", "hold_boost", "catch_up", "frame_note"):
            setattr(c, f, getattr(earthd.Connection, f).__get__(c))
        return c

    def pose(self, c, x, y, vx, vy, t, aid=1):
        self.now = t
        c.on_pose({"type": "pose", "anchorId": aid, "x": x, "y": y, "z": 0.0, "vx": vx, "vy": vy,
                   "follow": False, "view": False, "map": False})

    def test_a_spike_then_good_poses_never_leave_the_server_fast(self):
        # a real 30 m/s (67 mph, below FAST_BASE_V): the car moves 1.5 m per 0.05 s frame; one pose's velocity glitches
        c = self.conn()
        self.pose(c, 0.0, 0.0, 30.0, 0.0, 1000.00)                 # first pose, not fast
        self.assertFalse(c.s.fast)
        self.pose(c, 1.5, 0.0, 121.0, 0.0, 1000.05)                # the 270 mph glitch: the kernel latches fast
        self.assertFalse(c.s.fast, "the lone spike must not make the car fast")
        self.assertAlmostEqual(c.s.speed, 30.0, places=4, msg="speed rolled back to the distance really driven")
        self.pose(c, 3.0, 0.0, 30.0, 0.0, 1000.10)                # a good pose 0.05 s later, still 30 m/s
        self.assertFalse(c.s.fast, "and the FAST_KEEP_S latch is not left stuck on from the spike")

    def test_sustained_real_fast_is_fast(self):
        c = self.conn()
        self.pose(c, 0.0, 0.0, 60.0, 0.0, 1000.00)                # 60 m/s, really moving
        self.assertTrue(c.s.fast)
        self.pose(c, 3.0, 0.0, 60.0, 0.0, 1000.05)                # 3 m in 0.05 s = 60 m/s driven: not a glitch
        self.assertTrue(c.s.fast)
        self.assertEqual(c.s.speed, 60.0)


if __name__ == "__main__":
    unittest.main()
