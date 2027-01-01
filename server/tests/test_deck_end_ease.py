"""DECK_END_EASE (#131): a deck not measured leaves its abutment at the grade its ground road arrives with."""
import os
import sys
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import roads  # noqa: E402


def grade_at(line, z, a, b):
    s = np.r_[0.0, np.cumsum(np.hypot(*np.diff(np.asarray(line, float)[:, :2], axis=0).T))]
    return (np.interp(b, s, z) - np.interp(a, s, z)) / (b - a)


class DeckEndBendTest(unittest.TestCase):

    def test_bend_keeps_the_end_and_comes_back_to_nothing(self):
        t = np.arange(0.0, 300.0, 1.0)
        c = roads.deck_end_bend(t, -0.04, 40.0, 200.0)
        self.assertAlmostEqual(c[0], 0.0, places=9)
        self.assertAlmostEqual((c[1] - c[0]) / 1.0, -0.04, places=2)        # (the grade d more at the end)
        self.assertTrue(np.allclose(c[t >= 240.0], 0.0, atol=1e-9))
        self.assertAlmostEqual(float(c.min()), -0.8, places=2)              # (d L / 2 at L)
        self.assertLessEqual(float(np.diff(c).max()), 0.04 * 40.0 / 200.0 + 1e-9)   # (the tail's peak, |d| L / T)


