"""grading.portal_stubs: the few metres of ground between a bridge's end and a tunnel's portal, and a lesser road that
ends on them (the Fort Pitt Bridge's lower deck and tunnel: a service road stood 1.7 m over the lanes there)."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import grading  # noqa: E402
import roads  # noqa: E402

LAT = 40.439
KX, KY = 111320.0 * np.cos(np.radians(LAT)), 111320.0


def ll(*pts):
    return np.array([(-80.0 + x / KX, LAT + y / KY) for x, y in pts])


def spec(cls):
    return roads.Spec(width=14.0 if cls == "motorway" else 3.6, kind="paved", urban=False, cls=cls, oneway=True)


class PortalStubTest(unittest.TestCase):
    def run_it(self, length=5.0, side="service", at=(2.5, 0.0)):
        parts = [(ll((0, 0), (length, 0)), spec("motorway")), (ll((2.5, -30), at), spec(side)),
                 (ll((-200, 40), (-150, 40)), spec("service"))]
        abut = np.array([[True, False], [False, True], [True, False]])
        portals = np.array([[False, True], [False, False], [False, False]])
        stubs, got = grading.portal_stubs(parts, abut, portals)
        self.assertEqual(abut.tolist(), [[True, False], [False, True], [True, False]], "a copy")
        return stubs, got.tolist()

    def test_a_service_road_ending_on_it_is_no_approach(self):
        stubs, abut = self.run_it()
        self.assertEqual(stubs, {0: 1}, "its portal end")
        self.assertEqual(abut, [[True, False], [False, False], [True, False]], "the other road's bridge end stays")

    def test_a_longer_road_is_no_stub(self):
        self.assertEqual(self.run_it(length=30.0), ({}, [[True, False], [False, True], [True, False]]))

    def test_a_road_of_its_rank_or_ending_elsewhere_keeps_its_end(self):
        self.assertEqual(self.run_it(side="motorway")[1][1], [False, True])
        self.assertEqual(self.run_it(at=(2.5, -20.0))[1][1], [False, True])

    def test_nothing_known(self):
        self.assertEqual(grading.portal_stubs([], None, None), ({}, None))


if __name__ == "__main__":
    unittest.main()
