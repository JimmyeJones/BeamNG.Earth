"""world_reset (Connection.forget_world): the mod's level started again after another level in the same game, so it has
none of the tiles this connection sent. The geotile trackers keep what they sent across anchors and the far field
keeps its global tiles at a commit: after a stock map and back, the roads and buildings stayed missing until a teleport
(game perf report 2026-11-12, #10). Every tracker forgets, and the next commit starts with no previous frame."""
import concurrent.futures
import os
import sys
import unittest
import unittest.mock
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import earthd  # noqa: E402
import vegetation  # noqa: E402


class WorldResetTest(unittest.TestCase):
    def test_every_tracker_forgets(self):
        veg = vegetation.Tracker(geo=True)
        veg.sent = {(1, 2), (3, 4)}
        veg.aid = 7
        far = vegetation.Tracker(kind="bldfar", geo=True)
        far.sent = {(5, 6)}
        roads = SimpleNamespace(closed=False, close=lambda: setattr(roads, "closed", True))
        conn = SimpleNamespace(road_geo=True, roads=roads, signs=earthd.signstream.Tracker(), veg=veg, bldfar=far,
                               bldsky=None, brfar=None, turbines=vegetation.Tracker(kind="turbines", geo=True),
                               distant_traffic=vegetation.Tracker(kind="traffic", geo=True),
                               distant_traffic_far=vegetation.Tracker(kind="traffic_far", geo=True),
                               nav=earthd.navgraphmod.Tracker(), active=7, desired={}, refined={1},
                               node_changed={1: 0}, far=earthd.msgs.FarState(earthd._far_cfg()))
        g = earthd.farfield.GTile(12, 1, 1, 3, (0, 0, 1, 0, 1, 1, 0, 1), 1.0)
        conn.far.set_desired({g.key: g})
        conn.far.set_shown({(earthd.GLOBAL_AID, g.key): (0, 0, 1, 1)})
        conn.far.set_sent({g.key: g})
        conn.far.set_queue([g])
        conn.signs.sent = {(0, 0)}
        earthd.Connection.forget_world(conn)
        self.assertTrue(roads.closed)
        self.assertIsInstance(conn.roads, earthd.roadsmod.GeoTracker)      # (road_geo: a fresh geotile tracker)
        self.assertEqual(conn.roads.sent, set())
        self.assertEqual(conn.signs.sent, set())
        self.assertEqual((veg.sent, veg.aid, far.sent), (set(), None, set()))
        self.assertIsNone(conn.active)
        f = conn.far
        self.assertEqual((f.shown, f.sent, conn.desired, f.groups, f.queue, f.qi), ({}, {}, {}, [], [], 0))
        self.assertEqual((conn.refined, conn.node_changed, f.failed), (set(), {}, set()))

    def test_a_build_in_flight_is_not_counted_as_sent(self):
        """A build started for the level left that ends between world_reset and the next anchor's commit: the mod has no
        anchor to put it in (trees.lua drops it), and counted as sent it was missing until the car had driven away."""
        for kind in ("veg", "bldfar", "turbines"):
            tr = vegetation.Tracker(kind=kind, geo=True)
            tr.aid = 7
            jobs, sent = [], []
            loop = SimpleNamespace(run_in_executor=lambda *_a: jobs.append(concurrent.futures.Future()) or jobs[-1])
            conn = SimpleNamespace(s=SimpleNamespace(out_dir=None), send=sent.append)
            tr._start(conn, loop, lambda *_a: None, (1, 2))
            tr.forget()
            if not jobs[0].cancelled():
                jobs[0].set_result(vegetation.staging.Inlined(("/temp/x.json", 1, (39.0, -76.0), 0.0), None))
            self.assertEqual((sent, tr.sent, tr.building, tr.futs), ([], set(), set(), {}), kind)
            tr._start(conn, loop, lambda *_a: None, (1, 2))         # (asked for again at the new anchor's first pose)
            jobs[1].set_result(vegetation.staging.Inlined(("/temp/x.json", 1, (39.0, -76.0), 0.0), None))
            self.assertEqual((len(sent), tr.sent), (1, {(1, 2)}), kind)


class LevelLoadingTest(unittest.TestCase):
    """'level_loading': the worker processes started while our level loads, each pool once (Server.start_workers)."""

    def test_every_pool_once(self):
        asked = []
        pool = lambda name: SimpleNamespace(prestart=lambda: asked.append(name) or True)    # noqa: E731
        block, road, far = pool("block"), pool("road"), pool("far")
        # (a small machine: one block process for both lanes; the v2 host's pools have no prestart)
        s = SimpleNamespace(block_pools=[(block, None), (block, None)], road_pool=road, far_pool=far, photo_pool=None)
        earthd.Server.start_workers(s).join(10)
        self.assertEqual(asked, ["block", "road", "far"])
        with unittest.mock.patch.object(earthd, "START_WORKERS", False):
            self.assertIsNone(earthd.Server.start_workers(s))
        s = SimpleNamespace(block_pools=[], road_pool=object(), far_pool=None)
        self.assertIsNone(earthd.Server.start_workers(s))
        self.assertEqual(len(asked), 3)

    def test_the_message_starts_them(self):
        calls = []
        conn = SimpleNamespace(closing=False, lease=object(), s=SimpleNamespace(start_workers=lambda: calls.append(1)))
        earthd.Connection.dispatch(conn, {"type": "level_loading"})
        self.assertEqual(calls, [1])


if __name__ == "__main__":
    unittest.main()