class DeckEndEaseTest(unittest.TestCase):
    """A 300 m deck from an abutment at x = 0 up to a joint at x = 300: the road arrives level from the west, the deck
    climbs 5.7 % from its first metre (I-695's Key Bridge approach)."""

    LINE = np.c_[np.arange(0.0, 301.0, 4.0), np.zeros(76)]

    @staticmethod
    def ground(xy):
        xy = np.asarray(xy, np.float64).reshape(-1, 2)
        # (the road west of the end, water under the deck, the road going on east of x = 300 at the deck's grade)
        return np.where(xy[:, 0] <= 0.0, 7.8, np.where(xy[:, 0] >= 300.0, 7.8 + 0.057 * xy[:, 0], 0.0))

    def deck(self):
        return [7.8 + 0.057 * self.LINE[:, 0]]

    def test_the_deck_leaves_at_the_arriving_grade(self):
        got = roads.deck_end_ease([self.LINE], self.deck(), self.ground, speeds=[110.0])[0]
        self.assertAlmostEqual(float(got[0]), 7.8, places=9)               # (the end's height kept)
        self.assertLess(abs(grade_at(self.LINE, got, 0.0, 4.0)), 0.012)    # (was 5.7 %)
        self.assertLessEqual(np.abs(np.diff(got) / 4.0).max(), 0.057 + roads.DECK_END_EASE_TAIL_MAX + 1e-9)
        self.assertAlmostEqual(float(got[-1]), float(self.deck()[0][-1]), places=9)   # (the far end's height kept)

    def test_a_short_steep_ramp_gets_a_curve_at_its_foot(self):
        # (a ramp of Chicago's I-290: 67 m at 8.5 %, onto a level street; too short for the gentle tail)
        line = np.c_[np.arange(0.0, 69.0, 4.0), np.zeros(18)]
        z = [7.8 + 0.085 * line[:, 0]]

        def street(xy):
            xy = np.asarray(xy, np.float64).reshape(-1, 2)
            return np.where(xy[:, 0] >= 68.0, 7.8 + 0.085 * xy[:, 0], 7.8 - 0.06)
        with mock.patch.object(roads, "DECK_FOOT_ON", False):
            before = roads.deck_end_ease([line], z, street, speeds=[60.0])[0]
        got = roads.deck_end_ease([line], z, street, speeds=[60.0])[0]
        self.assertAlmostEqual(grade_at(line, before, 0.0, 4.0), 0.085, places=6)
        self.assertLess(grade_at(line, got, 0.0, 4.0), 0.035)
        self.assertLessEqual(np.diff(got).max() / 4.0, 0.085 + roads.DECK_FOOT_TAIL + 1e-9)
        self.assertEqual((float(got[0]), float(got[-1])), (float(z[0][0]), float(z[0][-1])))
        fast = roads.deck_end_ease([line], z, street, speeds=[90.0])[0]
        self.assertTrue(np.array_equal(fast, z[0]), "a fast road's as before")

    @staticmethod
    def ramp_ground(xy):
        # (#173: the approach climbs 2.07 m over 60 m on a cosine ramp, level where it meets the abutment at x = 0;
        # its last 12 m rise 1.65 % on average, the grade it arrives with is 0)
        xy = np.asarray(xy, np.float64).reshape(-1, 2)
        x = np.clip(xy[:, 0], -60.0, 0.0)
        west = 7.8 - 2.07 * (1.0 - np.cos(np.pi * x / 60.0)) / 2.0
        return np.where(xy[:, 0] <= 0.0, west, np.where(xy[:, 0] >= 300.0, 7.8 + 0.057 * xy[:, 0], 0.0))

    def test_the_deck_leaves_at_the_grade_of_the_ramp_where_it_meets_it(self):
        got = roads.deck_end_ease([self.LINE], self.deck(), self.ramp_ground, speeds=[110.0])[0]
        self.assertAlmostEqual(float(got[0]), 7.8, places=9)
        self.assertLess(abs(grade_at(self.LINE, got, 0.0, 4.0)), 0.008)    # (the 12 m chord's 1.65 %: a break at the joint)
        with mock.patch.object(roads, "_DECK_END_TANGENT_W", np.zeros((3, 7))):   # (a fit that strays: the chord)
            chord = roads.deck_end_ease([self.LINE], self.deck(), self.ramp_ground, speeds=[110.0])[0]
        self.assertGreater(grade_at(self.LINE, chord, 0.0, 4.0), 0.014)

    def test_off_switch_slow_road_and_small_change_keep_the_deck(self):
        with mock.patch.object(roads, "DECK_END_EASE_ON", False):
            self.assertTrue(np.array_equal(roads.deck_end_ease([self.LINE], self.deck(), self.ground,
                                                               speeds=[110.0])[0], self.deck()[0]))
        self.assertTrue(np.array_equal(roads.deck_end_ease([self.LINE], self.deck(), self.ground, speeds=[40.0])[0],
                                       self.deck()[0]))
        gentle = [7.8 + 0.015 * self.LINE[:, 0]]           # (1.5 % from a level road: as before)

        def ground(xy):
            xy = np.asarray(xy, np.float64).reshape(-1, 2)
            return np.where(xy[:, 0] <= 0.0, 7.8, np.where(xy[:, 0] >= 300.0, 7.8 + 0.015 * xy[:, 0], 0.0))
        self.assertTrue(np.array_equal(roads.deck_end_ease([self.LINE], gentle, ground, speeds=[110.0])[0],
                                       gentle[0]))

    def test_a_clearance_it_met_is_kept(self):
        # water under the deck 100 m from the end, held 5.3 m clear (+- DECK_ROAD_HALF): the deck met it, and still does
        deck = self.deck()
        zc = float(np.interp(100.0 - roads.DECK_ROAD_HALF, self.LINE[:, 0], deck[0])) - 5.3
        got = roads.deck_end_ease([self.LINE], deck, self.ground, [(0, 100.0, zc, 5.3)], speeds=[110.0])[0]
        near = np.abs(self.LINE[:, 0] - 100.0) <= roads.DECK_ROAD_HALF + 1e-9
        self.assertTrue((got[near] >= zc + 5.3 - 1e-6).all())
        self.assertLess(grade_at(self.LINE, got, 0.0, 4.0), 0.057 - 0.01)      # (eased all the same, shorter)

    def test_a_joint_is_not_an_abutment(self):
        # the same part with another deck going on from its west end: no ground road arrives there
        west = np.c_[np.arange(-100.0, 1.0, 4.0), np.zeros(26)]
        lines = [west, self.LINE]
        zs = [7.8 + 0.0 * west[:, 0], self.deck()[0]]
        got = roads.deck_end_ease(lines, zs, self.ground, speeds=[110.0, 110.0])
        self.assertTrue(np.array_equal(got[1], zs[1]))


