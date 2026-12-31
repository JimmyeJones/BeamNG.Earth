"""KyzoFox 1.5.4: overpass approach ramps (grading.bridge_lifts / approach_add / Grader._lift_approaches): a
short bridge over an interstate on flat ground gets its approach roads graded up so its deck clears the lanes (trucks
hit the I-20 overpass near Temple, GA: ~2.5 m over the lanes, 2026-10-19)."""
import math
import os
import sys
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import grading  # noqa: E402
import mapcells  # noqa: E402
import roads  # noqa: E402
from test_roads import features, FRAME  # noqa: E402
from test_grading import FakeMD  # noqa: E402

FLAT = 10.0


def flat_elev(la, lo):
    return np.full(np.shape(la), FLAT)


def overpass():
    """A secondary road east-west over x = -400..400, a bridge over x = -35..35, crossing a divided motorway (two
    carriageways north-south at x = -12 and x = +12)."""
    a, b = (400 - 35) / 800, (400 + 35) / 800
    return features([[(-400, 0), (400, 0)], [(-12, -500), (-12, 500)], [(12, 500), (12, -500)]],
                    ["secondary", "motorway", "motorway"], flags=[(0, "is_bridge", a, b)],
                    ids=["cross", "i20n", "i20s"])


class BridgeLiftsTest(unittest.TestCase):
    def test_both_abutments_raised_to_clearance(self):
        line = np.c_[np.linspace(-35, 35, 36), np.zeros(36)]
        ground = [np.array([[-12.0, -500], [-12, 500]]), np.array([[12.0, 500], [12, -500]])]
        out = grading.bridge_lifts(line, [line], ground, lambda xy: np.full(len(xy), FLAT))
        self.assertEqual(len(out), 2)
        clear = roads.deck_road_clear(roads.deck_depth(roads.geom_span([line])))     # (its span's deck depth)
        for _xy, lift in out:
            self.assertGreaterEqual(lift, clear)
            self.assertLessEqual(lift, clear + grading.APPROACH_MARGIN_M + 1e-9)

    def test_nothing_under_nothing_raised(self):
        line = np.c_[np.linspace(-35, 35, 36), np.zeros(36)]
        self.assertEqual(grading.bridge_lifts(line, [line], [], lambda xy: np.full(len(xy), FLAT)), [])

    def test_ground_already_high_enough(self):
        # Lidar already contains embankments above the current structural clearance.
        line = np.c_[np.linspace(-35, 35, 36), np.zeros(36)]
        ground = [np.array([[-12.0, -500], [-12, 500]])]
        high = roads.DECK_ROAD_CLEAR + grading.APPROACH_MARGIN_M + 0.2
        z = lambda xy: np.where(np.abs(xy[:, 0]) > 30, FLAT + high, FLAT)     # noqa: E731
        self.assertEqual(grading.bridge_lifts(line, [line], ground, z), [])

    def test_junction_at_grade_and_chained_ends_left(self):
        line = np.c_[np.linspace(0, 70, 36), np.zeros(36)]
        at_end = [np.array([[3.0, -50], [3, 50]])]           # a cross street 3 m from the end: at grade
        self.assertEqual(grading.bridge_lifts(line, [line], at_end, lambda xy: np.full(len(xy), FLAT)), [])
        nxt = np.c_[np.linspace(70, 200, 20), np.zeros(20)]     # the deck goes on at x = 70: no abutment there
        under = [np.array([[60.0, -50], [60, 50]])]
        out = grading.bridge_lifts(line, [line, nxt], under, lambda xy: np.full(len(xy), FLAT))
        self.assertEqual(len(out), 1)
        self.assertAlmostEqual(float(out[0][0][0]), 0.0)

    def test_junction_at_grade_near_the_abutment(self):
        # (a road meeting a deck 10 m from its free end where the deck cannot get roads.AT_GRADE_M over it is the
        # junction the deck profile treats at grade: no approach fill on its account. A track sharing a bridge's
        # mapped node came under an end skewed onto that junction and the fill rose 8 m over its own ground)
        line = np.c_[np.linspace(0, 70, 36), np.zeros(36)]
        near = [np.array([[10.0, -50], [10, 50]])]
        flat = lambda xy: np.full(len(xy), FLAT)        # noqa: E731
        self.assertEqual(grading.bridge_lifts(line, [line], near, flat), [])
        # (the same crossing, low enough under the deck for the deck to clear it, is still a road under it)
        low = lambda xy: np.where(np.abs(xy[:, 0] - 10.0) < 4.0, FLAT - 5.0, FLAT)     # noqa: E731
        out = grading.bridge_lifts(line, [line], near, low)
        self.assertEqual(len(out), 2)

    def test_short_part_of_a_chain_raises_its_free_end(self):
        # (GitHub #306, BR-343 at Teresina: the deck carried 5 m onto the road joined at its end; that short part no
        # road crosses under must still raise its free end for the carriageways under the rest of the chain, or the
        # whole deck sat ~4.5 m low)
        deck = np.c_[np.linspace(0, 34, 18), np.zeros(18)]
        stub = np.c_[np.linspace(-5, 0, 3), np.zeros(3)]            # joined at x = 0, free at x = -5
        under = [np.array([[8.0, -50], [8, 50]]), np.array([[14.0, 50], [14, -50]])]
        out = grading.bridge_lifts(stub, [deck, stub], under, lambda xy: np.full(len(xy), FLAT), chain=[deck])
        self.assertEqual(len(out), 1)
        self.assertAlmostEqual(float(out[0][0][0]), -5.0)
        self.assertGreaterEqual(out[0][1], roads.deck_road_clear(roads.deck_depth(roads.geom_span([stub, deck]))))
        # alone (no chain), a short part is no abutment of a span
        self.assertEqual(grading.bridge_lifts(stub, [stub], under, lambda xy: np.full(len(xy), FLAT)), [])

    def test_railway_by_the_end_still_counts(self):
        # (a track 3 m from an abutment is still crossed over: a road deck never meets a railway at grade, GitHub #324)
        line = np.c_[np.linspace(0, 70, 36), np.zeros(36)]
        track = [np.array([[3.0, -50], [3, 50]])]
        out = grading.bridge_lifts(line, [line], [], lambda xy: np.full(len(xy), FLAT), rail_lines=track)
        self.assertEqual(len(out), 2)
        near = [lift for end, lift in out if end[0] < 1][0]
        clear = roads.deck_road_clear(roads.deck_depth(roads.geom_span([line])))     # (its depth from its span)
        self.assertAlmostEqual(near, clear + grading.APPROACH_MARGIN_M, places=6)

    def test_deck_in_the_elevation_read_beside_it(self):
        # (GitHub #1077, the A-334 at Albox: the elevation keeps the overpass's deck, a band at the abutments' height
        # across the motorway's cut. Read on the crossing, the motorway stood 7 m over its cut and the abutments were
        # raised 8 m; read beside the deck, as the motorway's own plan reads it, the deck clears the cut as it is)
        line = np.c_[np.linspace(-35, 35, 36), np.zeros(36)]
        ground = [np.array([[-12.0, -500], [-12, 500]]), np.array([[12.0, 500], [12, -500]])]
        cut = FLAT - 8.0

        def z(xy):          # (a cut 30 m wide under the deck, the deck 8 m wide at the ground's height)
            out = np.where(np.abs(xy[:, 0]) < 30.0, cut, FLAT)
            return np.where((np.abs(xy[:, 1]) <= 4.0) & (np.abs(xy[:, 0]) < 30.0), FLAT, out)
        on_deck = grading.bridge_lifts(line, [line], ground, z)
        self.assertEqual(len(on_deck), 2)                   # (the old reading: the cut taken for the deck's height)
        self.assertGreater(min(lift for _e, lift in on_deck), 5.0)
        self.assertEqual(grading.bridge_lifts(line, [line], ground, z, half=4.0), [])
        # (a real road under at the ground's height is still cleared: nothing beside the deck to read lower)
        flat = lambda xy: np.full(len(xy), FLAT)        # noqa: E731
        self.assertEqual(len(grading.bridge_lifts(line, [line], ground, flat, half=4.0)), 2)

    def test_ground_under_deck_never_higher(self):
        deck = np.c_[np.linspace(-35, 35, 36), np.zeros(36)]
        road = np.array([[0.0, -100], [0, 100]])
        hump = lambda xy: np.where(np.abs(xy[:, 1]) < 30.0, FLAT - 3.0, FLAT)       # noqa: E731 (a dip under it)
        got = grading.ground_under_deck(deck, 4.0, [(np.array([0.0, 0.0]), road)], hump)
        self.assertAlmostEqual(float(got[0]), FLAT - 3.0)
        band = lambda xy: np.where(np.abs(xy[:, 1]) <= 4.0, FLAT + 6.0, FLAT)       # noqa: E731 (the deck)
        got = grading.ground_under_deck(deck, 4.0, [(np.array([0.0, 0.0]), road)], band)
        self.assertAlmostEqual(float(got[0]), FLAT)

    def test_long_viaduct_not_raised(self):
        line = np.c_[np.linspace(-400, 400, 201), np.zeros(201)]
        ground = [np.array([[0.0, -50], [0, 50]])]               # a street under the middle of an 800 m viaduct
        self.assertEqual(grading.bridge_lifts(line, [line], ground, lambda xy: np.full(len(xy), FLAT)), [])


