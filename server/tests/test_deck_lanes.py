"""The outer lanes of highway decks: nothing taken from them, and nothing standing in them, where decks and roads run side
by side (the 2026-12-22 survey: Norfolk, Richmond, Boston, Prague, Houston)."""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import grading  # noqa: E402
import roadmesh  # noqa: E402
import roads  # noqa: E402

BOX = (-200.0, -200.0, 200.0, 200.0)


def deck(fid, w, n, **kw):
    c = {"m": "x", "w": w, "tl": 10.0, "p": 20, "deck": True, "fixed": True, "fid": fid, "dd": 1.45, "n": n, **kw}
    return roadmesh.ribbons([c])[0], c


class GoreTaperTest(unittest.TestCase):
    """A ramp's deck over a road that comes up beside it lost 2 m of its outer lane from one row to the next where a car
    no longer fits under it: a 3.75 m drop off the corner (Norfolk, 36.846502, -76.282994)."""

    def right(self, x0=0.0, x1=100.0, near=()):
        x = np.arange(x0, x1 + 1e-9, 2.0)
        rb = [deck("a", 13.1, np.c_[x, np.zeros(len(x)), np.full(len(x), 20.0)].tolist())]
        g = np.arange(-20.0, 121.0, 4.0)
        road = {"m": "x", "w": 13.1, "tl": 11.0, "p": 10,
                "n": np.c_[g, np.full(len(g), -11.6), 15.0 + 0.04 * g].tolist()}        # (3.05 m under at x = 48.75)
        r = roadmesh._gore_clamp(rb, [], [road], near)[0][0]
        return x, np.asarray(r[1])[:, 1]

    def test_the_edge_comes_in_along_a_taper(self):
        x, y = self.right()
        self.assertAlmostEqual(float(y[0]), -6.55)
        self.assertAlmostEqual(float(y[x > 52][0]), -4.54, delta=0.05)
        self.assertLess(float(np.abs(np.diff(y)).max()), 0.25)
        self.assertGreater(float(y[x == 40][0]), -6.4)          # (it starts before the road is too near)
        with mock.patch.object(roadmesh, "GORE_TAPER_ON", False):
            self.assertGreater(float(np.abs(np.diff(self.right()[1])).max()), 1.5)

    def test_the_same_from_both_sides_of_a_tile_seam(self):
        x = np.arange(0.0, 101.0, 2.0)
        near = [deck("a", 13.1, np.c_[x, np.zeros(len(x)), np.full(len(x), 20.0)].tolist())]
        whole, a, b = self.right()[1], self.right(0.0, 44.0, near)[1], self.right(44.0, 100.0, near)[1]
        np.testing.assert_allclose(np.r_[a, b[1:]], whole, atol=1e-6)
        self.assertAlmostEqual(float(a[-1]), float(b[0]))


class GoreLevelTest(unittest.TestCase):
    """A deck coming down to a street beside it got its whole width back where it was still 0.3 m over the street's lanes:
    a corner of 2.5 m in the street (Richmond, 37.537665, -77.428707)."""

    def highest_corner(self):
        x = np.arange(0.0, 101.0, 2.0)
        z = 21.0 - 0.02 * x                                                       # (level with the street at x = 50)
        d = deck("a", 11.7, np.c_[x, np.zeros(len(x)), z].tolist())
        road = {"m": "x", "w": 5.1, "tl": 11.0, "p": 10, "n": [[-20.0, -6.5, 20.0], [120.0, -6.5, 20.0]]}
        y = np.asarray(roadmesh._gore_clamp([d], [], [road], [d])[0][0][1])[:, 1]
        inside = (y < -4.1) & (z > 20.0)            # (the deck's edge in the street's lanes, over them)
        self.assertGreater(float(y[0]), -4.0)       # (kept off them at 1 m)
        return float((z - 20.0)[inside].max())

    def test_given_back_where_level(self):
        self.assertLess(self.highest_corner(), 0.11)
        with mock.patch.object(roadmesh, "GORE_LEVEL_M", roadmesh.TRIM_DZ[0]):
            self.assertGreater(self.highest_corner(), 0.25)


