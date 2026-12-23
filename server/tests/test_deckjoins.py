"""Deck parts of one carriageway that the map does not join (roads._end_joins, earthfast.deck_end_joins) and short
ground gaps between decks (roads._deck_gaps, earthfast.deck_gaps): the surface a car drives on has no step where a
branch leaves a viaduct a few metres off the joint (I-83, the Jones Falls Expressway in Baltimore: the AI drove off an
8.8 m cliff, 2026-10-29) or where the map leaves a short stretch of a viaduct untagged; with and without measured deck
heights (roadz)."""
import os
import sys
import unittest
import unittest.mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import fast  # noqa: E402
import roads  # noqa: E402
import roadz  # noqa: E402
from test_approaches import flat_elev, FLAT  # noqa: E402
from test_roads import features, FRAME  # noqa: E402
from test_roadz import StubProvider  # noqa: E402

NATIVE = fast.AVAILABLE and getattr(fast._ef, "VERSION", 0) >= 105
CROSS = [[(-200, -150), (200, -150)], [(-200, 150), (200, 150)]]       # streets under the viaduct
BRIDGE = (None, "is_bridge", 0.0, 1.0)


def _feats(lines, bridged, extra=()):
    lines = list(lines) + CROSS + [ln for ln, _ in extra]
    classes = ["motorway"] * (len(lines) - len(CROSS) - len(extra)) + ["residential"] * len(CROSS) + \
        [c for _, c in extra]
    flags = [(i, "is_bridge", 0.0, 1.0) for i in bridged]
    return features(lines, classes, flags=flags, ids=[f"p{i}" for i in range(len(lines))])


def _solve(f):
    bp = roads.BridgeProfiles(FRAME, lambda key: f, flat_elev)
    out = {}
    for fid, _spec, xy, z, _lon in bp.parts([f], (-400, -400, 400, 400)):
        out[fid] = (np.asarray(xy, np.float64)[:, :2], np.asarray(z, np.float64))
    return out


def _grade(xy, z):
    s = np.r_[0.0, np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]
    t = np.arange(0.0, s[-1], 2.0)
    zz = np.interp(t, s, z)
    return float(np.abs(np.diff(zz)).max() / 2.0) if len(zz) > 1 else 0.0


def _measured(xy, s):
    """A viaduct measured 8 m over the ground all along (geodetic heights)."""
    return np.full(len(xy), FLAT + 8.0)


@unittest.skipUnless(NATIVE, "earthfast 105 (deck_end_joins, deck_gaps)")
class EndJoinTest(unittest.TestCase):
    """A viaduct (p0 then p1, joined at (0, 0)) and its right-hand branch p2 starting 3.3 m off the joint."""

    def setUp(self):
        self.old = roadz.PROVIDER, roads.END_JOIN_ON
        self.f = _feats([[(0, -300), (0, 0)], [(0, 0), (0, 300)], [(3.3, 0), (12, 300)]], [0, 1, 2])

    def tearDown(self):
        roadz.PROVIDER, roads.END_JOIN_ON = self.old

    def check(self):
        d = _solve(self.f)
        joint = d["p0"][1][-1]
        self.assertLess(abs(d["p1"][1][0] - joint), 0.1)
        self.assertLess(abs(d["p2"][1][0] - joint), 0.1, "the branch starts at the viaduct's height, no cliff")
        self.assertGreater(joint, FLAT + 2.5, "(an elevated joint: the streets under it)")
        for k in ("p0", "p1", "p2"):
            self.assertLessEqual(_grade(*d[k]), roads.OBS_MAX_GRADE, k)
        return d

    def test_branch_joins_the_viaduct(self):
        roadz.PROVIDER = None
        self.check()

    def test_with_measured_heights(self):
        roadz.PROVIDER = StubProvider(_measured)
        d = self.check()
        self.assertGreater(d["p2"][1][0], FLAT + 7.0)

    def test_was_a_cliff_without_it(self):
        roadz.PROVIDER = None
        roads.END_JOIN_ON = False
        d = _solve(self.f)
        self.assertGreater(abs(d["p2"][1][0] - d["p0"][1][-1]), 3.0, "(the case the join is for)")

    def test_a_crossing_or_a_ground_road_keeps_the_abutment(self):
        roadz.PROVIDER = None
        # a deck ending on a road going on on the ground there: an abutment, whatever is near
        f = _feats([[(0, -300), (0, 0)], [(0, 0), (0, 300)], [(3.3, 0), (12, 300)]], [0, 1, 2],
                   extra=[([(3.3, 0), (60, -80)], "primary")])
        d = _solve(f)
        self.assertLess(abs(d["p2"][1][0] - FLAT), 0.2)
        # a deck crossing the joint's road at right angles: no join
        joins = roads._end_joins([np.array([[0.0, -100], [0, 0]]), np.array([[0.0, 0], [0, 100]]),
                                  np.array([[3.0, 0], [100, 0]])], [5.0, 5.0, 5.0], [])
        self.assertEqual(joins, [])

    def test_kernel_order_and_reach(self):
        lines = [np.array([[0.0, 0], [0, 50]]), np.array([[0.0, 53], [0, 100]]), np.array([[30.0, 0], [30, 50]])]
        joins = roads._end_joins(lines, [5.0, 5.0, 5.0], [])
        self.assertEqual(joins, [(1, 0, (0.0, 50.0))], "a gap of 3 m in one deck: the later end meets the earlier")
        self.assertEqual(roads._end_joins(lines, [1.0, 1.0, 1.0], []), [], "(beyond the half width)")


