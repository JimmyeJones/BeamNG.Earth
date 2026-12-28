"""#198: trees keep a clear strip past the drawn edge of a fast road without sidewalks (big trunks at the edge of Booker
T Washington Hwy stopped the tester's car dead from 113 mph); a town street keeps its curbside tree pits."""
import os
import sys
import unittest
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import vegetation as veg  # noqa: E402


class Feats:
    """mapgeom.Features' fields _mask_roads reads (test_vegetation's): one part of one ring per feature."""

    def __init__(self, kind, rows, cls):
        self.kind = np.full(len(rows), kind, np.uint8)
        self.attrs = {"class": np.array(cls, object)}
        self.lonlat = np.concatenate([np.asarray(r, np.float64) for r in rows])
        self.coord_off = np.cumsum([0] + [len(r) for r in rows]).astype(np.int64)
        self.ring_off = np.arange(len(rows) + 1, dtype=np.int64)
        self.part_off = np.arange(len(rows) + 1, dtype=np.int64)


LAT = 37.12124
K = 1.0 / np.cos(np.radians(LAT))       # Web Mercator m per ground m
N = 200


def _corridor(cls, spec, clear):
    """The ground metres from an east-west road's line to the far edge of its corridor on a 1 m CHM-like grid (the
    street trees' curb mask when clear is TREE_PIT_M)."""
    x0, y0 = -8860000.0, 4467000.0
    chm = SimpleNamespace(x0=x0, y0=y0, dx=1.0, dy=1.0)
    mid = y0 - N / 2
    lon, lat = veg._to4326(np.array([x0 - 50.0, x0 + N + 50.0]), np.array([mid, mid]))
    road = Feats(2, [[(float(lon[0]), float(lat[0])), (float(lon[1]), float(lat[1]))]], [cls])
    mask = np.zeros((N, N), bool)
    veg._mask_roads(road, mask, chm, clear=clear, specs=lambda f: [spec])
    rows = np.flatnonzero(mask[:, N // 2])
    return (rows.max() - rows.min() + 1) / 2 / K


def _spec(width, sides):
    return SimpleNamespace(width=width, walk=2.0, street=None, sides=sides, kind="paved", oneway=False, kmh=None,
                           urban=False, cls="primary")


class OpenRoadClearZoneTest(unittest.TestCase):
    def test_street_trees_stand_well_off_a_fast_open_road(self):
        # a 14 m wide primary (four lanes and shoulders), no sidewalks: before, a crown over its lanes was pushed to
        # 7 + 0.4 m from the line, a trunk by the white line; now past the drawn edge + OPEN_CLEAR_M
        reach = _corridor("primary", _spec(14.0, []), veg.TREE_PIT_M)
        self.assertGreaterEqual(reach, 7.0 + veg.OPEN_CLEAR_M["primary"] - 0.75)
        self.assertGreaterEqual(veg.OPEN_CLEAR_M["primary"], 3.0)

    def test_canopy_trees_too(self):
        reach = _corridor("trunk", _spec(10.0, []), veg.ROAD_CLEAR_M)
        self.assertGreaterEqual(reach, 5.0 + veg.OPEN_CLEAR_M["trunk"] - 0.75)

    def test_a_town_street_keeps_its_tree_pits(self):
        # the same road with sidewalks: the trees stand in pits by the curb as before (Boston Street, #424)
        reach = _corridor("primary", _spec(14.0, ["both"]), veg.TREE_PIT_M)
        self.assertLess(reach, 7.0 + veg.TREE_PIT_M + 0.75)

    def test_residential_streets_unchanged(self):
        reach = _corridor("residential", _spec(7.0, []), veg.TREE_PIT_M)
        self.assertLess(reach, veg.ROAD_HALF_WIDTH_M["residential"] + veg.TREE_PIT_M + 0.75)

    def test_switch_off_is_as_before(self):
        was = veg.OPEN_CLEAR_ON
        try:
            veg.OPEN_CLEAR_ON = False
            reach = _corridor("primary", _spec(14.0, []), veg.TREE_PIT_M)
        finally:
            veg.OPEN_CLEAR_ON = was
        self.assertLess(reach, 7.0 + veg.TREE_PIT_M + 0.75)


if __name__ == "__main__":
    unittest.main()
