"""earthd.Connection.catch_up: the loading boost while the world is behind a driving player (2026-11-02: another
part of the server ended it and it never came back for the rest of a 150 mph drive)."""
import os
import sys
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import earthd  # noqa: E402


OWN, QUARTER, HALF, WAIT = {12, 13, 14, 15}, set(range(10, 16)), set(range(6, 16)), set(range(4, 16))


def conn(behind=True, **server):
    """A bare connection on a real Server's boost (load_boost, lend, split_boost) of a 16-thread CPU; c.pins: every
    set the server's processes were put on."""
    s = types.SimpleNamespace(**{**dict(
        boost_on=False, boost_full=False, below_game=True, server_cpus=OWN, game_cpus=set(range(12)),
        catchup_cpus=QUARTER, boost_cpus=HALF, wait_cpus=WAIT, lent_cpus=None, user_dir=None), **server})
    for name in ("load_boost", "lend", "split_boost", "boost_check"):
        setattr(s, name, types.MethodType(getattr(earthd.Server, name), s))
    c = types.SimpleNamespace(s=s, catchup=False, caught_up_at=None, pending_at=time.monotonic() - 5, active=1,
                              far=types.SimpleNamespace(dirty=True, has_inflight=lambda: False))
    c.behind = lambda: behind
    s.connections = {1: c}.values()
    return c


class Clock:
    """earthd's time.monotonic for a test, the poses 0.5 s apart."""

    def __init__(self, case):
        self.t = 1000.0
        self.pins = []
        for p in (mock.patch.object(earthd.time, "monotonic", lambda: self.t),
                  mock.patch.object(earthd.cpupin, "pin_tree", lambda cpus: self.pins.append(set(cpus)) or 1),
                  mock.patch.object(earthd, "CATCHUP_LEND_SHARE", 0.25),
                  mock.patch.object(earthd, "_catchup_note", lambda *a: None)):
            p.start()
            case.addCleanup(p.stop)

    def drive(self, c, speed, seconds, ms=None, held=False):
        for _ in range(int(seconds * 2)):
            self.t += 0.5
            earthd.Connection.frame_note(c, ms)
            earthd.Connection.hold_boost(c, held)
            earthd.Connection.catch_up(c, speed)
            # (host/pose.rs, motion: the teleport's boost ends)
            if c.s.boost_on and not c.catchup and self.t - getattr(c, "boost_t0", 0.0) > earthd.BOOST_MAX_S:
                c.s.load_boost(False, "timeout")

    @property
    def now_on(self):
        return self.pins[-1] if self.pins else None