class DeckEndRoomTest(unittest.TestCase):
    """deck_end_room (#181): I-581 in Roanoke, 339 m over rail yards 10 m down, a siding and a street 5 m down 12 - 30 m from
    its abutments."""
    LINE = [np.c_[np.linspace(0.0, 339.0, 86), np.zeros(86)]]

    @staticmethod
    def ground(xy):
        return np.where((np.asarray(xy)[:, 0] > 1.0) & (np.asarray(xy)[:, 0] < 338.0), 280.0, 290.0)

    def crossings(self):
        c = roads.RoadClear(7.6)
        return [(0, 30.0, 285.1, 7.6), (0, 327.0, 284.3, c), (0, 170.0, 279.9, c), (0, 160.0, 285.0, c)]

    def test_a_fast_deck_climbs_from_its_end_in_comfort(self):
        got = roads.deck_end_room(self.LINE, self.crossings(), self.ground, 1.5, [110.0])
        r = (110.0 / 3.6) ** 2 / roads.DECK_END_ROOM_G
        self.assertAlmostEqual(got[0][2] + got[0][3], 290.0 + (30.0 - roads.DECK_ROAD_HALF) ** 2 / (2 * r), places=6)
        self.assertAlmostEqual(got[1][2] + got[1][3], 290.0, places=6, msg="its near side is over the end")
        self.assertIsInstance(got[1][3], roads.RoadClear)
        self.assertNotIsInstance(got[0][3], roads.RoadClear)
        self.assertEqual(got[2:], self.crossings()[2:], "far from the ends: their whole clearance")
        z = roads.deck_profile(self.LINE, self.ground, got[:3], clear=7.6, levels=[1.0], widths=[18.0])[0]
        self.assertLess(np.abs(np.diff(z) / np.diff(self.LINE[0][:, 0])).max(), 0.025)
        z = roads.deck_profile(self.LINE, self.ground, self.crossings()[:3], clear=7.6, levels=[1.0], widths=[18.0])[0]
        self.assertGreater(np.abs(np.diff(z) / np.diff(self.LINE[0][:, 0])).max(), 0.04, "(as it was)")

    def test_a_short_deck_over_a_road_near_its_end(self):
        """I-581 by 37.27709,-79.93636: 102 m, a siding 28 m and a street 48 m from the end, 6 m down: it rose 5.6 %."""
        line = [np.c_[np.linspace(0.0, 102.0, 52), np.zeros(52)]]
        g = lambda xy: np.where(np.asarray(xy)[:, 0] < 1.0, 286.0, np.where(np.asarray(xy)[:, 0] > 101.0, 288.0, 280.7))
        c = [(0, 48.0, 280.7, 7.6), (0, 28.0, 280.7, 7.6)]
        steep = lambda c: np.abs(np.diff(roads.deck_profile(line, g, c, clear=7.6, levels=[1.0], widths=[18.0])[0]) / 2.0).max()
        self.assertLess(steep(roads.deck_end_room(line, c, g, 1.5, [110.0])), 0.045)
        self.assertGreater(steep(c), 0.05, "(as it was)")

    def test_a_car_still_fits_under_it(self):
        got = roads.deck_end_room(self.LINE, [(0, 20.0, 289.0, roads.RoadClear(7.6))], self.ground, 1.5, [110.0])
        self.assertAlmostEqual(got[0][3], 1.5 + roads.DECK_END_ROOM_HEAD, places=6)
        low = [(0, 20.0, 289.0, roads.RoadClear(4.0))]
        self.assertEqual(roads.deck_end_room(self.LINE, low, self.ground, 1.5, [110.0]), low, "never raised")

    def test_slow_roads_joints_and_the_switch_keep_it(self):
        c = self.crossings()
        self.assertEqual(roads.deck_end_room(self.LINE, c, self.ground, 1.5, [60.0]), c)
        self.assertEqual(roads.deck_end_room(self.LINE, c, self.ground, 1.5, [None]), c)
        two = [self.LINE[0], np.c_[np.linspace(339.0, 700.0, 50), np.zeros(50)]]
        got = roads.deck_end_room(two, c, self.ground, 1.5, [110.0, 110.0])
        self.assertEqual(got[1], c[1], "a joint of decks is no abutment")
        self.assertNotEqual(got[0], c[0])
        with mock.patch.object(roads, "DECK_END_ROOM_ON", False):
            self.assertEqual(roads.deck_end_room(self.LINE, c, self.ground, 1.5, [110.0]), c)


