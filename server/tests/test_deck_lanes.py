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
        # (SHALLOW_STREETS_ON, the deck drawn thinner over the road, would hide the girders' place alone)
        with mock.patch.object(roadmesh.shells, "ON", False), mock.patch.object(roadmesh, "SHALLOW_STREETS_ON", False):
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


class TrimLanesTest(unittest.TestCase):
    """A one-lane ramp's deck beside a two-lane road's, their lines 5.6 m apart (Leverett Circle Connector, Boston): cut
    halfway between the lines, the parapet stood in the road's left lane."""

    def seam(self, gap=5.6, dz=0.9, lm=((2.0, 2.0), (0.0, 0.0)), w=(13.7, 10.0), way=(1, 1)):
        """m each deck keeps of the way to the other: a (y 0), b (y -gap)."""
        rb = [deck(f, v, [[0.0, y, z], [40.0, y, z], [80.0, y, z]], lm=m, tdir=t)
              for f, v, y, z, m, t in (("a", w[0], 0.0, 20.0 + dz, lm[0], way[0]), ("b", w[1], -gap, 20.0, lm[1], way[1]))]
        (a, _), (b, _) = roadmesh.trim_overlaps(rb)
        k = len(a[1]) // 2
        return -float(a[1][k, 1]), float(b[0][k, 1]) + gap

    def test_halfway_between_the_nearest_lanes(self):
        a, b = self.seam()
        self.assertAlmostEqual(a, 3.75, delta=0.01)
        self.assertAlmostEqual(b, 1.75, delta=0.01)         # (each 1.8 m from its lane's middle, less the gap)
        with mock.patch.object(roadmesh, "TRIM_LANES_ON", False):
            self.assertAlmostEqual(self.seam()[0], 2.75, delta=0.01)

    def test_lanes_into_each_other_share_the_room(self):
        a, b = self.seam(gap=4.0, lm=((6.0, 6.0), (2.0, 2.0)))
        self.assertAlmostEqual(a, 2.95, delta=0.01)
        self.assertAlmostEqual(b, 0.95, delta=0.01)

    def test_no_kerb_under_the_least_height(self):
        a, b = self.seam(dz=0.2)
        self.assertAlmostEqual(a, 3.8, delta=0.01)
        self.assertAlmostEqual(a + b, 5.6, delta=1e-6)      # (no gap between them)
        for dz in (0.02, 0.1):          # (one over the other from row to row: a step there would be in the lane)
            self.assertAlmostEqual(self.seam(dz=dz)[0], 6.85, delta=0.01)
        self.assertAlmostEqual(self.seam(dz=0.2, way=(1, 0))[0], 3.8, delta=0.01)       # (one of them two-way: alike)
        with mock.patch.object(roadmesh, "TRIM_SAME_DZ", None):
            self.assertAlmostEqual(self.seam(dz=0.2)[0], 6.85, delta=0.01)

    def test_opposite_decks_at_one_height_alike(self):
        a, b = self.seam(dz=0.1, way=(1, -1))
        self.assertAlmostEqual(a, 3.8, delta=0.01)
        self.assertAlmostEqual(a + b, 5.6, delta=1e-6)

    def test_outermost_lanes_middle(self):
        spec = roads.Spec(14.0, "paved", False, "motorway", True, lanes=2)
        w, n = roads.lane_layout(spec)
        self.assertEqual(n, 2)
        off = roads.driving_offset(spec)
        self.assertGreater(off, 0.5)            # (the inner shoulder narrower than the outer one)
        left, right = roads.outer_lane_mid(spec)
        self.assertAlmostEqual(left, w / 4 + off, delta=1e-3)
        self.assertAlmostEqual(right, w / 4 - off, delta=1e-3)
        left, right = roads.outer_lane_mid(spec._replace(lanes=1))
        self.assertGreater(left, 0.0)
        self.assertAlmostEqual(left, -right)
        street = roads.outer_lane_mid(roads.Spec(7.0, "paved", True, "secondary", False, lanes=2))
        self.assertAlmostEqual(street[0], street[1])

    def test_the_lanes_off_the_middle_of_their_deck(self):
        """Both roads' lanes lie toward their left edge: the seam on a's right lies nearer a than on its left."""
        off = ((2.9, 1.1), (0.9, -0.9))
        a, _b = self.seam(lm=off)                           # (b's left lane middle 0.9 m toward a)
        self.assertAlmostEqual(a + roadmesh.TRIM_GAP_M, 1.1 + (5.6 - 2.0) / 2, delta=0.01)
        rb = [deck(f, v, [[x, y, z] for x in q], lm=m, tdir=1) for f, v, y, z, m, q in (
            ("a", 13.7, 0.0, 20.9, off[0], (0.0, 40.0, 80.0)), ("b", 10.0, 5.6, 20.0, off[1], (0.0, 40.0, 80.0)))]
        (l, _), _b = roadmesh.trim_overlaps(rb)             # (b on a's left now, its right side facing it)
        self.assertAlmostEqual(float(l[0][1, 1]) + roadmesh.TRIM_GAP_M, 2.9 + (5.6 - 2.9 + 0.9) / 2, delta=0.01)


