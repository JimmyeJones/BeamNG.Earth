"""#114: no canopy tree in a mapped parking lot's stall rows (Kroger Westlake, Dec 28: small bare trees in the middle of
the rows and aisles); the lot's planted edge keeps its trees."""
import os
import sys
import unittest
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import vegetation as veg  # noqa: E402

LAT = 37.1189
CHM = SimpleNamespace(x0=-8873900.0, y0=4460500.0, dx=1.0, dy=1.0)


def _lot():
    lots = np.zeros((100, 100), bool)
    lots[20:80, 20:80] = True               # a 60 x 60 px lot (about 48 ground m a side here)
    return lots


def _items(px):
    """Canopy trees at the pixel centres px [(row, col), ...]."""
    r = np.array([p[0] for p in px], float)
    c = np.array([p[1] for p in px], float)
    lon, lat = veg._to4326(CHM.x0 + (c + 0.5) * CHM.dx, CHM.y0 - (r + 0.5) * CHM.dy)
    n = len(px)
    f = lambda v: np.full(n, v, np.float32)     # noqa: E731
    return veg.Items(lon, lat, f(6.0), f(1.7), np.full(n, veg.KIND_TREE, np.uint8),
                     np.full(n, veg.G_DECIDUOUS, np.uint8), f(0.5), f(0.0), f(1.0))


class LotInteriorTest(unittest.TestCase):
    def test_interior_is_the_lot_less_its_edge(self):
        inner = veg.lot_interior(_lot(), CHM, LAT)
        gm = np.cos(np.radians(LAT))            # ground m per Web Mercator px
        r = int(np.ceil(veg.LOT_EDGE_M / gm))
        self.assertTrue(inner[20 + r, 50] and not inner[20 + r - 1, 50])
        self.assertTrue(inner[50, 79 - r] and not inner[50, 79 - r + 1])
        self.assertFalse(inner[10, 10], "outside the lot")
        self.assertGreaterEqual(veg.LOT_EDGE_M, 2.0)

    def test_stall_row_trees_go_and_edge_trees_stay(self):
        it = _items([(50, 50), (35, 60), (21, 50), (78, 30), (10, 10)])
        keep = veg._keep_off_mask(it, veg.lot_interior(_lot(), CHM, LAT), CHM)
        self.assertEqual(list(keep), [False, False, True, True, True])

    def test_a_small_lot_keeps_all(self):
        lots = np.zeros((100, 100), bool)
        lots[40:45, 40:45] = True               # 4 m across: all of it edge
        self.assertFalse(veg.lot_interior(lots, CHM, LAT).any())


if __name__ == "__main__":
    unittest.main()
