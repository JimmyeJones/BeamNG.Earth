"""#193: a block's stand-in photo (the imagery alone, before its own photo) carries winter's snow like the photos
before and after it. Without it the ground went white, bare for 10-80 s, white again after a teleport (Roanoke,
2026-12-28)."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import geodesy  # noqa: E402
from test_snowcover import ALPS, winter  # noqa: E402

SIZE = 1024.0
X0 = Y0 = -SIZE / 2


def flat(la, lo):
    return 2500.0           # high alpine ground: deep snow can lie there


class StandinSnowTest(unittest.TestCase):
    def setUp(self):
        cm = winter()
        self.sc = cm.__enter__()
        self.addCleanup(cm.__exit__, None, None, None)
        self.frame = geodesy.EnuFrame(*ALPS)
        self.rgb = np.full((64, 64, 3), (170, 150, 115), np.uint8)    # bare, sand-coloured imagery (not dark: a crown)

    def spec(self, table):
        sc = self.sc
        sc.set_provider(lambda s, w, n, e: sc.Field(0.1, uniform=table))
        return sc.spec_for_square(self.frame, X0, Y0, SIZE)

    def test_white_table_whitens_the_standin(self):
        sc = self.sc
        spec = self.spec(sc.Table(((0, 8, 3, 0),), sc.NO_ROAD))
        self.assertIsNotNone(spec)
        out = np.asarray(sc.standin(spec, self.rgb, self.frame, X0, Y0, SIZE, flat))
        self.assertEqual(out.shape, self.rgb.shape)
        self.assertGreater(out.astype(float).mean(), self.rgb.astype(float).mean() + 40, "the stand-in is white")

    def test_same_as_the_full_photos_snow(self):
        """The stand-in's snow is snowcover.apply's on the same heights: the photo after it looks the same."""
        sc = self.sc
        spec = self.spec(sc.Table(((0, 8, 3, 0),), sc.NO_ROAD))
        n = sc.STANDIN_GRID
        U = np.full((n, n), 2500.0)
        full = sc.apply(spec, self.rgb, self.frame, X0, Y0, SIZE, U, X0, Y0, SIZE / (n - 1))
        out = sc.standin(spec, self.rgb, self.frame, X0, Y0, SIZE, flat)
        self.assertLess(np.abs(np.asarray(out, float) - np.asarray(full, float)).max(), 2.0)

    def test_no_spec_or_dry_leaves_it(self):
        sc = self.sc
        self.assertIs(sc.standin(None, self.rgb, self.frame, X0, Y0, SIZE, flat), self.rgb)
        dry = self.spec(sc.Table(((0, 0, 0, 0),), sc.NO_ROAD))
        out = np.asarray(sc.standin(dry, self.rgb, self.frame, X0, Y0, SIZE, flat))
        self.assertLess(np.abs(out.astype(float) - self.rgb.astype(float)).max(), 2.0)

    def test_height_error_leaves_it(self):
        sc = self.sc
        spec = self.spec(sc.Table(((0, 8, 3, 0),), sc.NO_ROAD))

        def broken(la, lo):
            raise OSError("no DEM tile")
        self.assertIs(sc.standin(spec, self.rgb, self.frame, X0, Y0, SIZE, broken), self.rgb)


class QuickElsewhereCarriesSnowTest(unittest.TestCase):
    """The block process's stand-in (blockworker.base_photo quick=True) is handed the block's snow (tex["snow"])."""

    def test_tex_has_the_blocks_snow(self):
        import earthd
        src = open(earthd.__file__, encoding="utf-8").read()
        i = src.index("def _quick_elsewhere")
        body = src[i:src.index("def _base_pack", i)]
        self.assertIn('"snow": Server.base_snow(self, anchor, cx, cy)', body)

    def test_worker_quick_branch_applies_it(self):
        import blockworker
        src = open(blockworker.__file__, encoding="utf-8").read()
        i = src.index("    if quick:\n        import surface as surfacemod")
        self.assertIn("snowcover.standin(tex[\"snow\"]", src[i:i + 800])


if __name__ == "__main__":
    unittest.main()
