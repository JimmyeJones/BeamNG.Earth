"""#204: a seasonal (intermittent) or underground stream is not open water in the snow's water mask. It took the
snow off a dry ditch and darkened the ground in a line (37.430772,-79.617931, stream w39527016); the water code draws
no water there (riverlines.py, seacarve.py)."""
import json
import os
import sys
import unittest
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import geodesy  # noqa: E402
import mapgeom  # noqa: E402
import snowcover  # noqa: E402

LAT, LON = 37.430772, -79.617931


class Feats:
    """Three stream lines running north-south through the square, at x = -200, 0 and +200 m."""

    def __init__(self, frame, inter, tags):
        self.frame = frame
        self.kind = np.array([2, 2, 2], np.int8)       # (lines)
        self.attrs = {"subtype": np.array(["stream"] * 3, object), "class": np.array(["stream"] * 3, object),
                      "is_intermittent": np.array(inter, bool), "tags": np.array(tags, object)}
        self.lines = []
        for x in (-200.0, 0.0, 200.0):
            lat, lon, _ = frame.enu_to_geodetic(np.array([x, x]), np.array([-600.0, 600.0]), 0.0)
            self.lines.append(np.column_stack([np.asarray(lon, np.float64), np.asarray(lat, np.float64)]))

    def __len__(self):
        return len(self.kind)

    def parts(self, i):
        return [[self.lines[i]]]       # (parts of rings, as Features.parts)


class MD:
    def __init__(self, feats):
        self.feats, self.served = feats, False

    def cell(self, key, layers=(), kind=None):
        f = None if self.served else self.feats     # (one cell carries them: no line drawn twice)
        self.served = True
        return SimpleNamespace(layers={"water": f})


def column_hits(mask, px, size, x):
    col = int(round((x + size / 2) * px / size))
    return int((mask[:, max(col - 2, 0):col + 3] == snowcover.WATER_MOVING).sum())


class SeasonalStreamTest(unittest.TestCase):
    def test_only_the_flowing_stream_is_water(self):
        frame = geodesy.EnuFrame(LAT, LON)
        culvert = json.dumps({"tunnel": "culvert", "waterway": "stream"})
        feats = Feats(frame, [False, True, False], ["", "", culvert])
        size, px = 1000.0, 512
        orig = mapgeom.enu_xy
        try:
            mapgeom.enu_xy = lambda f, fr, ring: tuple(fr.geodetic_to_enu(ring[:, 1], ring[:, 0], 0.0)[:2])
            mask = snowcover.water_classes(frame, -size / 2, -size / 2, size, px, MD(feats))
        finally:
            mapgeom.enu_xy = orig
        self.assertIsNotNone(mask)
        self.assertGreater(column_hits(mask, px, size, -200.0), 100, "a flowing stream stays open water")
        self.assertEqual(column_hits(mask, px, size, 0.0), 0, "an intermittent stream: snow lies on it")
        self.assertEqual(column_hits(mask, px, size, 200.0), 0, "a stream in a culvert: snow lies on it")

    def test_seasonal_rule(self):
        f = SimpleNamespace(attrs={"is_intermittent": np.array([False, True]),
                                   "tags": np.array(["", json.dumps({"location": "underground"})], object)})
        self.assertFalse(snowcover._seasonal(f, 0))
        self.assertTrue(snowcover._seasonal(f, 1))
        self.assertFalse(snowcover._seasonal(SimpleNamespace(attrs={}), 0), "no tags: a stream as before")


if __name__ == "__main__":
    unittest.main()
