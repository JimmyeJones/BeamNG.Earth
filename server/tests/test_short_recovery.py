"""A temporary fault (one failed read, an input out for some seconds) in a cell's road specs on the real MapData layers:
how soon what a player sees is whole again. dev.147's candidate (58c7ac431) kept such specs on the layer's short side,
which marks the layer: every road tile reading the cell or its neighbour stayed short until the map data decoded the
layer again (STAND_IN_S) and the tile's doubled retry came round, 45 s for one failed read instead of 3 s."""
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mapdata
import paintlist
import revisit
import roads
import surface as sf
from test_gen_seam import EAST, KEY, ROADS, Base
from test_paintlist import FRAME, SQUARES, FakeSurface, photo
from test_roads import LAT, LON, M_LON, features, rules

EDGE = (KEY.bounds()[2] - LON) * M_LON       # m east of (LAT, LON): the two cells' common side


def cells(key, layer, kind):
    """Both cells' roads: a motorway across their side (its lanes flow from one cell to the other), streets."""
    f = features([[(-400, 0), (EDGE + 60, 0)], [(-300, -40), (300, -40)], [(EDGE - 60, 0), (EDGE + 500, 0)],
                  [(0, -300), (0, 300)]], ["motorway", "residential", "motorway", "primary"],
                 ids=["w1", "w2", "w3", "w4"])
    f.rules["oneway"] = rules([(0, 1), (2, 1)], "float")
    a = f.to_arrays("")
    a["provenance"] = "{}"
    return a, True


class Recovery(Base):
    def setUp(self):
        super().setUp()
        roads._FACTS_MEM.clear()
        paintlist.clear()
        self.addCleanup(roads._FACTS_MEM.clear)
        self.addCleanup(paintlist.clear)
        self.off = 0.0
        clock = SimpleNamespace(**{k: getattr(time, k) for k in dir(time) if not k.startswith("_")})
        clock.monotonic = lambda: time.monotonic() + self.off
        for m in (mapdata, roads, paintlist):       # (theirs alone: another module's kept times stay the real clock's)
            p = mock.patch.object(m, "time", clock)
            p.start()
            self.addCleanup(p.stop)
        self.m = self.md()
        self.m.layer_arrays = mock.Mock(side_effect=cells)
        self.reads, self.out = 0, lambda n: False

    def urban(self, lat, lon):
        self.reads += 1
        if self.out(self.reads):
            revisit.fault(**self.kind)
            return np.zeros(np.shape(lon), bool)
        return np.asarray(lon) > LON

    kind = {"here": True}

    def tile(self, keys):
        """What a road tile's build reads of keys' roads; is it whole?"""
        with revisit.scope() as b:
            for k in keys:
                f = self.m.cell(k, ROADS).layers["roads"]
                roads.road_specs(f)
                roads.road_specs(f, self.urban)
                roads.road_tapers(f, self.urban)
                roads.bridge_specs(f)
                roads._lane_flow_home(f)
                for i in range(len(f)):
                    roads.ground_parts(f, i)
        return b.complete

    def seconds(self, *tiles):
        """s from the first build until each of tiles (lists of cells), built again at its own retries, is whole."""
        t0, due, whole = self.off, {i: (0.0, 0) for i in range(len(tiles))}, {}
        while due:
            i = min(due, key=lambda j: due[j][0])
            at, n = due.pop(i)
            self.off = t0 + at
            if self.tile(tiles[i]):
                whole[i] = at
            else:
                self.assertLess(n, 12, "never whole")
                due[i] = (at + roads.short_retry_s(n + 1), n + 1)
        return [whole[i] for i in range(len(tiles))]

    def test_one_failed_read_is_over_at_the_next_retry(self):
        self.out = lambda n: n == 1
        got = self.seconds([KEY], [EAST], [EAST, KEY])
        self.assertLessEqual(max(got), roads.SHORT_RETRY_S, "one failed read kept the tiles short")

    def out_for_a_while(self, **kind):
        """Out for 5 s: whole within the layer's STAND_IN_S and one retry (as before specs were handed on at all)."""
        self.kind, t1 = kind, self.off + 5.0
        self.out = lambda n: self.off < t1
        self.assertLessEqual(max(self.seconds([KEY], [EAST], [EAST, KEY])), 45.0)

    def test_an_input_out_for_a_while(self):
        self.out_for_a_while(here=True)

    def test_the_lidar_out_for_a_while(self):
        self.out_for_a_while(lidar=True)

    def test_a_far_photos_paint(self):
        """The paint part of the map data's layer: short for SHORT_KEEP_S, then whole."""
        self.out = lambda n: n == 1
        x0, y0, size, px = SQUARES[1]

        def paint():
            s = FakeSurface([self.m.cell(KEY, ROADS).layers["roads"]], [], [])
            s.urban = self.urban
            with revisit.scope() as b:
                got = sf.paint_square(photo(px, 2), FRAME, x0, y0, size, s, None, simple=True)
            return b.complete, got
        self.assertFalse(paint()[0])
        self.off += paintlist.SHORT_KEEP_S + 0.1
        ok, got = paint()
        self.assertTrue(ok, "the paint part stays short")
        paintlist.clear()
        self.assertLess(paintlist.SHORT_KEEP_S, mapdata.STAND_IN_S)
        np.testing.assert_array_equal(paint()[1], got)


class PlacementMemoTest(unittest.TestCase):
    """The placed roads' joints (roads.Placement, kept over the tiles of the same cells: placement_context) made while a
    cell's specs were short are neither kept nor read as whole."""

    def test_short_joints_are_told_and_made_again(self):
        f = features([[(0, 0), (100, 0)]], ["residential"])
        for name, ask in (("_ends_made", lambda p: p._ends()), ("_joints_made", lambda p: p.joints(f, 0, "w"))):
            with self.subTest(name):
                p, state, made = roads.Placement([f]), {"out": True}, []
                p.on = True

                def make(*a):
                    made.append(1)
                    if state["out"]:
                        revisit.fault(here=True)
                    return ("made",)
                with mock.patch.object(p, name, make):
                    with revisit.scope():
                        for _ in range(5):
                            with revisit.scope() as b:
                                self.assertEqual(ask(p), ("made",))
                            self.assertFalse(b.complete, "a short joint read as whole")
                    self.assertEqual(len(made), 2)
                    state["out"] = False
                    with revisit.scope() as b:
                        ask(p)
                        ask(p)
                    self.assertTrue(b.complete, "stays short")
                    self.assertEqual(len(made), 3)


if __name__ == "__main__":
    unittest.main()
