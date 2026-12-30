"""#311: a block's stand-in photo carries its roads. On a fast first drive (NASA Pkwy West, 120 mph, 2026-12-28) the
imagery was 10 m satellite texels and the far textures coarse or not there yet: the road had the grass's colour, only its
painted lines showed, until the block's full photo came."""
import os
import sys
import tempfile
import types
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import blockworker  # noqa: E402
import earthd  # noqa: E402
import surface  # noqa: E402
import test_far_standin as far  # noqa: E402
from test_snowcover import winter  # noqa: E402
from test_standin_layer import grid, layer  # noqa: E402

SIZE, PX = 256.0, 512
X0 = Y0 = -SIZE / 2
GRASS = (150, 165, 120)


class Surf:
    """A Surface whose cell's every hook fails the test when asked (test_standin_layer.layer), like its md."""
    urban = None

    def __init__(self, feats=None):
        self.feats = [layer()] if feats is None else feats

    def roads_at_hand(self, _la, _lo):
        return self.feats, len(self.feats) + 1

    def __getattr__(self, name):
        if name.startswith("__") or name == "clear_fuel_pads":       # (_take_pads: every job's)
            raise AttributeError(name)
        raise AssertionError(f"a stand-in photo asked for {name}")


def photo():
    return np.full((PX, PX, 3), GRASS, np.uint8)


