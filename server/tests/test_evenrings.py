"""evenrings.py: a roundabout mapped in pieces is one ring (Westlake VA, the play test of 2026-12-23)."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import evenrings  # noqa: E402
import mapgeom  # noqa: E402
import roads  # noqa: E402
import vegetation  # noqa: E402

LAT0, LON0 = 37.1277, -79.7509
KX, KY = 111320.0 * np.cos(np.radians(LAT0)), 110574.0
R = 17.0


def layer(entry_lanes=1, lanes=(1, 2, 1, 2), r=R, turn=1.0, at=(LON0, LAT0), oneway=False):
    """A ring of four pieces with their own lanes (one-way where one lane; oneway: all), a two-way road of 2 x entry_lanes lanes meeting it."""
    items, lane, junction, one = [], [], [], []
    for k, n in enumerate(lanes):
        t = np.linspace(k, k + 1, 12) * np.pi / 2 * turn
        items.append(np.c_[r * np.cos(t), r * np.sin(t)])
        lane.append(float(n))
        junction.append("roundabout")
        one.append("yes" if n == 1 or oneway else "")
    items.append(np.array([[r, 0.0], [r + 100.0, 0.0]]))
    lane.append(2.0 * entry_lanes)
    junction.append("")
    one.append("")
    lines = [(mapgeom.LINE, [[np.c_[at[0] + p[:, 0] / KX, at[1] + p[:, 1] / KY]]]) for p in items]
    f = mapgeom.build("roads", mapgeom.text_column(["r%d" % i for i in range(len(items))]), lines)
    n = len(items)
    f.attrs = {"class": mapgeom.text_column(["primary"] * n), "subtype": mapgeom.text_column(["road"] * n),
               "osm_junction": mapgeom.text_column(junction), "osm_oneway": mapgeom.text_column(one),
               "osm_lanes": np.array(lane), "lane_count": np.array(lane)}
    way = np.flatnonzero(np.array(one) == "yes")
    f.rules["oneway"] = mapgeom.RuleTable(way, np.ones(len(way)), np.zeros(len(way)), np.ones(len(way)))
    return f


class EvenRingsTest(unittest.TestCase):
    def test_one_lane_and_one_width_where_only_single_lanes_enter(self):
        sp = roads.road_specs(layer())
        self.assertEqual({s.lanes for s in sp[:4]}, {1})
        self.assertEqual(len({s.width for s in sp[:4]}), 1)
        self.assertAlmostEqual(sp[0].width, roads.ring_width(1, R), places=2)
        self.assertEqual(sp[4].lanes, 2)

    def test_what_keeps_its_counts(self):
        for name, kw in (("two lanes enter", dict(entry_lanes=2)), ("a one-way piece of two", dict(oneway=True))):
            with self.subTest(name):
                self.assertEqual([s.lanes for s in roads.road_specs(layer(**kw))[:4]], [1, 2, 1, 2])

    def test_half_a_circle_is_no_ring(self):
        self.assertEqual(evenrings.rings(layer(turn=0.5)), [])

    def test_no_trees_inside_a_small_american_ring(self):
        R3857 = 6378137.0
        x = np.radians(LON0) * R3857
        y = np.log(np.tan(np.pi / 4 + np.radians(LAT0) / 2)) * R3857
        chm = SimpleNamespace(x0=x - 100.0, y0=y + 100.0, dx=1.0, dy=1.0)

        def middle(f, **kw):
            mask = np.zeros((200, 200), bool)
            vegetation._mask_roads(f, mask, chm, **kw)
            return bool(mask[100, 100]), bool(mask[100, 60])
        country = SimpleNamespace(at=lambda la, lo: "US" if lo < 0 else "CZ")
        with mock.patch("countrybounds.bundled", lambda: country):
            self.assertEqual(middle(layer()), (True, False))
            push = np.zeros((3, 200, 200), np.float32)      # (the mask a moved street tree may not land on)
            push[2] = np.inf
            self.assertEqual(middle(layer(), push=push, clear=vegetation.TREE_PIT_M), (True, False))
            self.assertEqual(middle(layer(r=40.0))[0], False)               # (a big one keeps its trees)
            self.assertEqual(evenrings.discs(layer(at=(16.169, 50.4173))), [])      # (Nachod's)


if __name__ == "__main__":
    unittest.main()
