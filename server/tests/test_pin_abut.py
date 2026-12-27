"""A side road's end is held at the height its street's own plan has there, also where the street leads onto a bridge a
few metres on (BNE_PIN_ABUT, #178): the held height used to be read down into the cut under that bridge."""
import os
import sys
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import grading  # noqa: E402
from test_roads import features, FRAME  # noqa: E402
from test_grading import FakeMD  # noqa: E402

TOP, CUT, JOIN = 11.0, 5.0, 65.0


def cut_elev(la, lo):
    """Flat ground with a cut 5 m deep across the street's way, its banks 20 m wide."""
    x, _n, _u = FRAME.geodetic_to_enu(np.asarray(la, np.float64), np.asarray(lo, np.float64), 0.0)
    return np.interp(np.abs(x), [12.0, 32.0], [CUT, TOP])


def street():
    """A primary road along y = 0 over a motorway in the cut (its bridge |x| < 15), in two parts met at x = JOIN, where a
    lesser street comes in from the north."""
    return features([[(-400, 0), (JOIN, 0)], [(JOIN, 0), (400, 0)], [(JOIN, 0), (JOIN, 250)], [(0, -400), (0, 400)]],
                    ["primary", "primary", "residential", "motorway"],
                    flags=[(0, "is_bridge", 385.0 / (400 + JOIN), 415.0 / (400 + JOIN))],
                    ids=["west", "east", "side", "fwy"])


class PinAbutTest(unittest.TestCase):
    def heights(self, on):
        """(the height the side street's end is held at, the street's own planned height there, before any ramp)"""
        got = {"pin": [], "own": []}
        real, pins = grading.plan_roads, grading._Planner._pins

        def plan_roads(frame, parts, elev, abut=None, *a, **k):
            out = real(frame, parts, elev, abut, *a, **k)
            if k.get("cuts", True):         # (a cell's plans, not a pin's)
                at = [p.xy[0] for p, (_ll, sp) in zip(out, parts) if p is not None and sp.cls == "residential"]
                for p, (_ll, sp) in zip(out, parts):
                    if p is not None and at and sp.cls == "primary":
                        got["own"] += [float(p.z[i]) for i in (0, -1) if np.hypot(*(p.xy[i] - at[0])) < 0.5]
            return out

        def _pins(self, parts, ids, ext, cell=None):
            out = pins(self, parts, ids, ext, cell)
            for i, fid in enumerate(ids):
                if str(fid).startswith("side") and out is not None:
                    got["pin"] += [z for z in out[i] if z is not None]
            return out
        with mock.patch.object(grading, "PIN_ABUT_ON", on), mock.patch.object(grading, "plan_roads", plan_roads), \
                mock.patch.object(grading._Planner, "_pins", _pins):
            g = grading.Grader(FRAME, FakeMD(street()), cut_elev)
            la, lo, _ = FRAME.enu_to_geodetic(np.array([JOIN]), np.array([0.0]), 0.0)
            g.apply(la, lo, cut_elev(la, lo), 0.0)
        self.assertTrue(got["pin"] and got["own"])
        return got["pin"], got["own"]

    def test_the_side_road_meets_the_streets_own_height(self):
        pin, own = self.heights(True)
        for z in pin:
            self.assertAlmostEqual(z, max(own), delta=0.05)

    def test_the_bug_the_pin_lay_lower(self):
        pin, own = self.heights(False)
        self.assertLess(min(pin), max(own) - 0.3)


if __name__ == "__main__":
    unittest.main()