class CatchUpTest(unittest.TestCase):
    def setUp(self):
        self.k = Clock(self)

    def test_on_while_behind_and_again_after_another_ended_it(self):
        c = conn()
        self.k.drive(c, 40.0, 1)
        self.assertTrue(c.catchup and c.s.boost_on)
        c.s.boost_on = False                # (ended elsewhere)
        self.k.drive(c, 40.0, 1)
        self.assertTrue(c.catchup and c.s.boost_on, "on again while still behind")

    def test_no_game_cores_lent_at_the_games_priority(self):
        # ("World server priority: normal": its workers would take the game's own time on the lent cores)
        c = conn(below_game=False)
        self.k.drive(c, 40.0, 20)
        self.k.drive(c, 0.0, 20)
        self.assertEqual(self.k.pins, [])
        self.k.drive(c, 0.0, 1, held=True)
        self.assertEqual(self.k.now_on, HALF, "held: the teleport's half, never the wait set")
        c = conn(below_game=False)
        with mock.patch.object(earthd, "CATCHUP_LEND_AT_NORMAL", True):
            self.k.drive(c, 40.0, 1)
        self.assertTrue(c.catchup and c.s.boost_on, "BNGE_CATCHUP_LEND_NORMAL=1: as before")

    def test_more_cores_the_longer_it_is_behind(self):
        c = conn()
        self.k.drive(c, 40.0, 20)
        self.assertEqual(self.k.pins, [QUARTER, HALF, WAIT], "each once")

    def test_no_time_limit_while_behind(self):
        c = conn()
        self.k.drive(c, 40.0, 1200)
        self.assertEqual(self.k.now_on, WAIT)
        self.assertTrue(c.s.boost_on)

    def test_off_once_caught_up(self):
        c = conn()
        self.k.drive(c, 40.0, 20)
        c.behind = lambda: False
        self.k.drive(c, 40.0, 2)
        self.assertEqual(self.k.now_on, WAIT, "not at the first tile")
        self.k.drive(c, 40.0, 3)
        self.assertEqual(self.k.now_on, OWN)
        self.assertFalse(c.catchup or c.s.boost_on)
        n = len(self.k.pins)
        self.k.drive(c, 0.0, 600)
        self.assertEqual(len(self.k.pins), n, "nothing urgent: the game keeps its cores")

    def test_the_standing_car_waits_too(self):
        # (bug 136, 23:54:04: the car stopped at the missing bridge, "caught up", four threads for ten minutes)
        c = conn()
        self.k.drive(c, 40.0, 3)
        self.k.drive(c, 0.0, 600)
        self.assertEqual(self.k.now_on, WAIT)
        c = conn()
        self.k.drive(c, 0.0, 600)
        self.assertEqual(self.k.now_on, WAIT, "parked from the start")
        c = conn(behind=False)
        n = len(self.k.pins)
        self.k.drive(c, 0.0, 600)
        self.assertEqual(len(self.k.pins), n, "parked, all there: nothing")

    def test_the_held_car_until_it_is_let_go(self):
        c = conn(behind=False)
        self.k.drive(c, 0.0, 0.5, held=True)
        self.assertEqual(self.k.now_on, WAIT, "at once")
        self.k.drive(c, 0.0, 600, held=True)
        self.assertEqual(self.k.now_on, WAIT, "no limit")
        self.assertFalse([p for p in self.k.pins if 0 in p], "never every core")
        self.k.drive(c, 0.0, 5)
        self.assertEqual(self.k.now_on, OWN)

    def test_rough_ground_under_the_car(self):
        c = conn(behind=False)
        c.block, c.refining = types.SimpleNamespace(cx=0.0, cy=128.0), {(1, 0.0, 128.0)}
        self.k.drive(c, 40.0, 60)
        self.assertEqual(self.k.now_on, QUARTER, "driving on a stand-in: no more")
        self.k.drive(c, 0.0, 3)
        self.assertEqual(self.k.now_on, WAIT)
        c.refining = set()
        self.k.drive(c, 0.0, 5)
        self.assertEqual(self.k.now_on, OWN)

    def test_a_borrow_setting_off_holds_for_the_guards_too(self):
        c = conn(boost_cpus=None, catchup_cpus=None, wait_cpus=None)
        with mock.patch.object(earthd, "CATCHUP_LEND_SHARE", 0.0):
            self.k.drive(c, 40.0, 20)
            self.k.drive(c, 0.0, 20, held=True)
        self.assertEqual(self.k.pins, [])

    def test_two_players_the_most_waiting_one_counts(self):
        a, b = conn(), conn(behind=False)
        b.s = a.s
        a.s.connections = {1: a, 2: b}.values()
        self.k.drive(a, 0.0, 3)
        self.k.drive(b, 0.0, 20)
        self.assertEqual(self.k.now_on, WAIT)
        b.behind = lambda: True
        self.k.drive(b, 40.0, 1)
        self.assertEqual(self.k.now_on, WAIT, "the other one drives: not less for the first")


class FrameGuardTest(unittest.TestCase):
    """Connection.frame_cap: the lend while driving follows the game's frame time (the game fell to 12-24 fps with the
    server on every core, Las Vegas 2026-10-15)."""

    def setUp(self):
        self.k = Clock(self)

    def test_slow_frames_take_cores_back(self):
        c = conn(behind=False)
        self.k.drive(c, 40.0, 30, ms=18.0)
        c.behind = lambda: True
        self.k.drive(c, 40.0, 10, ms=19.0)
        self.assertEqual(self.k.now_on, WAIT, "smooth: all of it")
        self.k.drive(c, 40.0, 4, ms=50.0)
        self.assertEqual(self.k.now_on, HALF)
        self.k.drive(c, 40.0, 8, ms=50.0)
        self.assertEqual(self.k.now_on, QUARTER)
        self.k.drive(c, 40.0, 20, ms=50.0)
        self.assertNotIn(OWN, self.k.pins, "never under the quarter lend")

    def test_tried_again(self):
        c = conn()
        self.k.drive(c, 40.0, 10, ms=20.0)
        self.k.drive(c, 40.0, 4, ms=50.0)
        self.assertEqual(self.k.now_on, HALF)
        self.k.drive(c, 40.0, 20, ms=20.0)
        self.assertEqual(self.k.now_on, WAIT)

    def test_a_slow_pc_is_measured_against_itself(self):
        c = conn(behind=False)
        self.k.drive(c, 40.0, 60, ms=40.0)
        c.behind = lambda: True
        self.k.drive(c, 40.0, 60, ms=44.0)
        self.assertEqual(self.k.now_on, WAIT)

    def test_one_freeze_is_no_slow_game(self):
        c = conn()
        self.k.drive(c, 40.0, 10, ms=20.0)
        self.k.drive(c, 40.0, 0.5, ms=3700.0)
        self.k.drive(c, 40.0, 10, ms=20.0)
        self.assertEqual(self.k.pins, [QUARTER, HALF, WAIT])

    def test_not_while_the_player_waits(self):
        c = conn()
        self.k.drive(c, 0.0, 60, ms=60.0)
        self.assertEqual(self.k.now_on, WAIT)