class ApproachAddTest(unittest.TestCase):
    def test_ramp_shape_along_the_road(self):
        xy = np.c_[np.arange(-35.0, -400.1, -4.0), np.zeros(92)]
        add = grading.approach_add(xy, False, 7.8, 5.0)
        self.assertIsNotNone(add)
        self.assertAlmostEqual(float(add[0]), 7.8, places=6)
        self.assertLess(float(add[-1]), 1e-6, "back on the ground at the ramp's foot")
        self.assertLessEqual(np.abs(np.diff(add) / 4.0).max(), grading.APPROACH_GRADE * 1.01)
        rev = grading.approach_add(xy[::-1], True, 7.8, 5.0)
        np.testing.assert_allclose(rev[::-1], add)

    def test_follows_the_road_not_the_crow(self):
        # a road that turns back past the abutment: 10 m away in a straight line, 300 m along the road
        a = np.c_[np.zeros(38), np.arange(0.0, 150.1, 4.0)]
        b = np.c_[np.full(38, 10.0), np.arange(150.0, -0.1, -4.0)]
        xy = np.r_[a, b]
        add = grading.approach_add(xy, False, 7.8, 4.0)
        self.assertLess(float(add[-1]), 1e-6, "its far end is not raised though it passes the abutment")

    def test_fill_kept_off_the_road_beside(self):
        # a ramp running 14 m beside a motorway: its fill slope may not reach it
        xy = np.c_[np.arange(0.0, 300.1, 4.0), np.full(76, 14.0)]
        mot = [(np.array([[-100.0, 0.0], [400.0, 0.0]]), 7.0)]
        add = grading.approach_add(xy, False, 7.8, 4.0, mot)
        self.assertLessEqual(float(add.max()), 1.0 + 1e-9, "14 m apart: 7 + 4 + 1 m of gap leave 2 m: a 1 m fill")
        xy2 = xy + np.array([0.0, 30.0])
        add2 = grading.approach_add(xy2, False, 7.8, 4.0, mot)
        cap = (44.0 - 4.0 - 7.0 - grading.APPROACH_GAP_M) / grading.SLOPE_RUN
        self.assertAlmostEqual(float(add2.max()), min(7.8, cap), places=6)

    def test_side_road_lowers_the_ramp_gently(self):
        # a side road joining 40 m from the abutment caps the ramp to nothing there: it falls to it at
        # APPROACH_CAP_GRADE, not in one step (a 3 m drop in 8 m north of the I-20 bridge near Temple, GA)
        xy = np.c_[np.arange(0.0, 200.1, 4.0), np.zeros(51)]
        side = [(np.array([[40.0, 5.0], [40.0, 200.0]]), 3.0)]
        add = grading.approach_add(xy, False, 3.7, 4.0, side)
        self.assertLessEqual(np.abs(np.diff(add) / 4.0).max(), grading.APPROACH_CAP_GRADE + 1e-9)
        self.assertLess(float(add[10]), 0.5, "low where the side road joins")
        self.assertGreater(float(add[0]), 3.0, "the abutment still raised")

    def test_fill_to_a_surface_not_an_offset(self):
        # a diverging diamond's crossover: 25 m from a junction raised 9.9 m over a pond to the next junction, 8.6 m up
        # the bank (Wesley Chapel, GitHub #1043): never over the raised end's height, offset on top of the bank as before
        xy = np.c_[np.zeros(11), np.arange(0.0, 25.1, 2.5)]
        z = 26.0 + np.arange(11) * 0.86
        off = grading.approach_add(xy, False, 9.9, 4.0)
        fill = grading.approach_add(xy, False, 9.9, 4.0, fill_z=z)
        self.assertAlmostEqual(float(fill[0]), 9.9, places=6)
        self.assertGreater(float(off[-1] + z[-1]), 26.0 + 9.9 + 7.0, "(as an offset it stood 18 m over the pond)")
        self.assertLessEqual(float((fill + z).max()), 26.0 + 9.9 + 1e-9)
        down = 26.0 - np.arange(11) * 0.3          # a road falling away from its raised end: the offset, as before
        np.testing.assert_allclose(grading.approach_add(xy, False, 9.9, 4.0, fill_z=down), off)


class UnderDeckReachTest(unittest.TestCase):
    def test_a_deck_climbs_from_its_ends_for_the_dips_under_it(self):
        import fast
        reach = fast._ef.under_deck_reach
        # (ends 35 m and 37 m, 96 m long; the crossing 34 m from the lower end, its corridor +-8 m)
        straight = reach(35.0, 37.0, 96.0, 26.0, 42.0, roads.DECK_GRADE, grading.APPROACH_FLAT_M, False)
        self.assertAlmostEqual(straight, 35.0 + 2.0 * 26.0 / 96.0, places=9)
        self.assertAlmostEqual(reach(35.0, 37.0, 96.0, 26.0, 42.0, roads.DECK_GRADE, grading.APPROACH_FLAT_M, True),
                               straight, places=9, msg="the straight line is higher there already")
        # (level ends, the crossing in the middle: it climbs from both, the corridor's lowest point counts)
        climbed = reach(35.0, 35.0, 96.0, 40.0, 56.0, roads.DECK_GRADE, grading.APPROACH_FLAT_M, True)
        self.assertAlmostEqual(climbed, 35.0 + roads.DECK_GRADE * (40.0 - grading.APPROACH_FLAT_M), places=9)
        # a short deck: within both ends' flat run it is the straight line
        self.assertAlmostEqual(reach(35.0, 35.5, 30.0, 10.0, 20.0, roads.DECK_GRADE, grading.APPROACH_FLAT_M, True),
                               35.0 + 0.5 * 10.0 / 30.0, places=9)

    def test_junction_arm_raise_is_a_height(self):
        import fast
        jar = fast._ef.junction_arm_raise
        args = (grading.APPROACH_GRADE, grading.APPROACH_MIN_RUN, grading.APPROACH_MAX_RUN, grading.APPROACH_MIN_LIFT)
        one = (np.array([9.9]), np.array([8.0]), np.array([26.0]), np.array([26.0]))     # (lift, stub, z_b, z_far)
        level = jar(*one, 26.0, *args)
        up = jar(*one, 34.6, *args)
        down = jar(*one, 20.0, *args)
        self.assertAlmostEqual(up[0], level[0] - 8.6, places=9, msg="an arm end 8.6 m higher: only to the junction")
        self.assertAlmostEqual(down[0], level[0], places=9, msg="a lower arm end: the ramp's offset, as before")
        self.assertIsNone(jar(*one, 36.0, *args))
        # an abutment mapped down in a cut (Vienna's S1 under Rautenweg): the stub's climb out of it is taken off
        cut = jar(np.array([10.0]), np.array([10.0]), np.array([153.9]), np.array([160.5]), 160.5, *args)
        flat = jar(np.array([10.0]), np.array([10.0]), np.array([160.5]), np.array([160.5]), 160.5, *args)
        self.assertAlmostEqual(cut[0], flat[0] - 6.6, places=9)


