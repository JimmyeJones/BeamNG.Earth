"""A freeway's measured decks beside each other (bug 348, part 3): roads._beside_one."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import roads  # noqa: E402

STEP = 4.0


def line(a, b, y=0.0):
    n = int(round((b - a) / STEP)) + 1
    return np.c_[np.linspace(a, b, n), np.full(n, y)]


def bend(z):
    """m/s2 at 105 mph over heights every STEP m, as tools/height_sweep.py reads them."""
    return float(np.abs(z[4:] - 2 * z[2:-2] + z[:-4]).max() / (2 * STEP) ** 2 * 46.94 ** 2)


class MeasuredBesideTest(unittest.TestCase):
    """Measured decks of a freeway beside each other keep their own heights, touching ones are one surface."""

    def pair(self, gap):
        a, b = line(0.0, 120.0), line(0.0, 120.0, gap)
        return [a, b], [np.full(len(a), 12.0), np.full(len(a), 14.0)], [8.0, 8.0], [1.0, 1.0]

    def one(self, lines, zs, widths, levels, ends=((0, 1), (2, 3)), deg=None):
        return roads._beside_one(lines, zs, list(range(len(lines))), widths, levels, list(ends),
                                 deg or {n: 2 for e in ends for n in e})

    def test_apart(self):
        lines, zs, widths, levels = self.pair(16.0)
        old = roads._merge_overlaps(lines, zs, widths, levels)
        self.assertGreater(float(old[0].max()), 13.0, "(the bug: lifted off its lidar)")
        for a, b in zip(self.one(lines, zs, widths, levels), zs):
            np.testing.assert_array_equal(a, b)

    def test_touching(self):
        lines, zs, widths, levels = self.pair(8.5)
        zs[1] = zs[0] + 0.6
        new = self.one(lines, zs, widths, levels)
        self.assertLess(float(np.abs(new[0] - new[1])[1:-1].max()), 0.02, "no kerb between them")
        self.assertAlmostEqual(float(new[0][15]), 12.3, places=2)
        held = self.one(lines, zs, widths, levels, deg={0: 1, 1: 1, 2: 1, 3: 1})
        self.assertEqual((float(held[0][0]), float(held[1][-1])), (12.0, 12.6), "(abutments stay)")
        zs[1] = zs[0] + 2.5
        self.assertIs(type(self.one(lines, zs, widths, levels)), list)
        np.testing.assert_array_equal(self.one(lines, zs, widths, levels)[0], zs[0], "two decks, not one")

    def test_no_step_where_a_third_deck_comes_and_goes(self):
        # (a third deck touches both over a stretch only, another height: Atlanta's Connector, steps of 1 m in the deck)
        a, b, c = line(0.0, 240.0), line(0.0, 240.0, 8.5), line(80.0, 160.0, -8.5)
        zs = [np.full(len(a), 12.0), np.full(len(b), 12.4), np.full(len(c), 13.3)]
        zs[1][20:35] += 1.3                             # (and one that is one surface with the first, then not, then is)
        zs[1] = np.convolve(np.pad(zs[1], 4, mode="edge"), np.ones(9) / 9, "valid")
        new = roads._beside_one([a, b, c], zs, [0, 1, 2], [8.0] * 3, [1.0] * 3, [(0, 1), (2, 3), (4, 5)],
                                {n: 2 for n in range(6)})
        for k in range(3):
            self.assertLess(bend(new[k]), max(bend(zs[k]), 3.1) + 0.2, k)

    def test_a_fork(self):
        # (0.5 m apart in height where they part: no kerb while their edges touch, no step where they stop to)
        lines = [line(0.0, 240.0), np.c_[line(0.0, 240.0)[:, 0], np.linspace(4.0, 24.0, 61)]]
        zs = [np.full(61, 12.0), np.full(61, 12.5)]
        new = self.one(lines, zs, [8.0, 8.0], [1.0, 1.0])
        touch = lines[1][:, 1] < 8.9
        self.assertLess(float(np.abs(new[0] - new[1])[touch][1:].max()), 0.05)
        self.assertLess(max(bend(z) for z in new), 1.5)
        self.assertAlmostEqual(float(new[0][-1]), 12.0)


if __name__ == "__main__":
    unittest.main()
