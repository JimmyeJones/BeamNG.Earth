"""L0 roads (l0roads.py, earthfast.l0_flatten): a provisional block's road corridors flattened into its heights before
any road plan exists. The core is flat across at a smoothed profile, the ground beyond eased back and untouched past
T_MAX, a side road gives way to the main road inside its carriageway, two overlapping blocks agree away from their
edges, bridges are left out, and heightmap.generate writes the flattened heights."""
import os
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import geodesy  # noqa: E402
import grading  # noqa: E402
import heightmap  # noqa: E402
import l0roads  # noqa: E402
from test_roads import LAT, LON, features  # noqa: E402

FRAME = geodesy.EnuFrame(LAT, LON)


def ground(x, y):
    """A hillside (6 % up to the north) with 1 m of DEM bumps every few metres and a 2 % slope east."""
    return 50.0 + 0.06 * y + 0.02 * x + 0.5 * np.sin(x / 3.1) * np.cos(y / 2.3) + 0.3 * np.sin(x / 1.7 + y / 5.0)


def grid(cx=0.0, cy=0.0, size=256):
    xs, ys = heightmap.sample_coords(cx, cy, size)
    X, Y = np.meshgrid(xs, ys)
    return xs, ys, ground(X, Y)


def corridor(lines, core, sigma=14.0, median=24.0, rank=3.0):
    pts = np.concatenate([np.asarray(ln, np.float64) for ln in lines])
    starts = np.zeros(len(lines) + 1, np.int64)
    starts[1:] = np.cumsum([len(ln) for ln in lines])
    k = len(lines)

    def arr(v):
        return np.asarray(np.broadcast_to(np.asarray(v, np.float64), (k,)), np.float64).copy()
    return pts, starts, arr(core), arr(sigma), arr(median), arr(rank)


def roughness(z):
    """RMS of the second difference along a line of 1 m samples (m): bumps, not the grade."""
    return float(np.sqrt(np.mean(np.diff(z, 2) ** 2)))


class FlattenTest(unittest.TestCase):
    def test_core_flat_across_and_smooth_along(self):
        xs, ys, u = grid()
        before = u.copy()
        road = [(-120.0, 0.0), (120.0, 0.0)]          # east-west, along the 2 % slope, across the 6 % one
        n, dmax, _ = l0roads.flatten_grid(u, xs, ys, corridor([road], core=5.0))
        self.assertGreater(n, 0)
        self.assertLess(dmax, 2.0)
        j0 = int(np.flatnonzero(ys == 0.0)[0])
        cols = slice(64, 192)
        across = u[j0 - 4:j0 + 5, cols]             # 4 m either side of the centreline: inside the 5 m core
        self.assertLess(float(np.max(np.ptp(across, axis=0))), 0.02, "flat across the core")
        self.assertLess(roughness(u[j0, cols]), 0.25 * roughness(before[j0, cols]), "the bumps along it gone")
        # the grade along it kept (2 % east)
        g = np.polyfit(xs[cols], u[j0, cols], 1)[0]
        self.assertAlmostEqual(g, 0.02, delta=0.004)
        far = np.abs(ys) > 5.0 + grading.T_MAX + 1
        self.assertTrue(np.array_equal(u[far], before[far]), "nothing changed past the core + T_MAX")

    def test_ease_back_is_continuous(self):
        xs, ys, u = grid()
        l0roads.flatten_grid(u, xs, ys, corridor([[(-120.0, 0.0), (120.0, 0.0)]], core=4.0))
        col = u[:, 128]
        steps = np.abs(np.diff(col))
        # the hillside's own 6 % grade and its bumps, but no wall at the core's edge
        self.assertLess(float(steps.max()), 0.6)

    def test_side_road_gives_way_to_the_main_road(self):
        xs, ys, u = grid()
        main = [(-120.0, 0.0), (120.0, 0.0)]
        side = [(0.0, 0.0), (0.0, 120.0)]
        only = u.copy()
        l0roads.flatten_grid(only, xs, ys, corridor([main], core=6.0, rank=7.0))
        both = u.copy()
        pts, starts, core, sigma, median, rank = corridor([main, side], core=[6.0, 4.0], rank=[7.0, 3.0])
        _, _, joins = l0roads.flatten_grid(both, xs, ys, (pts, starts, core, sigma, median, rank))
        self.assertEqual(joins, 1, "the side road's end at the main road joined it")
        j0 = int(np.flatnonzero(ys == 0.0)[0])
        i0 = int(np.flatnonzero(xs == 0.0)[0])
        inside = both[j0 - 3:j0 + 4, i0 - 3:i0 + 4] - only[j0 - 3:j0 + 4, i0 - 3:i0 + 4]
        self.assertLess(float(np.max(np.abs(inside))), 0.03, "the main road's carriageway kept at the junction")
        up = both[j0:j0 + 40, i0]
        self.assertLess(float(np.max(np.abs(np.diff(up)))), 0.25, "the side road eases onto it, no step")

    def test_two_blocks_agree_away_from_their_edges(self):
        roads_ = [[(-300.0, -20.0), (-50.0, 10.0), (60.0, 5.0), (300.0, 40.0)], [(30.0, -300.0), (35.0, 300.0)]]
        cor = corridor(roads_, core=[5.0, 3.5], sigma=[14.0, 20.0], rank=[3.0, 5.0])
        xa, ya, ua = grid(0.0, 0.0, 512)
        xb, yb, ub = grid(128.0, 0.0, 512)
        l0roads.flatten_grid(ua, xa, ya, cor)
        l0roads.flatten_grid(ub, xb, yb, cor)
        # overlap x in [-128, 255]; away from either block's edge by 3 sigma + T_MAX + core
        keep = 3 * 20.0 + grading.T_MAX + 6.0
        x_lo, x_hi = xb[0] + keep, xa[-1] - keep
        ia = (xa >= x_lo) & (xa <= x_hi)
        ib = (xb >= x_lo) & (xb <= x_hi)
        rows = slice(int(keep), 512 - int(keep))
        self.assertTrue(np.allclose(ua[rows][:, ia], ub[rows][:, ib], atol=1e-9))

    def test_roads_off_the_grid_change_nothing(self):
        xs, ys, u = grid()
        before = u.copy()
        n, _, _ = l0roads.flatten_grid(u, xs, ys, corridor([[(1000.0, 1000.0), (1200.0, 1000.0)]], core=5.0))
        self.assertEqual(n, 0)
        self.assertTrue(np.array_equal(u, before))