@unittest.skipUnless(fast.AVAILABLE and getattr(fast._ef, "VERSION", 0) >= 107, "earthfast 107 (deck_end_on)")
class EndOnDeckTest(unittest.TestCase):
    """A cross street's bridge (p0, x -150..150 over two streets) and a ramp's deck (p1) starting on it 3 m off its
    line, going north 150 m down to a street (p2 goes on from its end on the ground)."""

    def setUp(self):
        self.old = roadz.PROVIDER, roads.END_JOIN_ON
        roadz.PROVIDER = None

    def tearDown(self):
        roadz.PROVIDER, roads.END_JOIN_ON = self.old

    def solve(self, extra=()):
        lines = [[(-150, 0), (150, 0)], [(0, 3), (0, 150)], [(0, 150), (0, 300)],
                 [(-100, -200), (-100, 200)], [(100, -200), (100, 200)]] + [ln for ln, _ in extra]
        classes = ["primary", "motorway", "motorway", "residential", "residential"] + [c for _, c in extra]
        f = features(lines, classes, flags=[(0, "is_bridge", 0.0, 1.0), (1, "is_bridge", 0.0, 1.0)],
                     ids=[f"p{i}" for i in range(len(lines))])
        return _solve(f)

    def test_ramp_starts_at_the_bridge_height(self):
        d = self.solve()
        xy0, z0 = d["p0"]
        s0 = np.r_[0.0, np.cumsum(np.hypot(*np.diff(xy0, axis=0).T))]
        z_at = float(np.interp(150.0, s0, z0))
        self.assertGreater(z_at, FLAT + 2.0, "(the bridge stands over the streets)")
        self.assertLess(abs(d["p1"][1][0] - z_at), 0.1, "the ramp's start on the bridge, not on the ground under it")
        self.assertLessEqual(_grade(*d["p1"]), roads.DECK_STEEP_GRADE)

    def test_ground_road_there_keeps_the_abutment(self):
        d = self.solve(extra=[([(0, 3), (-80, 60)], "residential")])
        self.assertLess(abs(d["p1"][1][0] - FLAT), 0.2)

    def test_off(self):
        roads.END_JOIN_ON = False
        self.assertLess(abs(self.solve()["p1"][1][0] - FLAT), 0.2, "(the case it is for)")