class OverpassIntegrationTest(unittest.TestCase):
    def deck_over_lanes(self, on):
        old = grading.APPROACH_ON
        grading.APPROACH_ON = on
        try:
            f = overpass()
            g = grading.Grader(FRAME, FakeMD(f), flat_elev)

            def elev(la, lo):
                return g.apply(la, lo, flat_elev(la, lo), grading.ROAD_LIFT)
            bp = roads.BridgeProfiles(FRAME, lambda key: f, elev)
            parts = bp.parts([f], (-100, -100, 100, 100))
            self.assertEqual(len(parts), 1)
            _fid, _spec, xy, z, _lon = parts[0]
            s = np.r_[0.0, np.cumsum(np.hypot(*np.diff(np.asarray(xy)[:, :2], axis=0).T))]
            at = [float(np.interp(x, np.asarray(xy)[:, 0], s)) for x in (-12.0, 12.0)]
            lanes = elev(*FRAME.enu_to_geodetic(np.array([-12.0, 12.0]), np.array([0.0, 0.0]), 0.0)[:2])
            # and the approach road 100 m out: on its ramp, not a wall
            ramp = elev(*FRAME.enu_to_geodetic(np.array([-135.0, -137.0]), np.array([0.0, 0.0]), 0.0)[:2])
            self.lanes = lanes - 10.0
            return np.interp(at, s, z) - lanes, abs(ramp[1] - ramp[0]) / 2.0
        finally:
            grading.APPROACH_ON = old

    def test_deck_clears_the_lanes(self):
        before, _ = self.deck_over_lanes(False)
        self.assertLess(before.max(), 4.0, "the bug: the deck low over the motorway")
        after, grade = self.deck_over_lanes(True)
        depth = roads.deck_depth(roads.geom_span([np.c_[np.linspace(-35, 35, 36), np.zeros(36)]]))
        self.assertGreaterEqual(after.min(), roads.deck_road_clear(depth) - 0.05, after)
        under = after.min() - depth     # (the deck's slab and girders, from its span)
        self.assertGreater(under, 4.9, "16 ft headroom under the girders")
        self.assertLessEqual(grade, grading.APPROACH_GRADE * 1.05)
        self.assertLess(np.abs(self.lanes).max(), 0.2, "the motorway is not raised")

    def test_motorway_over_a_road_not_raised(self):
        # the user's crash (I-20 in Greene County, AL): the motorway was the bridge, over a local road, and both its
        # carriageways went up 7.8 m on 300 m fills, differently in different cells
        a, b = (400 - 35) / 800, (400 + 35) / 800
        f = features([[(-400, 0), (400, 0)], [(-12, -500), (-12, 500)]], ["motorway", "residential"],
                     flags=[(0, "is_bridge", a, b)], ids=["i20", "local"])
        g = grading.Grader(FRAME, FakeMD(f), flat_elev)
        la, lo, _ = FRAME.enu_to_geodetic(np.array([-100.0, -60.0, 100.0]), np.zeros(3), 0.0)
        z = g.apply(la, lo, flat_elev(la, lo))
        self.assertLess(np.abs(z - FLAT)[[0, 2]].max(), 1.0, "(the curve into its deck's climb alone: fast_sag)")
        x = np.r_[-399.0:-35.0:3.0, 36.0:399.0:3.0]
        la, lo, _ = FRAME.enu_to_geodetic(x, np.zeros(len(x)), 0.0)
        up = g.apply(la, lo, flat_elev(la, lo)) - FLAT
        self.assertLess(up.max(), grading.FAST_SAG_MAX_M + 0.05)
        self.assertGreater(up.max(), 0.8, "bugs 318, 376: the deck's whole bend at its abutment")
        self.assertLess(np.abs(up[np.abs(x) > 130.0]).max(), 0.05, "on the ground 95 m from its abutments")
        with mock.patch.object(grading, "FAST_SAG_ON", False):
            g = grading.Grader(FRAME, FakeMD(f), flat_elev)
            self.assertLess(np.abs(g.apply(la, lo, flat_elev(la, lo)) - FLAT).max(), 0.05, "off: on the ground")

    def test_a_short_deck_over_a_street_held_over_the_sea(self):
        # (I-695 over North Point Boulevard: the street may not be dug under the bay, the 63 m deck took all its climb)
        a, b = (400 - 30) / 800, (400 + 30) / 800
        f = features([[(-400, 0), (400, 0)], [(-12, -500), (-12, 500)]], ["motorway", "residential"],
                     flags=[(0, "is_bridge", a, b)], ids=["i695", "street"])
        x = np.r_[-399.0:-32.0:3.0, 33.0:399.0:3.0]
        la, lo, _ = FRAME.enu_to_geodetic(x, np.zeros(len(x)), 0.0)

        def up(level):
            def elev(la, lo):
                return np.full(np.shape(la), level)
            return grading.Grader(FRAME, FakeMD(f), elev).apply(la, lo, elev(la, lo)) - level
        low = up(3.0)
        self.assertGreater(low.max(), grading.FAST_SAG_LEAST_M)
        self.assertLess(low.max(), grading.FAST_SAG_MAX_M + 0.05)
        self.assertLess(np.abs(up(30.0)).max(), 0.05, "dug under it: the deck lies as its road does")

    def test_the_most_a_road_may_be_dug(self):
        import seatiles
        floor = seatiles.SEA_E + grading.UNDER_SEA_M
        self.assertAlmostEqual(grading._most_dug(floor + 2.0), 2.0)
        self.assertEqual(grading._most_dug(floor - 0.3), 0.0)
        self.assertEqual(grading._most_dug(floor + 50.0), grading.UNDER_MAX_DROP_M)
        self.assertEqual(grading._most_dug(grading.UNDER_POLDER_M - 1.0), grading.UNDER_MAX_DROP_M, "a polder")

    def test_the_curve_as_high_as_there_is_room_for(self):
        xy = np.c_[np.arange(0.0, 303.0, 3.0), np.zeros(101)]
        self.assertAlmostEqual(float(grading.fast_sag(xy, False, 2.0, 8.0, fit=True)[0]), 0.6)
        short = grading.fast_sag(xy[:18], False, 6.0, 8.0, fit=True)
        self.assertLess(float(short[-1]), 0.02, "back on the ground at the road's far end")
        self.assertGreater(float(short[0]), 0.4)
        self.assertIsNone(grading.fast_sag(xy[:8], False, 6.0, 8.0, fit=True))

    def test_a_ramp_over_the_freeways_lane_stays_at_its_height(self):
        # (the exit lane beside I-695's own on one deck: its road rose 2 m from the freeway's, 0.8 m over the deck)
        def low(la, lo):
            return np.full(np.shape(la), 3.0)       # (by the sea: the street under them is not dug deep enough)

        def rise(aside, on=1.0):
            y = float(aside)
            f = features([[(-90, 0), (-30, 0)], [(-30, 0), (30, 0)], [(30, 0), (400, 0)],
                          [(-90, 0), (-30, y)], [(-30, y), (30, y)], [(30, y), (400, 3 * y)], [(0, -500), (0, 500)],
                          [(-400, 0), (-90, 0)]],
                         ["motorway"] * 6 + ["residential", "motorway"],
                         flags=[(1, "is_bridge", 0.0, 1.0), (4, "is_bridge", 0.0, 1.0)],
                         subclasses=[(k, "link", 0.0, 1.0) for k in (3, 4, 5)],
                         ids=["m0", "m1", "m2", "l0", "l1", "l2", "s", "m"])
            x = np.r_[-60.0:-32.0:2.0]
            la, lo, _ = FRAME.enu_to_geodetic(x, y * (x + 90.0) / 60.0, 0.0)
            with mock.patch.object(grading, "MAIN_OVER_M", on):
                return float((grading.Grader(FRAME, FakeMD(f), low).apply(la, lo, low(la, lo)) - 3.0).max())
        self.assertGreater(rise(6.0, on=1e6), 1.5, "(the case: raised without the rule)")
        self.assertLess(rise(6.0), 0.3)
        self.assertGreater(rise(40.0), 1.5, "a ramp's deck of its own")

    def test_the_curve_into_a_fast_decks_climb(self):
        xy = np.c_[np.arange(0.0, 303.0, 3.0), np.zeros(101)]
        a = grading.fast_sag(xy, False, 6.0, 8.0)
        self.assertAlmostEqual(float(a[0]), grading.FAST_SAG_MAX_M)
        np.testing.assert_allclose(grading.fast_sag(xy, True, 6.0, 8.0), a[::-1], atol=1e-9)
        self.assertLessEqual(np.abs(np.diff(a, 2) / 9.0).max(), grading.FAST_SAG_BEND * 1.001)
        self.assertEqual(float(a[xy[:, 0] > 90.0].max()), 0.0)
        self.assertAlmostEqual(float(grading.fast_sag(xy, False, 4.0, 8.0)[0]), 1.2, msg="a share of what the deck asks")
        self.assertIsNone(grading.fast_sag(xy, False, 2.0, 8.0), "the deck climbs that by itself")
        self.assertIsNone(grading.fast_sag(xy, False, 6.0, 8.0, [(np.array([[40.0, 40.0], [60.0, 5.0]]), 4.0)]), "a ramp joins")
        self.assertIsNone(grading.fast_sag(xy[:11], False, 6.0, 8.0), "no room before the road's next piece")
        self.assertIsNone(grading.fast_sag(xy, False, 0.0, 8.0))


