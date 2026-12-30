"""blockworker._NavBand: the AI graph's terrain-bump road band plans no cells past NAV_GRADED_M (Codex review of PR
#1407: with BNE_TERRAIN_BUMPS on, the band planned every cell of the graph's 2.2 km window)."""
import inspect
import os
import sys
import types
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import blockworker  # noqa: E402
import earthd  # noqa: E402
import geodesy  # noqa: E402
import revisit  # noqa: E402
import roads  # noqa: E402


class FakeGrader:
    def __init__(self):
        self.calls = []

    def road_band(self, lat, lon, reach, planned_only=False):
        self.calls.append((len(lat), planned_only))
        return np.full(len(lat), not planned_only)


class NavBandTest(unittest.TestCase):
    def test_far_points_ask_planned_cells_only(self):
        frame = geodesy.EnuFrame(50.0, 9.0)
        e = np.array([0.0, 500.0, blockworker.NAV_GRADED_M + 50.0, -2000.0])
        la, lo, _ = frame.enu_to_geodetic(e, np.zeros(4), 0.0)
        g = FakeGrader()
        got = blockworker._NavBand(g, frame, 0.0, 0.0).road_band(la, lo, 12.0)
        self.assertEqual(sorted(g.calls), [(2, False), (2, True)])
        np.testing.assert_array_equal(got, [True, True, False, False])

    def test_all_near(self):
        frame = geodesy.EnuFrame(50.0, 9.0)
        la, lo, _ = frame.enu_to_geodetic(np.array([10.0, 20.0]), np.zeros(2), 0.0)
        g = FakeGrader()
        blockworker._NavBand(g, frame, 0.0, 0.0).road_band(la, lo, 12.0)
        self.assertEqual(g.calls, [(2, False)])


class NavScopeTest(unittest.TestCase):
    """The AI graph is made in a build scope: what a cell's roads made short is handed on inside it. Without one every
    road made its cell's specs again, 20-25 s a graph, and Autodrive stood for want of road (US 220, 2026-12-26)."""

    def test_short_specs_are_not_made_for_every_road(self):
        made, seen = [], []
        layer = {}

        def specs():
            made.append(1)
            revisit.fault(here=True)        # (what they need is not there: they are never kept)
            return ["spec"]

        def graph(*a):
            f0 = revisit.thread_faults()
            for _ in range(50):
                got, whole = roads._build_made(layer, "_road_specs", specs)
                self.assertEqual((got, whole), (["spec"], False))
            seen.append((revisit.outermost(), revisit.thread_faults() - f0))
            return "path", 1, 1
        with mock.patch.object(blockworker, "_navgraph", graph):
            self.assertEqual(blockworker.navgraph(*range(12)), ("path", 1, 1))
        self.assertLessEqual(len(made), 2)
        self.assertIsNotNone(seen[0][0])
        self.assertGreaterEqual(seen[0][1], 50, "each read says its fault again")
        self.assertIsNone(revisit.outermost(), "the scope ends with the graph")
        blockworker_made = len(made)
        roads._build_made(layer, "_road_specs", specs)
        self.assertEqual(len(made), blockworker_made + 1, "not kept past the build")


