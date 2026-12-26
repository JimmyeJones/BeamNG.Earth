"""radiodishes.py, tools/build_radiodishes.py and buildings' radio telescopes: the sizes, the bundled index, the mesh, and
that each is drawn once, never as the building it is mapped as (the Green Bank Telescope was a glass office tower)."""
import os
import sys
import tempfile
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "server"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import build_radiodishes as tool  # noqa: E402
import buildings as B  # noqa: E402
import geodesy  # noqa: E402
import mapgeom  # noqa: E402
import radiodishes as R  # noqa: E402

GBT = (38.4323, -79.8398)


def index():
    z = R._load()
    return {"nwr"[t] + str(i): (int(k), d / 100.0, h / 100.0) for t, i, k, d, h in
            zip(z["type"], z["id"], z["kind"], z["diam_cm"], z["height_cm"])}


def flat(la, lo):
    return np.full(np.shape(la), 100.0)


def footprint(lat, lon, half_m, n=20):
    a = np.arange(n + 1) * (2 * np.pi / n)
    k = 111195.0
    return np.stack([lon + half_m * np.cos(a) / (k * np.cos(np.radians(lat))), lat + half_m * np.sin(a) / k], 1)


def layer(rows):
    """A buildings layer of [(id, ring lon/lat, src_record, dataset, height)]."""
    f = mapgeom.build("buildings", np.array([r[0] for r in rows]), [(mapgeom.POLYGON, [[r[1]]]) for r in rows])
    f.attrs = {"src_record": np.array([r[2] for r in rows]), "src_dataset": np.array([r[3] for r in rows]),
               "class": np.array([""] * len(rows)), "height": np.array([r[4] for r in rows], np.float64)}
    return f


class Sizes(unittest.TestCase):
    def test_height(self):
        self.assertEqual(R.height(100.0, 178.0), 150.0)             # (Green Bank: really 148 m)
        self.assertEqual(R.height(13.5, 19.5), 19.5)
        self.assertEqual(R.height(25.0, 27.0), 27.0)
        self.assertEqual(R.height(4.0, 5.0), 5.0)
        self.assertAlmostEqual(R.height(25.0), 28.5)
        self.assertAlmostEqual(R.height(25.0, 2.0), 28.5)           # (not the height of the whole)

    def test_diameter(self):
        self.assertEqual(R.diameter(100.0, 178.0, 110.0, 0.98), 100.0)
        self.assertEqual(R.diameter(None, None, 25.7, 0.98), 25.7)
        self.assertIsNone(R.diameter(None, None, 25.7, 0.6))        # (a hut, a field)
        self.assertIsNone(R.diameter(None, 0.7, 31.0, 0.98))        # (LOFAR's stations)
        self.assertIsNone(R.diameter(None, None, 31.0, 0.98, True))
        self.assertIsNone(R.diameter(None))
        self.assertIsNone(R.diameter(500.0))
        self.assertIsNone(R.diameter(0.8))


