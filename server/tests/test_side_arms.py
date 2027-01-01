"""A bridge ending on the side of a bridge road that climbs through lies in that road's surface, not level across its lanes
(roadmesh.side_arms, #179: a 15-19 cm kerb at Walnut Avenue, Roanoke). No engine or network required."""
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import roadmesh  # noqa: E402
import roads  # noqa: E402
from test_bridge_junction_surface import heights  # noqa: E402

GRADE = 0.065
BOX = (-110.0, -110.0, 110.0, 110.0)


def spec(width, cls="secondary"):
    return roads.Spec(width, "paved", False, cls, False)


def line(a, b, za, zb, n=12):
    return np.c_[np.linspace(a[0], b[0], n), np.linspace(a[1], b[1], n), np.linspace(za, zb, n)]


def tee(split=True, side_grade=0.0):
    """A climbing bridge road along y = 0 (in two parts met at the origin, or one), a lesser bridge from it northward."""
    z = 20.0
    main = [("m1", spec(7.1), line((-80, 0), (0, 0), z - 80 * GRADE, z), 7.0),
            ("m2", spec(7.1), line((0, 0), (90, 0), z, z + 90 * GRADE), 7.0)]
    if not split:
        p = np.vstack([main[0][2], main[1][2][1:]])
        main = [("m", spec(7.1), p, 7.0)]
    return main + [("s", spec(6.0, "unclassified"), line((0, 0), (10, 95), z, z + side_grade * 95), 7.0)]


def top(decks, xy, walks=None):
    chunks = roads._deck_chunks(decks, BOX, walks=walks)
    mesh = roadmesh.deck([c for c in chunks if not c.get("ctx")], np.zeros(3), context=[c for c in chunks if c.get("ctx")])
    return np.array([h.max() for h in heights(mesh, xy, roadmesh.DECK_TOP)])


class SideArmTest(unittest.TestCase):
    def through(self, decks, walks=None):
        """The worst step over 0.25 m along the through road's lanes, its own climb taken off."""
        x = np.arange(-25, 25.01, 0.25)
        worst = 0.0
        for y in (-2.8, -1.8, -0.9, 0.9, 1.8, 2.8):
            z = top(decks, np.c_[x, np.full(len(x), y)], walks) - GRADE * x
            worst = max(worst, float(np.abs(np.diff(z)).max()))
        return worst

    def test_the_through_roads_lanes_have_no_kerb(self):
        for split in (True, False):
            with self.subTest(split=split):
                self.assertLess(self.through(tee(split)), 0.02)

    def test_a_wider_side_road_bends_too(self):
        """West Adams Street, Chicago: an 8.3 m ramp leaving a 7.1 m deck; a wider road going on across is left alone."""
        main = tee()
        for width in (14.0, 8.3):
            wide = main[:2] + [("s", spec(width, "motorway"), main[2][2], 7.0)]
            self.assertLess(self.through(wide), 0.02)
        pts = [(f, s, p, d) for f, s, p, d in wide]
        self.assertEqual(set(roadmesh.side_arms(pts)), {2})
        on = wide + [("t", spec(8.3, "motorway"), line((0, 0), (-10, -95), 20.0, 20.0), 7.0)]
        self.assertFalse({2, 3} & set(roadmesh.side_arms(on)))

    def test_the_bug_a_kerb_across_the_lanes(self):
        with mock.patch.object(roadmesh, "SIDE_ARMS_ON", False):
            self.assertGreater(self.through(tee()), 0.12)

    # Old Woods Avenue as the game draws it: a sidewalk each side, which left it out (the car hit it again, 2026-12-27)
    WALKS = ({"s": (2.5, (1, -1))}, {"s": (2.5, (1, -1)), "m1": (2.5, (1, -1)), "m2": (2.5, (1, -1))},
             {"s": (2.0, (1,)), "m1": (2.5, (-1,)), "m2": (2.5, (-1,))})

    def test_a_side_road_with_sidewalks(self):
        for walks in self.WALKS:
            with self.subTest(walks=walks):
                self.assertLess(self.through(tee(), walks), 0.02)
                with mock.patch.object(roadmesh, "SIDE_ARMS_ON", False):
                    self.assertGreater(self.through(tee(), walks), 0.12)

    def test_its_sidewalk_stops_at_the_through_road(self):
        for walks, reach in zip(self.WALKS, (3.55, 6.05, 6.05)):
            strips = [c for c in roads._deck_chunks(tee(), BOX, walks=walks)
                      if c["m"] == roads.DECK_WALK["m"] and c["fid"] == "s" and not c.get("deck")]
            self.assertEqual(len(strips), len(walks["s"][1]))
            for c in strips:
                y = np.asarray(c["n"])[:, 1]
                self.assertGreaterEqual(y.min(), reach - 0.01)
                self.assertLess(y.min(), reach + 0.5)
                self.assertGreater(y.max(), 90.0)

    def test_the_side_road_joins_without_a_step(self):
        for off in (-1.5, 0.0, 1.5):
            y = np.arange(0.0, 60.0, 0.25)
            z = top(tee(side_grade=0.03), np.c_[y * 10 / 95 + off, y])
            self.assertLess(float(np.abs(np.diff(z)).max()), 0.06)
            # (and has its own height again past the ease)
            far = y > 25
            self.assertLess(float(np.abs(z[far] - (20.0 + 0.03 * np.hypot(y[far], y[far] * 10 / 95))).max()), 0.05)

    def test_every_tile_makes_the_same_surface(self):
        a = roads._deck_chunks(tee(), BOX)
        b = roads._deck_chunks(tee(), (-20.0, 10.0, 110.0, 110.0))
        xy = np.c_[np.linspace(1.5, 6, 30), np.linspace(12, 50, 30)]
        fa, fb = (roadmesh._junction_surfaces([c for c in q if not c.get("ctx")], [c for c in q if c.get("ctx")])["s"]
                  for q in (a, b))
        self.assertTrue(np.array_equal(fa.at(xy), fb.at(xy)))

    def test_who_is_a_side_arm(self):
        self.assertEqual(sorted(roadmesh.side_arms(tee())), [2])
        self.assertEqual(sorted(roadmesh.side_arms(tee(False))), [1])
        gore = tee()[:2] + [("s", spec(6.0), line((0, 0), (90, 20), 20, 24), 7.0)]
        self.assertEqual(roadmesh.side_arms(gore), {})
        over = tee()[:2] + [("s", spec(6.0), line((0, 0), (10, 95), 27, 27), 7.0)]     # (7 m over it: no joint)
        self.assertEqual(roadmesh.side_arms(over), {})
        wide = tee()[:2] + [("s", spec(14.0), line((0, 0), (10, 95), 20, 20), 7.0)]
        self.assertEqual(sorted(roadmesh.side_arms(wide)), [2])     # (it ends there: its width is no reason)
        self.assertEqual(roadmesh.side_arms(tee()[1:]), {})         # (two arms only: a bend)


if __name__ == "__main__":
    unittest.main()