class DeckEndKeptTest(unittest.TestCase):
    """deck_end_kept: an ease is put back where parts overlapping in plan do not keep what they had."""

    LINE = DeckEndEaseTest.LINE
    ground = staticmethod(DeckEndEaseTest.ground)

    def deck(self):
        return 7.8 + 0.057 * self.LINE[:, 0]

    def beside(self, dy):
        return self.LINE + np.r_[0.0, dy]

    def test_overlapping_parts_of_one_level_stay_at_one_height(self):
        # (two parts 3 m apart, 8 m wide, merged at one height; one of them eased alone: the guard puts it back)
        lines = [self.LINE, self.beside(3.0)]
        zs = [self.deck(), self.deck()]
        loose = roads.deck_end_ease(lines, zs, self.ground, speeds=[110.0, 40.0])
        self.assertGreater(np.abs(loose[0] - loose[1]).max(), 0.5)        # (without the widths: torn apart)
        got = roads.deck_end_kept(lines, zs, [loose[0], zs[1]], [8.0, 8.0], [0, 0])
        self.assertTrue(np.array_equal(got[0], zs[0]))
        # (through deck_end_ease they are one group, eased together: still at one height)
        got = roads.deck_end_ease(lines, zs, self.ground, speeds=[110.0, 40.0], widths=[8.0, 8.0], levels=[0, 0])
        self.assertLessEqual(np.abs(got[0] - got[1]).max(), roads.DECK_END_EASE_SAME_M + 1e-9)

    def test_overlapping_parts_eased_alike_keep_the_ease(self):
        lines = [self.LINE, self.beside(3.0)]
        zs = [self.deck(), self.deck()]
        got = roads.deck_end_ease(lines, zs, self.ground, speeds=[110.0, 110.0], widths=[8.0, 8.0], levels=[0, 0])
        self.assertLess(abs(grade_at(self.LINE, got[0], 0.0, 4.0)), 0.012)
        self.assertLessEqual(np.abs(got[0] - got[1]).max(), 1e-9)

    def test_overlapping_parts_apart_in_height_already_keep_the_ease_with_the_twin_rule_off(self):
        # (twin decks whose widths reach over each other, 0.5 m apart in height, never merged: Roanoke's I-581 pair)
        lines = [self.LINE, self.beside(3.0)]
        zs = [self.deck(), self.deck() + 0.5]
        with mock.patch.object(roads, "DECK_END_TWIN_LEVEL", False):
            got = roads.deck_end_ease(lines, zs, self.ground, speeds=[110.0, 40.0], widths=[8.0, 8.0], levels=[0, 0])
        self.assertLess(abs(grade_at(self.LINE, got[0], 0.0, 4.0)), 0.012)
        self.assertTrue(np.array_equal(got[1], zs[1]))

    def test_a_twin_is_not_eased_away_from_its_partner(self):
        # (the twin beside it held where it is (here: too slow to ease; in Roanoke a clearance under it): the eased one
        # stood 0.39 m off it where they had been 0.14 m apart, #180; now it eases only as far as keeps them so,
        # here not at all: lowered 2 cm is all the gap may grow)
        lines = [self.LINE, self.beside(3.0)]
        zs = [self.deck(), self.deck() + 0.14]
        got = roads.deck_end_ease(lines, zs, self.ground, speeds=[110.0, 40.0], widths=[8.0, 8.0], levels=[0, 0])
        self.assertTrue(np.array_equal(got[1], zs[1]))
        self.assertLessEqual(np.abs(got[0] - got[1]).max(), 0.14 + roads.DECK_END_EASE_SAME_M + 1e-6)
        with mock.patch.object(roads, "DECK_END_TWIN_LEVEL", False):
            off = roads.deck_end_ease(lines, zs, self.ground, speeds=[110.0, 40.0], widths=[8.0, 8.0], levels=[0, 0])
        self.assertGreater(np.abs(off[0] - off[1]).max(), 0.3)  # (without the rule: eased apart)

    def test_a_short_twin_has_no_step_in_its_middle(self):
        # (the eases of both ends meeting in the middle, one end's held back by a partner: one factor for the whole part)
        x = np.arange(0.0, 41.0, 2.0)
        a = np.c_[x, np.zeros(len(x))]
        b = np.c_[x[x <= 16.0], np.full(int((x <= 16.0).sum()), 3.0)]       # (beside the first half only)
        before = [np.zeros(len(a)), np.full(len(b), 0.14)]
        out = [np.full(len(a), -0.3), before[1].copy()]
        roads._deck_end_twins([a, b], before, out, {0}, [8.0, 8.0], [0, 0])
        self.assertLessEqual(float(np.abs(np.diff(out[0])).max()), 1e-9)
        self.assertLessEqual(float(np.abs(out[0]).max()), roads.DECK_END_EASE_SAME_M + 1e-6)

    def test_parts_apart_in_plan_are_eased_alone(self):
        lines = [self.LINE, self.beside(30.0)]
        zs = [self.deck(), self.deck()]
        got = roads.deck_end_ease(lines, zs, self.ground, speeds=[110.0, 40.0], widths=[8.0, 8.0], levels=[0, 0])
        self.assertLess(abs(grade_at(self.LINE, got[0], 0.0, 4.0)), 0.012)
        self.assertTrue(np.array_equal(got[1], zs[1]))

    def test_a_deck_over_another_keeps_its_clearance(self):
        # (an upper roadway 5 m over a lower one from x = 100 on, the lower road's clearance 4.9 m: an ease of the upper
        # would take up to ~0.8 m of it)
        lower = self.LINE[self.LINE[:, 0] >= 100.0]
        lines = [self.LINE, lower]
        zs = [self.deck(), 7.8 + 0.057 * lower[:, 0] - 5.0]
        loose = roads.deck_end_ease(lines, zs, self.ground, speeds=[110.0, 40.0])
        gap = lambda z: z[0][self.LINE[:, 0] >= 100.0] - z[1]           # noqa: E731
        self.assertLess(gap(loose).min(), 4.9 - 0.1)                      # (without the levels: under its clearance)
        got = roads.deck_end_ease(lines, zs, self.ground, speeds=[110.0, 40.0], widths=[8.0, 8.0], levels=[1, 0],
                                  level_clear=[None, 4.9])
        self.assertGreaterEqual(gap(got).min(), 4.9 - 1e-6)

    def test_a_clearance_short_already_gets_no_shorter_and_room_to_spare_keeps_the_ease(self):
        lower = self.LINE[self.LINE[:, 0] >= 100.0]
        lines = [self.LINE, lower]
        gap = lambda z: z[0][self.LINE[:, 0] >= 100.0] - z[1]           # noqa: E731
        short = [self.deck(), 7.8 + 0.057 * lower[:, 0] - 4.0]          # (4 m where 4.9 is asked)
        got = roads.deck_end_ease(lines, short, self.ground, speeds=[110.0, 40.0], widths=[8.0, 8.0],
                                  levels=[1, 0], level_clear=[None, 4.9])
        self.assertGreaterEqual(gap(got).min(), 4.0 - 1e-6)
        roomy = [self.deck(), 7.8 + 0.057 * lower[:, 0] - 8.0]
        got = roads.deck_end_ease(lines, roomy, self.ground, speeds=[110.0, 40.0], widths=[8.0, 8.0],
                                  levels=[1, 0], level_clear=[None, 4.9])
        self.assertLess(abs(grade_at(self.LINE, got[0], 0.0, 4.0)), 0.012)
        self.assertGreaterEqual(gap(got).min(), 4.9 - 1e-6)


