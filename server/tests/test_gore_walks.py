"""A one-way link's gore side gets no made-up sidewalk (roads.gore_sides; VA 40 at Old Franklin Turnpike, the playtest
of 2026-12-27: the invented sidewalk ran into the gore's point and ended square beside the main road's lanes)."""
import math
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import roads  # noqa: E402
from test_roads import FRAME, features, flat, rules  # noqa: E402

URBAN = lambda la, lo: np.ones(np.shape(la), bool)  # noqa: E731


def slip():
    """A main road east-west, a side road north from it at x 200 and a one-way slip link from the main road at x 150
    curving left onto the side road at y 150, 5 m wide (a slip lane's one lane and shoulders): its right side (-1)
    faces the corner between the two, its gore."""
    arc = [(150 + 50 * math.sin(a), 150 - 50 * math.cos(a)) for a in np.linspace(0, math.pi / 2, 16)]
    f = features([[(-60, 100), (320, 100)], [(200, 100), (200, 300)], arc],
                 ["primary", "tertiary", "primary"], widths=[(2, 5.0)], subclasses=[(2, "link")])
    f.rules["oneway"] = rules([(2, 1.0)], "float")
    return f


def built(f):
    walks = []
    roads.build_tile(FRAME, 0, 0, [f], flat, URBAN, walks=walks)
    return [w for w in walks if "pts" in w]


def link_sides(f):
    """The sides of the link that have a sidewalk beside them (by place: the runs are joined across roads, the outer
    one to the side road's): -1 in the gore (outside the arc, short of both roads' curbs), +1 inside the arc."""
    got = set()
    for w in built(f):
        p = w["pts"][:, :2]
        r = np.hypot(p[:, 0] - 150, p[:, 1] - 150)
        if np.any((r > 52) & (p[:, 0] < 192) & (p[:, 1] > 108) & (p[:, 0] > 150)):
            got.add(-1)
        if np.any((r < 48) & (r > 40) & (p[:, 0] > 150) & (p[:, 1] < 150)):
            got.add(1)
    return sorted(got)


def others(f):
    """The main road's sidewalk runs: (fid, side, x range, y range) rounded (the side road's west one is joined
    to the link's outer one)."""
    return sorted((w["fid"], w["side"], round(float(w["pts"][:, 0].min())), round(float(w["pts"][:, 0].max())),
                   round(float(w["pts"][:, 1].min())), round(float(w["pts"][:, 1].max())))
                  for w in built(f) if w.get("fid") not in ("id002", "id001"))


class GoreWalksTest(unittest.TestCase):
    def test_the_gore_side_has_no_invented_sidewalk(self):
        with mock.patch.object(roads, "GORE_WALKS_ON", False):
            self.assertEqual(link_sides(slip()), [-1, 1], "before: a sidewalk both sides of the link")
        self.assertEqual(link_sides(slip()), [1], "the gore side (-1, toward the corner) has none; the outer side keeps its")

    def test_the_other_roads_sidewalks_are_unchanged(self):
        with mock.patch.object(roads, "GORE_WALKS_ON", False):
            before = others(slip())
        self.assertEqual(others(slip()), before, "the main road's sidewalks as before")

    def test_gore_sides_pure(self):
        f = slip()
        rs = []
        roads.build_tile(FRAME, 0, 0, [f], flat, URBAN, roads_out=rs)
        self.assertEqual(roads.gore_sides(rs), {("id002", -1)})
        with mock.patch.object(roads, "GORE_WALKS_ON", False):
            self.assertEqual(roads.gore_sides(rs), set())

    def test_a_tagged_sidewalk_stays(self):
        spec = mock.Mock(street=None, sides=(1, -1))
        self.assertFalse(roads.invented_walks(spec), "the map's sidewalk tag: kept on the gore side too")
        self.assertTrue(roads.invented_walks(mock.Mock(street=None, sides=None)))


if __name__ == "__main__":
    unittest.main()
