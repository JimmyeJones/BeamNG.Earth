"""routeplan (bug 327 part 3): the road plans further along the car's way, one cell at a time in a second process."""
import concurrent.futures
import os
import sys
import unittest
from types import SimpleNamespace as NS
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import blockworker
import earthd
import geodesy
import pools
import revisit
import routeplan

FRAME = geodesy.EnuFrame(39.27, -76.65)
ROUTE = [(0.0, 0.0), (3000.0, 0.0), (3000.0, 9000.0)]


class Pool:
    def __init__(self, workers=2):
        self.workers, self.jobs = workers, []

    def submit_low(self, fn, *args):
        f = concurrent.futures.Future()
        self.jobs.append((fn, args, f))
        return f


class Grader:
    def __init__(self):
        self.made, self.held, self.store = set(), set(), object()
        self.shared = NS(has=lambda k: tuple(k)[:3] in self.made, busy=lambda k: tuple(k)[:3] in self.held)

    def planned(self, k):
        return False


def server(workers=2, shared=False, preparing=()):
    req, pre = Pool(1), Pool(workers)
    a = NS(id=3, lat=39.27, lon=-76.65, frame=FRAME, grader=None)
    g = Grader()
    s = NS(block_pools=[(req, None), (req if shared else pre, None)], anchors_preparing=preparing, anchors={3: a},
           route_plan=None, out_dir="x", layout=NS(block=1024), grader_for=lambda _a: g)
    return s, a, g, pre


class Along(unittest.TestCase):
    def test_from_the_car_round_the_corner(self):
        p = routeplan.along(ROUTE, 2000.0, 5.0, far=2000.0, step=500.0)
        self.assertEqual([(round(x), round(y)) for x, y in p],
                         [(2000, 0), (2500, 0), (3000, 0), (3000, 500), (3000, 1000)])

    def test_off_the_route(self):
        self.assertEqual(routeplan.along(ROUTE, 1000.0, 200.0), [])

    def test_ends_with_the_route(self):
        self.assertEqual(routeplan.along(ROUTE, 3000.0, 9000.0), [(3000.0, 9000.0)])

    def test_the_way_without_a_route(self):
        self.assertEqual(routeplan.way(0.0, 0.0, 3.0, 0.0), [])
        p = routeplan.way(0.0, 0.0, 50.0, 0.0)
        self.assertLessEqual(p[-1][0], routeplan.FREE_M)
        self.assertGreater(p[-1][0], routeplan.FREE_M - routeplan.STEP_M)


class OneAtATime(unittest.TestCase):
    def setUp(self):
        self.now, self.pool, self.made = 0.0, Pool(), set()
        self.p = routeplan.Planner(lambda a, c: self.pool.submit_low(None, a, c), lambda a, c: c in self.made,
                                   clock=lambda: self.now)

    def test_nearest_first_and_one(self):
        self.assertEqual(self.p.update(3, ["a", "b", "c"]), "a")
        self.assertIsNone(self.p.update(3, ["a", "b", "c"]))
        self.pool.jobs[0][2].set_running_or_notify_cancel()
        self.assertIsNone(self.p.update(3, ["b", "c"]))     # (left behind, but running: no second one beside it)
        self.assertEqual(len(self.pool.jobs), 1)

    def test_a_waiting_one_left_behind_is_dropped(self):
        self.p.update(3, [(14, 0, 0), (14, 0, 1)])
        self.assertEqual(self.p.update(3, [(14, 0, 1)]), (14, 0, 1))
        self.assertTrue(self.pool.jobs[0][2].cancelled())

    def test_another_players_list_leaves_it(self):
        self.p.update(3, [(14, 0, 0)])
        self.assertIsNone(self.p.update(4, [(14, 9, 9)]))
        self.assertFalse(self.pool.jobs[0][2].cancelled())

    def test_a_failing_cell_is_given_up(self):
        for _ in range(4):
            self.p.update(3, [(14, 0, 0)])
            for _f, _a, f in self.pool.jobs:
                if not f.done():
                    f.set_exception(pools.Abandoned("x"))
        self.assertEqual(len(self.pool.jobs), routeplan.TRIES)

    def test_looks_once_a_second(self):
        self.assertTrue(self.p.due(3))
        self.p.update(3, [])
        self.assertFalse(self.p.due(3))
        self.now = 1.0
        self.assertTrue(self.p.due(3))