class TeleportBoostTest(unittest.TestCase):
    """The loading boost lasts until the place is there (bugs 136, 137: over by its 120 s three times in one evening,
    the ground still missing)."""

    def setUp(self):
        self.k = Clock(self)

    def ask(self, c, seq=1):
        c._prep_running = {seq}
        earthd.Connection.teleport_boost(c, "teleport", seq)

    def test_until_the_place_is_there(self):
        c = conn(behind=False)
        self.ask(c)
        self.assertEqual(self.k.now_on, WAIT, "at the request, no pose needed")
        self.k.drive(c, 0.0, 900)
        self.assertEqual(self.k.now_on, WAIT, "its first ground still being built after 15 minutes")
        c.s.load_boost(False, "far field done")     # (the old place's far field)
        self.assertTrue(c.s.boost_on)
        c._prep_running, c.arrive_seq, c.behind = set(), None, lambda: True     # (committed; its roads missing)
        self.k.drive(c, 0.0, 900)
        self.assertEqual(self.k.now_on, WAIT)
        c.behind = lambda: False
        self.k.drive(c, 0.0, 5)
        self.assertEqual(self.k.now_on, HALF, "the far field's rest: the boost as it was")
        self.k.drive(c, 0.0, earthd.BOOST_MAX_S + 5)
        self.assertEqual(self.k.now_on, OWN, "that with its limit")

    def test_over_when_the_far_field_was_done_meanwhile(self):
        c = conn()
        self.ask(c)
        c._prep_running, c.arrive_seq = set(), None
        self.k.drive(c, 0.0, 10)
        c.behind, c.far.dirty = (lambda: False), False
        self.k.drive(c, 0.0, 5)
        self.assertEqual(self.k.now_on, OWN)

    def test_a_failed_or_ignored_teleport(self):
        c = conn(behind=False)
        self.ask(c)
        earthd.Connection._prep_end(c, {"seq": 1, "done": False})
        self.assertFalse(earthd.Connection.arriving(c, self.k.t))
        self.ask(c, 2)
        c._prep_seq = 2
        earthd.Connection._prep_end(c, {"seq": 2, "done": True})
        self.assertTrue(earthd.Connection.arriving(c, self.k.t))
        self.k.t += earthd.ARRIVE_COMMIT_S + 1
        self.assertFalse(earthd.Connection.arriving(c, self.k.t), "sent, never switched to: the mod's wait")

    def test_a_catch_up_becomes_the_teleports(self):
        c = conn()
        self.k.drive(c, 40.0, 1)
        self.assertTrue(c.catchup)
        self.ask(c)
        self.assertFalse(c.catchup)
        self.assertTrue(c.s.boost_on)
        self.assertEqual(self.k.now_on, WAIT)

    def test_a_split_keeps_its_cores_and_gives_back_the_boosts(self):
        c = conn()
        with mock.patch.object(earthd.cpupin, "full_split", lambda s, g: (set(range(16)), {0, 1, 2, 3})):
            self.assertTrue(c.s.split_boost(True, "3D map"))
        self.k.drive(c, 0.0, 10)
        self.assertEqual(self.k.now_on, set(range(16)))
        c.s.split_boost(False, "3D map closed")
        self.assertEqual(self.k.now_on, WAIT)

    def test_no_game_left(self):
        c = conn()
        self.k.drive(c, 0.0, 10)
        c.s.boost_check()
        self.assertTrue(c.s.boost_on)
        self.k.t += earthd.BOOST_NO_POSE_S + 1
        c.s.boost_check()
        self.assertFalse(c.s.boost_on or c.catchup)
        self.assertEqual(self.k.now_on, OWN)


