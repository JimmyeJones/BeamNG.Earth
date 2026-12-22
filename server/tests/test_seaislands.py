"""seaislands.py: a man-made island the DEM left at the sea's level is lifted, the same whichever of its tunnel ends
finds it; measured land, the mainland and an island by a lake are left as they are."""
import os
import sys
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import fast  # noqa: E402
import seacarve  # noqa: E402
import seaislands  # noqa: E402

LAT, LON = 36.9655, -76.1126
M_LAT = 111320.0
M_LON = 111320.0 * np.cos(np.radians(LAT))


def _xy(la, lo):
    return (np.asarray(lo, np.float64) - LON) * M_LON, (np.asarray(la, np.float64) - LAT) * M_LAT


class FakeDem:
    def __init__(self, h):
        self.h = h

    def sample(self, la, lo, zoom):
        x, y = _xy(la, lo)
        return self.h(x, y)


class FakeCarver:
    """The sea everywhere but an island 60 x 300 m round (LAT, LON) (and, with mainland, all land north of y = 100);
    a lake's water (level 5) east of x = 50 when lake."""

    def __init__(self, dem_h=0.0, mainland=False, lake=False):
        self.md = object()
        self.dem = FakeDem(lambda x, y: np.where((np.abs(x) <= 30) & (np.abs(y) <= 150), dem_h, 0.0))
        self.mainland, self.lake = mainland, lake

    def water(self, la, lo):
        x, y = _xy(la, lo)
        land = (np.abs(x) <= 30) & (np.abs(y) <= 150)
        if self.mainland:
            land |= y >= 100
        d = np.where(land, 0.0, 8.0)
        lv = np.where(land, np.nan, 0.0)
        if self.lake:
            lk = ~land & (x > 30) & (x < 60) & (np.abs(y) < 160)
            lv = np.where(lk, 5.0, lv)
        return d.astype(np.float32), lv.astype(np.float32)


def _ll(x, y):
    return LAT + np.asarray(y, np.float64) / M_LAT, LON + np.asarray(x, np.float64) / M_LON


@unittest.skipUnless(getattr(fast._ef, "VERSION", 0) >= seaislands.NATIVE, "earthfast island_dist (770)")
class IslandsTest(unittest.TestCase):
    def isl(self, carver, seeds):
        i = seaislands.Islands(carver)
        i._seeds = lambda key: list(seeds)
        return i

    def test_an_unmeasured_island_is_lifted(self):
        end = _ll(0.0, 140.0)
        i = self.isl(FakeCarver(), [(float(end[0]), float(end[1]))])
        la, lo = _ll(np.array([0.0, 0.0, 28.0, 45.0]), np.array([0.0, -100.0, 0.0, 0.0]))
        z = np.asarray(i.apply(la, lo, np.zeros(4)))
        self.assertAlmostEqual(float(z[0]), seaislands.ABOVE_M, places=6)      # (its middle)
        self.assertAlmostEqual(float(z[1]), seaislands.ABOVE_M, places=6)
        self.assertLess(float(z[2]), seaislands.ABOVE_M * 0.5)                 # (2 m in from its shore: rising)
        self.assertEqual(float(z[3]), 0.0)                                     # (the sea beside it: as it was)
        bed = np.asarray(i.apply(la, lo, np.full(4, -9.0)))
        self.assertEqual(float(bed[3]), -9.0)                                  # (its floor too: never raised)
        self.assertEqual(len(i.islands), 1)
        # (z over the lift kept; the same island from its other end: the same lift)
        self.assertEqual(float(i.apply(la[:1], lo[:1], np.array([7.0]))[0]), 7.0)
        other = _ll(0.0, -140.0)
        j = self.isl(FakeCarver(), [(float(other[0]), float(other[1]))])
        self.assertEqual(np.asarray(j.apply(la, lo, np.zeros(4))).tobytes(), z.tobytes())

    def test_measured_land_the_mainland_and_a_lake_island_are_not(self):
        end = _ll(0.0, 140.0)
        seed = [(float(end[0]), float(end[1]))]
        la, lo = _ll(np.array([0.0]), np.array([0.0]))
        for label, carver in (("measured", FakeCarver(dem_h=3.0)), ("mainland", FakeCarver(mainland=True)),
                              ("by a lake", FakeCarver(lake=True))):
            with self.subTest(label):
                i = self.isl(carver, seed)
                self.assertEqual(float(np.asarray(i.apply(la, lo, np.zeros(1)))[0]), 0.0)
                self.assertEqual(i.islands, {})
        # (no tunnel end on it: nothing looked for)
        i = self.isl(FakeCarver(), [])
        self.assertEqual(float(np.asarray(i.apply(la, lo, np.zeros(1)))[0]), 0.0)

    def test_off(self):
        end = _ll(0.0, 140.0)
        la, lo = _ll(np.array([0.0]), np.array([0.0]))
        with mock.patch.object(seaislands, "ON", False):
            i = self.isl(FakeCarver(), [(float(end[0]), float(end[1]))])
            self.assertEqual(float(np.asarray(i.apply(la, lo, np.zeros(1)))[0]), 0.0)

    def test_its_height_is_the_causeway_clearance(self):
        import roads
        self.assertEqual(seaislands.ABOVE_M, roads.WATER_CAUSEWAY_CLEAR)


if __name__ == "__main__":
    unittest.main()