class PaintStandinTest(unittest.TestCase):
    def setUp(self):
        self.frame = grid(8)[0]

    def paint(self, surf, **kw):
        return np.asarray(surface.paint_standin(photo(), self.frame, X0, Y0, SIZE, surf, **kw))

    def test_the_roads_are_painted_and_nobody_waits(self):
        with self.assertLogs("earthd", "INFO") as said:
            out = self.paint(Surf())
        self.assertEqual(len(said.output), 1, said.output)
        self.assertIn("roads of 1 of 2 cells in memory painted", said.output[0])
        mid = out[PX // 2, 40].astype(int)
        self.assertLess(int(mid.max() - mid.min()), 20, "the street is grey")
        self.assertGreater(int(np.abs(mid - GRASS).max()), 40)
        self.assertEqual(tuple(out[40, 40]), GRASS, "the grass is left")

    def test_nothing_cached_or_no_surface_leaves_it(self):
        self.assertTrue((self.paint(Surf([])) == photo()).all())
        self.assertTrue((self.paint(None) == photo()).all())

    def test_an_error_leaves_it(self):
        class Broken:
            urban = None

            def roads_at_hand(self, _la, _lo):
                raise OSError("unreadable cell")
        with self.assertLogs("earthd", "INFO"):
            self.assertTrue((self.paint(Broken()) == photo()).all())

    def test_snow_then_only_the_road_changes(self):
        """In snow: the road takes the full photo's look (snowcover with its plow classes), the ground its own snow."""
        with winter() as sc:
            sc.set_provider(lambda s, w, n, e: sc.Field(0.1, uniform=sc.Table(((0, 8, 3, 0),), sc.NO_ROAD)))
            spec = sc.spec_for_square(self.frame, X0, Y0, SIZE)
            self.assertIsNotNone(spec)
            white = np.full((PX, PX, 3), 235, np.uint8)
            with self.assertLogs("earthd", "INFO") as said:
                out = np.asarray(surface.paint_standin(white, self.frame, X0, Y0, SIZE, Surf(), spec,
                                                       lambda la, lo: 2500.0))
        self.assertEqual(len(said.output), 1, said.output)
        self.assertTrue((out[40, 40] == 235).all(), "the snow beside it is left")
        self.assertLess(int(out[PX // 2, 30:90].astype(int).min()), 200, "the road shows")


class AtHandTest(unittest.TestCase):
    def test_a_cell_not_in_memory_is_never_decoded(self):
        """The first 311 (14bbf2052, reverted) had every cell on disk decoded again: 281 s of one drive."""
        import threading
        import mapdata
        frame = grid(8)[0]
        la, lo, _ = frame.enu_to_geodetic(np.array([X0, X0 + SIZE]), np.array([Y0, Y0 + SIZE]), 0.0)
        md = mapdata.MapData.__new__(mapdata.MapData)
        md._mem, md._mem_lock = {}, threading.RLock()
        s = surface.Surface.__new__(surface.Surface)
        s.md = md
        asked = lambda *a, **k: self.fail("a cell was read")       # noqa: E731
        md.cell = md.has = asked
        s._queue = asked
        got, n = s.roads_at_hand(la, lo)
        self.assertEqual(got, [])
        self.assertGreater(n, 0)
        feats = layer()
        for k in surface.mapcells.cells_for_points(la, lo):
            md._mem[(str(k), "roads")] = (feats, None, 0)
        self.assertEqual(s.roads_at_hand(la, lo), ([feats] * n, n))


class WiredTest(unittest.TestCase):
    def written(self, tiles, render=None, **kw):
        """write_quick_base's file as an array, in a stand-in server with the crossing streets of layer()."""
        with tempfile.TemporaryDirectory() as d:
            anchor = types.SimpleNamespace(id=1, frame=grid(8)[0], zooms=[12])
            s = far.server(d, {}, render)
            s.far_standin_tiles = lambda *a: tiles(d) if tiles else []
            s.surface, s.road_widths, s.base_px, s.dem = Surf(), None, 2 * PX, None
            name = earthd.Server.write_quick_base(s, anchor, 0.0, 0.0, **kw)
            return np.asarray(earthd.Image.open(os.path.join(d, name)))

    def street_is_grey(self, rgb):
        # (the west-east street through the square's middle, the grass 100 m north of it)
        n, size = rgb.shape[0], far.LAYOUT.block * earthd.heightmap.SQUARE
        row = int(n / 2 - earthd.BASE_SHIFT_M * n / size)
        col = int(n / 2 + 100 * n / size)
        road, grass = rgb[row, col].astype(int), rgb[row - int(100 * n / size), col].astype(int)
        self.assertLess(int(np.abs(grass - GRASS).max()), 12)
        self.assertLess(int(road.max() - road.min()), 20, road)
        self.assertGreater(int(np.abs(road - grass).max()), 40)

    def test_the_server_paints_the_imagery(self):
        self.street_is_grey(self.written(None, lambda f, x0, y0, size, px, pending: (
            np.full((px, px, 3), GRASS, np.uint8), {"s2": 1})))

    def test_the_server_paints_the_far_textures(self):
        """One coarse far texture (8 m texels) over the whole block, no imagery pass."""
        def tiles(d):
            p = os.path.join(d, "far.dds")
            far.imagery.write_dds(p, np.full((256, 256, 3), GRASS, np.uint8))
            return [(p, -1024.0, -1024.0, 2048.0)]
        self.street_is_grey(self.written(tiles, far_only=True))

    def test_the_block_process_paints_it(self):
        frame = grid(8)[0]
        im = types.SimpleNamespace(render=lambda f, x0, y0, size, px, pending: (
            np.full((px, px, 3), GRASS, np.uint8), {"s2": 1}))
        st = types.SimpleNamespace(surface=Surf(), widths=None, dem=None, md=None)
        old, oldim = getattr(blockworker, "_s", None), blockworker._imagery
        blockworker._s, blockworker._imagery = st, lambda tex: im
        try:
            with tempfile.TemporaryDirectory() as d:
                rgb, used, _ = blockworker._base_photo(frame.lat0, frame.lon0, X0, Y0, SIZE, 64, {}, False, 12,
                                                       os.path.join(d, "q.png"), None, out_px=PX, quick=True, pack=False)
        finally:
            blockworker._s, blockworker._imagery = old, oldim
        self.assertGreater(int(np.abs(rgb[PX // 2, 40].astype(int) - GRASS).max()), 40, "the street is painted")


if __name__ == "__main__":
    unittest.main()
