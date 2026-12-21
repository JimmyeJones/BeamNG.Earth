"""tprobe.py's tile choice: the tiles a probed run loads."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "probes"))
import tprobe  # noqa: E402


class RunTilesTest(unittest.TestCase):
    def test_a_run_by_a_tile_corner_loads_the_tiles_its_deck_reaches(self):
        # a run just south of the corner of four 256 m tiles, never in the two north of it: a 22 m deck along it is
        # drawn there too (its slab's north half; at Fort Pitt the tile the line itself was in), so the probe must
        # load them, or its lanes fall through a slab the game draws (24.7 m, Fort Pitt's lower deck, 2026-12-21)
        t = np.linspace(0.0, 1.0, 121)[:, None]
        X = np.array([30.0, -3.0]) + t * np.array([-60.0, -5.0])
        on_run = sorted({(int(np.floor(x / 256.0)), int(np.floor(y / 256.0))) for x, y in X})
        self.assertEqual(on_run, [(-1, -1), (0, -1)])
        got = tprobe.run_tiles(X, 256.0, tprobe.TILE_MARGIN_M)
        self.assertEqual(got, [(-1, -1), (-1, 0), (0, -1), (0, 0)])
        self.assertEqual(tprobe.run_tiles(X, 256.0, 0.0), on_run)


if __name__ == "__main__":
    unittest.main()