class JunctionRaiseTest(unittest.TestCase):
    """GitHub #1043 / #1045: an overpass over a freeway mapped right up to a junction at each end (an 8 m stub, then a
    cross street): the junction's roads capped the stub's ramp to nothing and the deck stood 1-2 m over the interstate.
    The junction rises with the approach and the roads leaving it ramp down (grading JUNCTION_RAISE_ON)."""

    def deck_over_lanes(self, on):
        old = grading.JUNCTION_RAISE_ON
        grading.JUNCTION_RAISE_ON = on
        try:
            a, b = (43 - 35) / 86, (43 + 35) / 86
            f = features([[(-43, 0), (43, 0)], [(-400, 0), (-43, 0)], [(43, 0), (400, 0)],
                          [(-12, -500), (-12, 500)], [(12, 500), (12, -500)],
                          [(43, -300), (43, 300)], [(-43, -300), (-43, 300)]],
                         ["secondary", "secondary", "secondary", "motorway", "motorway", "tertiary", "tertiary"],
                         flags=[(0, "is_bridge", a, b)], ids=["deck", "west", "east", "fwn", "fws", "xe", "xw"])
            g = grading.Grader(FRAME, FakeMD(f), flat_elev)

            def elev(la, lo):
                return g.apply(la, lo, flat_elev(la, lo), grading.ROAD_LIFT)
            bp = roads.BridgeProfiles(FRAME, lambda key: f, elev)
            parts = bp.parts([f], (-100, -100, 100, 100))
            _fid, _spec, xy, z, _lon = parts[0]
            s = np.r_[0.0, np.cumsum(np.hypot(*np.diff(np.asarray(xy)[:, :2], axis=0).T))]
            at = [float(np.interp(x, np.asarray(xy)[:, 0], s)) for x in (-12.0, 12.0)]
            lanes = elev(*FRAME.enu_to_geodetic(np.array([-12.0, 12.0]), np.array([30.0, -30.0]), 0.0)[:2])
            return np.interp(at, s, z) - lanes, lanes - FLAT
        finally:
            grading.JUNCTION_RAISE_ON = old

    def test_the_junction_rises_and_the_deck_clears_the_freeway(self):
        before, _ = self.deck_over_lanes(False)
        after, lanes = self.deck_over_lanes(True)
        depth = roads.deck_depth(roads.geom_span([np.c_[np.linspace(-35, 35, 36), np.zeros(36)]]))
        # (the real cases' slip lanes and twin carriageway capped the stub's ramp; this plain junction already
        # clears without the raise: the raise must keep it so, and never lower it)
        self.assertGreaterEqual(after.min(), roads.deck_road_clear(depth) - 0.3, (before, after))
        self.assertGreaterEqual(after.min(), before.min() - 0.05)
        self.assertLess(np.abs(lanes).max(), 0.2, "the freeway is not raised")


class JunctionRaiseFalseLiftTest(unittest.TestCase):
    """GitHub #1077 (Andalusia, the A-334 and A-7): the junction raise (#1043) went off where no lift was needed. The
    elevation model held the decks over the motorway in its cut (a roundabout's two decks 7 m over the A-334: 8.5 m
    asked, 1.5 m clears it), and a motorway's own deck asked its abutment's lift (never applied: the road under dips)
    and raised the links at the gore past it. The roundabouts, their links and the roads round them stood 5-8 m (one
    track 21 m) over the ground for 400 m, the slip roads climbing onto them from the motorway."""

    def graded(self, elev_fn, f, pts, **knobs):
        old = {k: getattr(grading, k) for k in knobs}
        for k, v in knobs.items():
            setattr(grading, k, v)
        try:
            g = grading.Grader(FRAME, FakeMD(f), elev_fn)
            la, lo, _ = FRAME.enu_to_geodetic(np.asarray(pts, float)[:, 0], np.asarray(pts, float)[:, 1], 0.0)
            base = elev_fn(la, lo)
            return np.asarray(g.apply(la, lo, base, grading.ROAD_LIFT)) - base
        finally:
            for k, v in old.items():
                setattr(grading, k, v)

    def test_a_deck_the_elevation_holds_over_a_cut_raises_no_junction(self):
        # (JunctionRaiseTest's overpass and junctions, the motorway in a 6.5 m cut; the elevation holds the deck: the
        # ground at the overpass's level across the cut under it)
        def cut_elev(la, lo):
            e, n, _ = FRAME.geodetic_to_enu(np.asarray(la, float), np.asarray(lo, float), 0.0)
            e, n = np.asarray(e), np.asarray(n)
            z = np.full(np.shape(e), FLAT)
            z = np.where(np.minimum(np.abs(e + 12), np.abs(e - 12)) < 10, FLAT - 6.5, z)
            return np.where((np.abs(e) < 24) & (np.abs(n) < 8), FLAT + 0.5, z)
        a, b = (43 - 35) / 86, (43 + 35) / 86
        f = features([[(-43, 0), (43, 0)], [(-400, 0), (-43, 0)], [(43, 0), (400, 0)],
                      [(-12, -500), (-12, 500)], [(12, 500), (12, -500)],
                      [(43, -300), (43, 300)], [(-43, -300), (-43, 300)]],
                     ["secondary", "secondary", "secondary", "motorway", "motorway", "tertiary", "tertiary"],
                     flags=[(0, "is_bridge", a, b)], ids=["deck", "west", "east", "fwn", "fws", "xe", "xw"])
        # (the junction's roads: the cross streets 20-60 m off it, the road on past it)
        pts = [(x, y) for x in (-43.0, 43.0) for y in (-60.0, -40.0, -20.0, 20.0, 40.0, 60.0)] + \
              [(x, 0.0) for x in (-100.0, -70.0, 70.0, 100.0)]
        before = self.graded(cut_elev, f, pts, JR_TRUSTED=False, LIFT_UNDER_BESIDE=False)
        after = self.graded(cut_elev, f, pts)
        self.assertGreater(before.max(), 2.0, "the case raised its junction before the fix")
        self.assertLess(after.max(), 0.5, (before.round(1), after.round(1)))
        # (either alone: the junction raise asking the road under's own ground, or the abutment's lift reading it)
        for knobs in ({"JR_TRUSTED": False}, {"LIFT_UNDER_BESIDE": False}):
            self.assertLess(self.graded(cut_elev, f, pts, **knobs).max(), 0.5, knobs)

    def test_a_freeways_own_deck_is_no_raised_junctions(self):
        # (a motorway on the ground over a street on its own deck, 20 m on to the gore where a link leaves: its
        # abutment asks a lift that is never applied, and the gore is no junction to raise)
        f = features([[(0, -500), (0, -20)], [(0, -20), (0, 20)], [(0, 20), (0, 40)], [(0, 40), (0, 500)],
                      [(0, 40), (150, 150)], [(-300, 0), (300, 0)]],
                     ["motorway"] * 5 + ["secondary"],
                     flags=[(1, "is_bridge", 0.0, 1.0), (4, "is_link", 0.0, 1.0)],
                     ids=["mws", "deck", "stub", "mwn", "link", "street"])
        got = {}
        fw0 = getattr(grading, "JR_FREEWAY_LIFT", None)
        # (JR_FREEWAY_LIFT off for the case and the JR_OWN_CLASS rule alone; on, it keeps the gore down by itself:
        # the motorway's own pieces meet its deck at its ends, the lift is the street's)
        for own, fw in ((False, False), (True, False), (False, True)):
            old = grading.JR_OWN_CLASS
            grading.JR_OWN_CLASS = own
            if fw0 is not None:
                grading.JR_FREEWAY_LIFT = fw
            try:
                g = grading.Grader(FRAME, FakeMD(f), flat_elev)
                la, lo, _ = FRAME.enu_to_geodetic(np.array([0.0, 0.0]), np.array([20.0, 40.0]), 0.0)
                g.plans(la[:1], lo[:1])
                pl = g.store.planners_of(la[:1], lo[:1])[0][0]
                e = np.stack([np.asarray(v) for v in pl.frame.geodetic_to_enu(la, lo, 0.0)[:2]], 1)
                lift = pl._end_lift(e[0])
                got[own, fw] = (lift is not None and float(lift[0]) >= grading.JUNCTION_MIN_LIFT, pl._jr_at(e[0]),
                                pl._junction_lift(e[1], e[1] + (150.0, 110.0)))
            finally:
                grading.JR_OWN_CLASS = old
                if fw0 is not None:
                    grading.JR_FREEWAY_LIFT = fw0
        self.assertEqual(got[False, False][:2], (True, True),
                         "the case: the deck's end asks a big lift, read as a raise's")
        self.assertIsNotNone(got[False, False][2], "... and the gore's link would rise from it")
        self.assertEqual(got[True, False][1:], (False, None), got)
        if fw0 is not None:
            self.assertEqual(got[False, True][1:], (False, None), got)