@unittest.skipUnless(NATIVE, "earthfast 105 (deck_end_joins, deck_gaps)")
class GroundGapTest(unittest.TestCase):
    """A viaduct p0 - a 40 m stretch p1 the map has on the ground - a viaduct p2."""

    def setUp(self):
        self.old = roadz.PROVIDER, roads.GAP_DECK_ON
        self.lines = [[(0, -300), (0, -20)], [(0, -20), (0, 20)], [(0, 20), (0, 300)]]

    def tearDown(self):
        roadz.PROVIDER, roads.GAP_DECK_ON = self.old

    def check(self, max_grade=roads.DECK_MAX_GRADE + 0.02):
        f = _feats(self.lines, [0, 2])
        self.assertEqual(roads.level_ranges(f, 1), [(0.0, 1.0, "bridge")])
        d = _solve(f)
        self.assertIn("p1", d)
        self.assertLess(abs(d["p0"][1][-1] - d["p1"][1][0]), 0.1)
        self.assertLess(abs(d["p1"][1][-1] - d["p2"][1][0]), 0.1)
        self.assertGreater(d["p1"][1].min(), FLAT + 2.0, "no dip to the ground between the decks")
        for k in ("p0", "p1", "p2"):
            self.assertLessEqual(_grade(*d[k]), max_grade, k)

    def test_gap_is_deck(self):
        roadz.PROVIDER = None
        self.check()

    def test_gap_is_deck_with_measured_heights(self):
        roadz.PROVIDER = StubProvider(_measured)
        self.check(roads.OBS_MAX_GRADE)     # (eased from 8 m onto the abutments at the far ends)

    def test_long_gap_or_junction_stays_ground(self):
        f = _feats([[(0, -300), (0, -50)], [(0, -50), (0, 50)], [(0, 50), (0, 300)]], [0, 2])
        self.assertEqual(roads.level_ranges(f, 1), [], "100 m: a road on the ground between two bridges")
        f = _feats(self.lines, [0, 2], extra=[([(0, 0), (80, 0)], "residential")])
        self.assertEqual(roads.level_ranges(f, 1), [], "a street joins it: a junction at grade")

    def test_within_one_road(self):
        f = features([[(0, -300), (0, 300)]] + CROSS, ["motorway", "residential", "residential"],
                     flags=[(0, "is_bridge", 0.0, 280 / 600), (0, "is_bridge", 320 / 600, 1.0)])
        self.assertEqual(roads.level_ranges(f, 0), [(0.0, 1.0, "bridge")])

    def test_off(self):
        roads.GAP_DECK_ON = False
        f = _feats(self.lines, [0, 2])
        self.assertEqual(roads.level_ranges(f, 1), [])

    def test_as_the_python_it_was(self):
        """_deck_gaps' answers are exactly those of the Python before its look round moved to earthfast
        (tests/gradesep_reference.py)."""
        import gradesep_reference
        roadz.PROVIDER = None
        for f in [_feats(self.lines, [0, 2]), _feats([[(0, -300), (0, -50)], [(0, -50), (0, 50)], [(0, 50), (0, 300)]],
                                                     [0, 2]),
                  _feats(self.lines, [0, 2], extra=[([(0, 0), (80, 0)], "residential")]),
                  _feats(self.lines, [0, 2], extra=[([(0, 0.3), (80, 0)], "residential"),
                                                    ([(0, -0.2), (-60, 0)], "residential")]),
                  _feats([[(0, -300), (0, -20)], [(0.4, -20), (0, 20)], [(0, 20), (0, 300)]], [0, 2]),
                  features([[(0, -300), (0, 300)]] + CROSS, ["motorway", "residential", "residential"],
                           flags=[(0, "is_bridge", 0.0, 280 / 600), (0, "is_bridge", 320 / 600, 1.0)])]:
            for i in range(len(f)):
                rngs = roads._skew_decks(f, i, roads.raw_level_ranges(f, i))
                with self.subTest(n=len(f), i=i):
                    self.assertEqual(repr(roads._deck_gaps(f, i, list(rngs))),
                                     repr(gradesep_reference.deck_gaps(f, i, list(rngs))))



class JoinedAtTheEndTest(unittest.TestCase):
    """The roads joined at a bridge's end node (the road going on, a side street through the node) are not roads
    crossing under it: the bridge keeps its mapped range (earthfast levelrules END_EPS_M). The crossing's place along
    the bridge and the bridge's end are the same number only to the last bit: 4 of these 60 bridges (glibc 2.44) took
    a joined road for a crossing and grew up to 30 m (roads.SKEW_MAX_M) back along their road, which ones depending
    on the C library's hypot (glibc 2.35 against 2.44: Vienna's S1 / Rautenweg built other decks on GitHub's Ubuntu
    22.04 runner than on the PC, 2026-11-12)."""

    def test_no_bridge_grows_over_a_road_joined_at_its_end(self):
        import random
        rnd = random.Random(11)
        grown = []
        for k in range(60):
            line, x, y = [], rnd.uniform(-5, 5), -200.0
            for _ in range(rnd.randint(4, 9)):
                line.append((x, y))
                x, y = x + rnd.uniform(-9, 9), y + rnd.uniform(20, 60)
            end = line[-1]
            on = [end, (end[0] + rnd.uniform(-6, 6), end[1] + rnd.uniform(40, 90))]
            side = [(end[0] - rnd.uniform(30, 70), end[1] - rnd.uniform(-30, 30)), end,
                    (end[0] + rnd.uniform(30, 70), end[1] + rnd.uniform(-30, 30))]
            length = float(np.hypot(*np.diff(np.array(line), axis=0).T).sum())
            f = features([line, on, side], ["secondary", "secondary", "residential"],
                         flags=[(0, "is_bridge", round(1.0 - 12.0 / length, 6), 1.0)])    # (its last 12 m a bridge)
            raw = roads.raw_level_ranges(f, 0)
            got = roads._skew_decks(f, 0, list(raw))
            self.assertEqual(len(got), 1)
            if abs(got[0][0] - raw[0][0]) * length > 1e-3 or got[0][1:] != raw[0][1:]:
                grown.append((k, raw, got))
        self.assertEqual(grown, [])

    def test_a_road_under_it_still_counts(self):
        """... and a street crossing under the bridge 2 m before its end still lengthens it."""
        line = [(0.0, -200.0), (3.0, -100.0), (1.0, 0.0)]
        f = features([line, [(1.0, 0.0), (2.0, 80.0)], [(-60.0, -30.0), (60.0, 26.0)]],
                     ["secondary", "secondary", "residential"], flags=[(0, "is_bridge", 0.94, 1.0)])
        raw = roads.raw_level_ranges(f, 0)
        got = roads._skew_decks(f, 0, list(raw))
        self.assertLess(got[0][0], raw[0][0] - 0.01)