class OfTheServer(unittest.TestCase):
    def setUp(self):
        m = mock.patch.dict(os.environ, {earthd.plancachemod.RUN_ENV: "run"})
        m.start()
        self.addCleanup(m.stop)

    def far(self, s, a, g, pre, **kw):
        """Every cell it would give out, each made at once."""
        out = []
        for _ in range(40):
            if s.route_plan is not None:
                s.route_plan.looked.clear()
            c = earthd.Server.plan_route(s, a, 0.0, 0.0, 34.0, 0.0, **kw)
            if c is None:
                break
            out.append(c)
            g.made.add(c)
            pre.jobs[-1][2].set_result(True)
        return out

    def test_cells_the_warm_list_does_not_reach(self):
        import numpy as np
        s, a, g, pre = server()
        got = self.far(s, a, g, pre, route=np.array(ROUTE))
        warm = []
        ws = NS(grader_for=lambda _a: g, layout=s.layout, road_pool=object(), _ahead={}, late_focus=None,
                anchors_preparing=(3,),
                block_pools=[(object(), NS(put_nowait=warm.append)), (object(), NS(put_nowait=warm.append))])
        with mock.patch("roadz.PROVIDER", None):
            earthd.Server.warm_roads(ws, a, 0.0, 0.0, 34.0, 0.0)
        near = {(k.z, k.x, k.y) for k in warm[0][3]}
        la, lo, _ = FRAME.enu_to_geodetic(3000.0, 2900.0, 0.0)
        import mapcells
        k = mapcells.cell_of(float(la), float(lo))
        self.assertNotIn((k.z, k.x, k.y), near)
        self.assertIn((k.z, k.x, k.y), got)
        self.assertEqual(len(got), len(set(got)))

    def test_a_cell_being_made_is_left_out(self):
        s, a, g, pre = server()
        first = self.far(*server(), route=ROUTE)[0]
        g.held.add(first)
        self.assertNotEqual(earthd.Server.plan_route(s, a, 0.0, 0.0, 34.0, 0.0, route=ROUTE), first)

    def test_a_standing_car_on_its_route(self):
        s, a, g, pre = server()
        self.assertIsNotNone(earthd.Server.plan_route(s, a, 0.0, 0.0, 0.0, 0.0, route=ROUTE))
        s, a, g, pre = server()
        self.assertIsNone(earthd.Server.plan_route(s, a, 0.0, 0.0, 0.0, 0.0))

    def test_none_where_the_blocks_need_the_process(self):
        for kw in ({"workers": 1}, {"shared": True}, {"preparing": (3,)}):
            s, a, g, pre = server(**kw)
            self.assertIsNone(earthd.Server.plan_route(s, a, 0.0, 0.0, 34.0, 0.0, route=ROUTE), kw)
            self.assertEqual(pre.jobs, [])


class StandingLook(unittest.TestCase):
    """Bug 79: a standing car's cells in the order it would drive off the way the camera looks."""

    def order(self, vx=0.0, vy=0.0, look=None):
        s, a, g, pre = server()
        got = []
        ws = NS(grader_for=lambda _a: g, layout=s.layout, road_pool=object(), _ahead={}, late_focus=None,
                anchors_preparing=(3,),
                block_pools=[(object(), NS(put_nowait=got.append)), (object(), NS(put_nowait=got.append))])
        with mock.patch("roadz.PROVIDER", None):
            earthd.Server.warm_roads(ws, a, 0.0, 0.0, vx, vy, look=look)
        return [(k.z, k.x, k.y) for k in got[0][3]]

    def cell(self, x, y):
        import mapcells
        la, lo, _ = FRAME.enu_to_geodetic(x, y, 0.0)
        k = mapcells.cell_of(float(la), float(lo))
        return k.z, k.x, k.y

    def test_ahead_before_behind(self):
        """The cells under the car's own block first, whichever way it looks; then the one ahead before the one behind."""
        s, _a, _g, _pre = server()
        r = s.layout.block * earthd.heightmap.SQUARE / 2 + earthd.gradingmod.T_MAX + 40.0
        own = {self.cell(x, y) for x in (-r, 0, r) for y in (-r, 0, r)}
        for look in ((1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0)):
            o = self.order(look=look)
            self.assertEqual(set(o[:len(own)]), own, look)
            rest = o[len(own):]
            pos = [i for i, k in enumerate(rest) if self.side(k, look) > 0]
            neg = [i for i, k in enumerate(rest) if self.side(k, look) < 0]
            self.assertTrue(pos and neg, "cells on both sides")
            self.assertEqual(min(pos), 0, look)
            self.assertLess(sum(pos) / len(pos), sum(neg) / len(neg), look)

    def side(self, k, look):
        import mapcells
        la, lo = mapcells.CellKey(*k).center()
        e, n, _ = FRAME.geodetic_to_enu(la, lo, 0.0)
        return float(e) * look[0] + float(n) * look[1]

    def test_the_own_cell_first_and_none_lost(self):
        plain = self.order()
        for look in ((1.0, 0.0), (0.0, 1.0)):
            o = self.order(look=look)
            self.assertEqual(o[0], plain[0])
            self.assertLessEqual(set(plain), set(o))
            self.assertEqual(len(o), len(set(o)))

    def test_a_moving_car_goes_by_its_speed(self):
        self.assertEqual(self.order(20.0, 0.0, look=(-1.0, 0.0)), self.order(20.0, 0.0))

    def test_look_way(self):
        f = lambda **k: earthd.Connection.look_way(NS(**k))
        self.assertEqual(f(cam={"fx": 0.0, "fy": 0.5}), (0.0, 1.0))
        for k in ({}, {"cam": None}, {"cam": {}}, {"cam": {"fx": 0.0, "fy": 0.01}}, {"cam": {"fx": "a", "fy": 1}},
                  {"cam": {"fx": 1.0, "fy": 0.0}, "map_open": True}):
            self.assertIsNone(f(**k), k)


