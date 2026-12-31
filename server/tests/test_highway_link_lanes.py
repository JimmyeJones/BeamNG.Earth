"""A freeway's own part mapped as a link of three or more lanes has its class's lanes, not a one-lane ramp's 4.8 m each
(roads.HIGHWAY_LINK_LANES_ON, bug 393: the Kennedy Expressway at the Jane Byrne Interchange in Chicago)."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import roads  # noqa: E402
from test_roads import features, rules  # noqa: E402


def specs(cls, lanes, deck=False):
    f = features([[(-200, 0), (200, 0)]], [cls], flags=[(0, "is_bridge", 0.0, 1.0)] if deck else [],
                 subclasses=[(0, "link", 0.0, 1.0)], ids=["a"])
    f.attrs["osm_lanes"] = [float(lanes)]
    f.rules["oneway"] = rules([(0, 1.0)], "float")
    return (roads.bridge_specs if deck else roads.road_specs)(f)[0]


class HighwayLinkLanesTest(unittest.TestCase):
    def test_three_lanes_and_more(self):
        for deck in (False, True):
            for lanes, wide in ((3, 15.5), (4, 19.5)):
                sp = specs("motorway", lanes, deck)
                self.assertTrue(sp.link and sp.oneway)
                self.assertAlmostEqual(sp.width, wide)
                drive, n = roads.lane_layout(sp)
                self.assertEqual(n, lanes)
                self.assertAlmostEqual(drive / n, roads.LANE_W["motorway"])
            self.assertAlmostEqual(specs("trunk", 3, deck).width, 17.9, msg="Porte Maillot's: as before")

    def test_ramps_as_before(self):
        for lanes, wide in ((1, 8.3), (2, 13.1)):
            self.assertAlmostEqual(specs("motorway", lanes).width, wide)
            self.assertAlmostEqual(specs("motorway", lanes, True).width, wide)

    def test_one_width_wherever_it_is_asked(self):
        self.assertAlmostEqual(roads.carriageway("motorway", "paved", False, None, True, 3, link=True), 15.5)
        self.assertAlmostEqual(roads.carriageway("motorway", "paved", False, None, True, 1, link=True), 8.3)
        self.assertEqual(roads.highway_link_width(22.0, "motorway", 3), 22.0, "a mapped width stands")
        with mock.patch.object(roads, "HIGHWAY_LINK_LANES_ON", False):
            self.assertAlmostEqual(roads.carriageway("motorway", "paved", False, None, True, 3, link=True), 17.9)


if __name__ == "__main__":
    unittest.main()
