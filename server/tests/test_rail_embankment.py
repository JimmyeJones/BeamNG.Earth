"""A rail fill's foot stops at a road or another track, not a slope over them (railways._foot_limits)."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import railways  # noqa: E402


class FootLimitsTest(unittest.TestCase):
    def setUp(self):
        self.xy = np.array([[0.0, 0.0], [10.0, 0.0], [20.0, 0.0]])
        self.side = np.array([[0.0, 1.0]] * 3)        # the left side of a track running east
        self.foot = np.full(3, 5.0)

    def test_a_road_beside_the_fill_stops_its_foot(self):
        road = (np.array([[0.0, 6.0], [20.0, 6.0]]), 2.0, 0.0)
        got = railways._foot_limits(self.xy, self.side, self.foot, [], [road])
        # the road's edge is at 4 m (6 - half 2), its clearance 0.5: the foot ends at 3.5
        np.testing.assert_allclose(got, np.full(3, 3.5), atol=1e-9)

    def test_another_track_beside_the_fill_stops_its_foot(self):
        other = [("a-line", np.array([[0.0, 5.0], [20.0, 5.0]]))]
        got = railways._foot_limits(self.xy, self.side, self.foot, other, [])
        # the other deck's edge (half 2.4) and 1 m clear leave 1.6; the ballast top (1.8) is the wall's face
        np.testing.assert_allclose(got, np.full(3, railways.BALLAST_TOP_M + 0.01), atol=1e-9)

    def test_a_road_on_the_other_side_does_not_clip(self):
        road = (np.array([[0.0, -6.0], [20.0, -6.0]]), 2.0, 0.0)
        got = railways._foot_limits(self.xy, self.side, self.foot, [], [road])
        np.testing.assert_allclose(got, self.foot)

    def test_a_far_road_or_track_does_not_clip(self):
        road = (np.array([[0.0, 40.0], [20.0, 40.0]]), 2.0, 0.0)
        other = [("far", np.array([[0.0, -40.0], [20.0, -40.0]]))]
        got = railways._foot_limits(self.xy, self.side, self.foot, other, [road])
        np.testing.assert_allclose(got, self.foot)

    @staticmethod
    def _every_segment(xy, side, foot, others, crossers):
        """The limits by every point against every segment of every line, as before kernel 860."""
        lim = np.array(foot, np.float64)
        lines = [(c[0], c[1] + railways.ROAD_FOOT_CLEAR_M) for c in crossers]
        lines += [(xy_, railways.DECK_HALF_M + railways.RAIL_FOOT_CLEAR_M) for _f, xy_ in others]
        for line, extra in lines:
            a, d = line[:-1], np.diff(line, axis=0)
            for i, p in enumerate(xy):
                t = np.clip(((p - a) * d).sum(1) / np.maximum((d * d).sum(1), 1e-9), 0.0, 1.0)
                q = a + d * t[:, None]
                v = np.hypot(*(q - p).T)
                k = int(np.argmin(v))
                edge = v[k] - extra
                if (q[k] - p) @ side[i] > 0.0 and 0.0 < edge < lim[i]:
                    lim[i] = edge
        return np.maximum(lim, railways.BALLAST_TOP_M + 0.01)

    def test_the_segments_near_a_point_give_what_every_segment_gives(self):
        """A yard's tracks and roads beside, across and far off, short segments and long ones (kernel 860's grid)."""
        rng = np.random.default_rng(7)
        clipped = 0
        for _ in range(12):
            n = 120
            x = np.arange(n) * 2.0 + rng.uniform(-300, 300)
            xy = np.column_stack((x, 3.0 * np.sin(x / 40.0) + rng.uniform(-300, 300)))
            side = np.tile([0.0, rng.choice([-1.0, 1.0])], (n, 1))
            foot = rng.uniform(2.4, 6.0, n)

            def line(k):
                a = xy[rng.integers(n)] + rng.uniform(-12, 12, 2)
                h = rng.uniform(0, 2 * np.pi)
                s = np.linspace(-1, 1, k)[:, None] * rng.uniform(5, 400)
                return a + s * [np.cos(h), np.sin(h) * rng.choice([0.02, 1.0])]
            others = [(str(j), line(int(rng.integers(2, 60)))) for j in range(25)]
            crossers = [(line(int(rng.integers(2, 40))), rng.uniform(1.5, 9.0), 0.0) for _ in range(8)]
            got = railways._foot_limits(xy, side, foot, others, crossers)
            np.testing.assert_allclose(got, self._every_segment(xy, side, foot, others, crossers), rtol=0, atol=1e-9)
            clipped += int((np.asarray(got) < foot).sum())
        self.assertGreater(clipped, 100)


if __name__ == "__main__":
    unittest.main()