class StartBoostTest(unittest.TestCase):
    """The start's place is made with a waiting player's CPUs until the game is there (Server.start_boost, bug 360)."""

    def server(self, k, wait=WAIT):
        c = conn(k)
        s = c.s
        s.start_boost = types.MethodType(earthd.Server.start_boost, s)
        s.start_boost_until, s.connections, s.wait_cpus = None, set(), wait
        return c, s

    def test_on_until_the_game_is_there(self):
        k = Clock(self)
        c, s = self.server(k)
        s.start_boost()
        self.assertTrue(s.boost_on)
        self.assertEqual(k.now_on, WAIT)
        k.t += earthd.BOOST_NO_POSE_S + 1
        s.boost_check()
        self.assertTrue(s.boost_on, "ended with the game still loading")
        s.connections = [c]
        earthd.Connection.teleport_boost(c, "joining")
        self.assertTrue(s.boost_on)
        self.assertIsNone(s.start_boost_until)

    def test_ends_without_a_game(self):
        k = Clock(self)
        _c, s = self.server(k)
        s.start_boost()
        k.t += earthd.START_BOOST_MAX_S + 1
        s.boost_check()
        self.assertFalse(s.boost_on)
        self.assertEqual(k.now_on, OWN)

    def test_nothing_to_lend_or_a_game_there(self):
        k = Clock(self)
        c, s = self.server(k)
        s.boost_cpus = None
        s.start_boost()
        self.assertFalse(s.boost_on)
        s.boost_cpus, s.connections = HALF, [c]
        s.start_boost()
        self.assertFalse(s.boost_on)


class PoseBoostTest(unittest.TestCase):
    """The same through the native pose (host/pose.rs, motion), which holds the boost's own ends."""

    class Stop(Exception):
        pass

    def pose(self, c, held=None):
        def stop(*a):
            raise self.Stop
        c.__dict__.update(slots_gone=lambda *a: None, weather=types.SimpleNamespace(on_pose=lambda *a: None),
                          intent=types.SimpleNamespace(feed=lambda *a: None), intent_aid=1, focus=(0.0, 0.0),
                          teleport_pending=False, focus_hint=None, _pose_ground=stop)
        c.s.__dict__.update(claim_sessions=lambda *a: None, anchors={1: None}, mapdata=None, horizon=False)
        for name in ("hold_boost", "catch_up", "_vel_sane"):   # _vel_sane: bug 149, on_pose calls it before the kernel
            setattr(c, name, types.MethodType(getattr(earthd.Connection, name), c))
        msg = {"type": "pose", "anchorId": 1, "x": 0.0, "y": 0.0, "z": 0.0, "vx": 0.0, "vy": 0.0, "guardHold": held}
        with self.assertRaises(self.Stop):
            earthd.Connection.on_pose(c, msg)

    def test_no_timeout_while_waiting(self):
        k = Clock(self)
        c = conn()
        c.pz = 0.0
        earthd.Connection.teleport_boost(c, "teleport")
        for _ in range(600):
            k.t += 0.5
            self.pose(c)
        self.assertTrue(c.s.boost_on, "five minutes, the roads still missing")
        self.assertEqual(k.now_on, WAIT)
        c.behind = lambda: False
        for _ in range(int(2 * earthd.BOOST_MAX_S) + 20):
            k.t += 0.5
            self.pose(c)
        self.assertFalse(c.s.boost_on, "all there: the boost's own end")
        self.assertEqual(k.now_on, OWN)
        self.pose(c, held=True)
        self.assertEqual(k.now_on, WAIT, "guardHold")


