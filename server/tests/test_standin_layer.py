"""roads.standin_layer: a stand-in block's roads never ask for a neighbour cell or the lidar (a teleport to Baltimore,
2026-12-26: its first block's road paint waited 1011 s)."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import aprons  # noqa: E402
import geodesy  # noqa: E402
import l0roads  # noqa: E402
import mapgeom  # noqa: E402
import roads  # noqa: E402
import surface  # noqa: E402

LAT, LON = 39.27, -76.56


def layer():
    """Two crossing streets round (LAT, LON), with every hook a decoded cell carries: each one asked fails the test."""
    d = 0.003
    ll = np.array([[LON - d, LAT], [LON + d, LAT], [LON, LAT - d], [LON, LAT + d]], np.float64)
    f = mapgeom.Features("roads", np.array(["a", "b"]), np.full(2, mapgeom.LINE, np.uint8), np.arange(3), np.arange(3),
                         np.array([0, 2, 4]), ll, own=np.ones(2, bool), clipped=np.zeros(2, bool),
                         attrs={"class": np.array(["residential", "residential"]),
                                "subtype": np.array(["road", "road"])}, rules={})

    def asked(*_a, **_k):
        raise AssertionError("a stand-in block asked for a neighbour cell")
    f.__dict__["_bnge_gradesep"] = f.__dict__["_bnge_neighbours"] = asked
    f.__dict__["_bnge_cell"] = ("14/4707/6245", "roads", "{}")
    return f


def grid(n=128):
    fr = geodesy.EnuFrame(LAT, LON)
    x, y = np.meshgrid(np.arange(n) - n / 2., np.arange(n) - n / 2.)
    la, lo, _ = fr.enu_to_geodetic(x, y, 0.0)
    return fr, la, lo


class StandinLayerTest(unittest.TestCase):
    def test_the_copy_has_the_map_and_no_hooks(self):
        f = layer()
        g = roads.standin_layer(f)
        self.assertIs(g.lonlat, f.lonlat)
        self.assertEqual([k for k in g.__dict__ if k.startswith("_bnge")], [])
        self.assertIs(roads.standin_layer(f), g, "made once")
        self.assertIs(roads.standin_layer(g), g)
        self.assertIsNone(roads.standin_layer(None))
        self.assertIn("_bnge_cell", f.__dict__, "the graded block's layer keeps its own")

    def test_the_quick_paint_asks_nobody(self):
        _fr, la, lo = grid()
        out = surface.paint_roads(np.full(la.shape, 200, np.uint8), la, lo, [layer()], 1.0, None, None, (), quick=True)
        self.assertGreater(int((out != 200).sum()), 128, "the streets are painted")

    def test_the_l0_roads_ask_nobody(self):
        fr, la, lo = grid()

        class Surf:
            urban = None

            def roads(self, _la, _lo):
                return [layer()], True
        st = {}
        u = np.random.default_rng(1).random(la.shape).astype(np.float64)
        with self.assertNoLogs("earthd", "WARNING"):
            l0roads.post_for(fr, Surf(), 0.0, 0.0, 128, st)(u, {"lat": la, "lon": lo})
        self.assertGreater(st["l0Samples"], 0)

    def test_a_standin_works_no_aprons_out(self):
        class Md:
            def has(self, *_a):
                return True

            def versions(self):
                return {}
        made = aprons._build
        aprons._build = lambda *_a: self.fail("worked out for a stand-in")
        try:
            self.assertEqual(aprons.made_aprons(Md(), "no cell"), (None, None))
        finally:
            aprons._build = made


if __name__ == "__main__":
    unittest.main()
