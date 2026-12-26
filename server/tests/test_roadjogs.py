"""roadjogs.py: a main road's sideways jog at a driveway made straight (VA 40, the play test of 2026-12-23)."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import geodesy  # noqa: E402
import mapgeom  # noqa: E402
import roadjogs  # noqa: E402

LAT0, LON0 = 37.0113, -79.8596
FRAME = geodesy.EnuFrame(LAT0, LON0)
BOUNDS = (LON0 - 0.011, LAT0 - 0.0088, LON0 + 0.011, LAT0 + 0.0088)


def layer(off=2.0, side="service", bend=0.0, long=100.0, flags=None):
    """An east-west primary with a side road's end off m beside its line at x = 0; bend: degrees it turns there."""
    c, s = np.cos(np.radians(bend)), np.sin(np.radians(bend))
    west = [[-200.0, 0.0], [-100.0, 0.0], [-50.0, 0.0], [-20.0, 0.0]]
    east = [[c * d, s * d] for d in (20.0, 50.0, 100.0, 200.0)]
    lines = [np.array(west + [[0.0, -off]] + east), np.array([[0.0, -off], [0.0, -long]])]
    items = []
    for p in lines:
        la, lo, _ = FRAME.enu_to_geodetic(p[:, 0], p[:, 1], 0.0)
        items.append((mapgeom.LINE, [[np.c_[lo, la]]]))
    f = mapgeom.build("roads", mapgeom.text_column(["main", "side"]), items)
    f.attrs = {"class": mapgeom.text_column(["primary", side]), "subtype": mapgeom.text_column(["road"] * 2)}
    f.rules = {"connectors": mapgeom.RuleTable(np.array([0, 1]), np.array(["n", "n"], object),
                                               np.array([0.5, 0.0]), np.array([0.5, 0.0]))}
    if flags:
        f.rules["flags"] = mapgeom.RuleTable(np.array([0]), np.array([flags], object), np.array([0.0]),
                                             np.array([1.0]))
    return f.localize(FRAME)


def jog(f):
    """(the main road's y at the junction, the side road's end's y) once applied."""
    f = roadjogs.apply(f, FRAME, BOUNDS)
    a = int(f.coord_off[1])
    return round(float(f.en[4, 1]), 2), round(float(f.en[a, 1]), 2)


class RoadJogsTest(unittest.TestCase):
    def test_a_jog_goes_and_the_driveway_comes_along(self):
        f = layer()
        y = jog(f)
        self.assertEqual(y[0], y[1])
        self.assertLess(abs(y[0]), 0.25)
        self.assertTrue(np.array_equal(f.lonlat[4], f.lonlat[int(f.coord_off[1])]))

    def test_what_stays(self):
        for name, kw in (("small", dict(off=0.8)), ("big", dict(off=6.0)), ("a real bend", dict(bend=25.0)),
                         ("a real street", dict(side="residential")), ("another cell's too", dict(long=1200.0)),
                         ("a bridge", dict(flags="is_bridge"))):
            with self.subTest(name):
                self.assertEqual(jog(layer(**kw)), (-kw.get("off", 2.0),) * 2)


if __name__ == "__main__":
    unittest.main()
