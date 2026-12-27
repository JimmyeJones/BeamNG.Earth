"""A tunnel under ground an airport levels down keeps its tube under that ground (airporttubes,
#116: Airport Road under Roanoke's taxiway). No engine or network required."""
import sys
import types
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import airporttubes  # noqa: E402
import roads  # noqa: E402
from test_roads import FRAME, LON, M_LON, features  # noqa: E402

BOX = (-256.0, -256.0, 256.0, 256.0)
N = 256


def hill(la, lo):
    """A 14 m hill over the middle of the tunnel, its mouths at 10 m."""
    e = (np.asarray(lo, float) - LON) * M_LON
    return 10.0 + np.clip((110.0 - np.abs(e)) * 0.5, 0.0, 14.0)


def levelled(top):
    """The hill with an airport's ground cut into it at height top."""
    return lambda la, lo: np.minimum(hill(la, lo), top)


class AirportTubes(unittest.TestCase):
    def solve(self, air, on=True):
        f = features([[(-120, 0), (120, 0)]], ["secondary"], flags=[(0, "is_tunnel")])
        tp = roads.TunnelProfiles(FRAME, lambda key: f, hill)
        tp.raw = hill
        grader = None if air is None else types.SimpleNamespace(apply=lambda la, lo, z: air(la, lo))
        tp.tube_fit = airporttubes.fitter(grader, on)
        parts = tp.parts([f], BOX)
        self.assertTrue(parts)
        return tp, parts

    def holes(self, tp, parts, ground):
        g = np.arange(N) * 2.0 - N
        x, y = np.meshgrid(g, g)
        la, lo, _ = FRAME.enu_to_geodetic(x.ravel(), y.ravel(), 0.0)
        m = roads.tunnel_hole_mask(parts, np.asarray(ground(la, lo), float).reshape(N, N), 0.0, 0.0, 2.0, tp.heights, tp.mouths)
        return int((m & (np.abs(x) < 70)).sum())            # (away from the mouths)

    def test_the_runway_stays_whole(self):
        air = levelled(15.5)
        tp, parts = self.solve(air)
        self.assertEqual(self.holes(tp, parts, air), 0)
        for p in parts:
            self.assertLessEqual(tp.height(p[0]), 5.5 - roads.ARCH_SOIL_MIN + 0.05)
            self.assertGreaterEqual(tp.height(p[0]), roads.TUNNEL_LOW_H)

    def test_the_bug_a_strip_cut_through_it(self):
        air = levelled(15.5)
        tp, parts = self.solve(air, on=False)
        self.assertGreater(self.holes(tp, parts, air), 200)

    def test_the_floor_and_sections_are_the_plans(self):
        a, b = self.solve(levelled(15.5)), self.solve(None)
        self.assertEqual(a[0].sections, b[0].sections)
        self.assertEqual([p[0] for p in a[1]], [p[0] for p in b[1]])
        for p, q in zip(a[1], b[1]):
            np.testing.assert_array_equal(p[3], q[3])

    def test_nothing_changes_where_no_ground_was_taken(self):
        base = self.solve(None)[0]
        for air in (hill, levelled(20.0), lambda la, lo: hill(la, lo) + 3.0):    # (none; enough left; filled up)
            tp = self.solve(air)[0]
            self.assertEqual((tp.heights, tp.ups, tp.caps, tp.mouths), (base.heights, base.ups, base.caps, base.mouths))

    def test_no_tube_fits_under_a_deep_cut(self):
        base = self.solve(None)[0]
        self.assertEqual(self.solve(levelled(11.5))[0].heights, base.heights)


if __name__ == "__main__":
    unittest.main()