@unittest.skipUnless(NATIVE, "earthfast 105")
class PinnedJointTest(unittest.TestCase):
    """Two decks leaving a joint a street goes on from on the ground (Charles Street over I-83: the decks' joint is
    pinned, _ground_pins), one over a street that wants headroom: the joint stays at the street's height in the curve
    solve too (it stood 8.5 m over it) and with measured decks (eased to their measured mean, 2.5 m under it)."""

    def setUp(self):
        self.old = roadz.PROVIDER
        roadz.PROVIDER = None

    def tearDown(self):
        roadz.PROVIDER = self.old

    def check(self):
        lines = [[(0, -200), (0, 0)], [(0, 0), (0, 120)], [(0, 0), (60, 100)], [(-80, 60), (80, 60)],
                 [(-200, 0), (0, 0)]]
        f = features(lines, ["secondary", "secondary", "secondary", "residential", "residential"],
                     flags=[(1, "is_bridge", 0.0, 1.0), (2, "is_bridge", 0.0, 1.0)],
                     ids=["street", "deck1", "deck2", "under", "side"])
        d = _solve(f)
        for k in ("deck1", "deck2"):
            self.assertLess(abs(d[k][1][0] - FLAT), 0.05, k)
        return d

    def test_curve_solve_keeps_the_pin(self):
        d = self.check()
        self.assertGreater(float(np.max(d["deck1"][1])), FLAT + 2.0, "(the deck still rises over the street under it)")

    def test_measured_keeps_the_pin(self):
        roadz.PROVIDER = StubProvider(lambda xy, s: np.full(len(xy), FLAT + 6.0))
        self.check()

    def test_pin_splits_connectivity_without_moving_geometry(self):
        lines = [np.array([[0.0, 0], [0, 50]]), np.array([[0.0, 0], [50, 50]]),
                 np.array([[0.0, -50], [0, 0]])]
        nodes, edges, adj = roads._curve_graph(lines, [(0.0, 0.0)])
        ends = [edges[0][0], edges[1][0], edges[2][1]]
        self.assertEqual(len(set(ends)), 3, "each incident part has its own abutment")
        np.testing.assert_allclose(np.array(nodes)[ends], 0.0)
        self.assertTrue(all(len(adj[nd]) == 1 for nd in ends))



