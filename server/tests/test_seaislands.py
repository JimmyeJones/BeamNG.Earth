"""seaislands.py: a man-made island the DEM left at the sea's level is lifted, the same whichever of its tunnel ends
finds it, the road plans' ground coming down to its tunnels' ends; measured land, the mainland and an island by a lake are
left as they are."""
import os
import sys
import types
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

    def test_the_plans_ground_comes_down_to_its_portals(self):
        # (the approach road comes down to the portal's estimated height, cut into the island: the terrain keeps the
        # island's top)
        north, south = (float(v) for v in _ll(0.0, 240.0)), (float(v) for v in _ll(0.0, -240.0))
        north, south = tuple(north), tuple(south)
        i = self.isl(FakeCarver(), [north, south])
        la, lo = _ll(np.zeros(5), np.array([240.0, 140.0, 0.0, -140.0, -240.0]))
        z = np.asarray(i.apply(la, lo, np.zeros(5), portals=True))
        terrain = np.asarray(i.apply(la, lo, np.zeros(5)))
        self.assertTrue(np.allclose(terrain, seaislands.ABOVE_M, atol=0.05), terrain)     # (the ends 10 m from its shore)
        self.assertAlmostEqual(float(z[0]), seaislands.PORTAL_Z_M, delta=0.15)  # (at the portal)
        self.assertAlmostEqual(float(z[1]), seaislands.PORTAL_Z_M + 100.0 * seaislands.APPROACH_GRADE, delta=0.15)
        self.assertAlmostEqual(float(z[2]), seaislands.ABOVE_M, places=6)      # (its middle)
        self.assertAlmostEqual(float(z[3]), float(z[1]), delta=0.2)            # (the other end's alike)
        self.assertAlmostEqual(float(z[4]), seaislands.PORTAL_Z_M, delta=0.15)
        # (the grade it asks, all the way up)
        ys = np.arange(5.0, 235.0, 4.0)
        a, b = _ll(np.zeros(len(ys)), ys)
        zz = np.asarray(i.apply(a, b, np.zeros(len(ys)), portals=True))
        self.assertLess(float(np.max(np.abs(np.diff(zz)))), 4.0 * 1.1 * seaislands.APPROACH_GRADE)
        # (whichever end finds it first: the same lift)
        j = self.isl(FakeCarver(), [south, north])
        self.assertEqual(np.asarray(j.apply(la, lo, np.zeros(5), portals=True)).tobytes(), z.tobytes())
        self.assertEqual(np.asarray(j.apply(la, lo, np.zeros(5))).tobytes(), terrain.tobytes())

    def test_only_the_approach_comes_down(self):
        # (the Thimble Shoal island's service road beside the approach and over the tunnel sank with it, its bank in the
        # approach's lanes; and a tunnel nothing is built of, the second one beside the first, takes no road down)
        end, inner = _ll(0.0, 100.0), _ll(0.0, 160.0)
        seed = tuple(float(v) for v in (*end, *inner))
        la, lo = _ll(np.array([0.0, 0.0, 16.0, -16.0, 0.0]), np.array([95.0, 40.0, 40.0, 90.0, 115.0]))
        z = np.asarray(self.isl(FakeCarver(), [seed]).apply(la, lo, np.zeros(5), portals=True))
        g = seaislands.APPROACH_GRADE
        np.testing.assert_allclose(z[:2], seaislands.PORTAL_Z_M + g * np.array([5.0, 60.0]), atol=0.15)
        np.testing.assert_allclose(z[2:], seaislands.ABOVE_M, atol=0.05)     # (beside it, and over the tunnel)
        i = self.isl(FakeCarver(), [seed + (False,)])
        np.testing.assert_allclose(np.asarray(i.apply(la, lo, np.zeros(5), portals=True)), seaislands.ABOVE_M, atol=0.05)
        self.assertEqual(len(i.islands), 1)

    def test_a_portals_height_is_the_islands(self):
        # (subsea's pin: the island's, whatever low height the DEM holds there; none off the islands, none on measured
        # land, none for a water test that is no carver's)
        end = _ll(0.0, 100.0)
        for dem_h in (0.0, 0.75):
            carver = FakeCarver(dem_h=dem_h)
            carver._islands = self.isl(carver, [(float(end[0]), float(end[1]))])
            self.assertEqual(seaislands.portal_z(carver.water, float(end[0]), float(end[1])), seaislands.PORTAL_Z_M)
            off = _ll(200.0, 100.0)
            self.assertIsNone(seaislands.portal_z(carver.water, float(off[0]), float(off[1])))
        high = FakeCarver(dem_h=3.0)
        high._islands = self.isl(high, [(float(end[0]), float(end[1]))])
        self.assertIsNone(seaislands.portal_z(high.water, float(end[0]), float(end[1])))
        self.assertIsNone(seaislands.portal_z(lambda la, lo: None, float(end[0]), float(end[1])))

    def test_the_lift_by_the_water_test(self):
        end = _ll(0.0, 240.0)
        carver = FakeCarver()
        carver._islands = self.isl(carver, [(float(end[0]), float(end[1]))])
        la, lo = _ll(np.array([0.0, 45.0]), np.array([-100.0, -100.0]))
        self.assertEqual(np.asarray(seaislands.lift(carver.water, la, lo, np.zeros(2))).tolist(), [seaislands.ABOVE_M, 0.0])
        z = np.zeros(2)
        self.assertIs(seaislands.lift(lambda la, lo: None, la, lo, z), z)

    def test_the_ends_order_changes_nothing(self):
        """An end on a second island, or under the water, inside an island's box: the same ground whichever end is
        looked at first."""
        def land(x, y):
            a = ((np.abs(x) <= 30) & (np.abs(y) <= 250)) | ((x >= -30) & (x <= 230) & (y >= 190) & (y <= 250))
            return a | ((np.abs(x - 150) <= 40) & (np.abs(y) <= 60))
        carver = FakeCarver()
        carver.dem = FakeDem(lambda x, y: np.zeros(np.shape(x)))
        carver.water = lambda la, lo: (np.where(land(*_xy(la, lo)), 0.0, 8.0),
                                       np.where(land(*_xy(la, lo)), np.nan, 0.0))
        seeds = [tuple(float(v) for v in _ll(*p)) for p in ((0.0, -240.0), (150.0, 50.0), (60.0, 0.0))]
        la, lo = _ll(np.array([150.0, 0.0, 0.0, 200.0]), np.array([-40.0, 0.0, 100.0, 220.0]))
        got = [[np.asarray(self.isl(carver, s).apply(la, lo, np.zeros(4), portals=p)) for p in (False, True)]
               for s in (seeds, seeds[::-1], seeds[1:] + seeds[:1])]
        self.assertAlmostEqual(float(got[0][0][0]), seaislands.ABOVE_M, places=6)    # (the second island is one)
        for g in got[1:]:
            np.testing.assert_array_equal(g, got[0])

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

    def test_an_end_on_higher_ground_asks_for_no_water(self):
        # (a city's street tunnels: the DEM alone says no, no cell's water raster is built, or read short, for them)
        carver = FakeCarver(dem_h=seaislands.DEM_MAX_M + 2.0)
        carver.water = mock.Mock(side_effect=AssertionError("water asked"))
        end = _ll(0.0, 240.0)
        i = self.isl(carver, [(float(end[0]), float(end[1]))])
        la, lo = _ll(np.array([0.0]), np.array([-100.0]))
        self.assertEqual(float(np.asarray(i.apply(la, lo, np.full(1, 3.0)))[0]), 3.0)
        self.assertEqual((len(i.islands), len(i._done)), (0, 9))       # (each cell round it settled)

    def high_of(self, tile, line=None, **k):
        """_high of a road along line [(x, y) m] over DEM tiles tile(z, x, y) gives."""
        from types import SimpleNamespace
        lo_la = [(float(lo), float(la)) for la, lo in (_ll(x, y) for x, y in (line or [(0.0, 0.0), (0.0, 120.0)]))]
        asked = []

        def tiles(keys):
            asked.extend(keys)
            return {k: tile(*k) for k in keys}
        carver = FakeCarver()
        carver.dem.tiles = tiles
        i = seaislands.Islands(carver)
        feats = SimpleNamespace(parts=lambda _i: [[np.array(lo_la)]])
        return i._high(feats, 0), i._high(feats, 0), asked

    def test_a_road_on_high_tiles_only_is_left_out(self):
        high = np.full((512, 512), 30.0, np.float32)
        low = high.copy()
        low[17, 400] = 0.5
        got, again, asked = self.high_of(lambda *_k: high)
        self.assertEqual((got, again), (True, True))
        self.assertEqual(len(asked), len(set(asked)))              # (each tile read once, its lowest kept)
        for z, x, y in asked:
            self.assertEqual(z, seaislands.DEM_ZOOM)
        with mock.patch.object(seaislands, "NEAR_ONLY", False):
            self.assertEqual(self.high_of(lambda *_k: low)[:2], (False, False))   # (one low pixel anywhere: end by end)
        at = np.full((512, 512), seaislands.DEM_MAX_M, np.float32)
        self.assertFalse(self.high_of(lambda *_k: at)[0])
        nan = np.full((512, 512), np.nan, np.float32)
        self.assertFalse(self.high_of(lambda *_k: nan)[0])
        self.assertFalse(self.high_of(lambda *_k: high, [(0.0, 0.0), (0.0, 9000.0)])[0])      # (too long a road)

        def gone(*_k):
            raise OSError("offline")
        self.assertFalse(self.high_of(gone)[0])

    def test_only_the_ground_near_the_road_counts(self):
        # (Washington's street tunnels, 5-18 m over the sea in the same tiles as the Potomac's bank)
        line = [(-130.0, 40.0), (15.0, 160.0), (90.0, 420.0)]
        n = 1 << seaislands.DEM_ZOOM

        def one_low(x, y):
            la, lo = _ll(x, y)
            u = (float(lo) + 180.0) / 360.0 * n
            v = (1.0 - np.arcsinh(np.tan(np.radians(float(la)))) / np.pi) / 2.0 * n

            def tile(_z, tx, ty):
                a = np.full((512, 512), 30.0, np.float32)
                if (tx, ty) == (int(u), int(v)):
                    a[int((v - int(v)) * 512), int((u - int(u)) * 512)] = 0.5
                return a
            return tile
        rng = np.random.default_rng(1)
        seen = {True: 0, False: 0}
        for x, y in rng.uniform((-300.0, -150.0), (300.0, 600.0), (150, 2)):
            d = min(np.hypot(*(np.array([x, y]) - (np.array(p) + np.clip(np.dot(np.array([x, y]) - p, np.subtract(q, p))
                                                                         / np.sum(np.subtract(q, p) ** 2.0), 0, 1)
                                                   * np.subtract(q, p)))) for p, q in zip(line, line[1:]))
            if seaislands.HIGH_MARGIN_M - 2.0 < d < seaislands.HIGH_MARGIN_M + 8.0:
                continue                        # (the reach's own edge: a bilinear height's pixels)
            high = self.high_of(one_low(x, y), line)[0]
            self.assertEqual(high, d > seaislands.HIGH_MARGIN_M, (x, y, d))
            seen[high] += 1
        self.assertGreater(min(seen.values()), 10)

    def test_a_cells_tiles_are_asked_for_at_once(self):
        """The tiles round every tunnel road in one read, each once; one that cannot be had is no fault and stops nothing."""
        import revisit
        line = lambda x: types.SimpleNamespace(p=[[-76.6 + x, 39.27], [-76.6 + x + 0.004, 39.272]])
        lines = [line(0.0), line(0.03), line(0.06)]
        feats = types.SimpleNamespace(parts=lambda i: [[np.array(lines[i].p)]])
        for refuse in (False, True):
            asked = []

            def tiles(keys):
                asked.append(list(keys))
                if refuse and len(keys) > 1:
                    raise OSError("offline")
                return {k: np.full((8, 8), 40.0, np.float32) for k in keys}
            carver = FakeCarver()
            carver.dem.tiles = tiles
            isl = seaislands.Islands(carver)
            f0 = revisit.thread_faults()
            isl._fetch_round(feats, [0, 1, 2])
            want = set().union(*(isl._tiles_round(feats, i)[0] for i in range(3)))
            self.assertEqual(len(asked), 1)
            self.assertEqual({k[1:] for k in asked[0]}, want)
            self.assertEqual(len(asked[0]), len(want))
            self.assertTrue(all(isl._high(feats, i) for i in range(3)))
            self.assertEqual(revisit.thread_faults(), f0)

    def test_the_roads_are_made_for_an_island_alone(self):
        # (whether an end's tunnel is built is asked once the end lies on an island, not for every low street tunnel)
        end, inner = _ll(0.0, 240.0), _ll(0.0, 200.0)
        for dem_h, want in ((seaislands.DEM_MAX_M + 2.0, 0), (0.0, 1)):
            asked = []
            i = seaislands.Islands(FakeCarver(dem_h=dem_h))
            self.assertTrue(i._seed(float(end[0]), float(end[1]), float(inner[0]), float(inner[1]),
                                    lambda: asked.append(1) or True))
            self.assertEqual((len(asked), len(i.islands)), (want, want))

    def test_a_tile_read_short_is_no_fault_of_the_build_round_it(self):
        import revisit

        def short(*_k):
            revisit.fault()
            return np.full((512, 512), 30.0, np.float32)

        def gone(*_k):
            revisit.fault()
            raise OSError("offline")
        for tile in (short, gone):
            with revisit.scope() as b:
                n = revisit.thread_faults()
                self.assertFalse(self.high_of(tile)[0])
                self.assertEqual((b.n, revisit.thread_faults() - n), (0, 0))
                revisit.fault()             # (the build's own are its own as before)
                self.assertEqual((b.n, revisit.thread_faults() - n), (1, 1))

    def test_a_window_read_short_is_not_made_again_at_every_read(self):
        import revisit
        c = FakeCarver()
        plain, asked, broken = c.water, [], [True]

        def water(la, lo):
            asked.append(len(np.atleast_1d(la)))
            if broken[0] and asked[-1] > 1:         # (the window's, not the end's own point)
                revisit.fault()
            return plain(la, lo)
        c.water = water
        ends = [tuple(float(v) for v in _ll(0.0, y)) for y in (240.0, -240.0)]      # (two ends in one window)
        i = self.isl(c, ends)
        la, lo = _ll(np.array([0.0]), np.array([-100.0]))
        with mock.patch.object(seaislands.time, "monotonic", lambda: now[0]):
            now = [1000.0]
            for k in range(5):
                if k == 1:
                    made = sum(n > 1 for n in asked)        # (one for each window the ends lie in)
                with revisit.scope() as b:          # (each reader's build is short, the first and those told so)
                    self.assertEqual(float(np.asarray(i.apply(la, lo, np.zeros(1)))[0]), 0.0)
                self.assertFalse(b.complete)
            self.assertEqual(sum(n > 1 for n in asked), made)
            broken[0] = False
            now[0] += seaislands.SHORT_RETRY_S      # (then looked at again, whole)
            with revisit.scope() as b:
                z = float(np.asarray(i.apply(la, lo, np.zeros(1)))[0])
            self.assertAlmostEqual(z, seaislands.ABOVE_M, places=6)
            self.assertTrue(b.complete)
            self.assertGreater(sum(n > 1 for n in asked), made)

    def test_every_tile_an_end_can_read_is_looked_at(self):
        # (the least a bilinear read of any end within the margin's reach touches is a tile _high read)
        high = np.full((512, 512), 30.0, np.float32)
        line = [(-130.0, 40.0), (15.0, 160.0), (90.0, 420.0)]
        _g, _a, asked = self.high_of(lambda *_k: high, line)
        n = 1 << seaislands.DEM_ZOOM
        for (x0, y0), (x1, y1) in zip(line, line[1:]):
            for t in np.linspace(0.0, 1.0, 40):
                for dx, dy in ((0, 0), (30, 0), (-30, 0), (0, 30), (0, -30)):
                    la, lo = _ll(x0 + t * (x1 - x0) + dx, y0 + t * (y1 - y0) + dy)
                    k = (seaislands.DEM_ZOOM, int((float(lo) + 180.0) / 360.0 * n),
                         int((1.0 - np.arcsinh(np.tan(np.radians(float(la)))) / np.pi) / 2.0 * n))
                    self.assertIn(k, asked)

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
