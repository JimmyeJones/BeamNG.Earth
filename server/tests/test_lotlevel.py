"""lotlevel.py: mapped parking lots on level ground (the BeamMP test 2026-12-21: the Bridgewater marina's lumpy lot)."""
import math
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import busyard  # noqa: E402
import lotlevel  # noqa: E402
import mapgeom  # noqa: E402

LAT0, LON0 = 37.1433, -79.6708
KX = 111320.0 * math.cos(math.radians(LAT0))


def ll(xy):
    xy = np.asarray(xy, np.float64)
    return np.column_stack((LON0 + xy[:, 0] / KX, LAT0 + xy[:, 1] / 110574.0))


def box(x, y, w, h):
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]


class FakeSurface:
    def __init__(self, rings, subtypes=None):
        ids = [f"lot{i}" for i in range(len(rings))]
        self.f = mapgeom.build("infrastructure", mapgeom.text_column(ids),
                               [(mapgeom.POLYGON, [[ll(r)]]) for r in rings])
        self.f.attrs = {"class": mapgeom.text_column(["parking"] * len(rings)),
                        "subtype": mapgeom.text_column(subtypes or [""] * len(rings))}

    def mapped_lots(self, lat, lon, pad_m=0.0):
        return [self.f]


class FakeDem:
    def __init__(self, fn):
        self.fn = fn

    def sample(self, la, lo, zoom):
        x = (np.asarray(lo, np.float64) - LON0) * KX
        y = (np.asarray(la, np.float64) - LAT0) * 110574.0
        return self.fn(x, y)


def bumpy(x, y):
    return 100.0 + 0.03 * x + 0.4 * np.sin(x / 3.0) * np.cos(y / 4.0)


def at(xy):
    xy = np.asarray(xy, np.float64)
    return LAT0 + xy[:, 1] / 110574.0, LON0 + xy[:, 0] / KX