class DeckEndGroupTest(unittest.TestCase):
    """Parts merged to one surface that share an abutment end are eased together (#131 b): one bend along the group,
    taken by every part at the same station, so they stay as merged."""

    LINE = DeckEndEaseTest.LINE
    ground = staticmethod(DeckEndEaseTest.ground)

    @staticmethod
    def deck(x):
        return 7.8 + 0.057 * np.asarray(x, np.float64)

    def twins(self, west=0.0, first=0.0):
        a = self.LINE
        xb = np.r_[west, np.arange(first, 301.0, 4.0)] if west < 0.0 else self.LINE[:, 0]
        b = np.c_[xb, np.full(len(xb), 3.0)][::-1]                  # (the other direction, 3 m beside)
        return [a, b], [self.deck(a[:, 0]), self.deck(b[:, 0]) + 0.01]

    def ground_b(self, west):
        def g(xy):
            xy = np.asarray(xy, np.float64).reshape(-1, 2)
            return np.where(xy[:, 0] <= west, 7.8 + 0.057 * west, np.where(xy[:, 0] >= 300.0, 7.8 + 0.057 * xy[:, 0], 0.0))
        return g

    @staticmethod
    def apart(lines, zs):
        """|height a - height b| at each of a's points, b's height at the foot on b's line."""
        a, b = (np.asarray(ln, np.float64)[:, :2] for ln in lines)
        ia, sb, tb = roads._deck_end_feet(a, b, 8.0)
        zb = zs[1][sb] + tb * (zs[1][sb + 1] - zs[1][sb])
        return np.abs(zs[0][ia] - zb)

    def ease(self, lines, zs, ground=None, speeds=(110.0, 110.0)):
        return roads.deck_end_ease(lines, zs, ground or self.ground, speeds=list(speeds), widths=[8.0] * len(lines),
                                   levels=[0] * len(lines))

    @staticmethod
    def ground_two(xy):
        # (a's road arrives level, b's (y = 3) climbing 1 %: their eases alone differ by 1 % and tear them apart)
        xy = np.asarray(xy, np.float64).reshape(-1, 2)
        west = np.where(xy[:, 1] > 1.5, 7.8 + 0.01 * xy[:, 0], 7.8)
        return np.where(xy[:, 0] <= 0.0, west, np.where(xy[:, 0] >= 300.0, 7.8 + 0.057 * xy[:, 0], 0.0))

    def test_twins_sharing_an_end_are_eased_together_and_stay_merged(self):
        lines, zs = self.twins()
        got = self.ease(lines, zs, ground=self.ground_two)
        self.assertLess(abs(grade_at(lines[0], got[0], 0.0, 4.0)), 0.012)                  # (both eased: was 5.7 %)
        self.assertLess(abs(grade_at(lines[1][::-1], got[1][::-1], 0.0, 4.0)), 0.012)
        self.assertAlmostEqual(float(got[0][0]), float(zs[0][0]), places=9)                 # (the ends kept)
        self.assertAlmostEqual(float(got[1][-1]), float(zs[1][-1]), places=9)
        self.assertLessEqual(float(np.abs(self.apart(lines, got) - self.apart(lines, zs)).max()), 0.02 + 1e-9)

    def test_twins_whose_ends_are_apart_along_the_road_stay_merged(self):
        lines, zs = self.twins(west=-4.0)                   # (b's abutment 4 m further out, on a's 4 m grid)
        got = self.ease(lines, zs, ground=self.ground_b(-4.0))
        self.assertAlmostEqual(float(got[0][0]), float(zs[0][0]), places=9)
        self.assertAlmostEqual(float(got[1][-1]), float(zs[1][-1]), places=9)
        self.assertLessEqual(float(np.abs(self.apart(lines, got) - self.apart(lines, zs)).max()), 0.02 + 1e-9)
        self.assertLess(abs(grade_at(lines[0], got[0], 0.0, 4.0)), 0.02)                   # (a eased from its end: the mean d)

    def test_twins_with_vertices_apart_at_the_end_are_never_left_apart(self):
        # (b's end 2 m out, its next vertex 4 m past a's end: the bend's start lies inside b's first segment, whose
        # straight surface would be 7 cm off a's end; then the group is put back)
        lines, zs = self.twins(west=-2.0, first=4.0)
        got = self.ease(lines, zs, ground=self.ground_b(-2.0))
        self.assertLessEqual(float(np.abs(self.apart(lines, got) - self.apart(lines, zs)).max()), 0.02 + 1e-9)
        self.assertAlmostEqual(float(got[1][-1]), float(zs[1][-1]), places=9)

    def test_the_same_whatever_order_or_direction_the_parts_come_in(self):
        lines, zs = self.twins()
        got = self.ease(lines, zs, ground=self.ground_two)
        self.assertGreater(float(np.abs(got[0] - zs[0]).max()), 0.1)                       # (eased at all)
        swapped = self.ease(lines[::-1], zs[::-1], ground=self.ground_two)
        self.assertTrue(np.array_equal(swapped[0], got[1]) and np.array_equal(swapped[1], got[0]))
        flipped = self.ease([lines[0][::-1], lines[1]], [zs[0][::-1], zs[1]], ground=self.ground_two)
        self.assertTrue(np.allclose(flipped[0][::-1], got[0], atol=1e-9, rtol=0.0))
        self.assertTrue(np.allclose(flipped[1], got[1], atol=1e-9, rtol=0.0))

    def test_a_ramp_on_the_surface_away_from_the_end_is_never_left_apart(self):
        # (I-83 in Baltimore: a ramp on the deck's surface from x = 60 to 160, its own abutment at x = 60 in the bend)
        ramp = np.c_[np.arange(60.0, 161.0, 4.0), np.full(26, 2.0)]
        lines = [self.LINE, ramp]
        zs = [self.deck(self.LINE[:, 0]), self.deck(ramp[:, 0])]
        got = self.ease(lines, zs)
        self.assertLessEqual(float(np.abs(self.apart(lines, got) - self.apart(lines, zs)).max()), 0.02 + 1e-9)
        self.assertAlmostEqual(float(got[1][0]), float(zs[1][0]), places=9)                # (its abutment kept)


if __name__ == "__main__":
    unittest.main()