class TrimToEdgeTest(unittest.TestCase):
    """The Zakim Bridge's approach: a 22 m deck beside a 10 m one, 16 m apart and 0.9 m apart in height, was cut to
    halfway between their lines, 3 m into its own lane, with nothing in the place."""

    def halves(self, gap, dz=0.9, w=(22.0, 10.0)):
        rb = [deck(f, v, [[0.0, y, z], [40.0, y, z], [80.0, y, z]])
              for f, v, y, z in (("a", w[0], 0.0, 20.0 + dz), ("b", w[1], -gap, 20.0))]
        (a, _), (b, _) = roadmesh.trim_overlaps(rb)
        return round(-float(a[1][1, 1]), 2), round(float(b[0][1, 1]) + gap, 2)

    def test_side_by_side_both_whole(self):
        self.assertEqual(self.halves(16.0), (11.0, 5.0))

    def test_no_hole_between_them(self):
        for gap in (15.5, 14.0, 12.0, 10.5):
            a, b = self.halves(gap)
            self.assertGreaterEqual(a + b + 2 * roadmesh.PARAPET_W, gap, gap)      # (the slabs end that far past the edges)
            self.assertLessEqual(a + b, gap + 0.01, gap)

    def third(self, z, ground=False):
        """m kept of the 22 m deck where a 4 m ramp or road at height z runs 10.5 m from its line, on the narrow deck's side."""
        rb = [deck(f, v, [[0.0, y, h], [40.0, y, h], [80.0, y, h]])
              for f, v, y, h in (("a", 22.0, 0.0, 20.9), ("b", 10.0, -15.5, 20.0), ("c", 4.0, -10.5, z))]
        with mock.patch.object(roadmesh, "TRIM_CLEAR_M", 0.0):
            if ground:
                road = dict(rb.pop()[1], deck=False, fixed=False)
                return -float(roadmesh.trim_overlaps(rb, ground=[road])[0][0][1][1, 1])
            return -float(roadmesh.trim_overlaps(rb)[0][0][1][1, 1])

    def test_not_low_over_a_third(self):
        # (its concrete, PARAPET_W past the edge, ends where the ramp or road under it begins)
        for ground in (False, True):
            self.assertLessEqual(self.third(18.0, ground) + roadmesh.PARAPET_W, 8.5 + 1e-6, ground)
        self.assertGreater(self.third(10.0, True), 9.8)        # (a truck fits under it)

    def test_alike_halfway_as_before(self):
        a, b = self.halves(10.0, w=(13.1, 13.1))
        self.assertAlmostEqual(a, b)
        self.assertLess(a, 5.01)


class GirdersInTest(unittest.TestCase):
    """The outer girders of a deck cut back beside a ramp hung past its slab, 1.4 m over the ramp's lane (Houston)."""

    def low(self):
        x = np.arange(0.0, 101.0, 4.0)
        a = deck("a", 30.0, np.c_[x, np.zeros(len(x)), np.full(len(x), 22.0)].tolist())[1]
        n = x[x <= 40.0]
        b = deck("b", 13.0, np.c_[n, np.full(len(n), -14.0), np.full(len(n), 20.0)].tolist())[1]
        with mock.patch.object(roadmesh.shells, "ON", False):
            m = roadmesh.deck([a], (0.0, 0.0, 0.0), context=[b])
        pts = np.asarray(m[0], np.float64)
        cut = pts[(pts[:, 0] < 30.0) & (pts[:, 1] < 0.0)]
        top, girder = cut[cut[:, 2] > 21.9], cut[cut[:, 2] < 20.9]
        return float(top[:, 1].min()), float(girder[:, 1].min())

    def test_inside_the_slab_where_it_is_cut(self):
        edge, girder = self.low()
        self.assertGreater(girder, edge)
        with mock.patch.object(roadmesh, "GIRDERS_IN_ON", False):
            edge, girder = self.low()
            self.assertLess(girder, edge - 1.0)


class GirdersClearTest(unittest.TestCase):
    """A deck's cut moved its middle, and a girder with it 1 m lower over a road's shoulder (Pittsburgh)."""

    def low(self, road_z):
        x = np.arange(0.0, 101.0, 4.0)
        a = deck("a", 30.0, np.c_[x, np.zeros(len(x)), np.full(len(x), 22.0)].tolist())[1]
        n = x[x <= 40.0]
        b = deck("b", 13.0, np.c_[n, np.full(len(n), -14.0), np.full(len(n), 20.0)].tolist())[1]
        road = {"m": "x", "w": 8.0, "tl": 11.0, "p": 10, "n": [[-20.0, 8.0, road_z], [120.0, 8.0, road_z]]}
        with mock.patch.object(roadmesh.shells, "ON", False):
            pts = np.asarray(roadmesh.deck([a], (0.0, 0.0, 0.0), context=[b], ground=[road])[0], np.float64)
        over = pts[(pts[:, 1] > 4.5) & (pts[:, 1] < 11.5)]
        return float(over[:, 2].min()) if len(over) else np.inf

    def test_none_low_over_a_road(self):
        self.assertGreater(self.low(18.0), 21.0)            # (4 m under the deck: the slab alone)
        self.assertLess(self.low(10.0), 20.9)               # (12 m under it: girders as ever)
        with mock.patch.object(roadmesh, "GIRDERS_IN_ON", False):
            self.assertLess(self.low(18.0), 20.9)


