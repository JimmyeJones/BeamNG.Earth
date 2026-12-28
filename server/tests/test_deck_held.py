"""roads.deck_held: a short freeway deck the elevation data holds is not arched over a road the data shows at its height
(bug 348: I-95's ramps in Baltimore, 39.24949, -76.68006)."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import roads  # noqa: E402

CLEAR = 7.2


def line(a, b, n=5):
    return np.c_[np.linspace(a, b, n), np.zeros(n)]


class DeckHeldTest(unittest.TestCase):
    @staticmethod
    def run_(lines, crossings, raw=lambda x: 38.0 + 0.012 * x, ground=None):
        ground = raw if ground is None else ground
        return roads.deck_held(lines, crossings, lambda q: raw(q[:, 0]), lambda q: ground(np.asarray(q)[:, 0]), CLEAR)

    TWO = [line(0, 66), line(66, 123)]
    UNDER = [(0, 26.0, 38.7), (1, 34.0, 39.3)]

    def test_a_crossing_it_can_not_climb_over_asks_nothing(self):
        self.assertEqual(self.run_(self.TWO, self.UNDER), [])
        self.assertEqual(self.run_(self.TWO, [(0, 26.0, 38.7, roads.RoadClear(4.2))]), [])
        # (arched before: the solve with those crossings against the one without)
        req = [c + (roads.RoadClear(4.2),) for c in self.UNDER]
        ground = lambda q: 38.0 + 0.012 * np.asarray(q, np.float64)[:, 0]  # noqa: E731
        top = [max(float(np.max(z)) for z in roads.deck_profile(self.TWO, ground, r)) for r in (req, [])]
        self.assertGreater(top[0], 41.0)
        self.assertLess(top[1], 39.6)

    def test_a_viaduct_keeps_its_height(self):
        # (from touch-down to touch-down over flat ground: 150 m to climb)
        far = [(0, 150.0, 38.0 + 0.012 * 150)]
        self.assertIs(self.run_([line(0, 400)], far), far)

    def test_a_road_the_data_has_below_keeps_its_clearance(self):
        low = [(0, 26.0, 30.2)]
        self.assertIs(self.run_(self.TWO, low), low)

    def test_only_where_the_data_holds_the_deck(self):
        dip = lambda x: 38.0 - 3.0 * (np.abs(x - 60.0) < 20.0)  # noqa: E731    (the opening is in the data)
        self.assertIs(self.run_(self.TWO, self.UNDER, raw=dip), self.UNDER)
        high = lambda x: 45.6 + 0.0 * x  # noqa: E731      (its ends on the road's ground, 7 m over the data)
        self.assertIs(self.run_(self.TWO, self.UNDER, ground=high), self.UNDER)
        ring = [np.array([[0.0, 0.0], [50.0, 0.0], [50.0, 50.0], [0.0, 0.0]])]      # (no free end)
        one = [(0, 26.0, 38.3)]
        self.assertIs(self.run_(ring, one), one)
        self.assertIs(self.run_(self.TWO, self.UNDER, raw=lambda x: np.full(len(x), np.nan)), self.UNDER)


if __name__ == "__main__":
    unittest.main()
