"""docks.py: decks on the mapped piers over the water (the BeamMP test 2026-12-21: rows of boats with no docks)."""
import json
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import docks  # noqa: E402
import geodesy  # noqa: E402
import mapcells  # noqa: E402
import mapgeom  # noqa: E402

LAT0, LON0 = 36.9665, -76.2966
FRAME = geodesy.EnuFrame(LAT0, LON0)
SHORE_Y = 0.0           # land south of y 0, water north of it
BOX = (-128.0, -128.0, 128.0, 128.0)
ORIGIN = (-128.0, -128.0, 0.0)


def ll(xy):
    xy = np.asarray(xy, np.float64)
    la, lo, _ = FRAME.enu_to_geodetic(xy[:, 0], xy[:, 1], np.zeros(len(xy)))
    return np.column_stack((lo, la))


def layer(name, items, classes, tags=None, **cols):
    f = mapgeom.build(name, mapgeom.text_column([f"{name}{i}" for i in range(len(items))]),
                      [(k, [[ll(p)]]) for k, p in items])
    f.attrs = {"class": mapgeom.text_column(classes)}
    f.attrs.update({k: mapgeom.text_column(v) for k, v in cols.items()})
    if tags is not None:
        f.attrs["tags"] = mapgeom.text_column([json.dumps(t) for t in tags])
    return f


class MD:
    def __init__(self, piers, tags=None, roads=None):
        self.layers = {"infrastructure": layer("pier", piers, ["pier"] * len(piers), tags or [{}] * len(piers)),
                       "roads": roads}

    def cell(self, key, layers=(), kind="demand"):
        home = mapcells.cell_of(LAT0, LON0)

        class C:
            pass
        c = C()
        c.layers = {k: (self.layers.get(k) if key == home else None) for k in layers}
        return c


def world(level=0.0, land=1.5):
    def split(la, lo):
        return FRAME.geodetic_to_enu(np.asarray(la, float), np.asarray(lo, float), np.zeros(np.shape(la)))[1]

    def water(la, lo):
        wet = split(la, lo) > SHORE_Y
        return np.where(wet, 3.0, 0.0), np.where(wet, level, np.nan)

    def elev(la, lo):
        return np.where(split(la, lo) > SHORE_Y, level - 3.0, land)
    return water, elev


def verts(got):
    return np.asarray(got[0], np.float64) + ORIGIN


LINE, POLY = mapgeom.LINE, mapgeom.POLYGON