class PadBesideTest(unittest.TestCase):
    """The pad of an exit's fork lay 3.3 m into the carriageway of the other direction, its railing a wall along that
    one's left lane (Richmond's I-95, 37.53388, -77.42990)."""

    def pads(self, other_z=30.0, gap=12.7):
        def mk(w, link=False):
            return SimpleNamespace(width=w, cls="motorway", link=link)
        up = np.array([[0.0, 0.0], [0.0, 40.0]])
        down = np.array([[0.0, 0.0], [0.0, -40.0]])
        ramp = np.array([[0.0, 0.0], [-8.0, -38.0]])
        z = np.full(2, 30.0)
        decks = [("in", mk(12.7), up, z), ("on", mk(18.0), down, z), ("ramp", mk(8.3, True), ramp, z),
                 ("other", mk(18.0), np.array([[gap, -80.0], [gap, 80.0]]), np.full(2, other_z))]
        pad, = roads.deck_pads(decks, [], BOX, lambda p: np.zeros(len(p)))
        return pad[0], pad[2]

    def test_ends_between_the_two_directions(self):
        ring, walls = self.pads()
        self.assertLessEqual(float(ring[:, 0].max()), 12.7 / 2 + 1e-6)
        for pts, _out in walls:         # (none in the other one's lanes, nor on the seam)
            self.assertLess(float(np.asarray(pts)[:, 0].max()), 12.7 - 9.0)
        with mock.patch.object(roads, "PAD_TRIM_ON", False):
            ring, _w = self.pads()
            self.assertGreater(float(ring[:, 0].max()), 9.0)

    def test_whole_by_a_deck_on_another_level(self):
        ring, _w = self.pads(other_z=22.0)
        self.assertGreater(float(ring[:, 0].max()), 9.0)

    def test_whole_by_a_deck_that_does_not_reach_it(self):
        a, _w = self.pads(gap=60.0)
        with mock.patch.object(roads, "PAD_TRIM_ON", False):
            b, _w = self.pads(gap=60.0)
        np.testing.assert_array_equal(a, b)


class TwinEndsTest(unittest.TestCase):
    """Two roads leaving two decks that lie on each other, planned 2.7 m apart in height (Prague, 50.04009, 14.48254)."""

    def plans(self, dy=5.8, dz=2.7, turn=0.0, abut=(True, False)):
        x = np.arange(0.0, 200.0, 4.0)
        a = grading.Plan(np.c_[x, 0.0 * x], np.full(len(x), 273.8), 7.2, abut, road_half=6.2)
        b = grading.Plan(np.c_[x * np.cos(turn), -dy - x * np.sin(turn)], np.full(len(x), 273.8 + dz), 12.3, abut,
                         road_half=11.3)
        return [("a", a), ("b", b)]

    def test_one_height_at_the_decks_ends(self):
        p = self.plans()
        self.assertTrue(grading.meet_twin_ends(p, [object(), object()]))
        za, zb = p[0][1].z, p[1][1].z
        self.assertAlmostEqual(float(za[0]), float(zb[0]))
        self.assertTrue(273.8 < za[0] < 276.5)
        self.assertLess(max(np.abs(np.diff(za)).max(), np.abs(np.diff(zb)).max()) / 4.0, 0.045)     # (no new bump)
        self.assertAlmostEqual(float(za[-1]), 273.8)
        self.assertAlmostEqual(float(zb[-1]), 276.5)

    def test_same_whatever_the_order(self):
        p, q = self.plans(), self.plans()[::-1]
        grading.meet_twin_ends(p, [object(), object()])
        grading.meet_twin_ends(q, [object(), object()])
        np.testing.assert_array_equal(p[0][1].z, q[1][1].z)

    def test_left_alone(self):
        for k in (dict(dy=16.0), dict(dz=5.0), dict(turn=0.8), dict(abut=(False, False)), dict(dz=0.05)):
            p = self.plans(**k)
            self.assertFalse(grading.meet_twin_ends(p, [object(), object()]), k)


class LinkWidthTest(unittest.TestCase):
    """A four-lane link was drawn 22.7 m wide, over the edge of the bridge approach beside it (US 13 in Norfolk)."""

    def test_lanes_of_a_wide_link(self):
        self.assertEqual((roads.LINK_M[1], roads.LINK_M[2]), (8.3, 13.1))
        self.assertAlmostEqual(roads.LINK_M[4], 17.9)
        w = [roads.LINK_M[n] for n in sorted(roads.LINK_M)]
        self.assertEqual(w, sorted(w))


class ObservedFloorTest(unittest.TestCase):
    """A ramp whose two parts are measured 2.6 m apart at their joint climbed 1.3 m in its first 3.3 m: the joint lay at
    the mean, under the floor the higher part is kept over (Houston, 29.729774, -95.452870)."""

    def test_joint_not_under_a_parts_floor(self):
        self.assertAlmostEqual(roads._joint_floor(17.5, [(19.0, 18.8), (19.0, 16.2)]), 18.8)

    def test_no_higher_than_the_solve(self):
        self.assertAlmostEqual(roads._joint_floor(17.5, [(18.0, 18.8), (18.0, 16.2)]), 18.0)

    def test_the_mean_where_it_is_over_them(self):
        self.assertAlmostEqual(roads._joint_floor(17.5, [(15.0, 18.8), (15.0, 16.2)]), 17.5)
        self.assertAlmostEqual(roads._joint_floor(17.5, [(float("nan"), 18.8)]), 17.5)


if __name__ == "__main__":
    unittest.main()