class JunctionRaiseFreewayLiftTest(unittest.TestCase):
    """Charleston WV, I-64/I-77 (38.3511 N 81.6284 W): a link ramp leaves the elevated interstate, crosses a street 40 m
    on and lands at grade, its 15 m stub ending at a street junction. The viaduct passes over a motorway further along,
    so the ramp's junction counted as a freeway overpass's, and the lift the street under the ramp asked raised the
    junction: the streets round it 4.4 m over the ground, a 0.6 m step where the next junction was left down. Only the
    freeway under the chain decides the junction raise (JR_FREEWAY_LIFT); the street still asks the abutment's lift."""

    def setUp(self):
        self.old = getattr(grading, "JR_FREEWAY_LIFT", None)

    def tearDown(self):
        if self.old is not None:
            grading.JR_FREEWAY_LIFT = self.old

    @staticmethod
    def interchange():
        # (the viaduct east-west at y = 100, split at the ramp's joint x = 0; a motorway on the ground under it at
        # x = 300; the ramp south from the joint, landing at y = -6; its stub to the junction at y = -21)
        return features([[(-400, 100), (0, 100)], [(0, 100), (400, 100)],
                         [(-400, 140), (-400, 100)], [(400, 100), (400, 140)],
                         [(300, -500), (300, 500)],
                         [(0, 100), (0, -6)], [(0, -6), (0, -21)],
                         [(-200, 60), (200, 60)],
                         [(-300, -21), (0, -21)], [(0, -21), (300, -21)], [(0, -21), (0, -300)]],
                        ["motorway", "motorway", "motorway", "motorway", "motorway", "motorway", "motorway",
                         "tertiary", "tertiary", "tertiary", "tertiary"],
                        flags=[(0, "is_bridge", 0.0, 1.0), (1, "is_bridge", 0.0, 1.0), (5, "is_bridge", 0.0, 1.0)],
                        subclasses=[(5, "link", 0.0, 1.0), (6, "link", 0.0, 1.0)],
                        ids=["viaw", "viae", "mw_w", "mw_e", "under", "ramp", "stub", "street", "jw", "je", "js"])

    def raise_at_landing(self, on):
        grading.JR_FREEWAY_LIFT = on
        f = self.interchange()
        g = grading.Grader(FRAME, FakeMD(f), flat_elev)
        la, lo, _ = FRAME.enu_to_geodetic(np.array([0.0, 0.0]), np.array([-6.0, -21.0]), 0.0)
        g.plans(la[:1], lo[:1])
        pl = g.store.planners_of(la[:1], lo[:1])[0][0]
        e = np.stack([np.asarray(v) for v in pl.frame.geodetic_to_enu(la, lo, 0.0)[:2]], 1)
        lift = pl._end_lift(e[0])
        junction = np.asarray(g.apply(la[1:], lo[1:], flat_elev(la[1:], lo[1:]), grading.ROAD_LIFT)) - FLAT
        return (None if lift is None else float(lift[0])), pl._jr_at(e[0]), float(junction[0])

    def test_a_street_under_a_ramp_raises_no_junction(self):
        lift, jr, junction = self.raise_at_landing(True)
        self.assertIsNotNone(lift, "the street under the ramp still asks its abutment's lift")
        self.assertGreaterEqual(lift, grading.JUNCTION_MIN_LIFT)
        self.assertFalse(jr, "no junction raise: the freeway under the viaduct asks nothing here")
        self.assertLess(junction, 0.5, "the street junction stays at the ground")

    def test_the_bug_the_junction_rose(self):
        lift, jr, junction = self.raise_at_landing(False)
        self.assertGreaterEqual(lift, grading.JUNCTION_MIN_LIFT)
        self.assertTrue(jr, "the case: the street's lift read as the freeway overpass's")
        self.assertGreater(junction, 2.0)


class PortalEndTest(unittest.TestCase):
    """A freeway's deck ending at its tunnel's portal is not raised by an inferred lift (_lift_approaches,
    PORTAL_END_HELD: Fort Pitt), nor is it by _end_raised, what the dips under a deck are measured from; its other end,
    and the end of a deck that goes into no tunnel, are."""

    def raised(self, held, tunnel=True):
        # (the motorway's deck x -60..4 over a street at x = -30, into its tunnel at x = 4; a service road joins there)
        f = features([[(-400, 0), (4, 0)], [(4, 0), (400, 0)], [(4, 0), (12, -60), (12, -200)], [(-30, -300), (-30, 300)]],
                     ["motorway", "motorway", "service", "residential"],
                     flags=[(0, "is_bridge", 340 / 404, 1.0)] + ([(1, "is_tunnel", 0.0, 1.0)] if tunnel else []),
                     ids=["deck", "bore", "join", "street"])
        g = grading.Grader(FRAME, FakeMD(f), flat_elev)
        la, lo, _ = FRAME.enu_to_geodetic(np.array([4.0, -60.0]), np.zeros(2), 0.0)
        with mock.patch.object(grading, "PORTAL_END_HELD", held):
            service = float(np.asarray(g.apply(la[:1], lo[:1], flat_elev(la[:1], lo[:1])))[0]) - FLAT
            pl = g.store.planners_of(la[:1], lo[:1])[0][0]
            e = np.stack([np.asarray(v) for v in pl.frame.geodetic_to_enu(la, lo, 0.0)[:2]], 1)
            return service, pl._end_raised(e[0]), pl._end_raised(e[1])

    def test_a_freeway_deck_at_its_portal_counts_as_not_raised(self):
        service, portal, other = self.raised(True)
        self.assertLess(abs(service), 0.5, "the road joining at the portal is not raised")
        self.assertEqual(portal, 0.0, "nor does the deck's end count as raised")
        self.assertGreater(other, grading.JUNCTION_MIN_LIFT, "its other end as before")
        service, portal, _other = self.raised(False)
        self.assertGreater(service, grading.JUNCTION_MIN_LIFT, "(the case: raised without the rule)")
        self.assertGreater(portal, grading.JUNCTION_MIN_LIFT)

    def test_without_a_tunnel_it_is_raised(self):
        self.assertGreater(self.raised(True, tunnel=False)[1], grading.JUNCTION_MIN_LIFT)