class Index(unittest.TestCase):
    def test_table(self):
        def line(kind, i, tags, wkt):
            return "\t".join([f"<https://www.openstreetmap.org/{kind}/{i}>"]
                             + [f'"{tags.get(k, "")}"' if tags.get(k) else "" for k in tool.KEYS] + [f'"{wkt}"']) + "\n"
        def poly(lat, half):
            return "POLYGON((" + ",".join(f"{x:.7f} {y:.7f}" for x, y in footprint(lat, 10.0, half)) + "))"
        radio = {"telescope:type": "radio"}
        text = "?o\n" + line("way", 1, dict(radio, **{"telescope:diameter": "140'", "building": "yes"}), poly(1.0, 22)) \
            + line("node", 2, dict(radio, **{"telescope:diameter": "42"}), "POINT(10.0 1.0)") \
            + line("node", 3, dict(radio, name="Array", diameter="25"), "POINT(10.0 2.0)") \
            + line("node", 4, dict(radio, name="Array"), "POINT(10.1 2.0)") \
            + line("node", 5, dict(radio, name="Array"), "POINT(20.0 2.0)") \
            + line("node", 6, radio, "POINT(10.05 2.0)") \
            + line("way", 7, {"telescope:type": "optical", "telescope:diameter": "10", "building": "yes"}, poly(3.0, 9)) \
            + line("way", 8, radio, poly(4.0, 13)) \
            + line("way", 9, dict(radio, height="0.7", building="yes"), poly(5.0, 13)) \
            + line("way", 10, dict(radio, **{"telescope:diameter": "500", "building": "observatory"}), poly(6.0, 255))
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, tool.FILE), "w", encoding="utf-8") as f:
                f.write(text)
            got = {e[0]["id"]: e[1:] for e in tool.build(d, os.path.join(d, "x.npz"))}
        self.assertEqual(set(got), {1, 3, 4, 8, 10})
        self.assertAlmostEqual(got[1][1], 42.672)
        self.assertEqual(got[4][1], 25.0)                           # (its array's; the unnamed one is an empty pad)
        self.assertAlmostEqual(got[8][1], 25.8, delta=0.2)
        self.assertEqual(got[10][0], R.LEAVE_OUT)

    def test_bundled(self):
        d = index()
        self.assertEqual(d["w48381034"], (R.DISH, 100.0, 150.0))
        for osm, feet in (("w316692645", 140), ("w316692646", 85), ("w541675130", 85), ("w567072300", 40)):
            self.assertAlmostEqual(d[osm][1], feet * 0.3048, delta=0.006)
        self.assertEqual(d["w384699313"][0], R.LEAVE_OUT)           # (FAST: 500 m, in the ground)
        z = R._load()
        vla = (np.abs(z["lat"] * 1e-7 - 34.08) < 0.3) & (np.abs(z["lon"] * 1e-7 + 107.62) < 0.3)
        self.assertGreaterEqual(int(vla.sum()), 27)
        self.assertEqual(set(z["diam_cm"][vla].tolist()), {2500})