class DockTest(unittest.TestCase):
    def test_a_pier_stands_over_the_water_and_meets_the_shore(self):
        water, elev = world(level=0.0, land=1.5)
        rows = docks.layout(FRAME, MD([(LINE, [(10, -20), (10, 80)])]), water, elev, BOX)
        self.assertEqual(len(rows), 1)
        _p, q, z, lv, keep, over = rows[0]
        self.assertEqual(over, docks.SEA_M)
        self.assertGreater(q[keep][:, 1].min(), -2.5)                       # (none on dry land but its shore end)
        self.assertAlmostEqual(z[keep][-1], docks.SEA_M, delta=0.05)        # out on the water
        shore = z[keep][0]
        self.assertAlmostEqual(shore, 1.5, delta=0.1)                       # flush with the bank
        self.assertLess(np.abs(np.diff(z[keep]) / 2.0).max(), docks.GRADE + 0.05)
        got = docks.mesh(FRAME, MD([(LINE, [(10, -20), (10, 80)])]), water, elev, BOX, ORIGIN)
        v = verts(got)
        self.assertAlmostEqual(np.ptp(v[v[:, 1] > 40][:, 0]), docks.WIDTH_M, delta=0.05)
        self.assertLess(v[:, 2].min(), -2.0)                                # (its piles go under the water)

    def test_heights_by_kind_and_lake(self):
        far = [(-60, 5), (-60, 60)]
        water, elev = world(level=241.0, land=241.5)
        md = MD([(LINE, far), (LINE, [(60, 5), (60, 60)])], [{"floating": "yes"}, {}])
        over = [r[5] for r in docks.layout(FRAME, md, water, elev, BOX)]
        self.assertEqual(over, [docks.FLOAT_M, docks.LAKE_M])
        water, elev = world()
        long = (LINE, [(0, -5), (0, docks.TALL_LEN_M + 50)])
        self.assertEqual([r[5] for r in docks.layout(FRAME, MD([long]), water, elev, BOX)], [docks.TALL_M])
        rows = docks.layout(FRAME, MD([long, (LINE, [(30, -5), (30, 90)])]), water, elev, BOX)     # (a marina's)
        self.assertEqual([r[5] for r in rows], [docks.SEA_M, docks.SEA_M])

    def test_none_on_land_or_on_a_road(self):
        water, elev = world()
        self.assertIsNone(docks.mesh(FRAME, MD([(LINE, [(10, -80), (10, -10)])]), water, elev, BOX, ORIGIN))
        road = layer("roads", [(LINE, [(10, -80), (10, 90)])], ["residential"], subtype=["road"])
        self.assertIsNone(docks.mesh(FRAME, MD([(LINE, [(10, 5), (10, 80)])], roads=road), water, elev, BOX, ORIGIN))

    def test_tiles_share_a_pier_and_collision_is_lean(self):
        water, elev = world()
        md = MD([(LINE, [(-90, 30), (90, 30)]), (POLY, [(-20, 40), (20, 40), (20, 60), (-20, 60)])])
        whole = docks.mesh(FRAME, md, water, elev, BOX, ORIGIN)
        parts = [docks.mesh(FRAME, md, water, elev, b, ORIGIN) for b in ((-128, -128, 0, 128), (0, -128, 128, 128))]
        self.assertEqual(sum(len(p[1]) for p in parts), len(whole[1]))
        col, boxes = docks.collision(FRAME, md, water, elev, BOX, ORIGIN)
        self.assertLess(len(col[1]), len(whole[1]) / 2)
        v = verts(col)
        self.assertGreater(v[:, 2].min(), 0.0)          # (no piles)
        self.assertTrue(boxes and all(b[0] < b[3] and b[1] < b[4] and b[2] < b[5] for b in boxes))

    def decks(self, md, water, elev, boxes):
        """The upward faces' area (m2) each tile draws."""
        out = []
        for b in boxes:
            got = docks.mesh(FRAME, md, water, elev, b, (b[0], b[1], 0.0), collide=True)
            tri = np.asarray(got[0], np.float64)[np.asarray(got[1]).reshape(-1, 3)] if got is not None else np.zeros((0, 3, 3))
            n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]) / 2.0
            out.append(float(n[n[:, 2] > 0.05, 2].sum()))
        return out

    def everywhere(self, *a, **k):
        md = MD(*a, **k)

        class C:
            pass

        def cell(key, layers=(), kind="demand"):
            c = C()
            c.layers = {n: md.layers.get(n) for n in layers}
            return c
        md.cell = cell
        return md

    TILES = [(-128.0, -128.0 + 256.0 * k, 128.0, 128.0 + 256.0 * k) for k in range(4)]

    def test_a_long_pier_is_whole_across_its_tiles(self):
        """(a straight level run was one piece from what one tile saw to what another did)"""
        water, elev = world(level=0.0, land=4.5)
        street = layer("road", [(LINE, [(-60, 450), (60, 450)])], ["residential"], subtype=["road"])
        for roads, gap in ((None, 0.0), (street, 1.0)):
            md = self.everywhere([(LINE, [(10, -20), (10, 700)])], roads=roads)
            got = self.decks(md, water, elev, self.TILES)
            wide = docks.TALL_WIDTH_M
            self.assertAlmostEqual(got[1], 256.0 * wide, delta=9 * wide)      # (each tile its own length of it)
            self.assertAlmostEqual(got[3], 60.0 * wide, delta=9 * wide)
            whole = self.decks(md, water, elev, [(-600.0, -200.0, 600.0, 1000.0)])[0]
            self.assertAlmostEqual(sum(got), whole, delta=0.5)
            self.assertEqual(whole < 699.0 * wide, bool(gap))

    def test_an_outline_is_the_same_in_every_tile(self):
        """Its corners' heights, and whether a street runs over it (its tiles by the street left it out, the others
        drew the rest)."""
        ring = [(-20, -20), (40, -20), (40, 600), (-20, 600), (-20, -20)]
        water, elev = world(level=0.0, land=5.5)
        md = self.everywhere([(POLY, ring)])
        zs = [docks.layout(FRAME, md, water, elev, b)[0][2] for b in self.TILES[:3]]
        self.assertGreater(np.ptp(zs[0]), 1.0)                               # (it ramps at the shore)
        for z in zs[1:]:
            np.testing.assert_array_equal(z, zs[0])
        street = layer("road", [(LINE, [(10, 520), (10, 590)])], ["residential"], subtype=["road"])
        md = self.everywhere([(POLY, ring)], roads=street)
        self.assertEqual(self.decks(md, water, elev, self.TILES[:3]), [0.0] * 3)

    def test_top_faces_up(self):
        water, elev = world()
        md = MD([(LINE, [(-50, 30), (50, 30), (50, 60)]), (POLY, [(-20, 60), (-20, 40), (20, 40), (20, 60)])])
        P, T = (np.asarray(a) for a in docks.collision(FRAME, md, water, elev, BOX, ORIGIN)[0][:2])
        n = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])
        flat = np.abs(n[:, 2]) > 0.9 * np.linalg.norm(n, axis=1)
        self.assertTrue(flat.any())
        self.assertTrue((n[flat, 2] > 0).all())


if __name__ == "__main__":
    unittest.main()