class OwnDeckTest(unittest.TestCase):
    """A never-raised deck lowers the road under it, which takes its dip off the lifts of the decks beside it
    (_Planner._fixed_decks, bug 302), but never off its own: a deck across a cell's edge is in each cell as a copy of its
    own, whole or a piece."""

    def fixed(self, cells, spans):
        with mock.patch.object(grading, "UNDER_CHAIN_ON", True):
            got = grading._Planner._fixed_decks(None, [{"bridges": [np.asarray(b, float) for b in c],
                                                        "bridge_cls": ["motorway"] * len(c), "bridge_half": [6.0] * len(c)}
                                                       for c in cells], [np.asarray(b, float) for b in spans])
        return [np.round(b[[0, -1]]).tolist() for b, _l, _h in got]

    def test_its_copies_and_pieces_are_its_own(self):
        deck = [(-60, 0), (0, 0), (40, 5)]
        self.assertEqual(self.fixed([[deck]], [deck]), [])
        self.assertEqual(self.fixed([[deck], [deck[::-1]]], [deck]), [], "another cell's copy")
        self.assertEqual(self.fixed([[deck[:2]], [deck[1:]]], [deck]), [], "cut at the cells' edge")
        self.assertEqual(self.fixed([[deck], [[(-60, 0), (0, 0), (10, 1.25)]]], [deck[:2], deck[1:]]), [], "asked by its pieces")
        self.assertEqual(self.fixed([[[(-60, 0), (-10, 0)]]], [[(-40, 0), (0, 0)], [(0, 0), (40, 5)]]), [], "cut elsewhere")

    def test_other_decks_are_not(self):
        deck = [(-60, 0), (40, 0)]
        for other in ([(40, 0), (120, 0)],                      # (going on from its end)
                      [(-60, 9), (40, 9)],                      # (its twin)
                      [(-60, 0), (-20, 2), (40, 12)],           # (leaving a fork at its end)
                      [(0, -50), (0, 50)]):                     # (across it)
            self.assertEqual(self.fixed([[deck, other], [deck]], [deck]), [np.array(other, float)[[0, -1]].tolist()])

    def test_a_deck_over_a_cells_edge_keeps_its_lift(self):
        # (PortalEndTest's deck without the tunnel, over the edge of FRAME's cell: a copy of it in both cells' roads)
        home = mapcells.cell_of(FRAME.lat0, FRAME.lon0)
        lon1 = home.bounds()[2]
        x = float(FRAME.geodetic_to_enu(np.array([FRAME.lat0]), np.array([lon1]), 0.0)[0][0])
        f = features([[(x - 32, 0), (x + 32, 0)], [(x - 400, 0), (x - 32, 0)], [(x + 32, 0), (x + 400, 0)],
                      [(x, -300), (x, 300)]], ["motorway"] * 3 + ["residential"],
                     flags=[(0, "is_bridge", 0.0, 1.0)], ids=["deck", "w", "e", "street"])
        for at in (x - 32.0, x + 32.0):
            g = grading.Grader(FRAME, FakeMD(f), flat_elev)
            la, lo, _ = FRAME.enu_to_geodetic(np.array([at]), np.zeros(1), 0.0)
            pl = g.store.planners_of(la, lo)[0][0]
            e = np.stack([np.asarray(v) for v in pl.frame.geodetic_to_enu(la, lo, 0.0)[:2]], 1)[0]
            lift = pl._end_lift_raw(e)
            self.assertIsNotNone(lift)
            self.assertGreater(float(lift[0]), grading.JUNCTION_MIN_LIFT)


class EmbankmentApproachTest(unittest.TestCase):
    """Kurna - Tuhala over Tallinna ringtee (59.3364 N 24.8239 E, GitHub #684): the road reaches the bridge on
    embankments 6 m over the ring road, but lidar ground has the bridge taken out and its map line ends down their
    slopes. The approach was filled up the slope to the road (fill_abutment), then raised again by the whole lift the
    deck needed over the ground at the bridge's end point: the deck end 6 m over the embankment."""

    @staticmethod
    def embankment(la, lo):
        x = np.abs(np.asarray(FRAME.geodetic_to_enu(la, lo, 0.0)[0], np.float64))
        return np.clip(FLAT + 6.0 * (x - 35.0) / 10.0, FLAT, FLAT + 6.0)  # 16 m out from 45 m, down to 10 at the ends

    def test_deck_end_raised_only_by_what_it_lacks(self):
        f = overpass()
        g = grading.Grader(FRAME, FakeMD(f), self.embankment)

        def elev(la, lo):
            return g.apply(la, lo, self.embankment(la, lo), grading.ROAD_LIFT)
        parts = roads.BridgeProfiles(FRAME, lambda key: f, elev).parts([f], (-100, -100, 100, 100))
        self.assertEqual(len(parts), 1)
        _fid, _spec, xy, z, _lon = parts[0]
        z = np.asarray(z, np.float64)
        depth = roads.deck_depth(roads.geom_span([np.c_[np.linspace(-35, 35, 36), np.zeros(36)]]))
        need = FLAT + roads.deck_road_clear(depth) + grading.APPROACH_MARGIN_M     # (7.7 m: 2 m over the embankment)
        self.assertAlmostEqual(z[0], need, delta=0.5, msg="up to the clearance, not the lift again over the fill")
        self.assertAlmostEqual(z[-1], need, delta=0.5)
        lanes = elev(*FRAME.enu_to_geodetic(np.array([-12.0, 12.0]), np.array([0.0, 0.0]), 0.0)[:2])
        over = np.interp([-12.0, 12.0], np.asarray(xy)[:, 0], z) - lanes
        self.assertGreaterEqual(over.min(), roads.deck_road_clear(depth) - 0.05, "still clears the motorway")


class TwinKeepTest(unittest.TestCase):
    def test_twins_kept_ground_only_where_both_run(self):
        # GitHub #84: one twin's portal 3 m deeper than the other's; the other's kept ground reached over its approach
        from roads import Spec
        sp = Spec(11.0, "paved", False, "trunk", True, 0.0, 0, None, None, False)
        xs = np.arange(0.0, 100.1, 1.0)            # (sections come resampled every few metres)
        a = ("a", sp, np.c_[xs, np.zeros_like(xs)], np.full(len(xs), 5.0), 2)
        b = ("b", sp, np.c_[103.0 - xs, np.full(len(xs), 9.5)], np.full(len(xs), 5.0), 2)
        out = grading._twin_trimmed([a, b])
        xa = np.asarray(out[0][2])
        self.assertGreaterEqual(float(xa[:, 0].min()), 3.0 - 1e-6, "a's keep starts at b's (deeper) portal")
        self.assertLessEqual(float(xa[:, 0].max()), 100.0 + 1e-6)
        xb = np.asarray(out[1][2])
        self.assertLessEqual(float(xb[:, 0].max()), 100.0 + 1e-6, "b's ends where a's does")
        self.assertEqual(grading._twin_trimmed([a]), [a])


class UnderwaterTunnelTest(unittest.TestCase):
    def test_no_plan_along_a_tunnel_under_water(self):
        # storm-ace's GitHub #85: the Maastunnel's sections were planned (at -0.4..-1.2 m over the river, whose DEM reads
        # about its surface) and the plan raised the carved bed (-6 m) into a dam across the river; roads.TunnelProfiles
        # leaves such tunnels out, now so does the grading (Rotterdam probe: no plan, the ground as it is)
        f = features([[(-300, 0), (300, 0)]], ["trunk"], flags=[(0, "is_tunnel", 0.0, 1.0)], ids=["maas"])

        def dem(la, lo):                    # the DEM: banks at 3 m, the river's surface at 0.5 m
            e, _, _ = FRAME.geodetic_to_enu(la, lo, 0.0)
            return np.where(np.abs(np.asarray(e)) < 200, 0.5, 3.0)
        la, lo, _ = FRAME.enu_to_geodetic(np.linspace(-280.0, 280.0, 57), np.zeros(57), 0.0)
        raw = dem(la, lo)
        g = grading.Grader(FRAME, FakeMD(f), dem)
        dry = g.apply(la, lo, raw)
        self.assertGreater(float(np.abs(dry - raw).max()), 0.3, "on land the tunnel's sections are planned")
        g2 = grading.Grader(FRAME, FakeMD(f), dem)
        g2.wet = lambda la, lo: np.where(np.asarray(dem(la, lo)) < 1.0, 6.0, 0.0)
        self.assertTrue(np.allclose(g2.apply(la, lo, raw), raw), "under water: none")


class EndsNearTest(unittest.TestCase):
    """_Planner._ends_near (planends.rs): the bridge ends of a point's own cells, rounded to the mm, each once in (x, y)
    order, in the distance band, the approach's own other end left out; None where a cell of its own is unreadable."""

    def planner(self, ends_of, bad=()):
        import threading
        import geodesy
        import mapcells
        g = object.__new__(grading._Planner)
        g.lock = threading.Lock()
        g.frame = geodesy.EnuFrame(40.754, -73.984)

        def cell_enu(k, ground=True):
            if (k.x, k.y) in bad:
                raise OSError("unreadable")
            return {"ends": ends_of.get((k.x, k.y), np.zeros((0, 2)))}
        g._cell_enu = cell_enu
        self.home = mapcells.cell_of(40.754, -73.984)
        return g

    def test_band_round_unique_order(self):
        self.planner({})
        k = (self.home.x, self.home.y)
        ends = np.array([[30.0004, 5.0], [30.0, 5.0], [-20.0, 1.0], [1.0, 1.0], [150.0, 0.0], [-20.0, -3.0]])
        g = self.planner({k: ends})
        got = g._ends_near([np.array([0.0, 0.0])], 100.0, 2.5, 100.0)[0]
        # (30.0004 rounds to 30.0: one; 1, 1 too near; 150 too far; sorted by x then y)
        self.assertEqual(got.tolist(), [[-20.0, -3.0], [-20.0, 1.0], [30.0, 5.0]])
        got = g._ends_near([np.array([0.0, 0.0])], 100.0, 2.5, 100.0, [np.array([-21.0, 1.5])])[0]
        self.assertEqual(got.tolist(), [[-20.0, -3.0], [30.0, 5.0]], "the other end's abutment left out")

    def test_unreadable_cell(self):
        self.planner({})
        g = self.planner({}, bad={(self.home.x, self.home.y)})
        self.assertIsNone(g._ends_near([np.array([0.0, 0.0])], 100.0, 2.5, 100.0)[0])


