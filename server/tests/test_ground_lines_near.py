"""roads._ground_lines_near: the ground roads' lines with an end near a tunnel line (tunnel_side_ground's), their ends
tested all at once."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import roads  # noqa: E402

M = roads.CHAIN_END_M
XY = np.array([[0.0, 0.0], [100.0, 0.0]])      # the tunnel line: its box is x 0..100, y 0


def one_by_one(xy, ground):
    """What the rule is, line by line (as it was written before)."""
    lines = [np.asarray(ln, np.float64).reshape(-1, 2) for gk, lns in sorted((ground or {}).items()) if gk[1] == "g"
             for ln in lns if len(ln) >= 2]
    lo, hi = xy.min(axis=0) - M, xy.max(axis=0) + M
    return [ln for ln in lines if ((ln[[0, -1]] >= lo) & (ln[[0, -1]] <= hi)).all(axis=1).any()]


class GroundLinesNearTest(unittest.TestCase):
    def kept(self, ground, xy=XY):
        return [ln.tolist() for ln in roads._ground_lines_near(xy, ground)]

    def test_a_line_ending_on_the_tunnel_is_kept(self):
        ends_on_it = [[50.0, 40.0], [50.0, 0.0]]
        self.assertEqual(self.kept({("a", "g"): [ends_on_it]}), [ends_on_it])

    def test_a_line_crossing_it_with_both_ends_away_is_not(self):
        self.assertEqual(self.kept({("a", "g"): [[[50.0, -40.0], [50.0, 0.0], [50.0, 40.0]]]}), [])

    def test_an_end_just_inside_the_margin_and_one_just_outside(self):
        inside = [[100.0 + M - 0.01, 0.0], [300.0, 0.0]]
        outside = [[100.0 + M + 0.01, 0.0], [300.0, 0.0]]
        self.assertEqual(self.kept({("a", "g"): [inside, outside]}), [inside])

    def test_only_the_ground_keys_in_their_order_and_no_single_points(self):
        a, b = [[10.0, 0.0], [10.0, 5.0]], [[20.0, 0.0], [20.0, 5.0]]
        ground = {("z", "g"): [b], ("a", "g"): [a, [[30.0, 0.0]]], ("a", "t"): [[[40.0, 0.0], [40.0, 5.0]]]}
        self.assertEqual(self.kept(ground), [a, b])

    def test_no_ground(self):
        self.assertEqual(self.kept(None), [])
        self.assertEqual(self.kept({}), [])
        self.assertEqual(self.kept({("a", "t"): [[[0.0, 0.0], [1.0, 1.0]]]}), [])

    def test_the_same_lines_as_asked_one_by_one(self):
        rng = np.random.default_rng(20261115)
        for _ in range(40):
            xy = rng.uniform(-200, 200, (int(rng.integers(2, 8)), 2))
            ground = {(f"f{k:03d}", "g" if k % 4 else "t"):
                      [rng.uniform(-400, 400, (int(rng.integers(1, 6)), 2)) for _ in range(int(rng.integers(0, 4)))]
                      for k in range(60)}
            got, want = roads._ground_lines_near(xy, ground), one_by_one(xy, ground)
            self.assertEqual(len(got), len(want))
            for a, b in zip(got, want):
                np.testing.assert_array_equal(a, b)


class StreetsOverTest(unittest.TestCase):
    """roads._streets_over: a junction of the streets over a tunnel beside its line is no slip road joining it."""
    HALF = [[50.0, 0.8], [90.0, 30.0]]          # a street split 0.8 m off the tunnel's line ...
    OTHER = [[10.0, -30.0], [50.0, 0.8]]        # ... its other half

    def ends(self, ground):
        """The ends still within CHAIN_END_M of the tunnel's line."""
        got = roads._streets_over(XY, roads._ground_lines_near(XY, ground), ground)
        return sorted(tuple(p) for ln in got for p in (ln[0], ln[-1]) if 0 <= p[0] <= 100 and abs(p[1]) < M)

    def test_a_junction_beside_the_line_is_the_streets_own(self):
        self.assertEqual(self.ends({("a", "g"): [self.HALF], ("b", "g"): [self.OTHER]}), [])
        self.assertEqual(self.ends({("a", "g"): [self.HALF, self.OTHER]}), [])       # (one road's two parts)

    def test_a_side_street_meeting_a_through_street_there(self):
        self.assertEqual(self.ends({("a", "g"): [self.HALF], ("b", "g"): [[[10.0, -31.2], [90.0, 32.8]]]}), [])

    def test_a_slip_road_on_the_line_still_joins(self):
        on = [[50.0, 0.0], [90.0, 30.0]]
        self.assertEqual(self.ends({("a", "g"): [on], ("b", "g"): [[[50.0, 0.0], [20.0, 40.0]]]}), [(50.0, 0.0)] * 2)

    def test_a_lone_end_beside_the_line_still_joins(self):
        self.assertEqual(self.ends({("a", "g"): [self.HALF]}), [(50.0, 0.8)])

    def test_the_other_end_is_kept_as_it_is(self):
        ln = [[50.0, 0.8], [60.0, 20.0], [80.0, 0.0]]       # (over the tunnel at one end, joining it at the other)
        self.assertEqual(self.ends({("a", "g"): [ln], ("b", "g"): [self.OTHER]}), [(80.0, 0.0)])

    def test_the_tunnel_is_buried_under_such_a_junction(self):
        xy = np.c_[np.arange(0.0, 601.0, 5.0), np.zeros(121)]
        s, g = xy[:, 0].copy(), np.full(121, 5.0)
        spec = type("Spec", (), {"cls": "secondary", "width": 7.0})()
        half = [[300.0, 0.8], [420.0, 8.0], [500.0, 60.0]]
        def held(ground):
            return int(np.isinf(roads.tunnel_side_ground(xy, s, g, spec, lambda p: np.full(len(p), 5.0), ground)[0]).sum())
        self.assertGreater(held({("a", "g"): [half]}), 20)
        self.assertEqual(held({("a", "g"): [half], ("b", "g"): [[[200.0, -40.0], [300.0, 0.8]]]}), 0)


if __name__ == "__main__":
    unittest.main()