class NavFirstTest(unittest.TestCase):
    """Connection.nav_first: the next graph goes before the waiting road tiles only when the car is about to run out."""

    def first(self, x, v, centre=(0.0, 0.0), aid=1, took=()):
        c = types.SimpleNamespace(s=types.SimpleNamespace(nav_took=took), focus=(x, 0.0), vel=(v, 0.0), nav=types.SimpleNamespace(aid=aid, centre=centre))
        return earthd.Connection.nav_first(c, 1)

    def test_when(self):
        self.assertFalse(self.first(-100.0, 25.0), "ordinary driving: its turn")
        self.assertTrue(self.first(-100.0, 58.0), "130 mph: 21 s of road left")
        self.assertTrue(self.first(950.0, 0.0), "standing at the end of the graph")
        self.assertTrue(self.first(3000.0, 0.0), "out of it")
        self.assertFalse(self.first(0.0, 58.0, centre=None), "no graph yet: the road tiles first")
        self.assertFalse(self.first(0.0, 58.0, aid=2), "a new anchor's first graph")

    def test_when_goes_by_what_graphs_take(self):
        """Bug 354: graphs of 30 s, asked for first with 30 s of road left: the car stood 27 s."""
        self.assertEqual(earthd.nav_need_s(()), 35.0)
        self.assertEqual(earthd.nav_need_s((3.0, 5.0, 82.0)), 35.0)     # (one slow one: not the middle)
        self.assertEqual(earthd.nav_need_s((30.0, 5.0, 36.0)), 45.0)
        self.assertEqual(earthd.nav_need_s((12.0, 40.0)), 55.0)
        self.assertFalse(self.first(100.0, 25.0), "40 s of road left")
        self.assertTrue(self.first(100.0, 25.0, took=(30.0, 31.0, 5.0)))

    def test_its_time_is_noted(self):
        import concurrent.futures
        import threading
        fut = concurrent.futures.Future()

        def submit(*_a):
            threading.Timer(0.05, fut.set_running_or_notify_cancel).start()
            threading.Timer(0.30, fut.set_result, (("/x/navgraph_1_1.json", 1, 1),)).start()
            return fut
        anchor = types.SimpleNamespace(lat=37.0, lon=-79.9, zooms=[16], frame=geodesy.EnuFrame(37.0, -79.9))
        s = types.SimpleNamespace(anchors={1: anchor}, mapdata=object(), road_pool=types.SimpleNamespace(submit=submit),
                                  airports_db=None, dej_on=False, vfs_dir="/x", left_hand=lambda a: False,
                                  out_dir=os.path.join(os.path.dirname(os.path.abspath(__file__)), "no-such-folder"),
                                  mph=lambda a: True)
        with mock.patch.object(earthd.navgraphmod, "country_at", lambda *a: "US"), \
                mock.patch.object(earthd, "_borders", lambda s_: False), mock.patch.object(earthd, "NAV_ASK_S", 0.01):
            earthd.Server.build_navgraph(s, 1, 0.0, 0.0, 1)
        self.assertEqual(len(s.nav_took), 1)
        self.assertGreater(s.nav_took[0], 0.1)
        self.assertLess(s.nav_took[0], 0.29, "its wait for a process is not in it")

    def test_submitted_first(self):
        calls = []
        pool = types.SimpleNamespace(submit=lambda *a: calls.append("submit") or fut,
                                     submit_first=lambda *a: calls.append("first") or fut)
        fut = types.SimpleNamespace(result=lambda: ("/x/navgraph_1_1.json", 1, 1))
        anchor = types.SimpleNamespace(lat=37.0, lon=-79.9, zooms=[16], frame=geodesy.EnuFrame(37.0, -79.9))
        s = types.SimpleNamespace(anchors={1: anchor}, mapdata=object(), road_pool=pool, airports_db=None, dej_on=False,
                                  out_dir=os.path.join(os.path.dirname(os.path.abspath(__file__)), "no-such-folder"),
                                  vfs_dir="/x", left_hand=lambda a: False, mph=lambda a: True)
        with mock.patch.object(earthd.navgraphmod, "country_at", lambda *a: "US"), \
                mock.patch.object(earthd, "_borders", lambda s_: False):
            earthd.Server.build_navgraph(s, 1, 0.0, 0.0, 1)
            earthd.Server.build_navgraph(s, 1, 0.0, 0.0, 2, first=True)
        self.assertEqual(calls, ["submit", "first"])

    def quick(self, need, early=True, on=True, after=0.05, took=()):
        """The serials asked for and what early got, the whole graph taking 0.4 s and a quick one none."""
        import collections
        import concurrent.futures
        import threading
        asked, got = [], []

        def submit(_fn, *a):
            fut = concurrent.futures.Future()
            fut.set_running_or_notify_cancel()
            asked.append((a[8], a[12:]))
            res = (f"/x/navgraph_1_{a[8]}.json", 1, 1)
            if a[12:]:
                fut.set_result(res)
            else:
                threading.Timer(0.4, fut.set_result, (res,)).start()
            return fut
        anchor = types.SimpleNamespace(lat=37.0, lon=-79.9, zooms=[16], frame=geodesy.EnuFrame(37.0, -79.9))
        s = types.SimpleNamespace(anchors={1: anchor}, mapdata=object(), road_pool=types.SimpleNamespace(submit=submit),
                                  airports_db=None, dej_on=False, vfs_dir="/x", left_hand=lambda a: False,
                                  out_dir=os.path.join(os.path.dirname(os.path.abspath(__file__)), "no-such-folder"),
                                  mph=lambda a: True)
        with mock.patch.object(earthd.navgraphmod, "country_at", lambda *a: "US"), \
                mock.patch.object(earthd, "_borders", lambda s_: False), mock.patch.object(earthd, "NAV_ASK_S", 0.01), \
                mock.patch.object(earthd, "NAV_QUICK_S", after), mock.patch.object(earthd, "NAV_QUICK_ON", on):
            if took:
                s.nav_took = collections.deque(took, maxlen=earthd.NAV_TOOK_KEPT)
            whole = earthd.Server.build_navgraph(s, 1, 0.0, 0.0, 6, first=need, early=got.append if early else None)
        self.assertEqual(whole[0], "/x/navgraph_1_6.json")
        return asked, [g[0] for g in got]

    def test_a_quick_one_beside_a_slow_one(self):
        """Bug 354: 74 s for a graph of a first visit, the car standing at the end of the last one."""
        self.assertEqual(self.quick(lambda: True), ([(6, ()), (5, (True,))], ["/x/navgraph_1_5.json"]))
        self.assertEqual(self.quick(lambda: False), ([(6, ())], []), "road enough left")
        self.assertEqual(self.quick(lambda: True, early=False), ([(6, ())], []))
        self.assertEqual(self.quick(lambda: True, on=False), ([(6, ())], []))
        # already urgent when asked for (Atlanta, drive atlE, 2026-12-30: 96 s stood, no quick one made)
        self.assertEqual(self.quick(True), ([(6, ()), (5, (True,))], ["/x/navgraph_1_5.json"]))
        self.assertEqual(self.quick(False), ([(6, ())], []), "an anchor's first graph: none")
        # the last graphs slow: at once, not after NAV_QUICK_S
        self.assertEqual(self.quick(True, after=30.0)[1], [])
        self.assertEqual(self.quick(True, after=30.0, took=(40.0, 60.0))[1], ["/x/navgraph_1_5.json"])

    def test_a_waiting_one_becomes_urgent(self):
        """Bug 354: a graph waited 55 s behind road tiles; the car had run out of the old one meanwhile."""
        import collections
        import concurrent.futures
        import threading
        import pools
        pool = pools.SlotPool.__new__(pools.SlotPool)       # (its queue alone: no process)
        pool.sched, pool._queue_cv = None, threading.Condition()
        mine = concurrent.futures.Future()
        tiles = [(concurrent.futures.Future(), "tile", (), {}, None, []) for _ in range(3)]
        pool._queue = (collections.deque(tiles), collections.deque())
        pool.submit = lambda *a: pool._queue[0].append((mine, "graph", a, {}, None, [])) or mine
        asked = []

        def urgent():
            asked.append([j[1] for j in pool._queue[0]])
            if len(asked) == 4:         # (at the front by now: it runs)
                mine.set_result(("/x/navgraph_1_1.json", 1, 1))
            return len(asked) >= 3
        hurry = pool.hurry

        def hurried(fut):
            self.assertTrue(hurry(fut))
            urgent()
        pool.hurry = hurried
        anchor = types.SimpleNamespace(lat=37.0, lon=-79.9, zooms=[16], frame=geodesy.EnuFrame(37.0, -79.9))
        s = types.SimpleNamespace(anchors={1: anchor}, mapdata=object(), road_pool=pool, airports_db=None, dej_on=False,
                                  out_dir=os.path.join(os.path.dirname(os.path.abspath(__file__)), "no-such-folder"),
                                  vfs_dir="/x", left_hand=lambda a: False, mph=lambda a: True)
        with mock.patch.object(earthd.navgraphmod, "country_at", lambda *a: "US"), \
                mock.patch.object(earthd, "_borders", lambda s_: False), mock.patch.object(earthd, "NAV_ASK_S", 0.01):
            got = earthd.Server.build_navgraph(s, 1, 0.0, 0.0, 1, first=urgent)
        self.assertEqual(got[1:], (1, 1))
        self.assertEqual(asked[0], ["tile"] * 3)
        self.assertEqual(asked[2], ["tile"] * 3 + ["graph"])
        self.assertEqual(asked[3], ["graph"] + ["tile"] * 3)
        self.assertFalse(hurry(concurrent.futures.Future()))        # (not waiting: nothing moved)