class OneLineTest(unittest.TestCase):
    """A road is as smooth where its pieces meet and over a deck the ground holds as elsewhere (346: a car thrown over
    at 62 mph past a bridge, its road's first metre 1.3 m over the ground)."""
    BRIDGE = (-60.0, 12.0)

    @staticmethod
    def hill(x):
        """Level, then a climb that steepens to 12 %: smoothed from one side its foot comes out too high."""
        return 40.0 + np.where(x > 0, 0.12 * (np.sqrt(x * x + 900.0) - 30.0), 0.0)

    def run_(self, dip):
        xs, ys = heightmap.sample_coords(0.0, 0.0, 512)
        X, _Y = np.meshgrid(xs, ys)
        a, b = self.BRIDGE
        u = self.hill(X) - dip * ((X > a + 3) & (X < b - 3))
        ll = [FRAME.enu_to_geodetic(np.array([x]), np.array([0.0]), 0.0) for x in (-240.0, a, b, 120.0, 240.0)]
        ll = [(float(o[0]), float(l_[0])) for l_, o, _ in ll]
        pieces = {"ground": [ll[:2], ll[2:4], ll[3:]], "bridge": [ll[1:3]]}
        feats = features([[(-240, 0), (240, 0)]], ["motorway"])
        import roads
        la, lo, _ = FRAME.enu_to_geodetic(X, _Y, 0.0)
        with mock.patch.object(roads, "ground_parts", lambda f, i: pieces["ground"]), \
                mock.patch.object(roads, "bridge_parts", lambda f, i: pieces["bridge"]):
            cor = l0roads.corridors(FRAME, [feats], None, np.asarray(la), np.asarray(lo), l0roads.height_of(u, xs, ys))
        raw = u.copy()
        l0roads.flatten_grid(u, xs, ys, cor)
        j = int(np.flatnonzero(ys == 0.0)[0])
        return xs, raw[j], u[j], cor

    def test_no_ramp_past_a_deck_the_ground_holds(self):
        xs, raw, z, cor = self.run_(0.0)
        w = (xs > -200) & (xs < 200)
        bend = np.abs(z[w][8:] - 2 * z[w][4:-4] + z[w][:-8]) / 16.0 * 35.0 ** 2
        self.assertLess(float(bend.max()), 9.8, "m/s^2 at 78 mph")
        self.assertLess(float(np.abs(z - raw)[w].max()), 1.5)
        self.assertEqual(len(cor[1]) - 1, 1, "one road, one line")

    def test_a_deck_over_a_valley_is_not_laid_into_it(self):
        xs, raw, z, cor = self.run_(8.0)
        self.assertEqual(len(cor[1]) - 1, 2)
        w = (xs > -30) & (xs < -18)
        self.assertLess(float(np.abs(z - raw)[w].max()), 0.05)

    def test_only_straight_on_and_of_one_class(self):
        a, b = np.array([[0.0, 0.0], [50.0, 0.0]]), np.array([[100.0, 5.0], [50.0, 0.0]])
        c, d = np.array([[50.0, 0.0], [50.0, 60.0]]), np.array([[100.0, 5.0], [150.0, 5.0]])
        got = l0roads.join_up([(a, 5.0, 14.0, 24.0, 9.0), (b, 6.0, 14.0, 24.0, 9.0), (c, 5.0, 14.0, 24.0, 9.0),
                               (d, 5.0, 14.0, 24.0, 8.0)])
        self.assertEqual([len(g[0]) for g in got], [3, 2, 2])
        self.assertEqual(got[0][1], 6.0)
        self.assertTrue(np.array_equal(got[0][0], [[0.0, 0.0], [50.0, 0.0], [100.0, 5.0]]))

    def test_a_ring_ends(self):
        t = np.linspace(0.0, 2 * np.pi, 41)
        ring = np.round(np.c_[50 * np.cos(t), 50 * np.sin(t)], 6)
        ring[-1] = ring[0]
        got = l0roads.join_up([(ring[:21], 5.0, 14.0, 24.0, 3.0), (ring[20:], 5.0, 14.0, 24.0, 3.0)])
        self.assertEqual([len(g[0]) for g in got], [41])


