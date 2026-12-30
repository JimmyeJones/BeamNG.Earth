"""Bug 373, part 3: a cell decided without its lidar takes its measured heights once the lidar is there, but nothing that
was told before that it has none gets any: a deck has one height a run, in every process (oneheight.Late)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import geodesy  # noqa: E402
import mapcells  # noqa: E402
import oneheight  # noqa: E402
import plancache  # noqa: E402
import revisit  # noqa: E402
import roadz  # noqa: E402
import xproc  # noqa: E402

CELL = mapcells.CellKey(14, 4351, 6559)
LAT, LON = CELL.center()
FRAME = geodesy.EnuFrame(LAT, LON, 0.0)


def line(x0, y0, x1, y1, n=30):
    return np.stack([np.linspace(x0, x1, n), np.linspace(y0, y1, n)], 1)


SHOWN, FAR = line(0, 0, 120, 0), line(-300, 200, -180, 200)     # (two decks of one cell)
UNDER = line(60, -60, 60, 60)                                   # (a deck across SHOWN)


def ll(xy):
    la, lo, _ = FRAME.enu_to_geodetic(xy[:, 0], xy[:, 1], 0.0)
    return np.stack([lo, la], 1)


def lines_of(decks, z=300.0, ground=(), gaps=()):
    ln = roadz.Lines.build([(ll(d), np.full(len(d), z), lev, "", "") for ds, lev in ((decks, 1), (ground, 0))
                            for d in ds])
    ln.gaps = list(gaps)
    return ln


class LateHeights(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.file = os.path.join(self.dir, "lidar.npz")
        self.lines = lines_of((SHOWN, FAR, UNDER))
        self.prov = self.process()
        for p in (mock.patch.dict(os.environ, {plancache.RUN_ENV: "run_1", xproc.RUN_ENV: "run_1",
                                               roadz.PREFETCH_ENV: "1", "BNGE_LIDARZ": "off"}),
                  mock.patch.object(revisit, "CACHE_DIR", self.dir),
                  mock.patch.object(roadz, "sources_at", lambda *a: ["lidar"])):
            p.start()
            self.addCleanup(p.stop)

    def process(self):
        """The provider as another process of the run has it: nothing in memory. The lidar is self.lines, once there."""
        prov = roadz.RoadZ(os.path.join(self.dir, "roadz"), object())
        prov.enabled = prov.lidar = True
        prov._path = lambda src, key, network=True: self.file
        prov.lines = lambda src, key, cdn_only=False: self.lines if os.path.exists(self.file) else None
        prov._cip_fill = lambda *a: False
        prov._want = lambda *a: None
        return prov

    def arrive(self):
        open(self.file, "w").close()

    def z(self, xy, prov=None):
        """The deck's measured height, None without."""
        with revisit.scope(local=True):
            got = (prov or self.prov).observed(FRAME, xy, 4.0, 1)
        return None if got is None else float(np.nanmean(got))

    def test_a_neighbours_read_does_not_settle_a_cell_whose_lidar_comes_later(self):
        # (a neighbour's plan reads the cell's roads: their level ranges are decided without the lidar)
        self.assertIsNone(self.prov.gap_answers([CELL])[CELL])
        self.arrive()
        self.assertIsNone(self.process().gap_answers([CELL])[CELL], "the ranges stay on the rule")
        self.assertAlmostEqual(self.z(SHOWN), 300.0, 3)
        self.assertAlmostEqual(self.z(FAR, self.process()), 300.0, 3)

    def test_a_plan_that_only_looks_from_afar_holds_nothing(self):
        """Atlanta, bad spot 1: the plan of 14/4350/6559 asked for decks 470 m inside this cell."""
        west = (14, 4350, 6559)
        edge = line(-700, 0, -600, 0)                           # (this cell's west side is some 930 m from its middle)
        self.lines = lines_of((SHOWN, FAR, UNDER, edge))
        with oneheight.planning(west):
            self.assertIsNone(self.z(SHOWN))
            self.assertIsNone(self.z(line(-740, 200, -600, 200)))
            with oneheight.planning(CELL):                      # (this cell's own road stage, made on the way)
                self.assertIsNone(self.z(UNDER))
        self.assertIsNone(self.z(FAR), "a tile's deck: nobody's plan, so shown")
        self.arrive()
        later = self.process()
        self.assertAlmostEqual(self.z(SHOWN, later), 300.0, 3)
        self.assertIsNone(self.z(UNDER, later))
        self.assertIsNone(self.z(FAR, later))

    def test_a_plan_holds_what_lies_by_its_cell(self):
        w = CELL.bounds()[0]
        x = float(FRAME.geodetic_to_enu(LAT, w, 0.0)[0])
        near, far = line(x + 150, 0, x + 240, 0), line(x + 300, 300, x + 400, 300)
        self.lines = lines_of((near, far))
        with oneheight.planning((14, 4350, 6559)):
            self.assertIsNone(self.z(near))
            self.assertIsNone(self.z(far))
        self.arrive()
        self.assertIsNone(self.z(near, self.process()))
        self.assertAlmostEqual(self.z(far, self.process()), 300.0, 3)

    def kept_from_afar(self, lidar):
        """Review of part 3, 2026-12-30: the planner keeps a bridge end's lift per point; made for a plan far off,
        before the lidar, the bridge's own cell took it, and its deck chain the measured height."""
        import threading
        import grading
        test, made = self, []

        class Planner:
            _marks_at, _marks_seen = grading._Planner._marks_at, grading._Planner._marks_seen

            def __init__(self):
                self.lock, self.ends, self.outer = threading.RLock(), {}, {}

            @grading._marked("ends", lambda self, k: k)
            def end(self, k):
                return self._kept("ends", k, lambda: test.z(SHOWN))

            @grading._marked("outer", lambda self, k: k)
            def cell(self, k):
                return self._kept("outer", k, lambda: self.end(k))

            def _kept(self, memo, k, make):
                with self.lock:
                    if k in getattr(self, memo):
                        self._marks_seen(memo, k)
                        return getattr(self, memo)[k]
                made.append(memo)
                got = make()
                with self.lock:
                    if k not in getattr(self, memo):
                        getattr(self, memo)[k] = got
                        self._marks_at(memo, k)
                    self._marks_seen(memo, k)
                    return getattr(self, memo)[k]

        p = Planner()
        with oneheight.planning((14, 4353, 6559)):
            self.assertIsNone(p.cell("k"))
            self.assertIsNone(p.cell("k"))
        self.assertEqual(made, ["outer", "ends"])           # (kept for its own plan)
        with oneheight.planning((14, 4354, 6559)):
            p.cell("k")
        self.assertEqual(made, ["outer", "ends"])           # (and for another one far off)
        if lidar:
            self.arrive()
        with oneheight.planning(CELL):
            got = p.cell("k")
            p.cell("k")
        self.assertEqual(made, ["outer", "ends"] * 2)       # (made again once, the one inside it too)
        self.arrive()
        return got, self.z(SHOWN, self.process())

    def test_an_answer_kept_from_afar_is_made_again_where_it_counts(self):
        got, tile = self.kept_from_afar(lidar=True)
        self.assertAlmostEqual(got, 300.0, 3)
        self.assertAlmostEqual(tile, 300.0, 3)

    def test_and_written_down_there_while_the_lidar_is_out(self):
        self.assertEqual(self.kept_from_afar(lidar=False), (None, None))

    def test_a_chain_solved_inside_a_plan_is_no_cells(self):
        import roads
        seen = []
        ask = oneheight.anywhere(lambda: seen.append(getattr(oneheight._tl, "cell", None)))
        with oneheight.planning(CELL):
            ask()
            self.assertEqual(oneheight._tl.cell, oneheight._cell(CELL))
        self.assertEqual(seen, [None])
        self.assertTrue(hasattr(roads.BridgeProfiles._chain_solve, "__wrapped__"))
        self.assertTrue(hasattr(roads.TunnelProfiles._chain_solve, "__wrapped__"))

    def test_the_plans_and_road_stages_say_whose_they_are(self):
        import inspect
        import grading
        for fn, call in ((grading._Planner._plan_cell, "self._make_cell(key)"),
                         (grading._Planner._road_stage, "self._make_cell_roads(key)")):
            src = inspect.getsource(fn)
            at = src.index("got = " + call)
            self.assertIn("oneheight.planning(key):", src[:at].splitlines()[-2])
        self.assertIsNone(getattr(oneheight._tl, "cell", None))

    def test_off_the_cell_stays_without(self):
        self.prov.gap_answers([CELL])
        self.arrive()
        with mock.patch.object(oneheight, "LATE_ON", False):
            self.assertIsNone(self.z(SHOWN))

    def test_block_and_bridge_tile_agree_when_the_lidar_comes_between(self):
        """I-64: the block made before the lidar, the bridge's tile after it in another process."""
        self.assertIsNone(self.z(SHOWN))
        self.arrive()
        tile, again = self.process(), self.process()
        for prov in (tile, self.prov, again):
            self.assertIsNone(self.z(SHOWN, prov))
            self.assertIsNone(self.z(SHOWN[::-1], prov), "drawn the other way")
            self.assertIsNone(self.z(SHOWN[[0, -1]], prov), "as two points")
            self.assertIsNone(self.z(line(60, 3, 160, 3), prov), "a piece of it, a lane beside")
            self.assertAlmostEqual(self.z(FAR, prov), 300.0, 3)
            self.assertAlmostEqual(self.z(UNDER, prov), 300.0, 3, "the road across it is another")

    def test_once_measured_it_stays_measured(self):
        self.prov.gap_answers([CELL])
        self.arrive()
        self.assertAlmostEqual(self.z(SHOWN), 300.0, 3)
        self.assertAlmostEqual(self.z(SHOWN, self.process()), 300.0, 3)

    def test_what_is_made_of_it_is_never_kept(self):
        self.prov.gap_answers([CELL])
        self.arrive()
        with revisit.scope() as b:
            self.assertIsNotNone(self.prov.observed(FRAME, FAR, 4.0, 1))
        self.assertTrue(b.lidar)

    def test_a_deck_ending_at_a_stretch_left_on_the_ground(self):
        end, past = ll(line(120, 0, 150, 0)), line(120, 0, 200, 0)
        gap = ("f", tuple(end[0]), tuple(end[-1]))
        self.prov.gap_answers([CELL])
        self.arrive()
        self.lines = lines_of((SHOWN, FAR, UNDER), gaps=[gap], ground=[line(120, 0, 150, 0)])
        self.assertIsNone(self.z(SHOWN), "its road is measured no further: an end high over the ground")
        self.assertAlmostEqual(self.z(FAR), 300.0, 3)
        shutil.rmtree(os.path.join(self.dir, "roadz"))
        self.prov = self.process()
        self.prov.gap_answers([CELL]) if not os.path.exists(self.file) else self.prov._decide(CELL, None)
        self.lines = lines_of((SHOWN, FAR, UNDER), gaps=[gap], ground=[past])
        self.assertAlmostEqual(self.z(SHOWN), 300.0, 3, "measured on down to the ground")

    def test_a_guard_not_had_says_none_and_apart(self):
        self.prov.gap_answers([CELL])
        self.arrive()
        n = roadz.apart()
        with mock.patch.object(xproc, "_guard", lambda p: _NoGuard()):
            self.assertIsNone(self.z(SHOWN))
        self.assertGreater(roadz.apart(), n)

    def test_the_read_goes_on_until_the_cells_plans_are_out(self):
        st = self.prov._pf()
        self.prov.gap_answers([CELL])
        self.assertFalse(self.prov._pf_ruled(st, CELL))
        oneheight.settle(self.dir, CELL, True)
        self.assertTrue(self.prov._pf_ruled(st, CELL))


