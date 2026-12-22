"""aprons.py: the unmapped lots round businesses and along parking aisles (the BeamMP test 2026-12-21)."""
import math
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import aprons  # noqa: E402
import mapcells  # noqa: E402
import mapgeom  # noqa: E402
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

    def test_waits_for_its_layers(self):
        md = md_with([box(-10, -10, 20, 20)], ["commercial"], missing=("places",))
        self.assertIsNone(aprons.cell_features(md, self.key))
        self.assertTrue(aprons.missing(md, self.key))


if __name__ == "__main__":
    unittest.main()
