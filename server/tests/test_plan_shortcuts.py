"""The shortcuts of a dense place's plans (bug 79, 2026-12-31) answer as the whole reckoning does."""
import os
import random
import sys
import types
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import grading  # noqa: E402
import seaislands  # noqa: E402


class CopiesTest(unittest.TestCase):
    def test_others_leaves_out_the_copies_and_only_them(self):
        """grading._others by one number of a part first: as _is_copy of every part, at the tolerance's edge, turned
        round, for lists, single points, empty parts and other types too."""
        r = random.Random(79)
        copies = 0
        for _ in range(400):
            own = np.cumsum([[r.uniform(-40, 40), r.uniform(-40, 40)] for _ in range(r.randint(2, 6))], axis=0)
            rest = []
            for _k in range(30):
                b = own + r.choice((0.0, 1e-5, 0.4, 0.999, 1.0, 1.001, 3.0)) * np.array(
                    r.choice(((1, 0), (-1, 0), (0, 1), (.7, .7))), float)
                b = b[::-1].copy() if r.random() < .5 else b
                kind = r.randrange(12)
                rest.append(b.tolist() if kind == 0 else b.astype(np.float32) if kind == 1 else b[:1] if kind == 2 else
                            np.zeros((0, 2)) if kind == 3 else np.c_[b, b[:, 0]] if kind == 4 else
                            b * np.nan if kind == 5 else b)
            want = [b for b in rest if not grading._is_copy(own, b)]
            got = grading._others(own, rest)
            self.assertEqual([id(b) for b in got], [id(b) for b in want])
            copies += len(rest) - len(want)
        self.assertGreater(copies, 1000)


class IslandCellsTest(unittest.TestCase):
    def test_the_cells_round_the_points_are_each_looked_at(self):
        """seaislands.Islands.apply looks at the cells of all its points, whatever their order, in the same order."""
        import seacarve
        r = np.random.default_rng(79)
        for n in (1, 2, 5000):
            la, lo = 33.75 + r.uniform(-.05, .05, n), -84.38 + r.uniform(-.05, .05, n)
            if n > 2:
                la[:2500], lo[:2500] = np.sort(la[:2500]), np.sort(lo[:2500])
            isl = seaislands.Islands(types.SimpleNamespace(md=object(), dem=object()))
            asked = []
            isl._cell = asked.append
            z = np.zeros(n)
            self.assertIs(isl.apply(la, lo, z), z)
            mx, my = seacarve._merc(la, lo)
            cells = sorted({(int(np.floor(a / seacarve.CELL_PX)), int(np.floor(b / seacarve.CELL_PX)))
                            for a, b in zip(mx, my)})
            self.assertEqual(asked, [(x + dx, y + dy) for x, y in cells for dx in (-1, 0, 1) for dy in (-1, 0, 1)])


if __name__ == "__main__":
    unittest.main()