class TrimTaperTest(unittest.TestCase):
    """US 1 in Boston lost 4 m of its outer lanes in one row where the ramp under it had climbed into its clearance."""

    def cut(self, split=None):
        """(x, m cut off the upper deck's near edge) of a level deck beside a ramp climbing 5 % under its edge."""
        x = np.arange(0.0, 121.0, 2.0)
        up = [[q, 0.0, 20.0] for q in x]
        low = deck("low", 8.0, [[q, 9.0, 14.0 + 0.05 * q] for q in x], tdir=1, lm=(0.0, 0.0))
        if split is None:
            rb = [deck("up", 16.0, up, tdir=1, lm=(5.4, 5.4))]
        else:
            rb = [deck("up", 16.0, up[:split + 1], tdir=1, lm=(5.4, 5.4)), deck("up", 16.0, up[split:], tdir=1, lm=(5.4, 5.4))]
        got = roadmesh.trim_overlaps(rb, [low])
        q = {round(float(a), 6): 8.0 - float(b) for r, _c in got for a, b in r[0][:, :2]}
        return np.array(sorted(q)), np.array([q[a] for a in sorted(q)])

    def test_the_edge_comes_in_along_a_taper(self):
        x, c = self.cut()
        self.assertGreater(c.max(), 0.8)
        self.assertEqual(float(c[0]), 0.0)
        n = x < 110.0           # (then both are at one height, one surface)
        self.assertLess(float(np.abs(np.diff(c[n]) / np.diff(x[n])).max()), 0.13)
        with mock.patch.object(roadmesh, "TRIM_TAPER_ON", False):
            _x, old = self.cut()
        self.assertGreater(float(np.abs(np.diff(old)).max()), 0.8)
        self.assertTrue((c >= old - 1e-9).all())        # (never less than the cut)

    def test_none_for_another_deck_far_below(self):
        """Leverett Circle: a deck cut at its last row by the ramp going on from it, over a road 7 m under both, got a
        taper of 22 m: a hole beside it."""
        x = np.arange(0.0, 61.0, 2.0)
        rb = [deck("up", 22.0, [[q, 0.0, 23.0 + 0.01 * q] for q in x], tdir=1, lm=(7.5, 4.5))]
        under = deck("under", 8.0, [[q, -4.0, 16.0] for q in x], tdir=1, lm=(0.0, 0.0))
        on = deck("on", 13.0, [[q, -4.5, 23.6 + 0.35 + 0.01 * (q - 58.0)] for q in (58.0, 70.0, 90.0)], tdir=1, lm=(3.0, 3.0))
        got = roadmesh.trim_overlaps(rb, [under, on])[0][0]
        far = got[1][:, 0] < 56.0
        np.testing.assert_allclose(got[1][far, 1], -11.0)

    def test_across_a_joint_and_from_the_tile_beside(self):
        x, c = self.cut()
        start = int(np.flatnonzero(c >= c.max() - 1e-9)[0])
        np.testing.assert_allclose(self.cut(start // 2)[1], c, atol=1e-9)


class NarrowRampTest(unittest.TestCase):
    def test_a_narrow_ramp_stays_passable(self):
        """The Zakim Bridge's approach, 42.378343, -71.075825: a 4 m ramp dives beside an 18 m deck whose outer lane is
        mapped 0.4 m from the ramp's; halfway between the lanes the ramp kept 2.2 m, no truck's width."""
        rb = [deck("road", 18.0, [[q, 0.0, 25.2] for q in (0.0, 20.0, 40.0)], tdir=1, lm=(5.5, 2.5)),
              deck("ramp", 4.0, [[q, 5.9, 22.9] for q in (0.0, 20.0, 40.0)], tdir=0, lm=(0.0, 0.0))]
        (road, _c), (ramp, _d) = roadmesh.trim_overlaps(rb)
        k = len(ramp[0]) // 2
        self.assertGreater(float(ramp[0][k, 1] - ramp[1][k, 1]), 2.9)
        self.assertGreater(float(road[0][k, 1]), 2.9)           # (halfway between the lines or what the ramp does not reach)
        self.assertLess(float(road[0][k, 1]), float(ramp[1][k, 1]) + 1e-9)


class TwoWayRampTest(unittest.TestCase):
    """The Zakim Bridge's approach, 42.378520, -71.076002: a two-way service ramp climbs past the level of a motorway's
    deck 5 m beside it; where the two were under 0.3 m apart both kept their whole width, the deck across the ramp."""

    def kept(self, dz, ramp=0, road=1):
        """m the 14 m deck keeps on the side of the 4 m ramp, dz higher than it"""
        rb = [deck("road", 14.0, [[q, 0.0, 20.0] for q in (0.0, 20.0, 40.0)], tdir=road, lm=(3.5, 0.5)),
              deck("ramp", 4.0, [[q, -5.0, 20.0 - dz] for q in (0.0, 20.0, 40.0)], tdir=ramp, lm=(0.0, 0.0))]
        edge = roadmesh.trim_overlaps(rb)[0][0][1]
        return -float(edge[len(edge) // 2, 1])

    def test_cut_at_every_height(self):
        for dz in (-0.6, -0.2, 0.2, 0.6):
            for road in (1, -1):
                self.assertLess(self.kept(dz, road=road), 3.3, (dz, road))
        with mock.patch.object(roadmesh, "TRIM_TWO_WAY_ON", False):
            self.assertEqual(self.kept(0.2), 7.0)

    def test_two_two_way_decks_stay_one_surface(self):
        self.assertEqual(self.kept(0.2, road=0), 7.0)


class SameWayEndTest(unittest.TestCase):
    def test_a_deck_going_on_from_a_ramps_end_keeps_its_edge(self):
        """The West Seattle Bridge, 47.57105, -122.35808: a 22 m deck goes on from a ramp's end 7 m beside its line,
        climbing; its second row reached back over the ramp's last metre and was cut there, a wedge open to the next."""
        ramp = deck("ramp", 8.3, [[-40.0, -7.0, 20.0], [-5.0, -7.3, 20.0], [0.0, -7.35, 20.0]], tdir=1, lm=(0.0, 0.0))
        a = np.deg2rad(-5.0)
        t = np.array([np.cos(a), np.sin(a)])
        on = deck("on", 22.0, [[*(np.array([0.3, 0.0]) + q * t), 20.0 + 0.1 * q] for q in (0.0, 2.0, 12.0, 40.0)],
                  tdir=1, lm=(6.0, 6.0))
        (r, _c), (o, _d) = roadmesh.trim_overlaps([ramp, on])
        np.testing.assert_allclose(o[1][:, :2], on[0][1][:, :2])
        np.testing.assert_allclose(r[1][:, :2], ramp[0][1][:, :2])


class MedianSideTest(unittest.TestCase):
    """SR 99 in Seattle: an 8 m deck lying 6 m under the edge of the 18 m one of the other direction lost 1 m along its
    outer edge too, its parapet 0.65 m from the lane's middle."""

    def reach(self):
        """(left, right) m the slab of the 8 m deck reaches past its road, half way along (roads._deck_reach)."""
        x = np.arange(-120.0, 121.0, 10.0)
        s = roads.Spec(8.0, "paved", False, "motorway", True, lanes=2)
        a = np.c_[x, np.zeros(len(x)), np.full(len(x), 20.2)]
        b = np.c_[x, np.full(len(x), 7.0), np.full(len(x), 20.25)][::-1]       # (the other way's, on its left)
        decks = [("a", s, a, 0.0), ("b", s._replace(width=18.0, lanes=4), b, 0.0)]
        st = roads._deck_reach(decks, {0: a, 1: b}, None, None, {}, (-60.0, -60.0, 60.0, 60.0))[0]
        k = int(np.abs(st[:, 0] - 120.0).argmin())
        return float(st[k, 1]), float(st[k, 2])

    def test_the_edge_away_from_the_other_deck_keeps_its_place(self):
        self.assertAlmostEqual(self.reach()[1], roadmesh.PARAPET_W, delta=1e-6)
        with mock.patch.object(roadmesh, "MEDIAN_SIDE_ON", False):
            self.assertLess(self.reach()[1], -0.5)

    def test_the_chunks_own_gaps_alike(self):
        def gaps():
            rb = [deck(f, w, [[q, y, 20.0] for q in x], tdir=t) for f, w, y, t, x in (
                ("a", 8.0, 0.0, 1, (0.0, 20.0, 40.0)), ("b", 14.0, 9.2, -1, (0.0, 20.0, 40.0)))]
            return roadmesh._median_gaps(rb)[0]
        self.assertGreater(float(gaps()[0][1]), 0.0)        # (its left edge faces the other's)
        rb = [deck("a", 8.0, [[q, 0.0, 20.0] for q in (0.0, 20.0, 40.0)], tdir=1),
              deck("b", 18.0, [[q, 7.0, 20.0] for q in (0.0, 20.0, 40.0)], tdir=-1)]
        self.assertEqual(float(roadmesh._median_gaps(rb)[0][1][1]), 0.0)
        with mock.patch.object(roadmesh, "MEDIAN_SIDE_ON", False):
            self.assertGreater(float(roadmesh._median_gaps(rb)[0][1][1]), 0.0)


class ShiftAlongTest(unittest.TestCase):
    """A loop ramp's shift at one joint measured as the crow flies moved its other end, back beside it, as far (the loop
    off the West Seattle Bridge onto SR 99: 10.3 m)."""
    LAT = 47.5

    def loop(self, off=15.0, r=60.0):
        t = np.linspace(0.0, 1.5 * np.pi, 40)
        x = np.r_[0.0, 100.0 + r * np.sin(t), 100.0 - r - np.arange(1, 9) * 5.0]
        y = np.r_[0.0, r - r * np.cos(t), np.full(8, r)]
        x, y = np.r_[x, off], np.r_[y, off]
        k = 111320.0 * np.cos(np.radians(self.LAT))
        return x / k, self.LAT + y / 110540.0, np.r_[0.0, np.cumsum(np.hypot(np.diff(x), np.diff(y)))]

    def feats(self, lon, lat):
        return SimpleNamespace(lonlat=np.c_[lon, lat], coord_off=np.array([0, len(lon)]), ring_off=np.array([0, 1]),
                               part_off=np.array([0, 1]))

    def test_only_the_joints_own_end_moves(self):
        lon, lat, s = self.loop()
        row = (float(lon[0]), float(lat[0]), 10.0, 160.0)
        self.assertGreater(roads.shift_at((row,), lon, lat)[-1], 9.0)       # (as the crow flies)
        along = roads._shift_along(self.feats(lon, lat), 0, row)
        self.assertEqual(along[:4], row)
        got = roads.shift_at((along,), lon, lat)
        self.assertAlmostEqual(float(got[0]), 10.0, places=6)
        np.testing.assert_array_equal(got[s >= 160.0], 0.0)
        # the same for a part of it, and either way round
        np.testing.assert_allclose(roads.shift_at((along,), lon[3:9], lat[3:9]), got[3:9], atol=1e-9)
        np.testing.assert_allclose(roads.shift_at((along,), lon[::-1], lat[::-1])[::-1], got, atol=1e-9)

    def test_a_ramp_going_away_as_before(self):
        lon = np.linspace(0.0, 0.01, 12)
        lat = self.LAT + 0.1 * lon
        row = (float(lon[0]), float(lat[0]), 3.0, 120.0)
        self.assertIs(roads._shift_along(self.feats(lon, lat), 0, row), row)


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

    def test_a_measured_end_goes_to_its_own_height(self):
        # (four ramps off Atlanta's Downtown Connector, each measured, were all brought to the lowest one's height)
        p, q = self.plans(), self.plans()
        at = float(p[0][1].xy[0][1])
        self.assertTrue(grading.meet_twin_ends(p, [object(), object()], lambda xy: 276.3 if xy[1] == at else 274.0))
        self.assertAlmostEqual(float(p[0][1].z[0]), 276.3)
        self.assertAlmostEqual(float(p[1][1].z[0]), 274.0)
        grading.meet_twin_ends(p := self.plans(), [object(), object()], lambda xy: None)
        grading.meet_twin_ends(q, [object(), object()])
        np.testing.assert_array_equal(p[0][1].z, q[0][1].z)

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
