"""firstreads.py: what the plans of a teleport's first cells read, fetched ahead (earthd.Server.first_reads)."""
import os
import sys
import threading
import types
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import earthd  # noqa: E402
import firstreads  # noqa: E402
import mapcells  # noqa: E402
import surface  # noqa: E402

KEY = mapcells.CellKey(14, 4578, 6386)


def layer(key=KEY, inside=6, far=True):
    """A roads layer of one diagonal road in cell key, and (far) one that runs 0.2 degrees past it."""
    lon0, lat0, lon1, lat1 = key.bounds()
    t = np.linspace(0.02, 0.98, inside)
    ll = np.stack([lon0 + t * (lon1 - lon0), lat0 + t * (lat1 - lat0)], 1)
    if far:
        ll = np.vstack([ll, [[lon1 + 0.2, lat1 + 0.2]]])

    class Feats:
        lonlat = ll

        def __len__(self):
            return 2
    return Feats()


class Map:
    def __init__(self, feats=None, there=(), fail=()):
        self.feats, self.there, self.fail = feats or layer(), set(there), set(fail)
        self.made, self.lock, self.now, self.most = [], threading.Lock(), 0, 0

    def cell(self, key, layers, kind):
        assert layers == ("roads",)
        return types.SimpleNamespace(layers={"roads": self.feats})

    def has(self, key, layer):
        return str(key) in self.there

    def layer_arrays(self, key, layer, kind):
        with self.lock:
            self.now += 1
            self.most = max(self.most, self.now)
        threading.Event().wait(0.002)
        with self.lock:
            self.now -= 1
            self.made.append(str(key))
        if str(key) in self.fail:
            raise OSError("no answer")


class Dem:
    def __init__(self, then=lambda: None):
        self.batches, self.then = [], then

    def raw_ahead(self, keys):
        self.batches.append(list(keys))
        self.then()


class FirstReadsTest(unittest.TestCase):
    def test_the_tiles_under_the_cells_roads(self):
        got = firstreads.road_tiles(layer(inside=200), KEY, 16)
        self.assertEqual(len(got), len(set(got)))
        self.assertTrue({(16, KEY.x * 4 + i, KEY.y * 4 + 3 - i) for i in range(4)} <= set(got))
        self.assertTrue(all((x >> 2, y >> 2) == (KEY.x, KEY.y) for _z, x, y in got),
                        "the point 0.2 degrees off is another cell's")

    def test_the_land_cover_of_the_town_test(self):
        """The cells grading._town_specs asks for: the whole layer's box, its far point too."""
        f = layer()
        want = mapcells.cells_for_points(*surface.warp(f.lonlat[:, 1], f.lonlat[:, 0]))
        self.assertEqual(firstreads.cover_cells(f), list(want))
        self.assertGreater(len(want), 20)

    def test_run(self):
        cells = [str(k) for k in firstreads.cover_cells(layer())]
        md, dem = Map(there=cells[:3], fail=cells[5:6]), Dem()
        n = firstreads.run(md, dem, [KEY, KEY], 16, lambda: False)
        self.assertEqual(sorted(md.made), sorted(cells[3:]), "each once, those on disk not; one that fails stops none")
        self.assertLessEqual(md.most, firstreads.COVER_THREADS)
        got = [t for b in dem.batches for t in b]
        self.assertEqual(got, firstreads.road_tiles(layer(), KEY, 16))
        self.assertTrue(all(len(b) <= firstreads.DEM_BATCH for b in dem.batches))
        self.assertEqual(n, (len(got), len(cells) - 4))

    def test_a_place_left_begins_nothing_more(self):
        left = []
        md, dem = Map(layer(inside=400)), Dem(then=lambda: left.append(1))
        with mock.patch.object(firstreads, "DEM_BATCH", 1):
            firstreads.run(md, dem, [KEY], 16, lambda: bool(left))
        self.assertEqual(len(dem.batches), 1)
        self.assertLess(len(md.made), len(firstreads.cover_cells(md.feats)))
        md, dem = Map(), Dem()
        self.assertEqual(firstreads.run(md, dem, [KEY], 16, lambda: True), (0, 0))
        self.assertEqual((md.made, dem.batches), ([], []))

    def test_no_heights_do_not_keep_the_land_cover(self):
        def fail():
            raise OSError("server down")
        md = Map()
        firstreads.run(md, Dem(then=fail), [KEY], 16, lambda: False)
        self.assertEqual(len(md.made), len(firstreads.cover_cells(layer())))

    def test_offline_and_ungraded_fetch_nothing(self):
        for kw in ({"net": types.SimpleNamespace(offline_flag=True)}, {"grading": False}, {"mapdata": None}):
            s = types.SimpleNamespace(**{"net": types.SimpleNamespace(offline_flag=False), "grading": True,
                                         "mapdata": Map(), **kw})
            self.assertIsNone(earthd.Server.first_reads(s, None, 0.0, 0.0))

    def test_the_first_blocks_cells(self):
        s = types.SimpleNamespace(net=types.SimpleNamespace(offline_flag=False), grading=True, mapdata=Map(), dem=Dem(),
                                  surface=None, layout=types.SimpleNamespace(block=1024), is_abandoned=lambda a: a != 7)
        with mock.patch.object(firstreads, "run") as run:
            earthd.Server.first_reads(s, types.SimpleNamespace(id=7, lat=36.8257, lon=-79.3981), 0.0, 0.0).join()
        md, dem, keys, zoom, gone = run.call_args.args
        self.assertEqual([tuple(k)[1:] for k in keys], [(4578, 6386), (4578, 6387)])
        self.assertEqual((md, dem, zoom, gone()), (s.mapdata, s.dem, earthd.gradingmod.PROFILE_ZOOM, False))
        self.assertFalse(run.call_args.kwargs["cover"])


if __name__ == "__main__":
    unittest.main()
