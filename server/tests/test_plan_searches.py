"""The plans' searches over many lines answer as the plain ones they stand for (2026-12-31, downtown Chicago)."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import railways  # noqa: E402
import roads  # noqa: E402


def lines(rng, n, size):
    return [np.cumsum(rng.uniform(-size, size, (rng.integers(2, 7), 2)), axis=0) + rng.uniform(-300, 300, 2)
            for _ in range(n)]


class PlanSearches(unittest.TestCase):
    def test_under_deck_any(self):
        rng = np.random.default_rng(3)
        parts = lines(rng, 60, 60.0)
        boxes = railways.part_boxes(parts)
        hits = 0
        for k in range(1500):
            b = parts[k % 60]
            pt = b[0] + (b[-1] - b[0]) * rng.uniform() + rng.normal(0, 8, 2)
            want = any(railways.under_deck_at(p, pt, 3.0) for p in parts)
            self.assertEqual(railways.under_deck_any(parts, boxes, pt, 3.0), want)
            hits += want
        self.assertTrue(50 < hits < 1450, hits)
        self.assertFalse(railways.under_deck_any([], railways.part_boxes([]), np.zeros(2), 3.0))

    def test_ground_lines_near(self):
        rng = np.random.default_rng(5)

        def plain(xy, ground):
            lo, hi = xy.min(0) - roads.CHAIN_END_M, xy.max(0) + roads.CHAIN_END_M
            return [ln for gk, lns in sorted(ground.items()) if gk[1] == "g" for ln in lns if len(ln) >= 2
                    and any(((e >= lo) & (e <= hi)).all() for e in (ln[0], ln[-1]))]

        def same(xy, ground):
            got, want = roads._ground_lines_near(xy, ground), plain(xy, ground)
            self.assertEqual([g.tolist() for g in got], [w.tolist() for w in want])
            return len(got)
        ground = {(i, "g" if i % 5 else "t"): lines(rng, 3, 40.0) for i in range(80)}
        asked = lines(rng, 12, 90.0)
        self.assertGreater(sum(same(xy, ground) for xy in asked), 10)
        for change in (lambda: ground.update({(200, "g"): [asked[0]]}), lambda: ground[(1, "g")].append(asked[1]),
                       lambda: ground.update({(2, "g"): [asked[2]]}), lambda: ground.pop((3, "g"))):
            change()
            for xy in asked:
                same(xy, ground)
        self.assertEqual(roads._ground_lines_near(asked[0], None), [])


if __name__ == "__main__":
    unittest.main()