class UnderLidTest(unittest.TestCase):
    """Where two roads cross at two heights the ground is the lower one's (357: elevation data that holds a block of
    Atlanta's streets over the Downtown Connector; the first ground rose 8 m under a car standing below them)."""

    def run_(self, ground, decks, on=True, line=((-240, 0), (240, 0))):
        """The heights along y = 0 of a motorway there after the block's roads are laid in; decks: lines crossing it."""
        import roads
        xs, ys = heightmap.sample_coords(0.0, 0.0, 512)
        X, Y = np.meshgrid(xs, ys)
        u = ground(X, Y)

        def lonlat(p):
            la, lo, _ = FRAME.enu_to_geodetic(np.array([float(a) for a, _ in p]), np.array([float(b) for _, b in p]), 0.0)
            return [(float(a), float(b)) for a, b in zip(lo, la)]
        feats = features([list(line)] + [list(d) for d in decks], ["motorway"] + ["primary"] * len(decks))
        la, lo, _ = FRAME.enu_to_geodetic(X, Y, 0.0)
        with mock.patch.object(roads, "ground_parts", lambda f, i: [lonlat(line)] if i == 0 else []), \
                mock.patch.object(roads, "bridge_parts", lambda f, i: [] if i == 0 else [lonlat(decks[i - 1])]), \
                mock.patch.object(l0roads, "LID_ON", on):
            cor = l0roads.corridors(FRAME, [feats], None, np.asarray(la), np.asarray(lo), l0roads.height_of(u, xs, ys),
                                    (u, xs, ys))
        l0roads.flatten_grid(u, xs, ys, cor)
        return xs, u[int(np.flatnonzero(ys == 0.0)[0])]

    DECKS = [((-20, -90), (-20, 90)), ((30, -90), (30, 90))]

    def test_a_block_of_streets_over_a_motorway(self):
        def block(x, y):        # (140 m of streets' level, 9 m up, on a motorway climbing at 2 %)
            return 300.0 + 0.02 * x + 9.0 * np.clip((74.0 - np.abs(x)) / 6.0, 0.0, 1.0)
        xs, was = self.run_(block, self.DECKS, on=False)
        xs, now = self.run_(block, self.DECKS)
        w = np.abs(xs) < 200
        self.assertGreater(float(was[np.abs(xs) < 40].min()), 306.0, "before: the motorway on the streets' level")
        self.assertLess(float(np.abs(now - 300.0 - 0.02 * xs)[w].max()), 0.5)

    def test_one_deck_and_a_wall_off_the_block(self):
        one = self.run_(lambda x, y: 300.0 + 7.0 * (np.abs(x) < 12), [((0, -60), (0, 60))])
        self.assertLess(float(np.abs(one[1] - 300.0)[np.abs(one[0]) < 200].max()), 0.3)
        xs, z = self.run_(lambda x, y: 300.0 + 8.0 * (x > 150), [((200, -60), (200, 60))])
        self.assertLess(float(np.abs(z - 300.0)[(xs > 0) & (xs < 230)].max()), 0.3, "level on from the foot in sight")

    def test_the_ground_stays_where_no_road_is_over_it(self):
        for ground, decks in ((lambda x, y: 300.0 + 0.06 * np.abs(x), self.DECKS),           # a valley, a hill
                              (lambda x, y: 300.0 - 0.06 * np.abs(x), self.DECKS),
                              (lambda x, y: 300.0 + 9.0 * (np.abs(x) < 70), [((90, -90), (90, 90))]),
                              (lambda x, y: 300.0 + 9.0 * (np.abs(x) < 70), [((-20, 40), (-20, 90))])):
            np.testing.assert_array_equal(self.run_(ground, decks)[1], self.run_(ground, decks, on=False)[1])


