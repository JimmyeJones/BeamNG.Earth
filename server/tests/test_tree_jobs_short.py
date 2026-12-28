"""treejobs (bug 327 part 4): a trees job lets the road process go after a few seconds while a car drives or waits."""
import contextlib
import os
import pickle
import sys
import threading
import unittest
from types import SimpleNamespace as NS
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import blockworker
import earthd
import geotiles
import mapcells
import revisit
import treejobs
from test_veg_geo_jobs import ANCHOR, FakePool

T0 = (37620, 49970)


def cells_of(k):
    _a, _b, s, w, n, e = geotiles.info(*k)
    return set(mapcells.cells_for_bbox(s, w, n, e))


class Grader:
    def __init__(self, made):
        self.made, self.asked = made, []
        self.shared = NS(has=lambda k: k in self.made)

    def planned(self, k):
        return False


class InTheWorker(unittest.TestCase):
    def run_job(self, tiles, made, cost=0.01, **kw):
        now, built = [0.0], []

        def one(aid, lat, lon, zoom, gx, gy, *a):
            now[0] += cost
            built.append((gx, gy))
            return ("tile", gx, gy)
        g = Grader(made)
        with mock.patch.object(blockworker, "veg_geo", one), \
                mock.patch.object(blockworker, "_s", NS(anchor=lambda *a: (g, None))), \
                mock.patch.object(blockworker, "_abandon_check", lambda *a, **k: contextlib.nullcontext()):
            out = treejobs.veg_geo_many(3, 39.27, -76.65, 15, tiles, "o", "v", False, clock=lambda: now[0], **kw)
        return out, built

    def test_a_tile_without_plans_is_left(self):
        far = (T0[0] + 40, T0[1])
        out, built = self.run_job([far, T0], self.round(T0), short=True)
        self.assertEqual(built, [T0])
        self.assertIs(out[0], treejobs.LATER)
        self.assertEqual(out[1], ("tile", *T0))

    def test_as_before_when_no_car_drives(self):
        far = (T0[0] + 40, T0[1])
        out, built = self.run_job([far, T0], set())
        self.assertEqual((len(out), built), (2, [far, T0]))

    def test_it_ends_after_the_limit(self):
        tiles = [T0] * 32
        out, built = self.run_job(tiles, self.round(T0), cost=2.0, short=True)
        self.assertEqual(len(built), 2)
        self.assertEqual((len(out), out[2:]), (32, [treejobs.LATER] * 30))

    def test_the_first_is_always_built(self):
        self.assertEqual(self.run_job([T0], self.round(T0), cost=99.0, short=True)[1], [T0])

    def round(self, k):
        return set().union(*(cells_of((k[0] + i, k[1] + j)) for i in (-1, 0, 1) for j in (-1, 0, 1)))

    def test_later_is_itself_after_the_pipe(self):
        self.assertIs(pickle.loads(pickle.dumps(treejobs.LATER)), treejobs.LATER)

    def test_outside_what_kept_places_depend_on(self):
        self.assertNotIn("treejobs.py", revisit.source_closure(os.path.dirname(os.path.abspath(treejobs.__file__))))


class OfTheServer(unittest.TestCase):
    def args(self, near):
        pool = FakePool()
        s = NS(road_pool=pool, _veg_jobs={}, _veg_job_lock=threading.Lock(), out_dir="/o", vfs_dir="/v")
        with mock.patch.object(earthd.Server, "near_first", lambda self: near):
            earthd.Server._veg_geo_job(s, ANCHOR, 15, 1, 7, False)
            _f, fn, make = pool.queued[0]
            return fn, make()

    def test_short_while_a_car_drives_or_waits(self):
        for near, want in ((True, {"short": True}), (False, {"short": True}), (None, {})):
            fn, (a, kw) = self.args(near)
            self.assertIs(fn, treejobs.veg_geo_many)
            self.assertEqual((a[4], kw), ([(1, 7)], want), near)

    def test_left_out_is_not_at_hand_yet(self):
        s = NS(veg=object(), anchors={3: NS(zooms=[15])}, road_pool=object(), mapdata=object(),
               _veg_geo_job=lambda *a: (None, 0))
        with mock.patch.object(earthd.poolsmod, "result_running", lambda *a, **k: [treejobs.LATER]), \
                mock.patch.object(earthd.urgencymod, "wait_turn", lambda: None), \
                mock.patch.object(earthd.time, "sleep") as sleep:
            self.assertIsNone(earthd.Server.build_veg_geo(s, 1, 7, aid=3))
        sleep.assert_called_once_with(treejobs.AGAIN_S)


if __name__ == "__main__":
    unittest.main()
