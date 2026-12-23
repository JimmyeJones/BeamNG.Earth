"""tools/roadhits.py: what a car would hit on a built road (its drive over triangles, no server)."""
import math
import sys
import types
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import roadhits  # noqa: E402


def quad(x0, y0, x1, y1, z):
    a, b, c, d = [x0, y0, z], [x1, y0, z], [x1, y1, z], [x0, y1, z]
    return [[a, b, c], [a, c, d]]


def wall(x, y0, y1, z0, z1):
    a, b, c, d = [x, y0, z0], [x, y1, z0], [x, y1, z1], [x, y0, z1]
    return [[a, b, c], [a, c, d]]


def road(half=5.0, z=0.0):
    x = np.arange(-40.0, 40.1, 2.0)
    n = len(x)
    return dict(kind="ground", id="r", cls="1", xy=np.c_[x, np.zeros(n)], z=np.full(n, z), half=np.full(n, half),
                shift=np.zeros(n))


class RoadHitsTest(unittest.TestCase):
    def hits(self, *parts):
        tris, what = [], []
        for name, t in parts:
            tris += t
            what += [name] * len(t)
        return roadhits.scan([road()], roadhits.Tris(np.array(tris, float), what), 60.0)

    def test_a_level_road_a_kerb_and_a_bridge_over_it(self):
        flat = ("terrain", quad(-60, -20, 60, 20, 0.0))
        self.assertEqual(self.hits(flat), [])
        self.assertEqual(self.hits(flat, ("sidewalk", quad(0, -20, 3, 20, 0.15) + wall(0, -20, 20, 0, 0.15))), [])
        self.assertEqual(self.hits(flat, ("deck", quad(0, -20, 10, 20, 5.0))), [])

    def test_a_strip_across_the_lanes(self):
        got = self.hits(("terrain", quad(-60, -20, 60, 20, 0.0)),
                        ("sidewalk", quad(0, -20, 3, 20, 1.05) + wall(0, -20, 20, 0, 1.05) + wall(3, -20, 20, 0, 1.05)))
        self.assertTrue(got)
        self.assertEqual({h["what"] for h in got}, {"sidewalk"})
        self.assertEqual(max(h["lanes"] for h in got), got[0]["of"])
        self.assertAlmostEqual(max(h["rise"] for h in got), 1.05, places=2)

    def test_a_seam_is_no_void_and_a_gap_is(self):
        a = ("terrain", quad(-60, -20, 0.2, 20, 0.0))
        self.assertEqual(self.hits(a, ("terrain", quad(0.6, -20, 60, 20, 0.0))), [])
        got = self.hits(a, ("terrain", quad(4.0, -20, 60, 20, 0.0)))
        self.assertEqual({h["what"] for h in got}, {"void"})
        self.assertTrue(all(math.isnan(h["rise"]) for h in got))


class DrawnHalfTest(unittest.TestCase):
    """A Houston road planned 21.6 m wide and drawn 12 m: the ramp's deck beside it counted as an edge in its outer lane."""

    def test_as_drawn_not_as_planned(self):
        plan = types.SimpleNamespace(road_half=10.79, fit=(7.0, 6.0, None))
        self.assertEqual(roadhits.drawn_half(plan), 6.0)

    def test_as_planned_where_nothing_else_is_known(self):
        for fit in (None, (7.0, None, None)):
            self.assertEqual(roadhits.drawn_half(types.SimpleNamespace(road_half=4.0, fit=fit)), 4.0)


if __name__ == "__main__":
    unittest.main()