class BridgeCopiesTest(unittest.TestCase):
    """The cells round a bridge each hold their own copy of it, converted from their own stored coordinates and laid
    among their own roads: the copies' ends differ by micrometres to half a metre, their middles by metres. Taken for
    another part joined at both its ends, a copy left the bridge with no abutment and no approach lift: North Gayton
    Road's deck lay 1 m over I-64 at Short Pump, VA, and cars driving under it hit it (the tester's report 2026-12)."""

    def setUp(self):
        self.old = getattr(grading, "BRIDGE_COPIES_ON", None)
        self.line = np.array([[-35.0, 0.0], [0.0, 0.0], [35.0, 0.0]])
        # (another cell's copy: ends 0.45 m off, its middle point 4.9 m)
        self.copy = self.line + np.array([[-0.42, 0.16], [-2.7, -4.1], [-0.39, 0.16]])
        self.ground = [np.array([[-12.0, -500], [-12, 500]]), np.array([[12.0, 500], [12, -500]])]

    def tearDown(self):
        if self.old is None:
            del grading.BRIDGE_COPIES_ON
        else:
            grading.BRIDGE_COPIES_ON = self.old

    def lifts(self):
        both = [self.line, self.copy]
        chain = grading.bridge_chain(self.line, both)
        return chain, grading.bridge_lifts(self.line, both, self.ground, lambda xy: np.full(len(xy), FLAT),
                                           chain=chain)

    def test_a_copy_is_no_chain_and_the_abutments_rise(self):
        grading.BRIDGE_COPIES_ON = True
        chain, out = self.lifts()
        self.assertEqual(chain, [])
        self.assertTrue(grading.bridge_chain_ends_free(self.line, [self.line, self.copy], self.line[0]))
        self.assertEqual(len(out), 2, out)
        clear = roads.deck_road_clear(roads.deck_depth(roads.geom_span([self.line])))
        for _xy, lift in out:
            self.assertGreaterEqual(lift, clear)

    def test_the_bug_a_copy_joined_both_ends(self):
        grading.BRIDGE_COPIES_ON = False
        chain, out = self.lifts()
        self.assertEqual(len(chain), 1)
        self.assertEqual(out, [], "the bug: no abutment, no lift")

    def test_a_real_part_joined_at_one_end_still_chains(self):
        grading.BRIDGE_COPIES_ON = True
        nxt = np.array([[35.0, 0.0], [70.0, 0.0]])
        self.assertEqual(len(grading.bridge_chain(self.line, [self.line, self.copy, nxt])), 1)
        self.assertFalse(grading.bridge_chain_ends_free(self.line, [self.line, self.copy, nxt], self.line[-1]))
        self.assertTrue(grading.bridge_chain_ends_free(self.line, [self.line, self.copy, nxt], self.line[0]))


class MeasuredApproachGradeTest(unittest.TestCase):
    """A lidar "approach" no road could be: VA-288's flyover at Short Pump, VA ends 9.6 m over the ground and its
    measured approach was the deck's end alone, the elevation after it: the plan fell from the deck's end at 49 %, 7 m
    in 16 m, and cars flew off it (the tester's report 2026-12). The measurement is dropped for the inferred ramp."""

    class Prov:
        enabled, lidar = True, True

        def __init__(self, z):
            self.z = z

        def observed(self, frame, xy, half, level, name="", info=None, lidar_ground=False):
            return np.asarray(self.z(np.asarray(xy, np.float64)), np.float64)

    def obs(self, z, on=True):
        import types
        import roadz
        old = roadz.PROVIDER, getattr(grading, "APPROACH_OBS_STEEP_ON", None), grading.APPROACH_LIDAR_ON
        roadz.PROVIDER, grading.APPROACH_OBS_STEEP_ON, grading.APPROACH_LIDAR_ON = self.Prov(z), on, True
        try:
            me = types.SimpleNamespace(frame=FRAME, elev=flat_elev, _coarse=lambda key: False,
                                       _touches_bridge_end=lambda xy: True)
            f = grading._Planner._obs_measured(me, "cell")
            xy = np.c_[np.arange(0.0, 200.0, 4.0), np.zeros(50)]
            return f(xy, types.SimpleNamespace(width=14.0))
        finally:
            roadz.PROVIDER, grading.APPROACH_OBS_STEEP_ON, grading.APPROACH_LIDAR_ON = old
            if old[1] is None:
                del grading.APPROACH_OBS_STEEP_ON

    @staticmethod
    def deck_end_only(xy):
        z = np.full(len(xy), np.nan)
        z[0] = FLAT + 9.6
        return z

    @staticmethod
    def embankment(xy):
        s = xy[:, 0]
        return np.where(s <= 40.0, FLAT + 3.0 * (1.0 - s / 40.0), np.nan)

    def test_a_deck_end_alone_is_no_approach(self):
        self.assertIsNone(self.obs(self.deck_end_only))

    def test_the_bug_kept(self):
        got = self.obs(self.deck_end_only, on=False)
        self.assertIsNotNone(got, "the bug: the deck's end over the elevation, a 2.4 m/m drop")
        self.assertAlmostEqual(float(got[0]), FLAT + 9.6)

    def test_a_measured_embankment_kept(self):
        got = self.obs(self.embankment)
        self.assertIsNotNone(got)
        self.assertAlmostEqual(float(got[0]), FLAT + 3.0)

    def test_measured_grade(self):
        xy = np.c_[np.arange(0.0, 40.0, 4.0), np.zeros(10)]
        z = np.full(10, np.nan)
        z[:3] = [20.0, 19.0, 18.0]
        self.assertAlmostEqual(grading._measured_grade(xy, z), 0.25)
        self.assertAlmostEqual(grading._measured_grade(xy, z, np.full(10, 18.0)), 0.25)
        self.assertAlmostEqual(grading._measured_grade(xy, z, np.full(10, 10.0)), 2.0)
        self.assertEqual(grading._measured_grade(xy, np.full(10, np.nan)), 0.0)


