"""A terrain block painted before its unmapped lots could be made (aprons.py: a layer still on its way) is painted again
once they are, when one reaches it (Server.lots_due, Connection.roads_refresh): after a first visit or a teleport the
block the player stood on kept grass where a lot belongs."""
import asyncio
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import aprons  # noqa: E402
import earthd  # noqa: E402
import mapcells  # noqa: E402
import mapgeom  # noqa: E402
import surface as sf  # noqa: E402
import test_aprons as ta  # noqa: E402
from test_gasstations import _Writer  # noqa: E402


class _MD(ta.FakeMD):
    def __init__(self, layers, missing=()):
        super().__init__(layers, missing)
        self.fetch = lambda key, layer: False       # (put off)

    def prefetch(self, key, layers):
        return self.fetch(key, layers[0])

    def versions(self):
        return {}


class _Surface(sf.Surface):
    """Grass everywhere, the roads complete: only the lots can be short."""
    def block_classes(self, frame, cx, cy, lat, lon):
        return np.full(np.shape(lat), 30, np.uint8), True

    def roads(self, lat, lon):
        return [], True


class _Dem:
    def sample(self, lat, lon, zoom, progress=None):
        return np.full(np.shape(lat), 100.0)

    def stats_snapshot(self):
        return {}


class LotsRefreshTest(unittest.TestCase):
    def setUp(self):
        for d in (aprons._memo, aprons._waiting, aprons._asked, aprons._looked):
            d.clear()
        for name, v in (("RECHECK_S", 0.0), ("PUT_OFF_WAIT_S", 0.0)):
            p = mock.patch.object(aprons, name, v)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(earthd, "LOTS_LOOK_S", 0.0)
        p.start()
        self.addCleanup(p.stop)

    def server(self, buildings, missing=("places",)):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        md = _MD(ta.md_with(buildings, ["commercial"] * len(buildings)).data, missing)
        md.data["land_use"] = mapgeom.empty("land_use")
        md.data["infrastructure"] = mapgeom.empty("infrastructure")
        sur = _Surface(md)
        self.addCleanup(sur.close)
        s = earthd.Server(tmp.name, os.path.join(tmp.name, "cache"), imagery=None, cells=64, block=1024, surface=sur)
        self.addCleanup(s.hm_pool.shutdown)
        self.addCleanup(s.tile_pool.shutdown)
        s.dem = _Dem()
        s.mapdata = md
        a = s.new_anchor(ta.LAT0, ta.LON0)
        s.anchors[a.id] = a
        return s, md, a

    def drive(self, s, a, md, arrive, wait=lambda s: False):
        """The first block built and in use, its poses, arrive(md), then more poses: (asphalt of the first, of the one
        shown last, blocks built)."""
        async def go():
            c = earthd.Connection(s, None, _Writer())
            c.terrain_msg = lambda k, info: {"cx": k[1], "cy": k[2]}
            built, terrain = [], s.terrain

            async def counted(*args, **kw):
                built.append(args[1:3])
                return await terrain(*args, **kw)
            s.terrain = counted
            info = await s.terrain(a, 0.0, 0.0)
            key = (a.id, 0.0, 0.0)
            s.hm_committed.append(key)
            first = self.asphalt(s, info)
            for _ in range(5):
                c.roads_refresh(a.id)
                await asyncio.sleep(0.02)
            early = len(built)
            arrive(md)
            end = time.monotonic() + 60
            while (s.roads_rebuild or c.roads_busy) and time.monotonic() < end:
                c.roads_refresh(a.id)
                await asyncio.sleep(0.02)
            for _ in range(5):
                c.roads_refresh(a.id)
                await asyncio.sleep(0.02)
            return first, self.asphalt(s, s.hm[key]), early, len(built)
        return asyncio.run(go())

    def asphalt(self, s, info):
        from PIL import Image
        if sf.ASPHALT not in info["mats"]:
            return 0
        return int((np.asarray(Image.open(os.path.join(s.out_dir, info["layers"][sf.ASPHALT]))) > 0).sum())

    def test_painted_again_once_when_its_lots_come(self):
        s, md, a = self.server([ta.box(-10, -10, 20, 20)])
        first, last, early, built = self.drive(s, a, md, lambda md: md.missing_layers.clear())
        self.assertEqual((first, early), (0, 1))
        self.assertGreater(last, 500)
        self.assertEqual(built, 2)

    def test_not_painted_again_without_a_lot_in_reach(self):
        s, md, a = self.server([])
        self.assertEqual(self.drive(s, a, md, lambda md: md.missing_layers.clear())[3], 1)
        self.assertEqual(s.roads_rebuild, set())

    def test_complete_block_is_built_once(self):
        s, md, a = self.server([ta.box(-10, -10, 20, 20)], missing=())
        first, last, early, built = self.drive(s, a, md, lambda md: None)
        self.assertGreater(first, 500)
        self.assertEqual((first, built), (last, 1))

    def test_a_source_that_was_down_and_came_back(self):
        """Made without the places after they failed: painted again when they are here, not RETRY_S later."""
        s, md, a = self.server([ta.box(-10, -10, 20, 20)])
        md.data["buildings"].attrs["class"][:] = ""
        md.data["places"] = ta.feats("places", [(mapgeom.POINT, [(0.0, 0.0)])], basic_category=["restaurant"],
                                     confidence=[0.9], operating_status=["open"])

        def down(key, layer):
            raise OSError("down")
        md.fetch = down
        keys = mapcells.cells_for_bbox(ta.LAT0 - 0.005, ta.LON0 - 0.006, ta.LAT0 + 0.005, ta.LON0 + 0.006)
        end = time.monotonic() + 20
        while any(aprons.cell_aprons(md, k)[0] is None for k in keys) and time.monotonic() < end:
            time.sleep(0.02)
        first, last, early, built = self.drive(s, a, md, lambda md: md.missing_layers.clear())
        self.assertEqual((first, early, built), (0, 1, 2))
        self.assertGreater(last, 500)

    def test_its_photo_is_drawn_anew_once(self):
        """The repaint does not take the photo kept on disk without the lots; the next build takes the new one."""
        s, md, a = self.server([ta.box(-10, -10, 20, 20)], missing=())
        key = (a.id, 0.0, 0.0)
        cells = [ta.mapcells.cell_of(ta.LAT0, ta.LON0)]
        s.base_revisit_key = lambda *x, **k: "bk"
        s._base_revisited = lambda *x: "kept.png"
        self.assertEqual(s._base_from_revisit(a, 0.0, 0.0, []), ("kept.png", "bk"))
        end = time.monotonic() + 20
        while not s.lots_due(a, key, cells) and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(s._base_from_revisit(a, 0.0, 0.0, []), (None, "bk"))
        self.assertEqual(s._base_from_revisit(a, 0.0, 0.0, []), ("kept.png", "bk"))


if __name__ == "__main__":
    unittest.main()