class Drawn(unittest.TestCase):
    def setUp(self):
        self.frame = geodesy.EnuFrame(GBT[0], GBT[1], 0.0)

    def tile(self, layers, **kw):
        return B.tile_buildings(self.frame, -128.0, -128.0, 128.0, 128.0, layers, flat, structures=({}, []), **kw)

    def test_dish_not_a_tower(self):
        z = R._load()
        k = int(np.flatnonzero(z["id"] == 48381034)[0])
        lat, lon = z["lat"][k] * 1e-7, z["lon"][k] * 1e-7
        self.frame = geodesy.EnuFrame(lat, lon, 0.0)
        rows = [("a", footprint(lat, lon, 55.0), "w48381034@9", "OpenStreetMap", 178.0),
                ("b", footprint(lat, lon, 20.0), "", "Microsoft ML Buildings", 9.0),
                ("c", footprint(lat + 0.0009, lon, 6.0), "w5@1", "OpenStreetMap", 5.0)]
        for kw in ({}, {"min_size": (30.0, 40.0)}):                 # (near and far; the skyline)
            items = self.tile([layer(rows)], **kw)
            self.assertEqual([s.cls == R.CLS for s, _a, _b in items].count(True), 1)
            self.assertEqual(len(items), 2)                      # (the house by it stays)
        self.assertEqual(len(self.tile([])), 1)                     # (a tile without any building)
        # (each tile of a pair sharing its middle: one of them)
        halves = [B.tile_buildings(self.frame, x, -128.0, x + 128.0, 128.0, [], flat, structures=({}, []))
                  for x in (-128.0, 0.0)]
        self.assertEqual(sum(map(len, halves)), 1)

    def test_on_a_roof(self):
        t = R.Tile(frozenset(), [R.Dish(0.0, 0.0, *GBT, 5.0, 6.5, "n1")])
        rows = [("a", footprint(*GBT, 30.0), "w1@1", "OpenStreetMap", 12.0)]
        self.assertEqual([s.cls == R.CLS for s, _a, _b in self.tile([layer(rows)], dishes=t)], [False])

    def item(self, d, h, lat=38.0):
        ring = B.power_ring(0.0, 0.0, 2 * R.base_radius(d))[:-1]
        return B.Spec(ring=ring, height=h, floors=1, floor_h=h, cls=R.CLS, seed="s", min_h=0.0, roof="flat",
                      pp=R.shape(d, h, lat) + (0.0, 0.0)), 10.0, 11.0

    def test_mesh(self):
        for d, h, lat in ((100.0, 150.0, 38.0), (25.0, 27.0, 34.0), (13.5, 19.5, -30.0), (4.0, 5.0, 0.0)):
            it = self.item(d, h, lat)
            near, lite, col = B.build([it]), B.build([it], lite=True), B.collision_mesh([it])
            self.assertLess(len(near[2]), 700)
            self.assertLess(len(lite[2]), 300)
            self.assertLess(len(col[2]), 300)
            for mesh in (near, lite, B._sky_mesh([it])[0]):
                P = np.asarray(mesh[0], np.float64)
                self.assertTrue(np.isfinite(P).all())
                self.assertAlmostEqual(P[:, 2].max() - 11.0, h, delta=0.05 * h)
                self.assertAlmostEqual(P[:, 2].min(), 10.0 - R.BASE_DOWN_M, places=3)
                self.assertAlmostEqual(np.ptp(P[:, 0]), d, delta=0.05 * d)
            # (its face looks up and toward the equator: the largest white part's mean normal)
            P, T, C = (np.asarray(near[k], np.float64) for k in (0, 2, 5))
            T = T.astype(int)
            n = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])[C[T[:, 0], 0] == R.PAINT[0]].sum(0)
            self.assertGreater(n[2], 0.0)
            self.assertLess(n[1] * (1.0 if lat >= 0 else -1.0), 0.0)

    def test_clear_of_its_legs(self):
        """A car drives under the dish: only its base and legs are near the ground; no box holds its collision back."""
        it = self.item(100.0, 150.0)
        P = np.asarray(B.collision_mesh([it])[0], np.float64)
        low = P[P[:, 2] < 11.0 + 10.0]
        self.assertLess(np.sqrt(low[:, 0] * low[:, 0] + low[:, 1] * low[:, 1]).max(), 36.0)
        self.assertEqual(B.collider_boxes([it], 0.0, 0.0), [])

    def test_no_roof_lights(self):
        import areaprops
        self.assertEqual(areaprops.warning_rows([self.item(100.0, 150.0)], 0.0, 0.0), [])

    def test_horizon(self):
        """The horizon ring's tile draws the tall ones that are its own, once, and leaves the building out."""
        from unittest import mock
        import bldhz
        import geotiles
        z = R._load()
        k = int(np.flatnonzero(z["id"] == 48381034)[0])
        lat, lon = float(z["lat"][k] * 1e-7), float(z["lon"][k] * 1e-7)
        rows = [("a", footprint(lat, lon, 55.0), "w48381034@9", "OpenStreetMap", 178.0),
                ("c", footprint(lat + 0.003, lon, 20.0), "w5@1", "OpenStreetMap", 70.0)]
        gx, gy = (int(v) for v in geotiles.tile_of(lat, lon, bldhz.Z))
        parts = mapgeom.build("building_parts", np.zeros(0, "<U1"), [])
        src = mock.Mock(load=lambda x, y: (layer(rows), parts))
        found = []
        with mock.patch.object(bldhz, "source", return_value=src):
            for x in (gx, gx + 1):
                got = bldhz.squares(geotiles.GeoBox(x, gy, bldhz.Z), flat)
                found.append(sorted(s.cls == R.CLS for v in got.values() for s, _a, _b in v))
        self.assertEqual(found[0], [False, True])               # (not the 43 m and smaller dishes near it)
        self.assertNotIn(True, found[1])

    def test_part_of_the_cached_tiles_key(self):
        import revisit
        self.assertIn("data/radiodishes.npz", revisit.KEYED_DATA)
        self.assertIn("radiodishes.py", revisit.source_closure(os.path.join(ROOT, "server")))


if __name__ == "__main__":
    unittest.main()