class _NoGuard:
    ok = False

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


CHILD = """
import json, os, sys, time
sys.path.insert(0, sys.argv[1])
import numpy as np, oneheight
late, me = oneheight.Late(sys.argv[2]), int(sys.argv[3])
key, out = (14, 4351, 6559), {}
import mapcells
la, lo = mapcells.CellKey(*key).center()
open(os.path.join(sys.argv[2], "up%d" % me), "w").close()
while not all(os.path.exists(os.path.join(sys.argv[2], "up%d" % i)) for i in range(3)):
    time.sleep(0.001)
order = np.random.RandomState(me).permutation(60)
for n, i in enumerate(order.tolist()):          # (decks 45 m apart; this process sees the lidar from its nth ask on)
    y = la + (i - 30) * 45.0 / 111320.0
    got = late.held(key, [y, y], [lo, lo + 0.0005], lambda: [] if n >= 12 + 9 * me else None)
    out[i] = got
print(json.dumps(out))
"""


class TwoAtOnce(unittest.TestCase):
    def test_processes_deciding_at_once_say_the_same(self):
        """Three processes ask for the same decks in their own order while the lidar comes, each seeing it at another
        ask: no deck has a height in one and none in another."""
        srv = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        for _round in range(2):
            with tempfile.TemporaryDirectory() as d:
                ps = [subprocess.Popen([sys.executable, "-c", CHILD, srv, d, str(i)], stdout=subprocess.PIPE,
                                       env=dict(os.environ, BNGE_PLAN_RUN="run_1")) for i in range(3)]
                got = [json.loads(p.communicate(timeout=60)[0]) for p in ps]
            self.assertEqual(got[0], got[1])
            self.assertEqual(got[0], got[2])
            self.assertEqual({type(v) for v in got[0].values()}, {bool})
            self.assertEqual(set(got[0].values()), {True, False})


class Places(unittest.TestCase):
    def test_the_same_squares_however_a_line_is_drawn(self):
        a = ll(line(0, 0, 200, 90, 2))
        b = ll(line(0, 0, 200, 90, 77))
        held = oneheight.places(CELL, a[:, 1], a[:, 0])
        self.assertTrue(oneheight._near(oneheight.places(CELL, b[::-1, 1], b[::-1, 0]), held))
        self.assertFalse(oneheight._near(oneheight.places(CELL, b[:, 1] + 60 / 111320.0, b[:, 0]), held))
        self.assertEqual(oneheight.places(CELL, [np.nan], [np.nan]), set())
        self.assertTrue(oneheight.places(CELL, [LAT, LAT], [LON, LON]))


if __name__ == "__main__":
    unittest.main()