class QuickStoreTest(unittest.TestCase):
    def test_a_quick_graph_gives_the_stores_no_ground(self):
        """Review of 354, 2026-12-30: a road process whose first job was a quick graph kept its half graded ground for
        the bridges and tunnels of every later graph and tile."""
        import threading
        import types
        import roads
        st = types.SimpleNamespace(lock=threading.RLock(), md=None)
        whole = lambda la, lo: la * 0 + 7.0        # noqa: E731
        with mock.patch.object(blockworker, "_st", lambda: st), \
                mock.patch.object(blockworker, "_joint_built", lambda: False):
            for name, cls in (("nav_bridges", roads.BridgeProfiles), ("bridges", roads.BridgeProfiles),
                              ("tunnels", roads.TunnelProfiles)):
                cs = blockworker._chain_store(name, cls, None)
                self.assertIsNone(cs.elev)
                region = types.SimpleNamespace(elev=None)
                cs.stores["r"] = region
                self.assertIs(blockworker._chain_store(name, cls, whole), cs)
                self.assertEqual(float(cs.elev(np.zeros(1), np.zeros(1))[0]), 7.0)
                self.assertEqual(float(region.elev(np.zeros(1), np.zeros(1))[0]), 7.0)
        src = inspect.getsource(blockworker._navgraph)
        self.assertIn("_nav_bridges(aid, frame, None if quick else elev)", src)
        self.assertIn("tunnel_profiles(aid, frame, None if quick else elev, g)", src)


if __name__ == "__main__":
    unittest.main()
