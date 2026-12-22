"""seaislands.py: a man-made island the DEM left at the sea's level is lifted, the same whichever of its tunnel ends
finds it, falling to the DEM's height round its tunnels' ends; measured land, the mainland and an island by a lake are
left as they are."""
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
    """The sea everywhere but an island 60 x 500 m round (LAT, LON) (and, with mainland, all land north of y = 100);
    a lake's water (level 5) east of x = 50 when lake."""

    def __init__(self, dem_h=0.0, mainland=False, lake=False):
        self.md = object()
        self.dem = FakeDem(lambda x, y: np.where((np.abs(x) <= 30) & (np.abs(y) <= 250), dem_h, 0.0))
        self.mainland, self.lake = mainland, lake

    def water(self, la, lo):
        x, y = _xy(la, lo)
        land = (np.abs(x) <= 30) & (np.abs(y) <= 250)
        if self.mainland:
            land |= y >= 100
        d = np.where(land, 0.0, 8.0)
        lv = np.where(land, np.nan, 0.0)
        if self.lake:
            lk = ~land & (x > 30) & (x < 60) & (np.abs(y) < 260)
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
        end = _ll(0.0, 240.0)
        i = self.isl(FakeCarver(), [(float(end[0]), float(end[1]))])
        la, lo = _ll(np.array([0.0, 0.0, 28.0, 45.0]), np.array([-100.0, -200.0, -100.0, -100.0]))
        z = np.asarray(i.apply(la, lo, np.zeros(4)))
        self.assertAlmostEqual(float(z[0]), seaislands.ABOVE_M, places=6)      # (its middle)
        self.assertAlmostEqual(float(z[1]), seaislands.ABOVE_M, places=6)
        self.assertLess(float(z[2]), seaislands.ABOVE_M * 0.5)                 # (2 m in from its shore: rising)
        self.assertEqual(float(z[3]), 0.0)                                     # (the sea beside it: as it was)
        bed = np.asarray(i.apply(la, lo, np.full(4, -9.0)))
        self.assertEqual(float(bed[3]), -9.0)                                  # (its floor too: never raised)
        self.assertEqual(len(i.islands), 1)
        # (z over the lift kept)
        self.assertEqual(float(i.apply(la[:1], lo[:1], np.array([7.0]))[0]), 7.0)

    def test_the_plans_ground_falls_to_the_dem_round_its_portals(self):
        # (the bore leaves its portal at the DEM's height as before; the approach road comes down to it over PORTAL_M,
        # cut into the island: the terrain keeps the island's top)
        north, south = (float(v) for v in _ll(0.0, 240.0)), (float(v) for v in _ll(0.0, -240.0))
        north, south = tuple(north), tuple(south)
        i = self.isl(FakeCarver(), [north, south])
        la, lo = _ll(np.zeros(5), np.array([240.0, 240.0 - seaislands.PORTAL_M / 2, 0.0, -165.0, -240.0]))
        z = np.asarray(i.apply(la, lo, np.zeros(5), portals=True))
        terrain = np.asarray(i.apply(la, lo, np.zeros(5)))
        self.assertTrue(np.allclose(terrain, seaislands.ABOVE_M, atol=0.05), terrain)     # (the ends 10 m from its shore)
        self.assertAlmostEqual(float(z[0]), 0.0, places=1)                     # (at the portal)
        self.assertAlmostEqual(float(z[1]), seaislands.ABOVE_M / 2, delta=0.2)  # (half way up its ramp)
        self.assertAlmostEqual(float(z[2]), seaislands.ABOVE_M, places=6)      # (its middle)
        self.assertAlmostEqual(float(z[3]), float(z[1]), delta=0.2)            # (the other end's alike)
        self.assertAlmostEqual(float(z[4]), 0.0, places=1)
        # (the grade it asks: no steeper than 1.5 * ABOVE_M / PORTAL_M)
        ys = np.arange(90.0, 240.0, 1.0)
        a, b = _ll(np.zeros(len(ys)), ys)
        zz = np.asarray(i.apply(a, b, np.zeros(len(ys)), portals=True))
        self.assertLess(float(np.max(np.abs(np.diff(zz)))), 1.6 * seaislands.ABOVE_M / seaislands.PORTAL_M)
        # (whichever end finds it first: the same lift)
        j = self.isl(FakeCarver(), [south, north])
        self.assertEqual(np.asarray(j.apply(la, lo, np.zeros(5), portals=True)).tobytes(), z.tobytes())
        self.assertEqual(np.asarray(j.apply(la, lo, np.zeros(5))).tobytes(), terrain.tobytes())

    def test_the_tunnels_raw_ground_leaves_it_out(self):
        # (blockworker.ground: the terrain lifted; islands=False, the tunnels' raw ground: the DEM's as before)
        import blockworker as bw
        from types import SimpleNamespace
        carver = FakeCarver()
        carver.carve = lambda la, lo, z: z
        end = _ll(0.0, 240.0)
        carver._islands = self.isl(carver, [(float(end[0]), float(end[1]))])
        la, lo = _ll(np.array([0.0]), np.array([-100.0]))
        st = SimpleNamespace(sea=carver, airports=None, lids=None)
        with mock.patch.object(bw, "_st", lambda: st), mock.patch.object(bw, "airports_of", lambda _s: None):
            lifted = np.asarray(bw.ground(None, la, lo, np.zeros(1), yards=False))
            raw = np.asarray(bw.ground(None, la, lo, np.zeros(1), yards=False, islands=False))
        self.assertAlmostEqual(float(lifted[0] - raw[0]), seaislands.ABOVE_M, delta=0.5)

    def test_the_far_tiles_lift_it_as_the_near_ground_does(self):
        # (seacarve.SeaDem with a carver, blockworker.far_base: the far tiles' ground; the Chesapeake Bay's islands
        # stood at 0 m from afar under buildings on the near ground's 5 m, 2026-12-22)
        import blockworker as bw
        from types import SimpleNamespace
        carver = FakeCarver()
        carver.carve = lambda la, lo, z: z
        end = _ll(0.0, 240.0)
        carver._islands = self.isl(carver, [(float(end[0]), float(end[1]))])
        la, lo = _ll(np.array([0.0, 45.0]), np.array([-100.0, -100.0]))
        near_st = SimpleNamespace(sea=carver, airports=None, lids=None)
        with mock.patch.object(bw, "_st", lambda: near_st), mock.patch.object(bw, "airports_of", lambda _s: None):
            near = np.asarray(bw.ground(None, la, lo, np.zeros(2), yards=False))
        dem = SimpleNamespace(sample=lambda a, o, zoom, progress=None: np.zeros(np.shape(a)))
        holder = SimpleNamespace(sea=carver, md=None, dem=dem)
        for level in (-1, 0, seacarve.CARVE_MAX_LEVEL):
            with self.subTest(level=level):
                far = np.asarray(bw.far_base(holder, dem, level).sample(la, lo, 15))
                np.testing.assert_allclose(far, near, atol=1e-9)
        self.assertAlmostEqual(float(near[0]), seaislands.ABOVE_M, places=6)
        past = np.asarray(bw.far_base(holder, dem, seacarve.CARVE_MAX_LEVEL + 1).sample(la, lo, 15))
        self.assertLess(float(past[0]), 1.0, "past the carved levels: no map data, sunk as before")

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
