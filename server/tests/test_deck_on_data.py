"""A freeway's deck without lidar on the line the elevation data holds (bug 348, part 3): roads.deck_on_data."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import roads  # noqa: E402

L = 44.0
S = np.linspace(0.0, L, 12)
LINE = np.c_[S, np.zeros(len(S))]


def data(q, sag=0.0):
    """A road falling 4 % to the deck and level after it, the deck between them in the data."""
    x = np.asarray(q, np.float64)[:, 0]
    t = np.clip(x / L, 0.0, 1.0)
    return 40.0 - 0.04 * np.minimum(x, 0.0) - 0.04 * L * t * (1.0 - t) ** 2 - sag * np.sin(np.pi * t) ** 2


def ground(under=32.0, bank=0.0):
    def fn(q):
        q = np.asarray(q, np.float64)
        x = q[:, 0]
        g = np.where((x > 12.0) & (x < 32.0), under, data(q) - np.where((x > 0.0) & (x < L), 0.6, 0.0))
        return g + bank * (np.abs(q[:, 1]) > 4.0) * ((x > 12.0) & (x < 32.0))
    return fn


def bend(z):
    return roads._worst_bend(S, z, -0.04, 0.0) * 46.94 ** 2


class DeckOnDataTest(unittest.TestCase):
    HUMP = 40.0 + 0.7 * np.sin(np.pi * S / L)

    def deck(self, z=None, raw=data, g=None, under=32.0):
        return roads.deck_on_data(LINE, self.HUMP if z is None else z, 12.0, raw, g or ground(under), [(22.0, under)], 0.05)

    def test_a_hump_over_the_data(self):
        now = self.deck()
        self.assertGreater(bend(self.HUMP), 12.0, "(the bug)")
        self.assertLess(bend(now), 6.0)
        self.assertEqual((float(now[0]), float(now[-1])), (40.0, 40.0), "its ends stay on the roads")
        self.assertLess(float(np.abs(now - data(LINE)).max()), 0.4)

    def test_headroom(self):
        for under, moved in ((34.9, True), (35.5, False)):      # (4.7 and 4.1 m on the data's line, 5.2 on the hump)
            self.assertEqual(bool(np.abs(self.deck(under=under) - self.HUMP).max() > 0.2), moved, under)
        # (at the edges too)
        self.assertLess(float(np.abs(self.deck(g=ground(34.9, 0.6), under=34.9) - self.HUMP).max()), 0.2)

    def test_never_into_the_ground(self):
        g = ground()
        now = self.deck()
        self.assertGreaterEqual(float((now - g(LINE))[1:-1].min()), 0.0)

    def test_where_the_data_is_no_deck(self):
        for what, raw in (("the ground under it", lambda q: data(q, 6.0)),
                          ("not smooth", lambda q: data(q) + 0.3 * (np.abs(np.asarray(q)[:, 0] - 20.0) < 3.0)),
                          ("another height", lambda q: data(q) + 1.4),
                          ("a hole", lambda q: np.full(len(q), np.nan))):
            np.testing.assert_array_equal(self.deck(raw=raw), self.HUMP, err_msg=what)

    def test_a_deck_already_smooth_is_not_made_worse(self):
        z = self.deck()
        self.assertLessEqual(bend(self.deck(z=z)), bend(z) + 1e-9)


if __name__ == "__main__":
    unittest.main()
