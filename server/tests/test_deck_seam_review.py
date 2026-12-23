"""Decks' trimmed edges at a tile seam and with a sidewalk on one side (review of fix-lanewalls)."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import roadmesh  # noqa: E402
import roads  # noqa: E402


def deck(fid, w, n, **kw):
    c = {"m": "x", "w": w, "tl": 10.0, "p": 20, "deck": True, "fixed": True, "fid": fid, "dd": 1.45, "n": n, **kw}
    return roadmesh.ribbons([c])[0], c


@unittest.skipUnless(hasattr(roadmesh, "_past_halfway"), "without the decks kept past halfway (fix-lanewalls)")
class PastHalfwaySeamTest(unittest.TestCase):
    """A deck kept past halfway to the one beside it, a road under that strip leaving it: drawn by two tiles, its edge at
    their seam is one."""

    def edge(self, rows, near, low):
        """y of the 22 m deck's right edge at its rows, drawn alone (a tile's piece), the decks round it at hand."""
        rb = [deck("a", 22.0, rows)]
        return np.asarray(roadmesh.trim_overlaps(rb, near, ground=[low])[0][0][1])[:, 1]

    def test_one_edge_at_the_seam(self):
        x = np.arange(0.0, 81.0, 8.0)
        whole = [[q, 0.0, 20.9] for q in x]
        near = [deck("a", 22.0, whole), deck("b", 10.0, [[q, -15.5, 20.0] for q in x])]
        worst = 0.0
        for off in np.arange(10.0, 70.0, 3.0):
            # (a 4 m street 2.9 m under, crossing the strip at 27 degrees)
            low = {"m": "x", "w": 4.0, "tl": 10.0, "p": 5, "n": [[off - 60.0, -38.0, 18.0], [off + 60.0, 22.0, 18.0]]}
            for k in range(2, len(x) - 2):
                a, b = self.edge(whole[:k + 1], near, low), self.edge(whole[k:], near, low)
                worst = max(worst, abs(float(a[-1] - b[0])))
        self.assertLess(worst, 0.05)


@unittest.skipUnless(hasattr(roads, "outer_lane_mid"), "without the lanes' seam (fix-lanewalls)")
class WalkSeamTest(unittest.TestCase):
    """The seam between two decks lies halfway between their nearest lanes; a sidewalk on a deck's far side, its slab that
    much off its road's line, moves it nowhere."""

    def seam(self, walk):
        spec = roads.Spec(7.0, "paved", True, "secondary", False, lanes=2)
        w, dc = roads._deck_frame(spec, walk)
        rb = [deck("a", w, [[q, dc, 20.9] for q in (0.0, 40.0, 80.0)], lm=roads.outer_lane_mid(spec, dc)),
              deck("b", 10.0, [[q, -5.0, 20.0] for q in (0.0, 40.0, 80.0)], lm=(0.0, 0.0))]
        return float(np.asarray(roadmesh.trim_overlaps(rb)[0][0][1])[1, 1])

    def test_a_walk_on_the_far_side(self):
        self.assertAlmostEqual(self.seam((2.0, (1,))), self.seam(None), delta=0.05)


if __name__ == "__main__":
    unittest.main()
