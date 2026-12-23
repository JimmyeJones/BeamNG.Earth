"""aprons.py: the unmapped lots round businesses and along parking aisles (the BeamMP test 2026-12-21)."""
import math
import sys
import threading
import time
import unittest
from unittest import mock
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import aprons  # noqa: E402
import mapcells  # noqa: E402
import mapgeom  # noqa: E402
import revisit  # noqa: E402
from polygon import Path as PPath  # noqa: E402

LAT0, LON0 = 37.1273, -79.6983
KX = 111320.0 * math.cos(math.radians(LAT0))


def ll(xy):
    xy = np.asarray(xy, np.float64)
    return np.column_stack((LON0 + xy[:, 0] / KX, LAT0 + xy[:, 1] / 110574.0))


def box(x, y, w, h):
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]


def feats(layer, items, **cols):
    ids = [f"{layer}{i}" for i in range(len(items))]
    geoms = [(kind, [[ll(pts)]]) for kind, pts in items]
    f = mapgeom.build(layer, mapgeom.text_column(ids), geoms)
    f.attrs = {k: mapgeom.text_column(v) if (not v or isinstance(v[0], str)) else np.asarray(v, object)
               for k, v in cols.items()}
    return f


class _Cell:
    def __init__(self, layers):
        self.layers = layers


class FakeMD:
    def __init__(self, layers, missing=()):
        self.data = layers
        self.missing_layers = set(missing)

    def has(self, key, layer):
        return layer not in self.missing_layers

    def cell(self, key, layers=(), kind="background"):
        home = mapcells.cell_of(LAT0, LON0)
        return _Cell({l: (self.data.get(l) if key == home else None) for l in layers})

    def prefetch(self, key, layers):
        raise OSError("source down")


def cover(cls_of):
    """A WorldCover raster of the cell, 10 m: cls_of(x, y) -> class (local metres)."""
    import maprasters
    lon0, lat0, lon1, lat1 = mapcells.cell_of(LAT0, LON0).bounds()
    d = 10 / 110574.0
    lon, lat = np.arange(lon0, lon1, d) + d / 2, np.arange(lat1, lat0, -d) - d / 2
    x, y = np.meshgrid((lon - LON0) * KX, (lat - LAT0) * 110574.0)
    return maprasters.Raster(cls_of(x, y).astype(np.uint8), "EPSG:4326", lon0, lat1, d, d)


def covers(f, pts):
    return np.any([PPath(r).contains_points(np.asarray(pts, float)) for r in rings_of(f)], axis=0)


def street(y=-40.0):
    return feats("roads", [(mapgeom.LINE, [(-200, y), (200, y)])], **{"class": ["residential"], "subtype": ["road"],
                                                                       "subclass": [""]})


def md_with(buildings, bclass, places=None, roads=None, infra=None, **kw):
    layers = {"buildings": feats("buildings", [(mapgeom.POLYGON, b) for b in buildings],
                                 **{"class": bclass, "subtype": [""] * len(bclass)}),
              "roads": roads if roads is not None else street()}
    if places:
        layers["places"] = feats("places", [(mapgeom.POINT, [p]) for p, _ in places],
                                 basic_category=[c for _, c in places], confidence=[0.9] * len(places),
                                 operating_status=["open"] * len(places))
    if infra is not None:
        layers["infrastructure"] = infra
    return FakeMD(layers, **kw)


def rings_of(f, kind=None):
    out = []
    for i in range(len(f)):
        if kind is not None and (kind in str(f.ids[i])) is False:
            continue
        r = np.asarray(f.parts(i)[0][0], np.float64)
        out.append(np.column_stack(((r[:, 0] - LON0) * KX, (r[:, 1] - LAT0) * 110574.0)))
    return out