class FreewayMeetsItsMeasuredDeckTest(unittest.TestCase):
    """A motorway's deck the lidar measured coming down 5.5 % to 4.4 m over the ground its next piece of road is read on
    (I-279 in Pittsburgh, 40.44015 N 80.00870 W, bug 348): the road rises to the deck, the deck is not pulled down on it."""

    class Prov:
        """The lidar's answers for the deck x -300..0 alone."""
        enabled, lidar = True, True

        def __init__(self, end, fall=0.055, over=0.0):
            self.end, self.fall, self.over = end, fall, over

        def observed(self, frame, xy, half, level, name="", info=None, lidar_ground=False):
            xy = np.asarray(xy, np.float64)
            la, lo, _ = frame.enu_to_geodetic(xy[:, 0], xy[:, 1], 0.0)
            x = np.asarray(FRAME.geodetic_to_enu(la, lo, 0.0)[0], np.float64)       # (asked in each cell's own frame)
            z = np.where(x <= 0.1, FLAT + self.end - self.fall * x + self.over * (x > -38.0), np.nan)
            z = np.where((x < -38.0) & (x > -86.0) & (self.over > 0.0), np.nan, z)
            return z if level == 1 and np.isfinite(z).any() else None

        def lidar_sources(self, key):
            return ()

        def gap_answers(self, keys, src="lidar"):
            return {k: [] for k in keys}

        def __getattr__(self, name):
            raise AttributeError(name)

    def heights(self, on, end=4.4, roads_=(((0, 0), (900, 0)),), bridges=(), at=None, fall=0.055, elev=flat_elev,
                over=0.0):
        import roadz
        f = features([[(-900, 0), (0, 0)]] + [list(r) for r in roads_], ["motorway"] * (1 + len(roads_)),
                     flags=[(0, "is_bridge", 600 / 900, 1.0)] + [(k + 1, "is_bridge", a, 1.0) for k, a in bridges],
                     ids=["deck"] + ["road%d" % i for i in range(len(roads_))])
        x, y = (np.arange(0.0, 700.0, 4.0), np.zeros(175)) if at is None else np.asarray(at, np.float64).T
        la, lo, _ = FRAME.enu_to_geodetic(x, y, 0.0)
        with mock.patch.object(roadz, "PROVIDER", self.Prov(end, fall, over)), \
                mock.patch.object(grading, "FAST_MEASURED_ON", on), mock.patch.object(grading, "FAST_SAG_ON", False):
            g = grading.Grader(FRAME, FakeMD(f), elev)
            return np.asarray(g.apply(la, lo, elev(la, lo)), np.float64) - FLAT

    def test_a_hole_in_the_data_before_a_level_deck(self):
        # (I-75/85 in Atlanta, 33.75409 N 84.37850 W, bug 356: level at 307.3, its deck measured level at 306.7, the data
        # falling to 299.2 over the embankment's last 90 m)
        def hole(la, lo):
            x = np.asarray(FRAME.geodetic_to_enu(np.asarray(la), np.asarray(lo), 0.0)[0], np.float64)
            return np.asarray(flat_elev(la, lo), np.float64) - np.where(x > -4.0, 7.5 * np.clip(1.0 - x / 90.0, 0.0, 1.0), 7.5)
        kw = dict(end=-0.6, fall=0.0, elev=hole)
        was, now = self.heights(False, **kw), self.heights(True, **kw)
        self.assertLess(was[2], -6.0, "(the bug: the road goes down into the hole, 7 m under its deck)")
        self.assertGreater(now[2], -0.8, "at the deck's end")
        self.assertGreater(now[2:30].min(), -3.0, "(what is left of the hole)")

    def test_another_structure_measured_over_the_decks_end(self):
        # (I-95's ramp in Baltimore, 39.26747 N 76.55972 W: 15 m over the deck's first 36 m, a gap, 9.8 m from 88 m on)
        kw = dict(end=1.0, fall=0.03, over=9.0)
        np.testing.assert_allclose(self.heights(True, **kw), self.heights(False, **kw), atol=0.02)

    def test_the_line_of_a_deck(self):
        d = np.r_[4.0:40.0:4.0, 88.0:160.0:4.0]
        own = 9.8 + 0.035 * (d - 88.0)
        self.assertFalse(grading.deck_line_breaks(d, own))
        self.assertTrue(grading.deck_line_breaks(d, np.where(d < 40.0, 14.8, own)))
        self.assertTrue(grading.deck_line_breaks(np.arange(0.0, 100.0, 4.0), np.where(np.arange(25) < 6, 6.0, 0.0)), "no gap")
        crest = 5.0 - 0.0006 * (d - 60.0) ** 2
        self.assertFalse(grading.deck_line_breaks(d, crest), "a crest over the gap")
        self.assertFalse(grading.deck_line_breaks(d[:1], own[:1]))
        self.assertFalse(grading.deck_line_breaks([], []))

    def test_the_road_rises_to_the_deck(self):
        was, now = self.heights(False), self.heights(True)
        self.assertLess(was[2], 0.5, "(the bug: the road stays on the ground, 4.4 m under its deck)")
        self.assertGreater(now[2], 3.9)
        np.testing.assert_allclose(now[2:14], 4.4 - 0.055 * np.arange(8.0, 56.0, 4.0), atol=0.15, err_msg="the deck's line")
        self.assertLess(np.abs(now[26:]).max(), 0.05, "on the ground from where the line meets it (80 m)")
        self.assertLessEqual(np.abs(np.diff(now) / 4.0).max(), 0.06, "no steeper than its deck")

    def test_through_a_fork(self):
        # (its next piece 47 m long, then a fork, one arm straight on)
        fork = (((0, 0), (47, 0)), ((47, 0), (900, 0)), ((47, 0), (200, 40), (900, 300)))
        was, now = self.heights(False, roads_=fork), self.heights(True, roads_=fork)
        self.assertLess(was[2], 0.5, "(the bug)")
        np.testing.assert_allclose(now[2:14], 4.4 - 0.055 * np.arange(8.0, 56.0, 4.0), atol=0.2, err_msg="the deck's line")
        self.assertLess(np.abs(now[26:]).max(), 0.05)

    def test_through_a_fork_whose_exit_leads_onto_another_bridge(self):
        # (bug 355: the exit lane beside kept its height, 3 m down, a dip in the motorway's own lanes)
        fork = (((0, 0), (15, 0)), ((15, 0), (900, 0)), ((15, 0), (400, -100)))
        at = np.c_[np.arange(20.0, 60.0, 4.0), -(np.arange(20.0, 60.0, 4.0) - 15.0) * 100 / 385]
        now = self.heights(True, roads_=fork, bridges=((2, 0.8),), at=at)
        np.testing.assert_allclose(now, 4.4 - 0.055 * at[:, 0], atol=0.25)

    def test_never_into_a_merge(self):
        # (a road coming from behind joins at 47 m: its height is its own)
        merge = (((0, 0), (47, 0)), ((47, 0), (900, 0)), ((-400, -120), (47, 0)))
        self.assertLess(np.abs(self.heights(True, roads_=merge)[13:]).max(), 0.3)

    def test_the_line(self):
        s = np.arange(0.0, 400.0, 2.0)
        add = grading.deck_descent(s, np.zeros(200), 5.0, 0.05)
        self.assertEqual(float(add[0]), 5.0)
        np.testing.assert_allclose(add[:30], 5.0 - 0.05 * s[:30], atol=1e-9)
        self.assertEqual(float(add[60:].max()), 0.0)
        valley = np.where(s > 150.0, -30.0, 0.0)
        self.assertEqual(float(grading.deck_descent(s, valley, 5.0, 0.05)[60:].max()), 0.0, "a valley is not filled")
        level = grading.deck_descent(s, np.zeros(200), 5.0, 0.0)
        self.assertLess(np.abs(np.diff(level, 2) / 4.0).max(), 0.0013, "a level deck's road bends down gently")
        self.assertEqual(float(grading.deck_descent(s, -0.2 * s, 5.0, 0.05)[161:].max()), 0.0, "out by the longest ramp")

    def test_straight_over_a_hole_in_the_ground_data(self):
        # (the Downtown Connector in Atlanta: its deck's end at 306.7 m, the ground there 299.1, the road level at 307.2)
        s = np.arange(0.0, 206.0, 2.0)
        z = np.interp(s, np.arange(18) * 12.0, [299.1, 299.8, 300.5, 301.2, 302.0, 302.8, 303.6, 304.3, 305.0, 305.7, 306.2,
                                               306.5, 306.8, 307.0, 307.1, 307.2, 307.2, 307.3])
        up = z + grading.deck_descent(s, z, 306.74, 0.0)
        self.assertGreater(up.min(), 306.5)
        self.assertLess(up.max(), 307.5)
        with mock.patch.object(grading, "DESCENT_HOLE_ON", False):
            self.assertLess((z + grading.deck_descent(s, z, 306.74, 0.0)).min(), 305.3, "the bug")

    def test_a_dip_a_freeway_can_have_is_kept(self):
        s = np.arange(0.0, 206.0, 2.0)
        for z in (np.interp(s, [0, 90, 200], [300.0, 296.0, 301.5]),       # (out of it at 5 %)
                  np.interp(s, [0, 60, 110, 200], [305.8, 301.0, 306.0, 306.2]),    # (its deck's end on the ground)
                  np.interp(s, [0, 100, 200], [299.0, 299.0, 312.0])):     # (up a hill, over the deck)
            on = grading.deck_descent(s, z, 306.0, 0.0)
            with mock.patch.object(grading, "DESCENT_HOLE_ON", False):
                np.testing.assert_array_equal(on, grading.deck_descent(s, z, 306.0, 0.0))

    def test_a_deck_on_the_ground_raises_nothing(self):
        np.testing.assert_allclose(self.heights(True, end=0.3), self.heights(False, end=0.3))


if __name__ == "__main__":
    unittest.main()
