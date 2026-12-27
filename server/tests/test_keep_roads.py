"""What mapdata's memory of decoded layers lets go first (MapData._least_worth): one city cell's plan reads the roads of
~114 cells again and again and each cell's buildings and structures once. No engine or network required."""
import sys
import threading
import types
import unittest
from collections import OrderedDict
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mapdata  # noqa: E402

MB = 1_000_000


class KeepRoads(unittest.TestCase):
    def store(self):
        md = types.SimpleNamespace(_mem=OrderedDict(), _mem_bytes=0, _mem_lock=threading.Lock())
        md._least_worth = lambda new: mapdata.MapData._least_worth(md, new)
        return md

    def put(self, md, cell, layer, mb):
        mapdata.MapData._remember(md, (cell, layer), (types.SimpleNamespace(), None, int(mb * MB)))
        self.assertEqual(md._mem_bytes, sum(e[2] for e in md._mem.values()))
        self.assertIn((cell, layer), md._mem, "the one just kept stays")

    def kept(self, md, layer):
        return [k[0] for k in md._mem if k[1] == layer]

    def fill(self, on):
        """20 cells' roads (3 MB), buildings (5), structures (10) and water (0.1) at 100 MB."""
        md = self.store()
        with mock.patch.multiple(mapdata, MEM_MB=100, KEEP_ROADS=on):
            for c in range(20):
                for layer, mb in (("roads", 3), ("buildings", 5), ("infrastructure", 10), ("water", 0.1)):
                    self.put(md, c, layer, mb)
                self.assertLessEqual(md._mem_bytes, 100 * MB)
        return md

    def test_the_roads_stay(self):
        md = self.fill(True)
        self.assertEqual(self.kept(md, "roads"), list(range(20)))
        self.assertEqual(self.kept(md, "water"), list(range(20)), "the small ones are not worth letting go")
        self.assertEqual(self.kept(md, "infrastructure")[-1], 19, "the newest of the others is there")

    def test_off_the_oldest_goes(self):
        md = self.fill(False)
        self.assertLess(len(self.kept(md, "roads")), 8)

    def test_roads_alone_go_oldest_first(self):
        md = self.store()
        with mock.patch.multiple(mapdata, MEM_MB=100, KEEP_ROADS=True):
            for c in range(50):
                self.put(md, c, "roads", 3)
            self.put(md, 0, "buildings", 5)
        self.assertEqual(self.kept(md, "roads"), list(range(19, 50)))
        self.assertEqual(self.kept(md, "buildings"), [0], "a layer of another kind keeps its share")

    def test_one_larger_than_all_is_kept_alone(self):
        md = self.store()
        with mock.patch.multiple(mapdata, MEM_MB=100, KEEP_ROADS=True):
            self.put(md, 0, "roads", 3)
            self.put(md, 1, "infrastructure", 150)
        self.assertEqual(list(md._mem), [(1, "infrastructure")])


if __name__ == "__main__":
    unittest.main()