class OneProcess(OfTheServer):
    """A PC with one process for the blocks ahead: its own look-ahead goes on along the route."""
    test_cells_the_warm_list_does_not_reach = test_a_cell_being_made_is_left_out = None
    test_a_standing_car_on_its_route = test_none_where_the_blocks_need_the_process = None

    def lists(self, workers, route=ROUTE):
        s, a, _g, pre = server(workers)
        req_q, pre_q = [], []
        s.block_pools = [(s.block_pools[0][0], NS(put_nowait=req_q.append)), (pre, NS(put_nowait=pre_q.append))]
        s._ahead, s.road_pool, s.late_focus = {}, object(), None
        with mock.patch("roadz.PROVIDER", None):
            earthd.Server.warm_roads(s, a, 0.0, 0.0, 34.0, 0.0, route=route)
        return req_q[0], pre_q[0], s, a

    def test_the_list_goes_on_along_the_route(self):
        req, pre, s, a = self.lists(1)
        self.assertEqual(len(pre), 6)
        far = pre[5]
        self.assertTrue(far)
        self.assertEqual({tuple(k)[:3] for k in pre[3]} - {tuple(k)[:3] for k in req[3]}, {tuple(k)[:3] for k in far})
        self.assertEqual([k for k in pre[3] if k not in far], list(req[3]), "the near cells in their order")
        at = [i for i, k in enumerate(pre[3]) if k in far]
        self.assertEqual(at, list(range(at[0], at[0] + len(far))))
        self.assertTrue(set(earthd.Server.route_cells(s, a, 0.0, 0.0, 34.0, 0.0, None, ROUTE))
                        <= {tuple(k)[:3] for k in pre[3]})

    def test_two_processes_as_before(self):
        req, pre, _s, _a = self.lists(2)
        self.assertEqual((len(pre), pre[3]), (5, req[3]))


class InTheWorker(unittest.TestCase):
    def test_far_cells_wait_while_a_block_is_built(self):
        s = NS(cv=mock.MagicMock(), anchor=lambda *a: ("g", None))
        with mock.patch.object(blockworker, "_s", s), mock.patch.object(blockworker, "_BUILDING", [0]) as b:
            blockworker._take_warm(3, 0.0, 0.0, ["near", "far", "ring"], [False, ["far"]])
            self.assertEqual([k for _g, k in blockworker._warm_now()], ["near", "far", "ring"])
            b[0] = 1
            self.assertEqual([k for _g, k in blockworker._warm_now()], ["near", "ring"])
            blockworker._take_warm(3, 0.0, 0.0, ["near"], [False])
            self.assertEqual(s.warm_far, frozenset())

    def test_leaves_a_cell_another_makes_and_stops_its_own_look_ahead(self):
        g, seen = Grader(), []
        g.store = NS(planner_of_cell=lambda k: NS(_cell_plans=lambda k: seen.append(blockworker._FIRST[0])))
        with mock.patch.object(blockworker, "_s", NS(anchor=lambda *a: (g, None))), \
                mock.patch.object(blockworker, "_abandon_check", lambda *a, **k: mock.MagicMock()):
            self.assertTrue(routeplan.plan_cell(3, 0.0, 0.0, (14, 1, 2), "x"))
            g.held.add((14, 1, 2))
            self.assertFalse(routeplan.plan_cell(3, 0.0, 0.0, (14, 1, 2), "x"))
        self.assertEqual((seen, blockworker._FIRST[0]), ([1], 0))

    def test_outside_what_kept_places_depend_on(self):
        self.assertNotIn("routeplan.py", revisit.source_closure(os.path.dirname(os.path.abspath(routeplan.__file__))))


if __name__ == "__main__":
    unittest.main()