class MouthTest(unittest.TestCase):
    """No provisional ground closes a tunnel (349: the Fort McHenry Tunnel, a car into the hill in its tube)."""
    def setUp(self):
        self.xs, self.ys = heightmap.sample_coords(0.0, 0.0, 256)
        self.X, self.Y = np.meshgrid(self.xs, self.ys)
        self.sq = float(self.xs[1] - self.xs[0])

    def open_at(self, mask, x, y):
        return bool(mask[int((y - self.ys[0]) / self.sq), int((x - self.xs[0]) / self.sq)])

    def test_the_hill_across_the_tube_is_open_and_the_rest_stays(self):
        u = -9.0 + 7.0 * np.clip((self.X - 5.0) / 8.0, 0.0, 1.0)        # (the cut, then the hill from x = 5 on)
        mask = l0roads.mouth_mask([(np.array([[0.0, 0.0], [110.0, 0.0]]), 4.0)], u, self.xs, self.ys)
        for x in (7.0, 9.0, 11.0):
            for y in (-4.0, 0.0, 4.0):
                self.assertTrue(self.open_at(mask, x, y), (x, y))
        for x, y in ((-6.0, 0.0), (2.0, 0.0), (9.0, 12.0), (60.0, 0.0)):
            self.assertFalse(self.open_at(mask, x, y), (x, y))
        # nothing left in the car's way: every square of the lanes is open, at the road, or 5 m over it
        j = np.abs(self.ys) < 4.0
        left = u[j][:, (self.xs > 0) & (self.xs < 100)][~mask[j][:, (self.xs > 0) & (self.xs < 100)]]
        self.assertFalse(((left > -8.5) & (left < -4.5)).any())

    def test_the_block_says_its_mouths_are_open_only_with_every_road_cell(self):
        for whole in (True, False):
            info = {}
            surf = mock.Mock(roads=lambda la, lo: ([], whole))
            got = l0roads.open_mouths(None, info, {"lat": self.X, "lon": self.Y, "u": self.X}, surf, FRAME, 0.0, 0.0, 256)
            self.assertIsNone(got)
            self.assertEqual(info.get("mouthsOpen", False), whole)

    def test_no_hole_without_a_hill(self):
        line = np.array([[0.0, 0.0], [110.0, 0.0]])
        flat = np.full(self.X.shape, 3.0)
        self.assertFalse(l0roads.mouth_mask([(line, 4.0)], flat, self.xs, self.ys).any(), "no cut in the data")
        self.assertFalse(l0roads.mouth_mask([], flat, self.xs, self.ys).any())

    def test_no_hole_where_pieces_go_on_or_fork(self):
        u = 20.0 + 6.0 * np.clip((self.X - 5.0) / 8.0, 0.0, 1.0)
        a, b = np.array([[-500.0, 0.0], [0.0, 0.0]]), np.array([[0.0, 0.0], [500.0, 0.0]])
        self.assertFalse(l0roads.mouth_mask([(a, 4.0), (b, 4.0)], u, self.xs, self.ys).any(), "one tunnel in two pieces")
        self.assertFalse(l0roads.mouth_mask([(a, 4.0), (b, 9.0)], u, self.xs, self.ys).any(), "a wider one goes on")


class FakeSurface:
    def __init__(self, feats):
        self.feats = feats

    def roads(self, lat, lon):
        return [self.feats], True

    urban = None


