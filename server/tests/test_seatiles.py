"""seatiles: the quadtree of water tiles around the player (small near, large far, every nearby point in
one tile), kept where there is sea, each at the sea level of its centre and tilted to the local
vertical."""
import math
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import geodesy  # noqa: E402
import seatiles  # noqa: E402


class SquaresTest(unittest.TestCase):
    def test_cover_once_small_near_large_far(self):
        x, y = 1234.0, -567.0
        sq = seatiles.squares(x, y)
        self.assertLessEqual(len(sq), 80)
        rng = np.random.default_rng(1)
        for px, py in rng.uniform(-6000, 6000, (300, 2)) + (x, y):
            cx = (math.floor(x / seatiles.TILE_MIN) + 0.5) * seatiles.TILE_MIN
            cy = (math.floor(y / seatiles.TILE_MIN) + 0.5) * seatiles.TILE_MIN
            if math.hypot(px - cx, py - cy) > seatiles.RADIUS_M:
                continue
            n = sum(1 for x0, y0, s in sq if x0 <= px < x0 + s and y0 <= py < y0 + s)
            self.assertEqual(n, 1, (px, py))
        near = [s for x0, y0, s in sq if x0 <= x < x0 + s and y0 <= y < y0 + s]
        self.assertEqual(near, [seatiles.TILE_MIN], "the player's own tile is the smallest")
        cx = (math.floor(x / seatiles.TILE_MIN) + 0.5) * seatiles.TILE_MIN
        cy = (math.floor(y / seatiles.TILE_MIN) + 0.5) * seatiles.TILE_MIN
        for x0, y0, s in sq:            # no tile is larger than its distance allows
            if s > seatiles.TILE_MIN:
                self.assertGreaterEqual(seatiles._dist(cx, cy, x0, y0, s), seatiles.SPLIT_K * s - 1e-6)

    def test_same_square_same_set(self):
        """Anywhere in the player's TILE_MIN square the set is the same (no tiles made every few metres);
        the next square changes only some of them."""
        a = set(seatiles.squares(10.0, 10.0))
        self.assertEqual(a, set(seatiles.squares(500.0, 300.0)))
        b = set(seatiles.squares(600.0, 10.0))
        self.assertGreater(len(a & b), len(a) * 0.6)


