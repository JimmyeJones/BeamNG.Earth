"""The decks of a chain fit each other after the merges (roads.DECK_FIT_ON): one height at every joint, and room for a
truck over every deck of a lower level. Baltimore's I-95 / I-395 interchange before its lidar had come: a 3.06 m wall
across I-95 northbound's left lanes at a joint, and a ramp crossing another at a car's roof."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import roads  # noqa: E402

CLEAR = roads.deck_road_clear(None)


def line(a, b, step=4.0):
    a, b = np.asarray(a, float), np.asarray(b, float)
    n = int(round(np.hypot(*(b - a)) / step)) + 1
    t = np.linspace(0.0, 1.0, n)[:, None]
    return np.c_[a + t * (b - a), np.zeros(n)]


def flat(xy):
    return np.zeros(len(xy))


def at(ln, z, x, y):
    d = np.hypot(ln[:, 0] - x, ln[:, 1] - y)
    return float(np.asarray(z)[int(np.argmin(d))])


class DeckFit(unittest.TestCase):
    def test_three_levels_over_each_other(self):
        """Each deck clears the one under it, also where that one rose over a third."""
        lines = [line((-400, 0), (400, 0)), line((1.3, -398), (1.3, 402)), line((-300, -303), (300, 304))]
        zs = roads.deck_profile(lines, flat, [(0, 400.0, 0.0)], clear=CLEAR, levels=[1., 2., 3.], widths=[8.] * 3)
        z = [at(ln, v, 0, 0) for ln, v in zip(lines, zs)]
        self.assertGreater(z[1] - z[0], CLEAR - 1.2)
        self.assertGreater(z[2] - z[1], CLEAR - 1.2)

    def split(self):
        """A carriageway in two parts of different levels, the second beside a higher deck of its own level."""
        lines = [line((-400, 0), (0, 0)), line((0, 0), (500, 0)), line((-60, 20), (560, 20))]
        zs = [np.full(len(lines[0]), 6.0), np.full(len(lines[1]), 6.0), np.full(len(lines[2]), 9.5)]
        return lines, zs

    def test_no_step_at_a_joint_after_the_merge(self):
        lines = self.split()[0]
        # (a road under the twin alone: it stands higher, and lifts the part of its level beside it)
        zs = roads.deck_profile(lines, flat, [(2, 90.0, 3.0), (0, 200.0, -2.0)], clear=CLEAR, levels=[3., 2., 2.],
                                widths=[12.] * 3)
        self.assertLess(abs(float(zs[0][-1]) - float(zs[1][0])), 0.02)

    def test_a_joint_is_closed_upward_without_an_edge(self):
        lines, _ = self.split()
        zs = [np.full(len(lines[0]), 6.0), np.full(len(lines[1]), 9.0), np.full(len(lines[2]), 9.0)]
        out = roads._close_joints(lines, zs)
        self.assertAlmostEqual(float(out[0][-1]), 9.0, places=6)
        self.assertAlmostEqual(float(out[0][0]), 6.0, places=6)            # (the abutment stays)
        self.assertTrue((out[0] >= zs[0] - 1e-9).all())
        g = np.diff(out[0]) / 4.0
        self.assertLess(np.abs(g).max(), 0.035)
        self.assertLess(np.abs(np.diff(g)).max() / 4.0 * 40.0 ** 2, 2.0)     # m/s2 at 40 m/s
        for a, b in zip(out[1:], zs[1:]):
            np.testing.assert_array_equal(a, b)

    def test_a_closed_joint_stays_as_it_is(self):
        lines, zs = self.split()
        for a, b in zip(roads._close_joints(lines, zs), zs):
            np.testing.assert_array_equal(a, b)

    def test_room_for_a_truck_and_no_change_where_there_is(self):
        lines = [line((-400, 0), (400, 0)), line((1.3, -398), (1.3, 402))]
        arcs = [np.linspace(0, 800, len(ln)) for ln in lines]
        over = roads._deck_crossings(lines)
        need = CLEAR - roads.MIN_BRIDGE_HEADROOM_M - roads.BRIDGE_HEADROOM_MARGIN_M + roads.DECK_FIT_HEADROOM_M
        low = [np.full(len(lines[0]), 6.0), np.full(len(lines[1]), 6.0 + 3.0)]
        out = roads._keep_room(lines, low, over, [1., 2.], arcs, CLEAR, None)
        self.assertGreaterEqual(at(lines[1], out[1], 0, 0) - at(lines[0], out[0], 0, 0), need - 0.02)
        np.testing.assert_array_equal(out[0], low[0])
        self.assertAlmostEqual(float(out[1][0]), 9.0, places=6)
        high = [low[0], np.full(len(lines[1]), 6.0 + need + 0.1)]
        self.assertIs(roads._keep_room(lines, high, over, [1., 2.], arcs, CLEAR, None), high)


if __name__ == "__main__":
    unittest.main()