class GenerateTest(unittest.TestCase):
    def elev(self, la, lo):
        e, n, _ = FRAME.geodetic_to_enu(np.asarray(la), np.asarray(lo), np.zeros(np.shape(la)))
        return ground(np.asarray(e), np.asarray(n))

    def build(self, feats, size=256):
        st = {}
        keep = {}
        with tempfile.TemporaryDirectory() as d:
            post = l0roads.post_for(FRAME, FakeSurface(feats), 0.0, 0.0, size, st)
            info = heightmap.generate(FRAME, self.elev, os.path.join(d, "hm.png"), 0.0, 0.0, size=size, keep=keep,
                                      q=1 / 256, post=post)
        return info, keep, st

    def test_written_heights_are_flattened(self):
        if not l0roads.ON:
            self.skipTest("BNGE_L0_ROADS=0")
        f = features([[(-200, 0), (200, 0)]], ["residential"])
        _, keep, st = self.build(f)
        self.assertGreater(st["l0Samples"], 0)
        q = keep["qgrid"].astype(np.float64) / 256
        j0 = 128                                     # y = 0
        self.assertLess(float(np.max(np.ptp(q[j0 - 3:j0 + 4, 40:216], axis=0))), 0.03, "the qgrid's core is flat")
        _, keep0, st0 = self.build(features([[(-200, 0), (200, 0)]], ["residential"], flags=[(0, "is_bridge")]))
        self.assertEqual(st0["l0Samples"], 0, "a bridge is not laid into the ground")


class GroundPhotoTest(unittest.TestCase):
    def test_materials_coloured_north_up(self):
        """The ground stand-in (l0roads.ground_photo): each sample's material colour, row 0 of the photo north (the
        .ter's row 0 south), the slope shading only a tint; dirt by climate where the land cover is unknown."""
        import surface as sf
        n, q = 256, 1 / 64
        z = np.tile(np.linspace(0.0, 10.0, n), (n, 1))
        idx = np.full((n, n), sf.GRASS, np.uint8)
        idx[120:136, :] = sf.ASPHALT
        idx[:40, :] = sf.DIRT
        with tempfile.TemporaryDirectory() as d:
            name, _ = sf.write_ter(d, "t.ter", np.round(z / q).astype(np.uint16), idx)
            rgb = l0roads.ground_photo(os.path.join(d, name), q, 40.0, -80.0, True, 512, 1.0)
            dry = l0roads.ground_photo(os.path.join(d, name), q, 25.0, 45.0, False, 512, 1.0)    # (Arabia: arid)
        self.assertEqual(rgb.shape, (512, 512, 3))
        g, a, dirt = rgb[20, 256].astype(int), rgb[512 - 2 * 128, 256].astype(int), rgb[-10, 256].astype(int)
        self.assertGreater(g[1], g[0], "grass at the top (north) is green")
        self.assertLess(abs(a[0] - a[2]), 8, "the road grey")
        self.assertLess(a.sum(), g.sum(), "the road darker than the grass")
        self.assertGreater(dirt[0], dirt[2], "the dirt (south, the bottom) brown")
        self.assertGreater(int(dry[-10, 256, 0]), 150, "unknown land in a desert: sand-coloured, not brown")


class RimColourFixtureTest(unittest.TestCase):
    def test_fixture_is_the_server_tables(self):
        """mod/tests/fixtures/rim_colour_tables.json (rimskirt.lua's mirrors are checked against it) is the imported
        GROUND_RGB, ground_palette's fallback and surface.MATERIALS' ASPHALT_OLD names (regenerate: python3
        tools/make_rim_template.py)."""
        import json

        import surface as sf
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with open(os.path.join(root, "mod", "tests", "fixtures", "rim_colour_tables.json"), encoding="utf-8") as f:
            fx = json.load(f)
        self.assertEqual(fx["GROUND_RGB"], {k: [int(c) for c in v] for k, v in l0roads.GROUND_RGB.items()})
        self.assertEqual(fx["ROAD"], sorted({nm for nm, model in sf.MATERIALS if model == "ASPHALT_OLD"}))
        fallback = l0roads.ground_palette(["noSuchMaterial"], 0.0, 0.0, True)[0].tolist()
        self.assertEqual(fallback, list(l0roads.GROUND_RGB[fx["DIRT"]]), "the fixture's dirt is the palette fallback")


if __name__ == "__main__":
    unittest.main()