class BehindTest(unittest.TestCase):
    """Connection.behind: a pending block counts while it is not answered yet; answered, the commit is the mod's
    (Fells Point 2026-11-07: answered in 0-4 s, the boost on 13-22 s after the request, at 20-60 mph)."""

    def make(self, answered, roads=(5, 5)):
        c = types.SimpleNamespace(pending_block="B", block="A", pending_at=time.monotonic() - 10,
                                  pending_answered=answered, s=types.SimpleNamespace(mapdata=object()),
                                  roads=types.SimpleNamespace(progress=lambda near_m=None: roads if near_m else (0, 9)))
        return earthd.Connection.behind(c)

    def test_unanswered_block_is_behind(self):
        self.assertTrue(self.make(False))

    def test_answered_block_is_not(self):
        self.assertFalse(self.make(True))

    def test_roads_still_count(self):
        self.assertTrue(self.make(True, roads=(3, 5)))

    def test_the_roads_reach_further_at_speed(self):
        asked = []
        for v in (0.0, 30.0, 54.0, 90.0):
            c = types.SimpleNamespace(pending_block=None, vel=(0.0, v), s=types.SimpleNamespace(mapdata=object()),
                                      roads=types.SimpleNamespace(progress=lambda near_m: asked.append(near_m) or (1, 1)))
            earthd.Connection.behind(c)
        self.assertEqual(asked, [300.0, 300.0, 432.0, 600.0])

    def test_only_the_road_tiles_near_the_car(self):
        self.assertFalse(self.make(True, roads=(5, 5)), "the radius asked: SEND_M's far edge (0 of 9) not counted")

    def test_geotracker_progress_by_distance(self):
        import roads
        t = roads.GeoTracker()
        t.car, t.car_m = {(1, 1), (2, 2), (3, 3)}, {(1, 1): 50.0, (2, 2): 250.0, (3, 3): 600.0}
        t.sent, t.skins, t.retry = {(1, 1), (2, 2)}, {(1, 1), (2, 2)}, {}
        self.assertEqual(t.progress(), (2, 3))
        self.assertEqual(t.progress(near_m=300.0), (2, 2), "within 300 m: all done")


class FirstRoadsDueTest(unittest.TestCase):
    """Server.first_roads_due (the gravity download waits while it is true), with the real road tile tracker."""

    def due(self, sent=(), mapdata=True, **conn):
        import roads
        t = roads.GeoTracker()
        t.car, t.car_m = {(1, 1), (2, 2), (3, 3)}, {(1, 1): 50.0, (2, 2): 250.0, (3, 3): 600.0}
        t.sent, t.skins = set(sent), set(sent)
        c = types.SimpleNamespace(**{"active": 7, "roads": t, "refining": set(), **conn})
        return earthd.Server.first_roads_due(types.SimpleNamespace(connections={1: c}.values(), mapdata=mapdata))

    def test_the_roads_near_the_car(self):
        near = [(1, 1), (2, 2)]
        self.assertTrue(self.due(near[:1]))
        self.assertFalse(self.due(near), "the tile 600 m away is not waited for")
        self.assertFalse(self.due(mapdata=None), "no map data: no roads to wait for")

    def test_the_place_and_its_ground(self):
        near = [(1, 1), (2, 2)]
        self.assertTrue(self.due(near, teleport_pending=True))
        self.assertTrue(self.due(near, preparing_aid=8))
        self.assertTrue(self.due(near, refining={(7, 0.0, 0.0)}))
        self.assertFalse(self.due(near, refining={(6, 0.0, 0.0)}), "the left place's")
        self.assertFalse(self.due(active=None), "nowhere yet")


class FarLimitTest(unittest.TestCase):
    """Server.far_limit: every far process with the 3D map or a teleport's loading boost (the player waits), the
    driving few with the catch-up boost (the player drives: the near world is behind, not the far one)."""

    def server(self, boost=False, **conn):
        c = types.SimpleNamespace(**conn)
        return types.SimpleNamespace(far_max=9, far_drive=3, boost_on=boost, connections=[c])

    def test_driving(self):
        self.assertEqual(earthd.Server.far_limit(self.server()), 3)

    def test_map_open(self):
        self.assertEqual(earthd.Server.far_limit(self.server(map_open=True)), 9)
        self.assertEqual(earthd.Server.far_limit(self.server(boost=True, catchup=True, map_view=True)), 9)

    def test_teleport_boost(self):
        self.assertEqual(earthd.Server.far_limit(self.server(boost=True, catchup=False)), 9)
        self.assertEqual(earthd.Server.far_limit(self.server(boost=True)), 9)

    def test_catch_up_boost_keeps_the_driving_few(self):
        s = self.server(boost=True, catchup=True)
        self.assertEqual(earthd.Server.far_limit(s), 3)
        with mock.patch.object(earthd, "CATCHUP_FAR", True):
            self.assertEqual(earthd.Server.far_limit(s), 9, "BNGE_CATCHUP_FAR=on: as before")
        # (pools.ElasticPool.want is far_limit: within the base, the catch-up starts no far-tile burst)