@unittest.skipUnless(NATIVE, "earthfast 105 (deck_end_joins, deck_gaps)")
class MergeAfterLidarTest(unittest.TestCase):
    """Two ramps meeting at one joint, overlapping in plan for their last metres: the lidar measured one, not the other.
    They stay one surface where they overlap (the solve's _merge_overlaps, again after the lidar): two I-95 ramps in
    Richmond stood 2 m apart 25 m off their joint, both slabs cut to the line between them, a wall and a hole."""

    def setUp(self):
        self.old = roadz.PROVIDER, roads.OBS_REMERGE_ON
        roadz.PROVIDER = StubProvider(lambda xy, s: np.where(xy[:, 1] < -1e-6, FLAT + 8.0, np.nan))

    def tearDown(self):
        roadz.PROVIDER, roads.OBS_REMERGE_ON = self.old

    def run_merge(self):
        lines = [[(-300, -12), (0, 0)], [(-300, 12), (0, 0)], [(0, 0), (200, 0)], [(-150, -100), (-150, 100)]]
        f = features(lines, ["motorway", "motorway", "motorway", "residential"],
                     flags=[(0, "is_bridge", 0.0, 1.0), (1, "is_bridge", 0.0, 1.0), (2, "is_bridge", 0.0, 1.0)],
                     ids=["a", "b", "c", "under"])
        d = _solve(f)
        x = np.linspace(-40.0, -10.0, 7)
        za = np.interp(x, d["a"][0][:, 0], d["a"][1])
        zb = np.interp(x, d["b"][0][:, 0], d["b"][1])
        return float(np.abs(za - zb).max())

    def test_one_surface_where_they_overlap(self):
        roads.OBS_REMERGE_ON = True
        self.assertLess(self.run_merge(), 0.3)

    def test_apart_without_the_rule(self):
        roads.OBS_REMERGE_ON = False
        with unittest.mock.patch.object(roads, "TIE_ORDER_ON", False):      # (ties in the roads' order join them too)
            self.assertGreater(self.run_merge(), 0.3, "(the case the rule is for)")


@unittest.skipUnless(NATIVE, "earthfast 105 (deck_end_joins, deck_gaps)")
class MeasuredApartTest(unittest.TestCase):
    """Decks of one layer the lidar measured far apart are not one deck (roads._measured_apart): the Brooklyn Bridge's
    roadway, 25 m up, lifted the ramp to FDR Drive beside it from 9 m to 18.7 m, into the two ramps crossing over it."""

    X = np.arange(0.0, 201.0, 4.0)

    def pair(self, dz, dy=12.0):
        low = np.c_[self.X, np.zeros(len(self.X))]
        return [low, low + [0.0, dy]], [np.full(len(low), 9.0), np.full(len(low), 9.0 + dz)]

    def test_a_low_ramp_is_not_lifted_to_a_high_deck_beside_it(self):
        lines, zs = self.pair(16.0, 9.0)
        old = roads._merge_overlaps(lines, zs, [13.0, 13.0], [1.0, 1.0])
        self.assertGreater(float(old[0].max()), 12.0, "(the case the rule is for)")
        apart = roads._measured_apart(lines, zs, [True, True], [(0, 1), (2, 3)], [1.0, 1.0])
        self.assertEqual(apart, {(0, 1), (1, 0)})
        out = roads._merge_overlaps(lines, zs, [13.0, 13.0], [1.0, 1.0], apart=apart)
        for a, b in zip(out, zs):
            np.testing.assert_allclose(a, b)

    def test_only_measured_decks_of_a_level_far_apart_everywhere(self):
        far, near, free = self.pair(16.0), self.pair(3.0), [(0, 1), (2, 3)]
        for what, (lines, zs), seen, ends, lv in (
                ("near in height", near, [True, True], free, [1.0, 1.0]),
                ("one inferred", far, [True, False], free, [1.0, 1.0]),
                ("meeting at a joint", far, [True, True], [(0, 1), (1, 2)], [1.0, 1.0]),
                ("other levels", far, [True, True], free, [1.0, 2.0]),
                ("out of reach", self.pair(16.0, 60.0), [True, True], free, [1.0, 1.0])):
            self.assertEqual(roads._measured_apart(lines, zs, seen, ends, lv), set(), what)
        lines, zs = far
        zs[1] = np.linspace(9.0, 25.0, len(self.X))         # (a fork: together at one end)
        self.assertEqual(roads._measured_apart(lines, zs, [True, True], free, [1.0, 1.0]), set())

    def test_measured_decks_beside_each_other_keep_their_heights(self):
        lines, zs = self.pair(3.0, 20.0)
        old = roads._merge_overlaps(lines, zs, [8.0, 8.0], [1.0, 1.0])
        self.assertGreater(float(old[0].max()), 9.5, "(the case the rule is for)")
        out = roads._merge_overlaps(lines, zs, [8.0, 8.0], [1.0, 1.0], hold={(0, 1)})
        np.testing.assert_allclose(out[0], zs[0])

    def test_held_are_the_split_decks_and_those_joined_to_them(self):
        ends = [(0, 1), (2, 3), (1, 4), (4, 5), (5, 6), (7, 8)]     # (0 - 2 - 3 - 4 end to end; 1 and 5 alone)
        lines = [np.c_[self.X, np.full(len(self.X), 12.0 * k)] for k in range(6)]
        rest = (lines, [np.full(len(self.X), 9.0)] * 6, [8.0] * 6, [1.0] * 6)
        got = roads._held({(0, 1), (1, 0)}, [True] * 6, ends, *rest)
        self.assertEqual({i for i, _j in got}, {0, 1, 2, 3})
        self.assertIn((3, 5), got)
        self.assertNotIn((0, 5), got, "(out of reach)")
        got = roads._held({(0, 1), (1, 0)}, [True, True, False, True, True, False], ends, *rest)
        self.assertEqual({i for i, _j in got}, {0, 1}, "(not over an inferred one)")
        self.assertNotIn((1, 2), got, "(an inferred one lifts as before)")
        self.assertEqual(roads._held((), [True] * 6, ends, *rest), set())
        lines[1] = lines[0] + [0.0, 2.0]
        for z, held in ((11.0, True), (14.0, False)):       # (over it in plan)
            zs = [np.full(len(self.X), 9.0), np.full(len(self.X), z)] + rest[1][2:]
            self.assertEqual((0, 1) in roads._held({(0, 3), (3, 0)}, [True] * 6, ends, lines, zs, [8.0] * 6,
                                                  [1.0, 2.0, 1.0, 1.0, 1.0, 1.0]), held)
        lines[4] = lines[3] + [0.0, 2.0]                    # (3 one surface with 4, which is not held)
        got = roads._held({(0, 3), (3, 0)}, [True] * 6, [(k, k + 10) for k in range(6)], *rest[:3],
                          [1.0, 2.0, 1.0, 1.0, 1.0, 1.0])
        self.assertEqual({i for i, _j in got}, {0})


