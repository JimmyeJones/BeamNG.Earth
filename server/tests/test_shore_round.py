"""DECK_SHORE_ROUND (#176): a deck climbing to a guessed clearance over water rounds onto it, it does not overshoot it."""
import os
import sys
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import roads  # noqa: E402

V = 31.3        # m/s: 70 mph
# length, the two ends' heights, the water's shores, the clearance asked over it
KEY_BRIDGE = (1190.0, 6.84, 4.27, 232.0, 962.0, 18.05)      # (I-695 at Baltimore, as planned there on 2026-12-27)
SHAPES = (KEY_BRIDGE, (700.0, 5.0, 5.0, 220.0, 480.0, 18.0), (500.0, 8.0, 8.0, 180.0, 320.0, 17.0),
          (400.0, 8.0, 8.0, 60.0, 340.0, 17.0), (1500.0, 3.0, 3.0, 300.0, 1200.0, 18.0),
          (600.0, 12.0, 3.0, 100.0, 500.0, 18.0))


def plan(shape, kind):
    """(stations, deck heights) of a straight bridge over water at 0 m, its clearance rows of type kind."""
    length, z0, z1, a, b, top = shape
    x = np.arange(0.0, length + 1e-6, 4.0)
    line = np.c_[x, np.zeros(len(x))]

    def ground(xy):
        q = np.asarray(xy, np.float64)[:, 0]
        return np.maximum(0.0, np.maximum(z0 * (1 - np.maximum(q, 0.0) / 60), z1 * (1 - np.maximum(length - q, 0) / 60)))
    rows = [(0, float(s), 0.0, kind(top)) for s in np.arange(a, b + 1e-6, roads.WATER_STEP_M)]
    return x, np.asarray(roads.deck_profile([line], ground, rows, clear=6.5)[0], np.float64)


def bounce(x, z):
    """m/s2 a car feels at V over the profile, over 10 m steps."""
    s = np.arange(0.0, x[-1], 10.0)
    return V * V * float(np.abs(np.diff(np.interp(s, x, z), 2)).max()) / 100.0


class ShoreRoundTest(unittest.TestCase):

    def test_no_hump_at_the_shore(self):
        for shape in SHAPES:
            with self.subTest(shape):
                x, z = plan(shape, roads.ShoreClear)
                self.assertLess(float(z.max()), shape[5] + 0.25)            # (1.3-2.3 m over it before)
                self.assertLess(bounce(x, z), 1.7)

    def test_the_deck_stays_well_over_the_water(self):
        for shape in SHAPES:
            with self.subTest(shape):
                x, z = plan(shape, roads.ShoreClear)
                wet = (x >= shape[3]) & (x <= shape[4])
                can = np.minimum(shape[5], np.minimum(shape[1] + roads.DECK_MAX_GRADE * x,
                                                      shape[2] + roads.DECK_MAX_GRADE * (x[-1] - x)))
                self.assertTrue((z[wet] >= (1.0 - roads.DECK_SHORE_SHARE) * can[wet] - 0.3).all())
                self.assertGreater(float(z[len(z) // 2]), shape[5] - 0.6)   # (its full height in the middle)

    def test_a_known_clearance_is_held_as_before(self):
        x, z = plan(KEY_BRIDGE, float)
        wet = (x >= KEY_BRIDGE[3] + 8) & (x <= KEY_BRIDGE[4] - 8)
        self.assertGreater(float(z[wet].min()), KEY_BRIDGE[5] - 0.2)
        self.assertGreater(bounce(x, z), 3.0)       # (what a guess no longer costs)

    def test_a_joint_of_two_parts_over_water_is_no_shore(self):
        one = [(s, 0.0, 18.0) for s in np.arange(200.0, 801.0, 16.0)]
        got = roads._shore_round(one, 6.0, 6.0, 1000.0)
        self.assertGreater(got[0], 1.0)
        self.assertEqual(float(got[len(got) // 2]), 0.0)
        shuffled = one[20:] + one[:20]                      # (the second part's rows first)
        self.assertEqual(sorted(got), sorted(roads._shore_round(shuffled, 6.0, 6.0, 1000.0)))

    def test_a_small_island_is_no_shore(self):
        length, z0, z1, a, b, top = KEY_BRIDGE
        x = np.arange(0.0, length + 1e-6, 4.0)
        line = np.c_[x, np.zeros(len(x))]

        def ground(xy):
            q = np.asarray(xy, np.float64)[:, 0]
            return np.maximum(0.0, np.maximum(z0 * (1 - np.maximum(q, 0) / 60), z1 * (1 - np.maximum(length - q, 0) / 60)))
        for gap in (30.0, 60.0, 140.0, 200.0):
            with self.subTest(gap):
                st = np.r_[np.arange(a, 440.1, 16.0), np.arange(440.0 + gap, b, 16.0)]
                z = np.asarray(roads.deck_profile([line], ground, [(0, float(s), 0.0, roads.ShoreClear(top))
                                                                   for s in st], clear=6.5)[0])
                self.assertGreater(float(z[(x > 400) & (x < 700)].min()), top - 0.1)

    def test_no_climb_gives_nothing_up(self):
        rows = [(s, 0.0, 17.0) for s in np.arange(100.0, 301.0, 16.0)]
        self.assertEqual(float(roads._shore_round(rows, 20.0, 20.0, 400.0).max()), 0.0)


class WaterRowsTest(unittest.TestCase):
    """Which of BridgeProfiles._water's rows are guesses."""

    def rows(self, on=True, **kw):
        bp = object.__new__(roads.BridgeProfiles)

        class Flat:
            def enu_to_geodetic(self, e, n, u):
                return np.asarray(n) / 111320.0, np.asarray(e) / 111320.0, u

            def geodetic_to_enu(self, la, lo, h):
                return np.asarray(lo) * 111320.0, np.asarray(la) * 111320.0, np.asarray(h, np.float64)
        bp.frame, bp._ground = Flat(), lambda xy: np.zeros(len(xy))
        bp.wet = lambda la, lo: np.where((np.asarray(lo) * 111320.0 > 99.0) & (np.asarray(lo) * 111320.0 < 301.0), 5.0, 0.0)
        line = np.c_[np.arange(0.0, 401.0, 4.0), np.zeros(101)]
        with mock.patch.object(roads, "DECK_SHORE_ROUND", on):
            return bp._water([line], **kw)

    def test_only_the_guess_is_rounded(self):
        guess = self.rows()
        self.assertTrue(guess and all(isinstance(r[3], roads.ShoreClear) for r in guess))
        self.assertFalse(any(isinstance(r[3], roads.ShoreClear) for r in self.rows(nav=20.0)))
        off = self.rows(on=False)
        self.assertFalse(any(isinstance(r[3], roads.ShoreClear) for r in off))
        self.assertEqual(guess, off)                        # (the same heights: only their kind differs)


if __name__ == "__main__":
    unittest.main()