if __name__ == "__main__":
    unittest.main()


class SplitBoostTest(unittest.TestCase):
    """Server.split_boost: every core for the paused game's 3D map and the fast pre-cache."""

    def server(self):
        return types.SimpleNamespace(boost_full=False, boost_on=False, server_cpus={6, 7, 14, 15},
                                     game_cpus={0, 1, 2, 3, 4, 5, 8, 9, 10, 11, 12, 13},
                                     boost_cpus={3, 4, 5, 6, 7, 11, 12, 13, 14, 15})

    def test_split_then_back(self):
        for pin in (False, True):   # (BNGE_FULL_PIN_GAME, off: the game's threads squeezed onto two cores and spread
            s, pins = self.server(), []             # back froze it in its TextureCooker, 2026-11-11)
            with mock.patch.object(earthd.cpupin, "pin_tree", lambda cpus: pins.append(("server", set(cpus))) or 1), \
                    mock.patch.object(earthd.cpupin, "pin_game", lambda cpus: pins.append(("game", set(cpus))) or 1), \
                    mock.patch.object(earthd, "FULL_PIN_GAME", pin):
                self.assertTrue(earthd.Server.split_boost(s, True, "3D map"))
                self.assertFalse(earthd.Server.split_boost(s, True, "3D map"), "on already")
                earthd.Server.split_boost(s, False, "3D map closed")
            self.assertEqual([p for p in pins if p[0] == "server"],
                             [("server", s.server_cpus | s.game_cpus), ("server", s.server_cpus)])
            self.assertEqual(len([p for p in pins if p[0] == "game"]), 2 if pin else 0)

    def test_not_over_full_priority(self):
        s = self.server()
        s.boost_full = True
        self.assertFalse(earthd.Server.split_boost(s, True, "3D map"))