class ApronTest(unittest.TestCase):
    def setUp(self):
        aprons._memo.clear()
        aprons._waiting.clear()
        aprons._asked.clear()
        self.key = mapcells.cell_of(LAT0, LON0)

    def test_business_apron_reaches_the_street(self):
        md = md_with([box(-10, -10, 20, 20)], ["commercial"])
        f = aprons.cell_features(md, self.key)
        self.assertEqual(len(f), 1)
        self.assertEqual(str(f.attrs["class"][0]), "parking")
        ring = rings_of(f)[0]
        p = PPath(ring)
        self.assertTrue(p.contains_points(np.array([[0.0, -15.0], [0.0, -37.0], [20.0, 0.0]])).all())   # front to the road
        self.assertFalse(p.contains_points(np.array([[0.0, 60.0]]))[0])          # not past its reach behind

    def test_house_gets_none(self):
        md = md_with([box(-10, -10, 20, 20)], ["house"])
        self.assertEqual(len(aprons.cell_features(md, self.key)), 0)

    def test_restaurant_place_makes_a_business(self):
        md = md_with([box(-10, -10, 20, 20)], [""], places=[((0.0, 0.0), "restaurant")])
        self.assertEqual(len(aprons.cell_features(md, self.key)), 1)

    def test_home_business_place_does_not(self):
        md = md_with([box(-10, -10, 20, 20)], [""], places=[((0.0, 0.0), "real_estate_agent")])
        self.assertEqual(len(aprons.cell_features(md, self.key)), 0)

    def test_mapped_lot_nearby_wins(self):
        lot = feats("infrastructure", [(mapgeom.POLYGON, box(15, -10, 30, 20))], **{"class": ["parking"]})
        md = md_with([box(-10, -10, 20, 20)], ["retail"], infra=lot)
        self.assertEqual(len(aprons.cell_features(md, self.key)), 0)

    def test_house_next_door_keeps_its_yard(self):
        md = md_with([box(-10, -10, 20, 20), box(22, -5, 10, 10)], ["church", "house"])
        ring = rings_of(aprons.cell_features(md, self.key))[0]
        self.assertFalse(PPath(ring).contains_points(np.array([[27.0, 0.0], [40.0, 0.0]])).any())

    def test_aisle_pad_covers_its_stalls(self):
        roads = feats("roads", [(mapgeom.LINE, [(-200, -40), (200, -40)]), (mapgeom.LINE, [(0, 0), (40, 0)])],
                      **{"class": ["residential", "service"], "subtype": ["road", "road"],
                         "subclass": ["", "parking_aisle"]})
        md = md_with([], [], roads=roads)
        md.data["buildings"] = mapgeom.empty("buildings")
        f = aprons.cell_features(md, self.key)
        self.assertEqual(len(f), 1)
        self.assertIn("aisle", str(f.ids[0]))
        stall = aprons.AISLE_HALF_M + aprons.STALL_D_M
        p = PPath(rings_of(f)[0])
        self.assertTrue(p.contains_points(np.array([[20.0, stall - 0.2], [20.0, -stall + 0.2]])).all())
        self.assertFalse(p.contains_points(np.array([[20.0, stall + 1.5]]))[0])

    def test_an_underground_aisle_paves_nothing(self):
        roads = feats("roads", [(mapgeom.LINE, [(0, 0), (40, 0)]), (mapgeom.LINE, [(0, 60), (40, 60)])],
                      **{"class": ["service"] * 2, "subtype": ["road"] * 2, "subclass": ["parking_aisle"] * 2})
        roads.rules["flags"] = mapgeom.RuleTable(np.array([0, 1], np.int32), np.array(["is_tunnel", "is_tunnel"]),
                                                 np.array([0.0, 0.0], np.float32), np.array([1.0, 0.5], np.float32))
        md = md_with([box(300, 300, 20, 20)], ["house"], roads=roads)
        f = aprons.cell_features(md, self.key)
        self.assertEqual(len(f), 1)                                 # (the second one's half on the ground)
        self.assertTrue(covers(f, [(30, 60), (22, 60)]).all())
        self.assertFalse(covers(f, [(20, 0), (30, 0), (10, 60)]).any())

    def test_waits_for_its_layers(self):
        md = md_with([box(-10, -10, 20, 20)], ["commercial"], missing=("places",))
        self.assertIsNone(aprons.cell_features(md, self.key))
        self.assertTrue(aprons.missing(md, self.key))

    def test_never_across_a_street_water_or_rails(self):
        """The review's finds (37.16006,-79.66413; 37.14606,-79.70711): paving over the lake, the street's far side
        and the tracks."""
        roads = feats("roads", [(mapgeom.LINE, [(-200, -20), (200, -20)]), (mapgeom.LINE, [(-200, 30), (200, 30)])],
                      **{"class": ["residential", ""], "subtype": ["road", "rail"], "subclass": ["", ""]})
        md = md_with([box(-10, -10, 20, 20)], ["commercial"], roads=roads)
        md.data["water"] = feats("water", [(mapgeom.POLYGON, box(20, -100, 100, 200))], **{"class": ["lake"]})
        f = aprons.cell_features(md, self.key)
        self.assertTrue(covers(f, [(0, -15), (0, 18), (-20, 0)]).all())
        self.assertFalse(covers(f, [(0, -25), (5, -24), (0, 31), (0, 40), (24, 0), (40, 5)]).any())

    def test_aisle_pad_keeps_off_the_water(self):
        roads = feats("roads", [(mapgeom.LINE, [(0, 0), (40, 0)])],
                      **{"class": ["service"], "subtype": ["road"], "subclass": ["parking_aisle"]})
        md = md_with([box(300, 300, 20, 20)], ["house"], roads=roads)
        md.data["water"] = feats("water", [(mapgeom.POLYGON, box(-50, 6, 200, 50))], **{"class": ["lake"]})
        f = aprons.cell_features(md, self.key)
        self.assertTrue(covers(f, [(20, -8), (20, 2.5)]).all())
        self.assertFalse(covers(f, [(20, 8), (10, 7.5)]).any())

    def test_a_building_on_the_water(self):
        """A boathouse in the lake has no lot; a shop hanging over the shore only one on its land side."""
        for x, n in ((-15, 0), (0, 1)):
            md = md_with([box(x - 10, -10, 20, 20)], ["commercial"])
            md.data["water"] = feats("water", [(mapgeom.POLYGON, box(-200, -200, 202, 400))], **{"class": ["lake"]})
            f = aprons.cell_features(md, self.key)
            self.assertEqual(len(f), n)
            if n:
                self.assertTrue(covers(f, [(20, 0)]).all())
                self.assertFalse(covers(f, [(-11, 0), (-6, 1), (-9, -9)]).any())

    def test_grass_ends_a_lot(self):
        """The church lawn at Burnt Chimney (37.0654,-79.7112): paved, its real lot on the other side."""
        md = md_with([box(-10, -10, 20, 20)], ["church"], roads=street(-200.0))
        md.data["landcover"] = cover(lambda x, y: np.where(x > 0, 50, 30))
        f = aprons.cell_features(md, self.key)
        self.assertTrue(covers(f, [(25, 0), (35, 5)]).all())
        self.assertFalse(covers(f, [(-25, 0), (-35, 5)]).any())

    def test_ends_at_the_cells_edge(self):
        """A cell's aprons are the same whatever is known of its neighbours: they are its own layers' and end with it."""
        lon0, lat0, _, _ = self.key.bounds()
        x0, y0 = (lon0 - LON0) * KX, (lat0 - LAT0) * 110574.0
        md = md_with([box(x0 + 8, y0 + 100, 20, 20)], ["commercial"])
        r = np.vstack(rings_of(aprons.cell_features(md, self.key)))
        self.assertAlmostEqual(r[:, 0].min(), x0, delta=0.01)

    def test_a_place_makes_only_its_own_house_a_business(self):
        md = md_with([box(-10, -10, 20, 20), box(14, -10, 20, 20)], ["", ""], places=[((8.0, 0.0), "restaurant")])
        self.assertEqual([str(i) for i in aprons.cell_features(md, self.key).ids], ["apron-buildings0"])

    def test_one_build_for_many_threads(self):
        md = md_with([box(-10, -10, 20, 20)], ["commercial"])
        made, build = [], aprons._build

        def slow(*a):
            made.append(1)
            time.sleep(0.2)
            return build(*a)
        got = []
        with mock.patch.object(aprons, "_build", slow):
            th = [threading.Thread(target=lambda: got.append(aprons.cell_features(md, self.key))) for _ in range(6)]
            [t.start() for t in th]
            [t.join() for t in th]
        self.assertEqual((len(made), [len(f) for f in got]), (1, [1] * 6))

    def test_a_source_that_is_down_is_done_without_for_a_while(self):
        md = md_with([box(-10, -10, 20, 20)], ["commercial"], missing=("places", "water"))
        end = time.monotonic() + 10
        with mock.patch.object(aprons, "RECHECK_S", 0.0):
            got = (None, None)
            while got[0] is None and time.monotonic() < end:
                got = aprons.cell_aprons(md, self.key)
                time.sleep(0.02)
        self.assertEqual(len(got[0]), 1)                            # (its class says a business: no place needed)
        self.assertGreater(got[1], time.time() + 60)                # ... and good only for a while
        with mock.patch.object(aprons, "time") as t:
            t.time.return_value, t.monotonic.return_value = got[1] + 1, time.monotonic() + 1
            self.assertIsNone(aprons._kept((id(md), self.key)))

    def queue(self, fetch, layers=aprons.LAYERS):
        """A map without these layers whose downloads are fetch(key, layer) -> as prefetch: (md, on disk)."""
        md, got = md_with([box(-10, -10, 20, 20)], ["commercial"]), set()
        md.has = lambda key, layer: layer not in layers or (key, layer) in got

        def prefetch(key, ls):
            ok = fetch(key, ls[0])
            if ok:
                got.add((key, ls[0]))
            return ok
        md.prefetch = prefetch
        return md, got

    def until_made(self, md, keys):
        out, end = {}, time.monotonic() + 30
        while len(out) < len(keys) and time.monotonic() < end:
            for k in keys:
                if k not in out:
                    f = aprons.cell_aprons(md, k)
                    if f[0] is not None:
                        out[k] = f
            time.sleep(0.005)
        return out

    def test_waiting_for_its_turn_is_not_a_failure(self):
        """The second review: nine cells' layers queued behind one another, each healthy and quick, all of them longer
        than GIVE_UP_S: every cell is made with every layer."""
        md, got = self.queue(lambda key, layer: time.sleep(0.02) or True)
        c = self.key
        keys = [mapcells.CellKey(c.z, c.x + i % 3, c.y + i // 3) for i in range(9)]
        with mock.patch.object(aprons, "GIVE_UP_S", 0.15), mock.patch.object(aprons, "RECHECK_S", 0.0):
            aprons.ahead(md, keys)
            out = self.until_made(md, keys)
        self.assertEqual([u for _, u in out.values()], [None] * 9)
        self.assertEqual(len(got), 9 * len(aprons.LAYERS))

    def test_a_download_that_hangs_is_done_without(self):
        go = threading.Event()
        self.addCleanup(go.set)
        md, _ = self.queue(lambda key, layer: go.wait(30), ("places",))
        with mock.patch.object(aprons, "GIVE_UP_S", 0.1), mock.patch.object(aprons, "RECHECK_S", 0.0):
            (f, until), = self.until_made(md, [self.key]).values()
            self.assertEqual(len(f), 1)
            self.assertGreater(until, time.time() + 60)
            go.set()                                    # (it comes after all: made again with it at once)
            end = time.monotonic() + 20
            while until is not None and time.monotonic() < end:
                until = aprons.cell_aprons(md, self.key)[1]
                time.sleep(0.01)
        self.assertIsNone(until)

    def test_the_limiters_refusals_are_not_the_sources(self):
        left = [5]

        def fetch(key, layer):
            left[0] -= 1
            return left[0] < 0
        md, _ = self.queue(fetch, ("places",))
        with mock.patch.object(aprons, "PUT_OFF_WAIT_S", 0.0), mock.patch.object(aprons, "RECHECK_S", 0.0):
            (f, until), = self.until_made(md, [self.key]).values()
        self.assertIsNone(until)
        md, _ = self.queue(lambda key, layer: False, ("places",))       # (for good: not for ever)
        aprons._memo.clear()
        with mock.patch.object(aprons, "PUT_OFF_WAIT_S", 0.0), mock.patch.object(aprons, "RECHECK_S", 0.0), \
                mock.patch.object(aprons, "PUT_OFF_S", 0.05):
            (f, until), = self.until_made(md, [self.key]).values()
        self.assertLess(until, time.time() + aprons.PUT_OFF_RETRY_S + 1)

    def test_a_host_known_to_be_down_is_a_failure(self):
        import netfetch
        md, _ = self.queue(None, ("places",))
        for err, want in ((netfetch.HostUnavailable("x"), "raises"), (netfetch.Deferred("x"), False)):
            md.layer_arrays = mock.Mock(side_effect=err)
            if want == "raises":
                self.assertRaises(netfetch.HostUnavailable, aprons._fetch, md, self.key, "places")
            else:
                self.assertIs(aprons._fetch(md, self.key, "places"), False)

    def test_only_the_cells_own_layers(self):
        md, asked = md_with([box(-10, -10, 20, 20)], ["commercial"]), []
        has = md.has
        md.has = lambda key, layer: asked.append(key) or has(key, layer)
        aprons.cell_features(md, self.key)
        self.assertEqual(set(asked), {self.key})

    def test_kept_on_disk(self):
        import tempfile
        md = md_with([box(-10, -10, 20, 20)], ["commercial"])
        md.versions = lambda: {"overture": "x"}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(revisit, "CACHE_DIR", d), \
                mock.patch.object(revisit, "ON", True):
            f = aprons.cell_features(md, self.key)
            aprons._memo.clear()
            with mock.patch.object(aprons, "_build", side_effect=AssertionError("built again")):
                g = aprons.cell_features(md, self.key)
            import revisitpack
            revisitpack.close_all() if hasattr(revisitpack, "close_all") else None
        self.assertEqual([str(i) for i in g.ids], [str(i) for i in f.ids])
        self.assertTrue(np.array_equal(g.lonlat, f.lonlat))


class SurfaceTest(unittest.TestCase):
    def setUp(self):
        ApronTest.setUp(self)

    def test_lots_and_mapped_lots_leave_aprons_alone(self):
        """The lots' levelling, the squares' mesh and the far photos ask for no apron and mark no fault for one."""
        import surface
        lot = feats("infrastructure", [(mapgeom.POLYGON, box(100, -10, 30, 20))], **{"class": ["parking"]})
        md = md_with([box(-10, -10, 20, 20)], ["retail"], infra=lot, missing=("places", "buildings"))
        md.data["land_use"] = mapgeom.empty("land_use")
        s = surface.Surface(md)
        try:
            with mock.patch.object(aprons, "cell_aprons", side_effect=AssertionError("asked")), revisit.scope() as b:
                s.lots([LAT0], [LON0])
                self.assertEqual(len(s.mapped_lots([LAT0], [LON0], 10.0)), 1)
            self.assertTrue(b.complete)
            with revisit.scope() as b:
                self.assertEqual(s.aprons([LAT0], [LON0]), ([], None, []))
            self.assertFalse(b.complete)                            # (its layers on their way: not kept)
        finally:
            s.close()

    def test_airfield_pads_go_with_their_features(self):
        import gc
        import weakref
        import surface
        f = feats("infrastructure", [(mapgeom.POLYGON, box(0, 0, 50, 50))], **{"class": ["apron"]})
        self.assertEqual(len(surface.airfield_pads([f])), 1)
        self.assertIs(surface.airfield_pads([f])[0], surface.airfield_pads([f])[0])
        w = weakref.ref(f)
        del f
        gc.collect()
        self.assertIsNone(w())


if __name__ == "__main__":
    unittest.main()
