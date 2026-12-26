"""lotfill.py: no filler roads across parking lots (the hospital's lot in Rocky Mount, the play test 2026-12-23)."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import geodesy  # noqa: E402
import lotfill  # noqa: E402
import mapgeom  # noqa: E402

LAT0, LON0 = 36.9933, -79.8900
FRAME = geodesy.EnuFrame(LAT0, LON0)


def roads(items):
    """A roads layer of [(id, [(x, y)...], class, subclass, dataset)]."""
    def ll(xy):
        xy = np.asarray(xy, np.float64)
        la, lo, _ = FRAME.enu_to_geodetic(xy[:, 0], xy[:, 1], 0.0)
        return np.column_stack((lo, la))
    f = mapgeom.build("roads", mapgeom.text_column([i[0] for i in items]), [(mapgeom.LINE, [[ll(i[1])]]) for i in items])
    f.attrs = {"class": mapgeom.text_column([i[2] for i in items]), "subclass": mapgeom.text_column([i[3] for i in items]),
               "src_dataset": mapgeom.text_column([i[4] for i in items])}
    return f


OSM = "OpenStreetMap"
AISLES = [("a", [(0, -40), (0, 40)], "service", "parking_aisle", OSM),
          ("b", [(18, -40), (18, 40)], "service", "parking_aisle", OSM)]


class LotFillTest(unittest.TestCase):
    def test_a_guessed_road_between_two_aisles_goes(self):
        f = roads(AISLES + [("t", [(0, 5), (9, 8), (18, 5)], "unknown", "", "TomTom")])
        g = lotfill.apply(f)
        self.assertEqual([str(i) for i in g.ids], ["a", "b"])
        self.assertEqual(g.attrs["class"].tolist(), ["service", "service"])

    def test_the_other_roads_stay(self):
        f = roads(AISLES + [("away", [(18, 5), (90, 5)], "unknown", "", "TomTom"),        # (leads out of the lot)
                            ("osm", [(0, 5), (18, 5)], "unknown", "", OSM),
                            ("known", [(0, 9), (18, 9)], "residential", "", "TomTom")])
        self.assertIs(lotfill.apply(f), f)
        g = roads([("t", [(0, 5), (18, 5)], "unknown", "", "TomTom")])                    # (no aisles mapped there)
        self.assertIs(lotfill.apply(g), g)


if __name__ == "__main__":
    unittest.main()