class OverCrossedTest(unittest.TestCase):
    """A deck no longer merged with the one beside it stays over the decks of its own layer it crosses, and under the
    higher ones (roads._over_crossed): the ramp to FDR Drive came 1.3 m over the ramp crossing under it."""

    def setUp(self):
        x, y = np.arange(-100.0, 101.0, 4.0), np.arange(-40.0, 41.0, 4.0)
        self.lines = [np.c_[x, np.zeros(len(x))], np.c_[np.zeros(len(y)), y], np.c_[x, np.full(len(x), 100.0)]]
        self.zs = [np.full(len(x), 7.0), np.full(len(y), 5.0), np.full(len(x), 25.0)]
        self.solved = [np.full(len(x), 13.0), self.zs[1], self.zs[2]]
        self.ends = [(0, 1), (2, 3), (4, 5)]

    def run_over(self, levels=(1.0, 1.0, 1.0), **kw):
        a = dict(solved=self.solved, apart={(0, 2), (2, 0)}, ends=self.ends)
        a.update(kw)
        return roads._over_crossed(self.lines, self.zs, a["solved"], [8.0] * len(self.lines),
                                   list(levels) + [1.0] * (len(self.lines) - len(levels)), a["apart"],
                                   a["ends"])

    def test_raised_over_the_one_it_crosses(self):
        out = self.run_over()
        mid = len(out[0]) // 2
        self.assertAlmostEqual(float(out[0][mid]), 5.0 + roads.OBS_OVER_GAPS_M[0], places=6)
        self.assertEqual((out[0][0], out[0][-1]), (7.0, 7.0), "(ends kept)")
        self.assertLessEqual(float(np.abs(np.diff(out[0])).max()) / 4.0, roads.DECK_MAX_GRADE + 1e-9)
        for a, b in zip(out[1:], self.zs[1:]):
            np.testing.assert_allclose(a, b)

    def test_left_alone(self):
        for what, kw in (("no apart pair", dict(apart=())),
                         ("the solve had it no clearance", dict(solved=self.zs)),
                         ("they meet at a joint", dict(ends=[(0, 1), (1, 2), (4, 5)]))):
            np.testing.assert_allclose(self.run_over(**kw)[0], self.zs[0], err_msg=what)

    def test_between_two_decks_the_largest_gap_that_fits(self):
        self.lines.append(np.c_[np.full(21, 6.0), np.arange(-40.0, 41.0, 4.0)])
        self.ends = self.ends + [(6, 7)]
        for top, gap in ((13.2, 3.9), (9.0, None)):
            self.zs = self.zs[:3] + [np.full(21, top)]
            self.solved = self.solved[:3] + [np.full(21, 25.0)]
            z = self.run_over((1.0, 1.0, 1.0, 2.0))[0]
            self.assertAlmostEqual(float(z.max()), 7.0 if gap is None else 5.0 + gap, places=6)

    def test_not_up_into_a_deck_of_its_own_layer_over_it(self):
        self.lines.append(np.c_[np.full(21, 6.0), np.arange(-40.0, 41.0, 4.0)])
        self.ends = self.ends + [(6, 7)]
        self.zs, self.solved = self.zs + [np.full(21, 10.5)], self.solved + [np.full(21, 19.0)]
        z = self.run_over()[0]              # (was raised to 9.5 m, 1 m under it)
        self.assertLessEqual(float(z.max()), 7.0 + 1e-9)

    def test_over_a_raised_deck_at_its_new_height(self):
        self.lines.append(np.c_[np.zeros(len(self.lines[0])), self.lines[0][:, 0]] + [30.0, 0.0])
        self.lines[1] = self.lines[1] + [30.0, 0.0]
        self.ends = self.ends + [(6, 7)]
        n = len(self.lines[3])
        self.zs, self.solved = self.zs + [np.full(n, 11.0)], self.solved + [np.full(n, 19.0)]
        for flip in (False, True):          # (in whichever order the parts come)
            o = [3, 1, 2, 0] if flip else [0, 1, 2, 3]
            out = roads._over_crossed([self.lines[k] for k in o], [self.zs[k] for k in o], [self.solved[k] for k in o],
                                      [8.0] * 4, [1.0] * 4, {(a, o.index(2)) for a in (o.index(0), o.index(3))},
                                      [self.ends[k] for k in o])
            low, high = out[o.index(0)], out[o.index(3)]
            k = int(np.argmin(np.abs(self.lines[0][:, 0] - 30.0)))
            self.assertGreaterEqual(float(high[len(high) // 2] - low[k]), roads.OBS_OVER_GAPS_M[-1] - 0.05)

    def test_not_raised_off_the_deck_it_forks_from(self):
        x = np.arange(0.0, 201.0, 4.0)
        self.lines = [np.c_[x, np.zeros(len(x))], np.c_[np.full(21, 70.0), np.arange(-40.0, 41.0, 4.0)],
                      np.c_[x, np.full(len(x), 100.0)], np.c_[x, x * 0.07]]      # (4 degrees apart: one surface for 110 m)
        self.zs = [np.full(len(x), 7.0), np.full(21, 5.0), np.full(len(x), 25.0), np.full(len(x), 7.0)]
        self.solved = [np.full(len(x), 13.0), self.zs[1], self.zs[2], np.full(len(x), 13.0)]
        self.ends = [(0, 1), (2, 3), (4, 5), (0, 6)]
        out = self.run_over()
        both = self.lines[3][:, 1] < 7.0
        self.assertLess(float(np.abs(out[0] - out[3])[both].max()), 0.31, "(was a wall of 2.5 m between the lanes)")


@unittest.skipUnless(NATIVE, "earthfast deck_blend")
class RejoinTest(unittest.TestCase):
    """After the lidar's overlap merge the parts of a deck meeting end to end meet at one height again (roads._rejoin):
    I-95's northbound link deck in downtown Richmond stepped 1.45 m at a joint of its own parts, a wall on every lane."""

    def test_parts_meet_at_their_joint(self):
        lines = [np.array([(-200.0, 0.0), (-100.0, 0.0), (0.0, 0.0)]), np.array([(0.0, 0.0), (100.0, 0.0), (200.0, 0.0)])]
        zs = [np.array([20.0, 25.0, 26.98]), np.array([28.43, 26.0, 20.0])]
        ends, deg = [(0, 1), (1, 2)], {0: 1, 1: 2, 2: 1}
        out = roads._rejoin(lines, zs, ends, deg)
        self.assertAlmostEqual(float(out[0][-1]), float(out[1][0]), places=6)
        self.assertAlmostEqual(float(out[0][-1]), (26.98 + 28.43) / 2, places=6)
        self.assertEqual((float(out[0][0]), float(out[1][-1])), (20.0, 20.0), "(free ends stay)")

    def test_meeting_parts_untouched(self):
        lines = [np.array([(-100.0, 0.0), (0.0, 0.0)]), np.array([(0.0, 0.0), (100.0, 0.0)])]
        zs = [np.array([20.0, 25.0]), np.array([25.0, 20.0])]
        self.assertIs(roads._rejoin(lines, zs, [(0, 1), (1, 2)], {0: 1, 1: 2, 2: 1}), zs)


@unittest.skipUnless(fast.AVAILABLE and getattr(fast._ef, "VERSION", 0) >= 110, "earthfast 110 (deck_pad)")
class JunctionPadTest(unittest.TestCase):
    """A street (ground, half 5.2 m) going north onto a bridge: a deck north (half 6.85) and a one-lane deck leaving
    north-east (half 1.75) from the joint (North Charles Street over I-83: the AI cut the corner onto the station's
    road over the motorway's cut)."""

    def pads(self, ne=True, box=(-50.0, -50.0, 50.0, 50.0), ground_z=22.0):
        Spec = type("S", (), {})
        def spec(w):
            s = Spec()
            s.width = w
            return s
        decks = [("north", spec(13.7), np.c_[np.zeros(11), np.linspace(0, 40, 11)], np.full(11, 22.0))]
        if ne:
            decks.append(("ne", spec(3.5), np.c_[np.linspace(0, 24, 11), np.linspace(0, 36, 11)], np.full(11, 22.0)))
        ground = [("street", spec(10.4), np.c_[np.zeros(11), np.linspace(-60, 0, 11)], None)]
        return roads.deck_pads(decks, ground, box, lambda xy: np.full(len(xy), ground_z))

    @staticmethod
    def inside(ring, x, y):
        k = len(ring)
        return all((ring[(i + 1) % k][0] - ring[i][0]) * (y - ring[i][1]) -
                   (ring[(i + 1) % k][1] - ring[i][1]) * (x - ring[i][0]) >= -1e-9 for i in range(k))

    def test_corner_paved(self):
        pads = self.pads()
        self.assertEqual(len(pads), 1)
        ring, centre = pads[0][:2]
        self.assertTrue(self.inside(ring, 6.0, 3.0), "the right turn's corner, outside both carriageways")
        self.assertTrue(self.inside(ring, 5.0, 8.0), "the wedge where the ramp leaves")
        self.assertFalse(self.inside(ring, 20.0, 0.0))
        np.testing.assert_allclose(centre, [0.0, 0.0, 22.0], atol=1e-9)

    def test_straight_joint_none(self):
        self.assertEqual(self.pads(ne=False), [], "a deck going on straight from the street: its abutment")

    def test_owned_by_one_tile(self):
        self.assertEqual(self.pads(box=(10.0, 10.0, 60.0, 60.0)), [])

    def test_mesh_faces_up_and_collides(self):
        import roadmesh
        ring, centre = self.pads()[0][:2]
        got = roadmesh.deck([], (0.0, 0.0, 0.0), pads=[(ring, centre)])
        P, T = got[0], got[1]
        top = T[: len(ring)]
        nrm = np.cross(P[top[:, 1]] - P[top[:, 0]], P[top[:, 2]] - P[top[:, 0]])
        self.assertTrue((nrm[:, 2] > 0).all(), "the top faces up")
        self.assertAlmostEqual(float(P[top[0, 0], 2]), 22.0 - roadmesh.PAD_DROP, places=6)

    def test_no_parapet_in_the_turn(self):
        """The decks' edges inside the pad get no parapet (the station road's began at the joint, in the turn's path,
        and the AI clipped its end); the pad reaches PAD_MARGIN_M past every carriageway."""
        pad = self.pads()[0]
        ne_right = np.c_[np.linspace(0, 6, 4), np.linspace(0, 9, 4)] + [1.75 * 0.832, -1.75 * 0.555]
        self.assertTrue(roads.pad_inside([pad], ne_right).all(), "the ramp's outer edge near the joint")
        self.assertFalse(roads.pad_inside([pad], np.array([[0.0, 40.0]])).any())
        ring = np.asarray(pad[0])[:, :2]
        d_street = np.abs(ring[:, 0])[ring[:, 1] < -2.0]       # (the street's arm: x from its line)
        self.assertGreaterEqual(float(d_street.min()), 5.2 + roads.PAD_MARGIN_M - 0.01)

    def test_rim_railing_over_a_drop_only(self):
        walls = self.pads(ground_z=15.0)[0][2]
        self.assertTrue(walls, "over the cut: a railing round the rim")
        pts = np.concatenate([w[0] for w in walls])
        # never across a carriageway leaving the pad
        for x, y in pts[:, :2]:
            self.assertFalse(abs(x) < 6.85 and y > 0 and y < 12, "not across the deck going north")
            self.assertFalse(abs(x) < 5.2 and y < 0, "not across the street")
        self.assertEqual(self.pads(ground_z=22.0)[0][2], [], "on level ground: none")


if __name__ == "__main__":
    unittest.main()