class PlanTest(unittest.TestCase):
    def test_sea_only_level_and_tilt(self):
        f = geodesy.EnuFrame(39.0, -76.4)
        east = lambda la, lo, s: np.asarray(lo) > -76.4 + 0.02     # noqa: E731  sea east of ~1.7 km
        tiles = seatiles.plan(f, 0.0, 0.0, east)
        self.assertTrue(tiles)
        for t in tiles:
            self.assertGreater(t.x + t.size / 2, 1000.0, t)            # no tile wholly west of the sea
            la, lo, _ = f.enu_to_geodetic(t.x, t.y, 0.0)
            self.assertAlmostEqual(t.z, float(f.geodetic_to_enu(la, lo, 0.0)[2]), places=6)
            self.assertLess(t.z, 0.0)                                  # below the anchor's tangent plane
            self.assertAlmostEqual(t.nx, t.x / seatiles.EARTH_R)
        far = max(tiles, key=lambda t: math.hypot(t.x, t.y))
        self.assertAlmostEqual(far.z, -(far.x ** 2 + far.y ** 2) / (2 * seatiles.EARTH_R), delta=0.05)
        self.assertEqual(len(tiles[0].to_msg()), 7)

    def test_land_under_the_sea_is_not_flooded(self):
        # GitHub #8: the polders by the coast (land 4 m under the sea) were under the sea's tiles
        f = geodesy.EnuFrame(52.3, 4.6)
        edge = 4.6 + 0.02                                           # the shore ~1.4 km east of the player
        east = lambda la, lo, s: np.asarray(lo) > edge             # noqa: E731
        polder = lambda la, lo, s: np.where(np.asarray(lo) > edge, -10.0, -4.0)    # noqa: E731
        tiles = seatiles.plan(f, 0.0, 0.0, east, ground_at=polder)
        self.assertTrue(tiles)
        for t in tiles:
            if math.hypot(t.x, t.y) > 2000.0:
                continue                                           # (far away a mostly-sea tile is kept whole)
            la, lo, _ = f.enu_to_geodetic(t.x - t.size / 2 + 1.0, t.y, 0.0)    # its west edge
            self.assertGreater(float(lo), edge - 0.0015, t)        # no tile reaches more than ~100 m over the polder
        dry = lambda la, lo, s: np.where(np.asarray(lo) > edge, -10.0, 2.0)    # noqa: E731
        self.assertEqual(sorted(t.key for t in seatiles.plan(f, 0.0, 0.0, east, ground_at=dry)),
                         sorted(t.key for t in seatiles.plan(f, 0.0, 0.0, east)), "land above the sea: as before")

    def test_a_road_cutting_under_the_sea_is_not_flooded(self):
        # GitHub #1059 / #1060: a tunnel's approach cut 2 m under the sea, 300 m from a harbour, was under its tile
        f = geodesy.EnuFrame(40.7, -74.0)
        edge = -74.0 + 0.004                                        # the shore ~340 m east of the player
        east = lambda la, lo, s: np.asarray(lo) > edge             # noqa: E731
        ground = lambda la, lo, s: np.where(np.asarray(lo) > edge, -10.0, 2.0)     # noqa: E731
        ramp = [np.c_[np.linspace(-74.0005, -73.9995, 20), np.full(20, 40.7)]]   # a road, lon / lat, ~85 m long
        cut = lambda la, lo: np.full(np.shape(la), -2.0)           # noqa: E731
        low = seatiles.low_roads(f, 0.0, 0.0, ramp, cut, lambda la, lo: east(la, lo, 64.0))
        self.assertEqual(len(low), 11)                              # (every 8 m)
        before = seatiles.plan(f, 0.0, 0.0, east, ground_at=ground)
        self.assertTrue(any(abs(t.x) <= t.size / 2 and abs(t.y) <= t.size / 2 for t in before), "flooded before")
        tiles = seatiles.plan(f, 0.0, 0.0, east, ground_at=ground, low_roads_xy=low)
        for x, y in low[:, :2]:
            self.assertFalse([t for t in tiles if abs(x - t.x) <= t.size / 2 and abs(y - t.y) <= t.size / 2], (x, y))
        self.assertTrue([t for t in tiles if t.x - t.size / 2 > 400.0], "the harbour keeps its water")
        self.assertEqual(sorted(t.key for t in seatiles.plan(f, 0.0, 0.0, east, ground_at=ground,
                                                            low_roads_xy=np.zeros((0, 2)))),
                         sorted(t.key for t in before), "no low road: as before")

    def test_a_low_road_by_the_shore_is_not_flooded(self):
        # A road under the sea a few metres from the shore (a tunnel's approach on an island the DEM has under the sea:
        # the Hampton Roads Bridge-Tunnel's north island, 2026-12-20): its 64 m tile, mostly sea, was kept over it
        f = geodesy.EnuFrame(40.7, -74.0)
        k = 111320.0 * math.cos(math.radians(40.7))
        lon = lambda x: -74.0 + x / k                                            # noqa: E731
        lat = lambda y: 40.7 + y / 111320.0                                      # noqa: E731
        shore = 458.0                                                            # the sea east of x = 458 m
        east = lambda la, lo, s=None: np.asarray(lo) > lon(shore)                # noqa: E731
        ground = lambda la, lo, s: np.where(east(la, lo), -10.0, 2.0)           # noqa: E731  land above the sea ...
        cut = lambda la, lo: np.full(np.shape(la), -1.5)                         # noqa: E731  ... but the road's
        road = [np.c_[np.full(30, lon(452.0)), [lat(y) for y in np.linspace(-120.0, 120.0, 30)]]]
        low = seatiles.low_roads(f, 0.0, 0.0, road, cut, east)
        self.assertGreater(len(low), 20, "the road by the shore is low")
        tiles = seatiles.plan(f, 0.0, 0.0, east, ground_at=ground, low_roads_xy=low)
        for y in np.arange(-100.0, 100.5, 1.0):
            for x in (449.0, 452.0, 455.0):                                      # its lanes
                self.assertFalse([t for t in tiles if abs(x - t.x) <= t.size / 2 and abs(y - t.y) <= t.size / 2],
                                 (x, y))
        self.assertTrue([t for t in tiles if t.x - t.size / 2 >= 464.0 and abs(t.y) < 100.0],
                        "the sea beside it keeps its water")
        self.assertLessEqual(len(tiles), seatiles.SEA_MAX_TILES)

    def test_a_motorways_cut_below_the_sea_is_dry_to_its_edges(self):
        # The rule for a tunnel's approach cut below the sea on an island (the Chesapeake Bay Bridge-Tunnel, the
        # Monitor-Merrimac tunnel's south portal, 2026-12-23): no water tile over any part of its carriageway, however
        # the road lies to the tiles' lattice and wherever in the shore's tile it runs; the sea past it keeps its water
        f = geodesy.EnuFrame(36.95, -76.4)
        half, over = 7.0, 0.5                                                    # (sea.lua: TILE_OVERLAP_M / 2)
        for turn in (0.0, 30.0, 45.0, 90.0):
            c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
            for at in np.arange(448.0, 464.0, 1.3):
                def across(la, lo):                                              # m from the road's middle, to the sea
                    e, n, _u = f.geodetic_to_enu(np.asarray(la), np.asarray(lo), 0.0)
                    return np.asarray(e) * c + np.asarray(n) * s - at
                sea = lambda la, lo, z=None: across(la, lo) > half + 1.0         # noqa: E731
                ground = lambda la, lo, z: np.where(sea(la, lo), -10.0, 0.0)     # noqa: E731
                cut = lambda la, lo: np.full(np.shape(la), -3.0)                 # noqa: E731
                t = np.linspace(-100.0, 100.0, 40)
                la, lo, _h = f.enu_to_geodetic(at * c - t * s, at * s + t * c, np.zeros(len(t)))
                road = [np.c_[lo, la]]
                tiles = seatiles.plan(f, 0.0, 0.0, sea, ground_at=ground,
                                      low_roads_xy=seatiles.low_roads(f, 0.0, 0.0, road, cut, sea))
                for q in np.arange(-90.0, 91.0, 3.0):
                    for w in (-half, 0.0, half):
                        x, y = (at + w) * c - q * s, (at + w) * s + q * c
                        self.assertFalse([t_ for t_ in tiles if abs(x - t_.x) <= t_.size / 2 + over
                                          and abs(y - t_.y) <= t_.size / 2 + over], (turn, at, q, w))
                x, y = (at + 60.0) * c, (at + 60.0) * s
                self.assertTrue([t_ for t_ in tiles if abs(x - t_.x) <= t_.size / 2 and abs(y - t_.y) <= t_.size / 2])

    def test_a_road_at_the_seas_level_on_an_island_is_not_flooded(self):
        # The Chesapeake Bay Bridge-Tunnel's portal islands: the DEM flattens them to 0 m, their roads graded 0.0 m;
        # the island is land in the map, but no lower than the sea, so the 2048 m tile round it was kept at 0 m over
        # the roads: the car drove in the sea (2026-12-21)
        f = geodesy.EnuFrame(36.96, -76.11)
        k = 111320.0 * math.cos(math.radians(36.96))
        lon = lambda x: -76.11 + x / k                                           # noqa: E731
        lat = lambda y: 36.96 + y / 111320.0                                     # noqa: E731
        x_ = lambda lo: (np.asarray(lo) + 76.11) * k                             # noqa: E731
        y_ = lambda la: (np.asarray(la) - 36.96) * 111320.0                      # noqa: E731
        island = lambda la, lo: (np.abs(x_(lo)) < 150.0) & (np.abs(y_(la)) < 60.0)   # noqa: E731
        sea = lambda la, lo, s=None: ~island(la, lo)                              # noqa: E731
        ground = lambda la, lo, s: np.where(island(la, lo), 0.0, -10.0)          # noqa: E731
        road = [np.c_[[lon(x) for x in np.linspace(-120.0, 120.0, 30)], np.full(30, lat(0.0))]]
        level = lambda la, lo: np.full(np.shape(la), 0.0)                        # noqa: E731
        before = seatiles.plan(f, 0.0, 0.0, sea, ground_at=ground)
        self.assertTrue([t for t in before if abs(t.x) <= t.size / 2 and abs(t.y) <= t.size / 2], "flooded before")
        low = seatiles.low_roads(f, 0.0, 0.0, road, level, sea)
        self.assertGreater(len(low), 20, "the island's road at the sea's level is low")
        tiles = seatiles.plan(f, 0.0, 0.0, sea, ground_at=ground, low_roads_xy=low)
        for x in np.arange(-100.0, 100.5, 2.0):
            self.assertFalse([t for t in tiles if abs(x - t.x) <= t.size / 2 and abs(t.y) <= t.size / 2], x)
        self.assertTrue([t for t in tiles if t.x - t.size / 2 >= 200.0], "the sea round it keeps its water")
        self.assertLessEqual(len(tiles), seatiles.SEA_MAX_TILES)
        up = lambda la, lo: np.full(np.shape(la), seatiles.LOW_ROAD_ABOVE_M + 0.5)  # noqa: E731
        self.assertEqual(len(seatiles.low_roads(f, 0.0, 0.0, road, up, sea)), 0, "a road well above the sea: dry")

    def test_a_road_dug_under_the_sea_is_dry_from_afar(self):
        # The rule for a tunnel's way in, dug 3 m under the sea on a small island (the Chesapeake Bay Bridge-Tunnel,
        # 2026-12-23): no water tile over it from any distance low roads are looked for, for a few tiles more; a road
        # as low that the DEM has there (a polder's) takes none
        f = geodesy.EnuFrame(37.0, -76.1)
        en = lambda la, lo: f.geodetic_to_enu(np.asarray(la), np.asarray(lo), 0.0)[:2]      # noqa: E731
        at = (1000.0, 1000.0)
        sea = lambda la, lo, s=None: np.hypot(en(la, lo)[0] - at[0], en(la, lo)[1] - at[1]) > 40.0    # noqa: E731
        ground = lambda la, lo, s: np.where(sea(la, lo), -10.0, 0.0)                        # noqa: E731
        la, lo, _h = f.enu_to_geodetic(np.linspace(970.0, 1030.0, 8), np.full(8, 1003.0), np.zeros(8))
        cut = lambda la, lo: np.full(np.shape(la), -3.0)                                    # noqa: E731

        def tiles(x, raw):
            low = seatiles.low_roads(f, x, 1000.0, [np.c_[lo, la]], cut, sea, raw_at=lambda a, b: np.full(np.shape(a), raw))
            return seatiles.plan(f, x, 1000.0, sea, ground_at=ground, low_roads_xy=low)

        def over(ts):
            return [t for t in ts for q in np.arange(972.0, 1029.0, 4.0) for w in (-7.0, 0.0, 7.0)
                    if abs(q - t.x) <= t.size / 2 + 0.5 and abs(1003.0 + w - t.y) <= t.size / 2 + 0.5]
        for d in (0.0, 600.0, 1100.0, 1500.0, 1900.0):
            dug = tiles(1000.0 - d, 0.0)
            self.assertFalse(over(dug), d)
            as_dem = tiles(1000.0 - d, -3.0)
            self.assertLessEqual(len(dug), len(as_dem) + 24, d)
        self.assertTrue(over(as_dem), "far off, a road the DEM has that low: the coarse tile stays whole")

    def test_low_roads_leave_out_the_dry_far_and_shore(self):
        f = geodesy.EnuFrame(40.7, -74.0)
        lon = lambda x: -74.0 + x / (111320.0 * math.cos(math.radians(40.7)))   # noqa: E731
        line = lambda x0, x1: np.c_[[lon(x0), lon(x1)], [40.7, 40.7]]           # noqa: E731
        sea_east = lambda la, lo: np.asarray(lo) > lon(500.0)                    # noqa: E731
        low = lambda la, lo: np.full(np.shape(la), -2.0)                         # noqa: E731
        dry = lambda la, lo: np.full(np.shape(la), 1.0)                          # noqa: E731
        self.assertEqual(len(seatiles.low_roads(f, 0.0, 0.0, [line(0, 80)], dry, sea_east)), 0, "above the sea")
        self.assertEqual(len(seatiles.low_roads(f, 0.0, 0.0, [line(505, 530)], low, sea_east)), 0, "on the sea")
        self.assertEqual(len(seatiles.low_roads(f, 0.0, 0.0, [line(470, 495)], low, sea_east)), 4,
                         "by the shore near the player: low all the same (test_a_low_road_by_the_shore_is_not_flooded)")
        far_sea = lambda la, lo: np.asarray(lo) > lon(1520.0)                    # noqa: E731
        self.assertEqual(len(seatiles.low_roads(f, 0.0, 0.0, [line(1490, 1515)], low, far_sea)), 0,
                         "by the shore past LOW_ROAD_NEAR_M (its tile there is coarser: kept whatever it holds)")
        self.assertEqual(len(seatiles.low_roads(f, 0.0, 0.0, [line(1470, 1480)], low, far_sea)), 2, "inland there")
        self.assertEqual(len(seatiles.low_roads(f, 0.0, 0.0, [line(3000, 3080)], low, sea_east)), 0, "far away")
        got = seatiles.low_roads(f, 0.0, 0.0, [line(0, 80)], lambda la, lo: 1 / 0, sea_east,
                                  raw_at=lambda la, lo: np.full(np.shape(la), 10.0))
        self.assertEqual(len(got), 0, "the raw DEM high above the sea: not graded")

    def test_low_roads_asked_lazily_once(self):
        f = geodesy.EnuFrame(40.7, -74.0)
        edge = -74.0 + 0.004
        east = lambda la, lo, s: np.asarray(lo) > edge             # noqa: E731
        ground = lambda la, lo, s: np.where(np.asarray(lo) > edge, -10.0, 2.0)     # noqa: E731
        calls = []

        def low():
            calls.append(1)
            return np.array([[0.0, 0.0]])
        tiles = seatiles.plan(f, 0.0, 0.0, east, ground_at=ground, low_roads_xy=low)
        self.assertEqual(len(calls), 1, "asked once for the whole plan")
        self.assertEqual(sorted(t.key for t in tiles),
                         sorted(t.key for t in seatiles.plan(f, 0.0, 0.0, east, ground_at=ground,
                                                             low_roads_xy=low())), "as the points themselves")
        calls.clear()
        dry = lambda la, lo, s: np.zeros(np.shape(la), bool)       # noqa: E731
        self.assertEqual(seatiles.plan(f, 0.0, 0.0, dry, ground_at=ground, low_roads_xy=low), [])
        self.assertEqual(calls, [], "inland: never asked")

    def test_road_points_every_step_along_each_line(self):
        f = geodesy.EnuFrame(40.7, -74.0)
        lon = lambda x: -74.0 + x / (111320.0 * math.cos(math.radians(40.7)))   # noqa: E731
        lines = [np.c_[[lon(0), lon(20), lon(20)], [40.7, 40.7, 40.7]], np.c_[[lon(100), lon(103)], [40.7, 40.7]],
                 np.array([[lon(0), 40.7]])]
        pts = seatiles.road_points(f, lines, 8.0)
        np.testing.assert_allclose(pts[:, 0], [0.0, 8.0, 16.0, 100.0], atol=0.3)     # (a spherical lon)
        np.testing.assert_allclose(pts[:, 1], 0.0, atol=0.05)

    def test_no_sea_no_tiles(self):
        f = geodesy.EnuFrame(36.9, -110.1)
        self.assertEqual(seatiles.plan(f, 0.0, 0.0, lambda la, lo, s: np.zeros(np.shape(la), bool)), [])


if __name__ == "__main__":
    unittest.main()
