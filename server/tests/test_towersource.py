"""towersource.py and tools/build_towers.py: OpenStreetMap's communication masts and towers, the bundled world file."""
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "tools"))
import build_towers  # noqa: E402
import mapcells  # noqa: E402
import towersource  # noqa: E402

TSV = ('?o\t?m\t?t\t?h\t?g\n'
       '<https://www.openstreetmap.org/node/20>\t"mast"\t"communication"\t30\tPOINT(-79.6 37.1)\n'
       '<https://www.openstreetmap.org/way/30>\t"tower"\t"radio"\t"100 ft"\t'
       'POLYGON((-79.602 37.101,-79.600 37.101,-79.600 37.103,-79.602 37.101))\n'
       '<https://www.openstreetmap.org/node/40>\t"mast"\t"lighting"\t\tPOINT(-79.6 37.1)\n'
       '<https://www.openstreetmap.org/relation/50>\t"tower"\t"radio"\t\tPOINT(-79.6 37.1)\n')


class TowerSourceTest(unittest.TestCase):
    def test_tables_to_cells(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "qlever_types.tsv").write_text(TSV, encoding="utf-8")
            out = str(Path(d) / "towers.npz")
            build_towers.build(d, out)
            got = towersource.Source(out).cells([mapcells.cell_of(37.1, -79.6), mapcells.cell_of(37.102, -79.601)])
            rows = {str(i): (f, k) for f in got for k, i in enumerate(f.ids)}
            self.assertEqual(set(rows), {"osm-tower-n000000000020", "osm-tower-w000000000030"})
            f, k = rows["osm-tower-w000000000030"]
            lon, lat = np.asarray(f.parts(k)[0][0], np.float64)[0]
            self.assertAlmostEqual(lon, -79.601, places=6)          # (its box's centre)
            self.assertAlmostEqual(lat, 37.102, places=6)
            self.assertAlmostEqual(float(f.attrs["height"][k]), 30.5, places=6)
            f, k = rows["osm-tower-n000000000020"]
            self.assertAlmostEqual(float(f.attrs["height"][k]), 30.0, places=6)

    def test_bundled_file_covers_the_world(self):
        src = towersource.Source()
        for name, (s, w, n, e) in {"Smith Mountain Lake": (37.0, -79.9, 37.2, -79.5), "Oslo": (59.85, 10.6, 60.0, 10.9),
                                   "Sao Paulo": (-23.7, -46.8, -23.4, -46.5), "Tokyo": (35.5, 139.5, 35.8, 139.9),
                                   "Sydney": (-34.0, 151.0, -33.7, 151.3)}.items():
            self.assertGreater(sum(len(f) for f in src.cells(mapcells.cells_for_bbox(s, w, n, e))), 5, name)

    def test_part_of_the_cached_tiles_key(self):
        """A road tile kept without the extract is not served once it is there (or another one is)."""
        import revisit
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "towersource.py").write_text("", encoding="utf-8")
            none = revisit.source_id(d)
            (Path(d) / "data").mkdir()
            (Path(d) / "data" / "towers.npz").write_bytes(b"1")
            one = revisit.source_id(d)
            (Path(d) / "data" / "towers.npz").write_bytes(b"2")
            self.assertEqual(len({none, one, revisit.source_id(d)}), 3)
        self.assertTrue(all((Path(towersource.PATH).parents[1] / n).is_file() for n in revisit.KEYED_DATA))


if __name__ == "__main__":
    unittest.main()