class BorrowSettingTest(unittest.TestCase):
    """GitHub #1643 (tq498): the settings page's "Borrow game cores when behind" off = no game core lent at all: the
    teleport's half boost (--load-boost off) and the catch-up lend (BNGE_CATCHUP_LEND=0), applied in start_cores as
    the page's other server choices; on or absent (an old file) = as before."""
    KEY = "serverBorrowCores"

    def start(self, settings, env=None, load_boost=None):   # (None: --load-boost not given, the parser's default)
        args = types.SimpleNamespace(max_ram_gb=None, telemetry=None, offline=True, user_dir=None, nice=earthd.NICE,
                                     pin="off", load_boost=load_boost)
        with mock.patch.dict(os.environ, {}, clear=False), \
                mock.patch.object(earthd.cpupin, "start_snapshot", return_value=dict(settings)), \
                mock.patch.object(earthd, "CATCHUP_LEND_SHARE", earthd.CATCHUP_LEND_SHARE):
            os.environ.pop("BNGE_CATCHUP_LEND", None)
            os.environ.update(env or {})
            earthd.start_cores(args)
            self.assertIsNone(args.settings_error)
            return args, os.environ.get("BNGE_CATCHUP_LEND"), earthd.CATCHUP_LEND_SHARE

    def test_off_lends_nothing(self):
        args, env, share = self.start({self.KEY: False})
        self.assertEqual((args.load_boost, env, share), ("off", "0", 0.0))
        self.assertNotIn(self.KEY, args.hand)
        self.assertIn("no game cores borrowed", args.chosen)
        with mock.patch.object(earthd.cpupin, "boosted", lambda *a, **k: {0, 1, 2, 3, 4, 5, 6, 7}):
            self.assertEqual(earthd.lend_sets(args.load_boost, {6, 7}, {0, 1, 2, 3, 4, 5}), (None, None),
                             "no cores to lend: the teleport's boost and the catch-up's")
        c, pins = conn(boost_cpus=None), []
        with mock.patch.object(earthd, "CATCHUP_LEND_SHARE", share), \
                mock.patch.object(earthd.cpupin, "pin_tree", lambda cpus: pins.append(cpus) or 1):
            earthd.Connection.catch_up(c, 40.0)
        self.assertEqual(pins, [])
        self.assertIsNone(earthd.wait_lend(None, {6, 7}, {0, 1, 2, 3, 4, 5}))

    def test_on_or_absent_as_before(self):
        for d in ({}, {self.KEY: True}, {self.KEY: "no"}, {self.KEY: 2}, {"version": 1}):
            with self.subTest(d=d):
                args, env, share = self.start(d)
                self.assertEqual((args.load_boost, env, share), ("on", None, earthd._catchup_lend_share({})))
                self.assertNotIn(self.KEY, args.hand)
        fake = lambda s, g, share=0.5: set(s) | ({3, 4, 5} if share >= 0.5 else {5})    # noqa: E731
        with mock.patch.object(earthd.cpupin, "boosted", fake), \
                mock.patch.object(earthd, "CATCHUP_LEND_SHARE", 0.25):
            self.assertEqual(earthd.lend_sets("on", {6, 7}, {0, 1, 2, 3, 4, 5}), ({3, 4, 5, 6, 7}, {5, 6, 7}),
                             "both lends as before")
            self.assertEqual(earthd.lend_sets("off", {6, 7}, {0, 1, 2, 3, 4, 5}), (None, None))

    def test_the_players_core_count_keeps_the_smaller_lend(self):
        with mock.patch.dict(os.environ, {"BNGE_SERVER_CORES": "2"}):
            self.assertEqual(earthd.wait_lend(HALF, OWN, set(range(12))), HALF)

    def test_set_by_hand_wins(self):
        # (Codex r1 P2-1 / P2-2: any lend set by hand, --load-boost on or off or BNGE_CATCHUP_LEND of any value, beats
        # the page, which then changes nothing, and is fixed on the restart page: the effect and the page agree)
        cases = (({self.KEY: False}, {}, "on", ("on", None, 0.25)),            # flag on + setting off
                 ({self.KEY: True}, {}, "off", ("off", None, 0.25)),           # flag off + setting on
                 ({}, {}, "off", ("off", None, 0.25)),
                 ({self.KEY: False}, {"BNGE_CATCHUP_LEND": "0.5"}, None, ("on", "0.5", 0.5)),   # env 0.5 + off
                 ({self.KEY: True}, {"BNGE_CATCHUP_LEND": "0.5"}, None, ("on", "0.5", 0.5)),
                 ({self.KEY: True}, {"BNGE_CATCHUP_LEND": "0"}, None, ("on", "0", 0.0)),       # env 0 + setting on
                 ({self.KEY: False}, {"BNGE_CATCHUP_LEND": "0"}, "on", ("on", "0", 0.0)))
        for d, env, flag, want in cases:
            with self.subTest(d=d, env=env, flag=flag), \
                    mock.patch.object(earthd, "_catchup_lend_share",
                                      lambda e: float(e.get("BNGE_CATCHUP_LEND", "0.25"))):
                args, got_env, share = self.start(d, env=env, load_boost=flag)
                self.assertEqual((args.load_boost, got_env, share), want)
                self.assertIn(self.KEY, args.hand, "fixed on the restart page")
                self.assertNotIn("no game cores borrowed", args.chosen, "the page changed nothing")

    def test_parser_default_is_not_given(self):
        # (the sentinel: an explicit --load-boost on is told from the default, the help's default on unchanged)
        ap = earthd.earthargs.build_parser(earthd.parser_spec(), "/nonexistent-home")
        self.assertIsNone(ap.parse_args([]).load_boost)
        self.assertEqual(ap.parse_args(["--load-boost", "on"]).load_boost, "on")
        self.assertEqual(ap.parse_args(["--load-boost", "off"]).load_boost, "off")

    def test_failed_read_keeps_the_default_on(self):
        args = types.SimpleNamespace(max_ram_gb=None, telemetry=None, offline=True, user_dir=None, nice=earthd.NICE,
                                     pin="off", load_boost=None)
        with mock.patch.dict(os.environ, {}, clear=False), \
                mock.patch.object(earthd.cpupin, "start_snapshot", side_effect=RuntimeError("x")), \
                mock.patch.object(earthd, "CATCHUP_LEND_SHARE", earthd.CATCHUP_LEND_SHARE):
            earthd.start_cores(args)
        self.assertIsNotNone(args.settings_error)
        self.assertEqual(args.load_boost, "on")