class LotLevelTest(unittest.TestCase):
    def grade(self, rings, pts, fn=bumpy, subtypes=None):
        g = lotlevel.LotGrader(FakeDem(fn), FakeSurface(rings, subtypes))
        la, lo = at(pts)
        z = fn(np.asarray(pts)[:, 0], np.asarray(pts)[:, 1])
        return z, np.asarray(g.apply(la, lo, z))

    def test_far_tile_under_a_block_without_the_roads(self):
        """--roads off: the worker's md is None, the block's lots come from its surface: the near far tiles' ground is
        the block's all the same (it kept the slope: 1.4 m between the two at a car park in the hills, 2026-12-23)."""
        import blockworker
        lots = FakeSurface([box(0, 0, 40, 30)])
        lots.md = object()
        pts = np.array([(x, y) for x in np.linspace(2, 38, 13) for y in np.linspace(2, 28, 9)])
        la, lo = at(pts)
        raw = bumpy(pts[:, 0], pts[:, 1])
        for holder in (SimpleNamespace(md=None, lots_md=lots.md, surface=None, dem=FakeDem(bumpy)),    # (a far worker)
                       SimpleNamespace(mapdata=None, surface=lots, dem=FakeDem(bumpy))):                # (the server)
            with mock.patch.object(lotlevel, "MapLots", lambda md: lots if md is lots.md else None):
                far = blockworker.far_base(holder, holder.dem, blockworker.LOTS_FAR_MAX_LEVEL).sample(la, lo, 16)
            block = blockworker._level_lots_of(SimpleNamespace(surface=lots, dem=holder.dem), raw, la, lo)
            self.assertGreater(np.abs(block - raw).max(), 0.2)
            np.testing.assert_array_equal(np.asarray(far), np.asarray(block))
        with tempfile.TemporaryDirectory() as tmp:      # (the far pool's worker: no surface of its own, told of the lots)
            st = blockworker._State(tmp, True, False, False, False, False, airports=False, lots=True)
            self.assertIsNotNone(blockworker._lots_md(st))
            self.assertIsNone(blockworker._lots_md(blockworker._State(tmp, True, False, False, False, False,
                                                                               airports=False)))

    def test_lot_is_its_plane_and_far_ground_kept(self):
        xs = np.linspace(2, 38, 13)
        inside = np.array([(x, y) for x in xs for y in np.linspace(2, 28, 9)])
        z, out = self.grade([box(0, 0, 40, 30)], inside)
        A = np.column_stack((inside - inside.mean(0), np.ones(len(inside))))
        res = out - A @ np.linalg.lstsq(A, out, rcond=None)[0]
        self.assertLess(np.abs(res).max(), 1e-6)                # flat: a plane
        self.assertGreater(np.abs(z - A @ np.linalg.lstsq(A, z, rcond=None)[0]).max(), 0.2)    # it was lumpy
        far = np.array([(60.0, 15.0), (-20.0, 10.0)])
        zf, outf = self.grade([box(0, 0, 40, 30)], far)
        self.assertTrue(np.allclose(zf, outf))

    def test_two_lots_meet_without_a_step(self):
        line = np.array([(x, 15.0) for x in np.arange(30.0, 50.0, 0.25)])
        _, out = self.grade([box(0, 0, 40, 30), box(40, 0, 40, 30)], line,
                            fn=lambda x, y: 100.0 + 0.0005 * x * x + 0.3 * np.sin(x / 2.0))
        self.assertLess(np.abs(np.diff(out)).max(), 0.05)       # (0.25 m apart: no jump at x = 40)

    def test_same_heights_whatever_asks(self):
        """Six hundred lots, one point or a fine square: the same heights, each lot's plane fitted once."""
        rings = [box(60 * i, 50 * j, 40, 30) for i in range(-12, 13) for j in range(-12, 12)]
        dem = FakeDem(bumpy)
        fits = []
        sample = dem.sample
        dem.sample = lambda *a: fits.append(1) or sample(*a)
        g = lotlevel.LotGrader(dem, FakeSurface(rings))
        X, Y = np.meshgrid(np.arange(-300, 300, 4.0), np.arange(-300, 300, 4.0))
        la, lo = at(np.column_stack((X.ravel(), Y.ravel())))
        z = bumpy(X.ravel(), Y.ravel())
        whole = g.apply(la.reshape(X.shape), lo.reshape(X.shape), z.reshape(X.shape)).ravel()
        n = len(fits)
        self.assertLessEqual(n, len(rings))
        again = g.apply(la.reshape(X.shape), lo.reshape(X.shape), z.reshape(X.shape)).ravel()
        self.assertEqual(len(fits), n)                          # (no thrash past 256 lots)
        self.assertTrue(np.array_equal(whole, again))
        for k in range(0, len(la), 997):
            self.assertEqual(float(g.apply(la[k:k + 1], lo[k:k + 1], z[k:k + 1])[0]), float(whole[k]))

    def test_a_plane_read_short_is_not_kept(self):
        import revisit
        dem = FakeDem(bumpy)
        good = dem.sample
        dem.sample = lambda *a: (revisit.fault(here=True), good(*a))[1]
        g = lotlevel.LotGrader(dem, FakeSurface([box(0, 0, 40, 30)]))
        la, lo = at([(10.0, 10.0)])
        with revisit.scope() as b:
            g.apply(la, lo, np.array([100.0]))
        self.assertFalse(b.complete)
        self.assertEqual(len(g._plans), 0)

    def test_aprons_and_terraces_left_alone(self):
        pts = np.array([(10.0, 10.0), (20.0, 15.0)])
        z, out = self.grade([box(0, 0, 40, 30)], pts, subtypes=["apron"])
        self.assertTrue(np.allclose(z, out))
        terrace = lambda x, y: 100.0 + np.where(x > 20, 6.0, 0.0)       # a 6 m step: no plane within LOT_MAX_CUT_M
        z, out = self.grade([box(0, 0, 40, 30)], pts, fn=terrace)
        self.assertTrue(np.allclose(z, out))

    def test_a_bank_along_one_edge_leaves_the_lot_alone(self):
        """(few of its samples: left out of the plane as a tree is, and of LOT_MAX_CUT_M's test: Richmond, a 3.1 m cut)"""
        def bank(x, y):
            return 100.0 + np.where(x > 57.0, 4.0, 0.0)
        pts = [(59.5, 20.0), (30.0, 20.0), (62.0, 20.0)]
        z, g = self.grade([box(0, 0, 60, 40)], pts, fn=bank)
        np.testing.assert_allclose(z, g)

    def test_only_lots_on_the_ground(self):
        pts = [(20.0, 20.0), (30.0, 11.0)]
        for kind, level in (("underground", False), ("multi-storey", False), ("rooftop", False), ("surface", True)):
            s = FakeSurface([box(0, 0, 60, 40)])
            s.f.attrs["tags"] = mapgeom.text_column(['{"amenity":"parking","parking":"%s"}' % kind])
            la, lo = at(pts)
            dem = FakeDem(bumpy)
            z0 = dem.sample(la, lo, 16)
            z = lotlevel.LotGrader(dem, s).apply(la, lo, z0)
            self.assertEqual(bool(np.abs(z - z0).max() > 0.01), level, kind)

    def test_yard_plan_defaults_unchanged(self):
        self.assertEqual(busyard.YardGrader.plan_kw, {})


if __name__ == "__main__":
    unittest.main()
