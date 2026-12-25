"""seacarve: the sea floor carved under ocean polygons, deterministic and continuous across the shoreline
and across cells; the far tiles' DEM sea sunk; which water-tile samples are sea; near()."""
import gc
import math
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import geodesy  # noqa: E402
import mapcells  # noqa: E402
import revisit  # noqa: E402
import seacarve  # noqa: E402
import staging  # noqa: E402

LAT0, LON0 = 39.28, -76.59
SEA_LAT = 39.27         # the "sea": every point south of this latitude in the test's area


class Water:
    """mapgeom.Features-like: one ocean polygon (the area south of SEA_LAT) and one lake beside it."""

    def __init__(self, polys):
        self.polys = polys
        self.attrs = {"subtype": np.array([s for s, _ in polys])}
        self.kind = np.full(len(polys), 3, np.uint8)

    def parts(self, i):
        return [[np.asarray(self.polys[i][1], np.float64)]]


class Cell:
    def __init__(self, water):
        self.layers = {"water": water}


class FakeMapData:
    release = "test"

    def __init__(self, fail=False):
        self.fail = fail
        self.calls = 0

    def cell(self, key, layers=None, kind="demand"):
        self.calls += 1
        if self.fail:
            raise OSError("offline")
        ocean = [(-77.5, 38.5), (-75.5, 38.5), (-75.5, SEA_LAT), (-77.5, SEA_LAT), (-77.5, 38.5)]
        lake = [(-76.62, 39.30), (-76.61, 39.30), (-76.61, 39.31), (-76.62, 39.31), (-76.62, 39.30)]
        return Cell(Water([("ocean", ocean), ("lake", lake)]))


class FakeBathy:
    """netfetch.Fetcher-like: NOAA's export, a sea floor BATHY m deep everywhere (a float TIFF)."""
    BATHY = -10.0

    def __init__(self):
        self.calls = 0

    def get(self, url, kind="demand"):
        import io
        import re
        from types import SimpleNamespace
        from PIL import Image
        self.calls += 1
        n = int(re.search(r"size=(\d+),", url).group(1))
        buf = io.BytesIO()
        Image.fromarray(np.full((n, n), self.BATHY, np.float32), mode="F").save(buf, "TIFF")
        return SimpleNamespace(body=buf.getvalue())


class BathyMapData(FakeMapData):
    def __init__(self):
        super().__init__()
        self.fetcher = FakeBathy()


def south(m):
    """The point m metres south of (SEA_LAT, LON0) (negative: north, on land)."""
    return SEA_LAT - m / 111320.0


class SeaCarveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sc = seacarve.SeaCarver(FakeMapData(), self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_depth_from_the_shore(self):
        d = [float(self.sc.depth(np.array([south(m)]), np.array([LON0]))[0]) for m in (-20, -2, 2, 10, 20, 100)]
        self.assertEqual(d[0], 0.0, "land")
        self.assertLess(d[1], 0.3, "within a pixel of the shore: hardly any depth")
        self.assertTrue(0 < d[2] < d[3] < d[4], f"deeper away from the shore: {d}")
        self.assertAlmostEqual(d[3], seacarve.DEPTH_SLOPE * 10, delta=0.6)
        self.assertEqual(d[5], seacarve.DEPTH_CAP)

    def test_lakes_are_not_sea(self):
        self.assertEqual(float(self.sc.depth(np.array([39.305]), np.array([-76.615]))[0]), 0.0)

    def test_continuous_across_cells(self):
        """Along a line through a cell edge the depth changes no more than its slope allows."""
        x, _ = seacarve._merc(np.array([SEA_LAT]), np.array([LON0]))
        edge_px = (math.floor(x[0] / seacarve.CELL_PX) + 1) * seacarve.CELL_PX
        edge_lon = edge_px / (256 << seacarve.PX_ZOOM) * 360.0 - 180.0
        lons = edge_lon + np.linspace(-0.0003, 0.0003, 61)
        d = self.sc.depth(np.full(61, south(12)), lons)
        self.assertLess(float(np.abs(np.diff(d)).max()), 0.05, d)

    def test_carve(self):
        lat = np.array([south(-50), south(50)])
        lon = np.full(2, LON0)
        z = np.array([3.21, 0.4])
        out = self.sc.carve(lat, lon, z)
        self.assertEqual(out[0], 3.21, "land: the DEM bit for bit")
        self.assertAlmostEqual(out[1], -seacarve.DEPTH_CAP, places=5)

    def test_cached_on_disk_and_deterministic(self):
        lat = np.array([south(7.3), south(31)])
        lon = np.array([LON0, LON0 + 0.001])
        a = seacarve.SeaCarver(BathyMapData(), self.tmp.name).depth(lat, lon)
        md = BathyMapData()
        b = seacarve.SeaCarver(md, self.tmp.name).depth(lat, lon)
        self.assertEqual(md.calls + md.fetcher.calls, 0, "read back from disk")
        np.testing.assert_array_equal(a, b)
        with tempfile.TemporaryDirectory() as other:
            np.testing.assert_array_equal(a, seacarve.SeaCarver(BathyMapData(), other).depth(lat, lon))

    def test_damaged_cell_files_built_again(self):
        """A cell file left empty, cut short or zeroed (a crash after its write) is built again, not an exception at
        every far tile and terrain block over the cell for good (telemetry 2026-11-08: far tiles' EOFError and
        BadZipFile)."""
        import glob
        lat = np.array([south(7.3), south(31)])
        lon = np.array([LON0, LON0 + 0.001])
        good = seacarve.SeaCarver(BathyMapData(), self.tmp.name).depth(lat, lon)
        files = glob.glob(os.path.join(self.tmp.name, "**", "*.npz"), recursive=True)
        self.assertTrue(files)
        for name, damage in (("empty", lambda b: b""), ("cut short", lambda b: b[:len(b) // 2]),
                             ("zeroed", lambda b: b"\0" * len(b))):
            for p in files:
                for raw in glob.glob(p[:-4] + ".rawb.npy"):
                    os.remove(raw)
                with open(p, "rb") as f:
                    body = f.read()
                with open(p, "wb") as f:
                    f.write(damage(body))
            with self.assertLogs("earthd.staging", "WARNING"):
                got = seacarve.SeaCarver(BathyMapData(), self.tmp.name).depth(lat, lon)
            np.testing.assert_array_equal(got, good, name)
            for p in files:
                with np.load(p) as f:       # written whole again
                    self.assertIn("any", f.files, name)

    def test_raw_copy_stores_only_the_blocks_with_water(self):
        """The raw copy keeps the RAW_BLOCK_PX blocks with water (and one land block): a landlocked first visit's
        cells were 9.4 MB each, 3 % of their pixels water (2026-11-05). Read back the same, lookups and all of it."""
        n = 1026
        rng = np.random.default_rng(3)
        depth = np.zeros((n, n), np.float32)
        level = np.full((n, n), np.nan, np.float32)
        outline = np.zeros((n, n), bool)
        depth[100:140, 600:700] = rng.random((40, 100), np.float32) * 3     # a pond
        level[98:142, 598:702] = 212.3
        outline[500:503, :] = True                                          # a river's outline across
        level[1020:, 1020:] = 0.0                                           # (a level of 0: not land)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "c.rawb.npy")
            seacarve._write_raw(p, (depth, level, outline))
            self.assertLess(os.path.getsize(p), 0.15 * n * n * seacarve.RAW_DTYPE.itemsize)
            got = seacarve._open_raw(p)
            for a, b in zip(got, (depth, level, outline)):
                self.assertEqual(a.shape, (n, n))
                np.testing.assert_array_equal(np.asarray(a), b)
                j, i = rng.integers(0, n, 3000), rng.integers(0, n, 3000)
                np.testing.assert_array_equal(a[j, i], b[j, i])
            self.assertEqual(float(got[1][1025, 1025]), 0.0)
            del got, a             # the loop variable also owns a mapped view; Windows cannot truncate it alive
            gc.collect()
            with open(p, "r+b") as fh:          # damaged: not read (the npz serves, and the copy is written again)
                fh.seek(-10, 2)
                fh.truncate()
            with self.assertRaises((ValueError, OSError)):   # Windows mmap rejects a truncated mapping with OSError
                seacarve._open_raw(p)
            # a raster under 2 x 2 px (water()'s lookup reads 2 x 2 pixels): damaged, the raw copy and the npz alike
            one = (np.ones((1, 1), np.float32),) * 2 + (np.zeros((1, 1), bool),)
            q = os.path.join(d, "one.rawb.npy")
            seacarve._write_raw(q, one)
            with self.assertRaises(ValueError):
                seacarve._open_raw(q)
            z = os.path.join(d, "one.npz")
            np.savez_compressed(z, any=True, depth=np.ones((1, 1), np.int16), level=one[1], outline=one[2])
            self.assertIsNone(staging.read_npz(z, lambda f: (seacarve._npz_raster(f),)))
            self.assertFalse(os.path.exists(z))

    def test_rasters_in_memory_as_blocks_bit_for_bit(self):
        """A cell decoded in a process is kept as its blocks (_in_blocks), not three full planes: the land blocks share
        one slot, and what is read back is the raster bit for bit, a -0.0 depth or another NaN in a land block too."""
        n = 1026
        rng = np.random.default_rng(5)
        depth = np.zeros((n, n), np.float32)
        level = np.full((n, n), np.nan, np.float32)
        outline = np.zeros((n, n), bool)
        depth[100:140, 600:700] = rng.random((40, 100), np.float32) * 3
        level[98:142, 598:702] = 212.3
        depth[900, 5] = -0.0                                                # (a rounded -0.0: not land's +0.0)
        level[7, 900] = np.array(0x7fc00001, np.uint32).view(np.float32)   # (another NaN)
        got = seacarve._in_blocks((depth, level, outline))
        self.assertTrue(all(isinstance(a, seacarve._Blocks) for a in got))
        self.assertLess(got[0].data.base.nbytes, 0.1 * n * n * seacarve.RAW_DTYPE.itemsize)
        for a, b in zip(got, (depth, level, outline)):
            self.assertEqual(a.shape, (n, n))
            whole = np.asarray(a)
            self.assertEqual(whole.dtype, b.dtype)
            self.assertEqual(whole.tobytes(), b.tobytes())
            j, i = rng.integers(0, n, 3000), rng.integers(0, n, 3000)
            self.assertEqual(a[j, i].tobytes(), b[j, i].tobytes())
        self.assertIsNone(seacarve._in_blocks(None))
        odd = (np.zeros((3, 4), np.float32),) * 3                          # (not a square raster: as it is)
        self.assertIs(seacarve._in_blocks(odd), odd)

    def test_lookup_from_the_blocks(self):
        """water()'s cell lookup (earthfast.sea_cell_lookup) reads the block-stored raster: the depth bilinear across a
        block edge and the raster's last pixels (clamped past it), the nearest pixel's level, only the cell's points
        written; plain planes give the same; by the sea a raster without its bathymetry writes nothing (False)."""
        n, b, c = 1026, seacarve.RAW_BLOCK_PX, seacarve.CELL_PX
        jj, ii = np.mgrid[0:n, 0:n].astype(np.float32)
        depth = (ii * 0.25 + jj * 0.5).astype(np.float32)
        level = np.full((n, n), 30.0, np.float32)
        level[:, 2 * b:] = 40.0
        r = seacarve._in_blocks((depth, level, np.zeros((n, n), bool)))
        kx, ky = 70, 90
        fx = np.array([b - 0.25, 2 * b + 0.5, n + 3.0, 10.0])          # raster coords: pixel i's centre at i + 0.5
        fy = np.array([b + 0.75, 5.5, n + 3.0, 10.0])
        mx, my = fx + kx * c - 0.5, fy + ky * c - 0.5
        cx = np.array([kx, kx, kx, kx + 1], np.int64)
        cy = np.full(4, ky, np.int64)
        for planes in (r, (depth, level)):
            d, lv = np.full(4, -1, np.float32), np.full(4, -1, np.float32)
            self.assertTrue(seacarve._lookup(planes, (mx, my, cx, cy), kx, ky, (d, lv), False))
            want = [fx[0] * 0.25 + fy[0] * 0.5, fx[1] * 0.25 + fy[1] * 0.5, (n - 1) * 0.75, -1]   # (exact in f32)
            self.assertEqual(d.tolist(), np.float32(want).tolist())
            self.assertEqual(lv.tolist(), [30.0, 40.0, 40.0, -1])
        sea = (depth, np.where(ii > 50, np.float32(seacarve.SEA_E), np.float32(30.0)).astype(np.float32))
        d = np.full(4, -1, np.float32)
        self.assertFalse(seacarve._lookup(seacarve._in_blocks(sea + (np.zeros((n, n), bool),)), (mx, my, cx, cy),
                                          kx, ky, (d, d.copy()), True))
        self.assertEqual(d.tolist(), [-1] * 4)

    def test_raw_copy_and_older_cells(self):
        """Read back memory-mapped (the raw copy) and from a cell cached before the raw copies (converted): the
        same water as the build."""
        import glob
        lat = np.array([south(7.3), south(31), south(-20)])
        lon = np.array([LON0, LON0 + 0.001, LON0])
        first = seacarve.SeaCarver(BathyMapData(), self.tmp.name)
        a = first.water(lat, lon)
        raws = glob.glob(os.path.join(self.tmp.name, "**", "*.rawb.npy"), recursive=True)
        self.assertFalse(raws, "no raw copy at a cell's first use (SeaCarver._second_use)")
        first._mem.clear()              # (out of the process's MEM_CELLS: needed again)
        first.water(lat, lon)
        raws = glob.glob(os.path.join(self.tmp.name, "**", "*.rawb.npy"), recursive=True)
        self.assertTrue(raws, "written at its second use")
        sc = seacarve.SeaCarver(BathyMapData(), self.tmp.name)
        b = sc.water(lat, lon)
        mapped = next(r for r, _, _ in sc._mem.values() if r is not None)[0].data
        self.assertFalse(mapped.flags.owndata or mapped.flags.writeable, "a view of the raw copy's mapping")
        del sc, mapped
        gc.collect()  # the mappings closed: Windows removes no mapped file
        for r in raws:
            os.remove(r)
        csc = seacarve.SeaCarver(BathyMapData(), self.tmp.name)
        c = csc.water(lat, lon)         # (from the npz, a cell cached before the raw copies)
        csc._mem.clear()
        csc.water(lat, lon)
        self.assertTrue(glob.glob(os.path.join(self.tmp.name, "**", "*.rawb.npy"), recursive=True))
        for x in (b, c):
            np.testing.assert_array_equal(a[0], x[0])
            np.testing.assert_array_equal(a[1], x[1])

    def test_without_bathymetry_not_cached(self):
        lat, lon = np.array([south(50)]), np.array([LON0])
        self.sc.depth(lat, lon)
        md = FakeMapData()
        seacarve.SeaCarver(md, self.tmp.name).depth(lat, lon)
        self.assertGreater(md.calls, 0, "built again (the bathymetry may come later)")

    def test_bathymetry_depths(self):
        sc = seacarve.SeaCarver(BathyMapData(), None)
        d = [float(sc.depth(np.array([south(m)]), np.array([LON0]))[0]) for m in (-20, 3, 10, 100)]
        self.assertEqual(d[0], 0.0)
        self.assertAlmostEqual(d[2], seacarve.SHORE_SLOPE * 10, delta=1.0)
        self.assertAlmostEqual(d[3], -FakeBathy.BATHY, places=1)
        self.assertTrue(0 < d[1] < d[2] < d[3])

    def test_surface_is_waters_without_the_bathymetry(self):
        """surface(): the same wet points and levels as water() with the sea's floor and without it, and never short
        for want of it (every read of heights by the sea was, seaislands, 2026-12-22)."""
        import revisit
        m = np.r_[np.linspace(-30, 30, 241), np.linspace(-400, 400, 161)]
        lat, lon = np.array([south(v) for v in m]), np.full(len(m), LON0)
        d, lv = seacarve.SeaCarver(BathyMapData(), None).water(lat, lon)
        self.assertTrue((d > 0).any() and not (d > 0).all())
        for md in (BathyMapData(), FakeMapData()):          # (its bathymetry to be had, and not)
            with revisit.scope() as b:
                wet, level = seacarve.SeaCarver(md, None).surface(lat, lon)
            np.testing.assert_array_equal(wet, d > 0)
            np.testing.assert_array_equal(level, lv)
            self.assertTrue(b.complete)
        with revisit.scope() as b:
            seacarve.SeaCarver(FakeMapData(), None).water(lat, lon)
        self.assertFalse(b.complete)                        # (its floor asked for: short, as before)

    def test_no_sea_floor_in_the_mosaic_generic_floor(self):
        """The mosaic's land DEM over a harbour (no depths): the generic floor, not BATHY_MIN (Sydney Harbour)."""
        md = BathyMapData()
        md.fetcher.BATHY = 3.0
        sc = seacarve.SeaCarver(md, None)
        self.assertAlmostEqual(float(sc.depth(np.array([south(100)]), np.array([LON0]))[0]), seacarve.DEPTH_CAP,
                               places=1)

    def test_harbour_water_is_sea(self):
        """natural=water + water=harbour (Port Jackson) is the sea, not a lake (its tags in Overture's attrs)."""
        class Tagged(FakeMapData):
            def cell(self, key, layers=None, kind="demand"):
                harbour = [(-77.5, 38.5), (-75.5, 38.5), (-75.5, SEA_LAT), (-77.5, SEA_LAT), (-77.5, 38.5)]
                w = Water([("water", harbour)])
                w.attrs["tags"] = np.array(['{"natural":"water","water":"harbour"}'], object)
                return Cell(w)
        sc = seacarve.SeaCarver(Tagged(), None)
        d, lv = sc.water(np.array([south(100)]), np.array([LON0]))
        self.assertEqual(float(lv[0]), seacarve.SEA_E)
        self.assertGreater(float(d[0]), 1.0)

    def test_a_lakes_harbour_is_not_the_sea(self):
        """GitHub #45: Chicago's harbours on Lake Michigan (176 m), tagged water=harbour, were carved as the sea at 0 m:
        holes 180 m deep. Near sea level (Port Jackson's DEM reads 2-6 m) it is still the sea."""
        class Tagged(FakeMapData):
            def cell(self, key, layers=None, kind="demand"):
                harbour = [(-77.5, 38.5), (-75.5, 38.5), (-75.5, SEA_LAT), (-77.5, SEA_LAT), (-77.5, 38.5)]
                w = LakeWater([("water", harbour)], ["h"])
                w.attrs["tags"] = np.array(['{"natural":"water","water":"harbour"}'], object)
                return Cell(w)

        class Dem:
            def __init__(self, z):
                self.z = z

            def sample(self, lat, lon, zoom, progress=None):
                return np.full(np.shape(lat), self.z)
        p = (np.array([south(100)]), np.array([LON0]))
        high = seacarve.SeaCarver(Tagged(), None, dem=Dem(176.0))
        self.assertFalse(bool(high.sea_at(Dem(176.0), *p, 512.0)[0]))
        self.assertAlmostEqual(float(high.lake_at(*p)[0]), 176.0, delta=seacarve.SHORE_DROP_M + 0.05)   # a lake at its level
        low = seacarve.SeaCarver(Tagged(), None, dem=Dem(4.0))
        self.assertTrue(bool(low.sea_at(Dem(4.0), *p, 512.0)[0]))

    def test_without_waiting(self):
        """Cells not at hand: the DEM band now, the cell built in the background for the next ask."""
        import time

        class Dem:
            def sample(self, lat, lon, zoom, progress=None):
                return np.full(np.shape(lat), 25.0)         # land by the band everywhere
        sc = seacarve.SeaCarver(BathyMapData(), self.tmp.name)
        p = (np.array([south(100)]), np.array([LON0]))
        self.assertFalse(sc.sea_at(Dem(), *p, 512.0, wait=False)[0], "the band (cell not at hand)")
        for _ in range(600):                 # (30 s: the gate's parallel lanes starved the 5 s this had, train26b 2026-12-14)
            if sc.ready(*map(int, np.floor(np.array(seacarve._merc(*p)) / seacarve.CELL_PX).ravel())):
                break
            time.sleep(0.05)
        self.assertTrue(sc.sea_at(Dem(), *p, 512.0, wait=False)[0], "the polygons once built")

    def test_no_map_data_no_sea(self):
        sc = seacarve.SeaCarver(FakeMapData(fail=True), None)
        self.assertFalse(sc.depth(np.array([south(100)]), np.array([LON0])).any())

    def test_near(self):
        self.assertTrue(self.sc.near(south(-1000), LON0, 2000))
        self.assertFalse(self.sc.near(south(-5000), LON0, 2000))


LAKE_LAT, LAKE_LON = 39.30, -76.62        # a 600 m x 600 m lake (north of the test's sea)
D = 600 / 111320.0


class LakeWater(Water):
    def __init__(self, polys, ids):
        super().__init__(polys)
        self.ids = np.array(ids)
        n = len(polys)
        self.attrs["class"] = np.array([""] * n, object)
        self.attrs["is_intermittent"] = np.zeros(n, bool)


class LakeMapData(FakeMapData):
    def cell(self, key, layers=None, kind="demand"):
        self.calls += 1
        sq = lambda la, lo, d: [(lo, la), (lo + d, la), (lo + d, la + d), (lo, la + d), (lo, la)]   # noqa: E731
        return Cell(LakeWater([("lake", sq(LAKE_LAT, LAKE_LON, D)),
                               ("pond", sq(LAKE_LAT, LAKE_LON + 2 * D, 0.00005)),     # ~5 m: too small
                               ("lake", sq(LAKE_LAT + 2 * D, LAKE_LON, D))],          # not flat
                              ["a", "b", "c"]))


class LakeDem:
    """50 m inside the first lake, sloping across the third, 60 m around (a valley at 30 m east of x+D)."""

    def sample(self, lat, lon, zoom, progress=None):
        lat, lon = np.asarray(lat, np.float64), np.asarray(lon, np.float64)
        e = np.full(lat.shape, 60.0)
        e[(lon > LAKE_LON + 1.2 * D) & (lat < LAKE_LAT + D)] = 30.0
        in1 = (lat > LAKE_LAT) & (lat < LAKE_LAT + D) & (lon > LAKE_LON) & (lon < LAKE_LON + D)
        e[in1] = 50.0
        island = (np.abs(lat - LAKE_LAT - 0.75 * D) < 0.08 * D) & (np.abs(lon - LAKE_LON - 0.75 * D) < 0.08 * D)
        e[island] = 56.0                # an island inside the outline
        in3 = (lat > LAKE_LAT + 2 * D) & (lat < LAKE_LAT + 3 * D) & (lon > LAKE_LON) & (lon < LAKE_LON + D)
        e[in3] = 40.0 + (lat[in3] - LAKE_LAT - 2 * D) / D * 20.0
        return e


class GatedBathy(FakeBathy):
    """NOAA's export held until the gate opens (a slow server)."""

    def __init__(self):
        super().__init__()
        import threading
        self.gate = threading.Event()

    def get(self, url, kind="demand"):
        self.gate.wait(60)    # longer than the joins below: a loaded machine must not open it early
        return super().get(url, kind)


class LandLookupTest(unittest.TestCase):
    """Lookups on land in a coastal cell do not wait for the sea's bathymetry (a coastal first visit's road tiles
    waited minutes for NOAA, 2026-11-06), and get what they would have got after it; a lookup by the sea waits."""

    def run_bg(self, fn):
        import threading
        out = {}
        t = threading.Thread(target=lambda: out.setdefault("r", fn()), daemon=True)
        t.start()
        return t, out

    def test_land_without_waiting_sea_waits(self):
        md = BathyMapData()
        md.fetcher = GatedBathy()
        land = (np.array([south(-200), south(-40), south(-10)]), np.array([LON0, LON0 + 0.002, LON0]))
        sea = (np.array([south(100)]), np.array([LON0]))
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as d2:
            sc = seacarve.SeaCarver(md, d)
            t, out = self.run_bg(lambda: sc.water(*land))
            t.join(20)
            self.assertFalse(t.is_alive(), "land: answered with the bathymetry still out")
            calls = md.calls
            ts, outs = self.run_bg(lambda: sc.water(*sea))
            ts.join(0.5)
            self.assertTrue(ts.is_alive(), "by the sea: waits for it")
            md.fetcher.gate.set()
            ts.join(20)
            self.assertFalse(ts.is_alive(), "by the sea: answered once the bathymetry is in")
            self.assertAlmostEqual(float(outs["r"][0][0]), -FakeBathy.BATHY, places=1)
            rsc = seacarve.SeaCarver(BathyMapData(), d2)
            ref = rsc.water(*land)
            for a, b in zip(out["r"], ref):
                np.testing.assert_array_equal(a, b)
            self.assertFalse(sc._land, "the whole raster replaced the one without bathymetry")
            self.assertEqual(md.calls, calls, "built with the bathymetry from the first build's state, not again")
            for ex in (sc._full_ex, sc._prefetch_ex, rsc._full_ex, rsc._prefetch_ex):
                if ex is not None:              # (the land cells' background builds still writing in d / d2)
                    ex.shutdown(wait=True)


class PrefetchTest(unittest.TestCase):
    def test_prefetched_cells_whole_on_disk(self):
        """A teleport's cells (earthd.warm_place) built whole with their sea floor in the background: on disk for the
        road processes, nobody asked yet."""
        import time
        with tempfile.TemporaryDirectory() as d:
            sc = seacarve.SeaCarver(BathyMapData(), d)
            mx, my = seacarve._merc(np.array([south(100)]), np.array([LON0]))
            k = (int(mx[0] // seacarve.CELL_PX), int(my[0] // seacarve.CELL_PX))
            self.assertEqual(sc.prefetch_full([k]), 1)
            self.assertEqual(sc.prefetch_full([k]), 0, "asked once")
            t0 = time.monotonic()
            while not (sc.ready(*k) and sc._mem.get(k, (None, False))[1]) and time.monotonic() - t0 < 10:
                time.sleep(0.05)
            self.assertTrue(os.path.exists(sc._path(*k)), "whole, on disk")
            other = seacarve.SeaCarver(FakeMapData(fail=True), d)
            self.assertAlmostEqual(float(other.depth(np.array([south(100)]), np.array([LON0]))[0]), -FakeBathy.BATHY,
                                   places=1)


class BathyKeptTest(unittest.TestCase):
    """NOAA's answers kept on disk (seacarve.BATHY_DIR): another process (another SeaCarver on the same cache) and a
    later visit read them, not NOAA again (43 % of a coastal first visit's NOAA requests were repeats, 2026-11-12); a
    failed request keeps nothing; a raster without its bathymetry makes what reads it short (revisit.fault)."""

    def test_one_request_per_cell_across_processes(self):
        import glob
        with tempfile.TemporaryDirectory() as d:
            lat, lon = np.array([south(100)]), np.array([LON0])
            a = seacarve.SeaCarver(BathyMapData(), d)
            da = a.depth(lat, lon)
            self.assertEqual(a.md.fetcher.calls, 1)
            self.assertTrue(glob.glob(os.path.join(d, "seacarve", seacarve.BATHY_DIR, "*.tif")))
            for p in glob.glob(os.path.join(d, "seacarve", f"v{seacarve.VERSION}", "**", "*.npz"), recursive=True):
                os.remove(p)            # (the raster built again: only its bathymetry is kept)
            b = seacarve.SeaCarver(BathyMapData(), d)
            np.testing.assert_array_equal(b.depth(lat, lon), da)
            self.assertEqual(b.md.fetcher.calls, 0, "NOAA's answer from the disk")

    def test_a_failed_request_keeps_nothing_and_reads_short(self):
        import glob
        import revisit

        class Down(FakeBathy):
            def get(self, url, kind="demand"):
                import netfetch
                self.calls += 1
                raise netfetch.FetchFailed("timed out")
        with tempfile.TemporaryDirectory() as d:
            md = BathyMapData()
            md.fetcher = Down()
            sc = seacarve.SeaCarver(md, d)
            lat, lon = np.array([south(100)]), np.array([LON0])
            with revisit.scope() as b:
                sc.depth(lat, lon)
            self.assertFalse(b.complete)
            self.assertFalse(glob.glob(os.path.join(d, "seacarve", seacarve.BATHY_DIR, "*.tif")))
            with revisit.scope() as b:  # (the generic floor from memory, BATHY_RETRY_S: still short)
                sc.depth(lat, lon)
            self.assertFalse(b.complete, "a raster without its bathymetry read again")
            with revisit.scope() as b:  # (land in the same cell: the same answer with its bathymetry or without)
                sc.depth(np.array([south(-200)]), lon)
            self.assertTrue(b.complete, "land away from the sea read the raster")
            ok = seacarve.SeaCarver(BathyMapData(), d)
            with revisit.scope() as b:
                ok.depth(lat, lon)
            self.assertTrue(b.complete)

    def test_prefetch_points_queues_the_cells(self):
        import glob
        import time
        with tempfile.TemporaryDirectory() as d:
            sc = seacarve.SeaCarver(BathyMapData(), d)
            self.assertEqual(sc.prefetch_points(np.array([south(100), south(120)]), np.array([LON0, LON0])), 1)
            t0 = time.monotonic()
            while sc.md.fetcher.calls == 0 and time.monotonic() - t0 < 10:
                time.sleep(0.05)
            # (the cell's build goes on after the fetch, writing its raster: waited for before the folder goes; gate 293
            # under load removed it meanwhile, "Directory not empty: 'bathy'")
            sc._prefetch_ex.shutdown(wait=True)
            self.assertEqual(sc.md.fetcher.calls, 1, "fetched in the background")
            self.assertTrue(glob.glob(os.path.join(d, "seacarve", seacarve.BATHY_DIR, "*.tif")), "and kept")


class LakeTest(unittest.TestCase):
    def setUp(self):
        self.sc = seacarve.SeaCarver(LakeMapData(), None, dem=LakeDem())

    def test_level_carve_and_filters(self):
        mid = (np.array([LAKE_LAT + D / 2]), np.array([LAKE_LON + D / 2]))
        self.assertEqual(float(self.sc.lake_at(*mid)[0]), 50.0)
        z = self.sc.carve(*mid, np.array([50.0]))
        self.assertAlmostEqual(float(z[0]), 50.0 - seacarve.LAKE_DEPTH_CAP, places=4)
        land = (np.array([LAKE_LAT - D / 2]), np.array([LAKE_LON + D / 2]))
        self.assertEqual(float(self.sc.carve(*land, np.array([61.25]))[0]), 61.25)
        self.assertTrue(np.isnan(self.sc.lake_at(*land)[0]))
        steep = (np.array([LAKE_LAT + 2.5 * D]), np.array([LAKE_LON + D / 2]))
        self.assertTrue(np.isnan(self.sc.lake_at(*steep)[0]), "not flat: not a lake")
        island = (np.array([LAKE_LAT + 0.75 * D]), np.array([LAKE_LON + 0.75 * D]))
        self.assertTrue(np.isnan(self.sc.lake_at(*island)[0]), "an island in the outline stays dry")
        self.assertEqual(float(self.sc.carve(*island, np.array([56.0]))[0]), 56.0, "and is not carved")
        tiny = (np.array([LAKE_LAT + 0.00002]), np.array([LAKE_LON + 2 * D + 0.00002]))
        self.assertTrue(np.isnan(self.sc.lake_at(*tiny)[0]), "too small")
        sea = (np.array([south(100)]), np.array([LON0]))
        self.assertTrue(np.isnan(self.sc.lake_at(*sea)[0]), "the sea is not a lake")

    def test_tiles_never_over_the_valley(self):
        import seatiles
        f = geodesy.EnuFrame(LAKE_LAT + D / 2, LAKE_LON + D / 2)
        dem = LakeDem()
        tiles = seatiles.plan_lakes(f, 0.0, 0.0, self.sc.lake_at, lambda la, lo: dem.sample(la, lo, 15))
        self.assertTrue(tiles)
        valley_x = float(f.geodetic_to_enu(LAKE_LAT, LAKE_LON + 1.2 * D, 0)[0])
        for t in tiles:
            self.assertLessEqual(t.x + t.size / 2, valley_x + 1e-6, t)
            la, lo, _ = f.enu_to_geodetic(t.x, t.y, 0.0)
            self.assertAlmostEqual(t.z, float(f.geodetic_to_enu(la, lo, 50.0)[2]), places=5)


class PoolMapData(FakeMapData):
    """One 600 m area over ground sloping 20 m along it (LakeDem's third), or a share of that slope."""

    def __init__(self, cls, name, tags, sub="canal"):
        super().__init__()
        self.row = cls, name, tags, sub

    def cell(self, key, layers=None, kind="demand"):
        self.calls += 1
        la, lo = LAKE_LAT + 2 * D, LAKE_LON
        cls, name, tags, sub = self.row
        w = LakeWater([(sub, [(lo, la), (lo + D, la), (lo + D, la + D), (lo, la + D), (lo, la)])], ["b"])
        w.attrs.update({"class": np.array([cls], object), "name": np.array([name], object),
                        "tags": np.array([tags], object)})
        return Cell(w)


class RoughDem(LakeDem):
    def sample(self, lat, lon, zoom, progress=None):        # (8 m of slope: a tower smeared into 30 m data)
        return 50.0 + (super().sample(lat, lon, zoom) - 50.0) * 0.4


class PoolTest(unittest.TestCase):
    """The Burj Khalifa's lake (named, natural=water, water=drain) and the reflecting pools stood dry (2026-12-23)."""

    def level(self, *row, **kw):
        sc = seacarve.SeaCarver(PoolMapData(*row, **kw), None, dem=RoughDem())
        q = np.array([LAKE_LAT + 2.05 * D, LAKE_LAT + 2.5 * D, LAKE_LAT + 2.95 * D])
        return sc.lake_at(q, np.full(3, LAKE_LON + D / 2))

    def test_a_named_drain_area_and_a_pool_are_level_water(self):
        for row in (("drain", "Burj Lake", '{"natural": "water", "water": "drain"}'),
                    ("basin", "Reflecting Pool", '{"natural":"water","water":"basin"}'),
                    ("reflecting_pool", "", '{"natural":"water","water":"reflecting_pool"}')):
            lv = self.level(*row)
            self.assertTrue(np.isfinite(lv).all(), row)     # (its high end too: no dry bank in it)
            self.assertEqual(len(set(lv.tolist())), 1, row)

    def test_ditches_storm_basins_and_rivers_are_not(self):
        for row in (("drain", "", '{"natural":"water","water":"drain"}'),
                    ("drain", "Mill Drain", '{"waterway":"drain"}'),
                    ("basin", "Basin 4", '{"natural":"water","basin":"detention"}'),
                    ("water", "Long Water", '{"natural":"water"}', "water")):
            self.assertTrue(np.isnan(self.level(*row)).all(), row)


CAN_LAT, CAN_LON = 39.36, -76.62          # a 40 m wide town canal the DEM does not see (flat 2 m all round),
CW, CL = 40 / 111320.0, 0.006               # and a polder's lake 2 m under the sea in ground 1.5 m under it


class CanalMapData(FakeMapData):
    def cell(self, key, layers=None, kind="demand"):
        self.calls += 1
        rect = lambda la, lo, h, w: [(lo, la), (lo + w, la), (lo + w, la + h), (lo, la + h), (lo, la)]   # noqa: E731
        return Cell(LakeWater([("water", rect(CAN_LAT, CAN_LON, CW, CL)),
                               ("lake", rect(CAN_LAT + 10 * CW, CAN_LON, 5 * CW, CL)),
                               ("lake", rect(CAN_LAT + 20 * CW, CAN_LON, 5 * CW, CL))], ["k", "p", "z"]))


class CanalDem:
    def sample(self, lat, lon, zoom, progress=None):
        lat = np.asarray(lat, np.float64)
        polder = (lat > CAN_LAT + 6 * CW) & (lat < CAN_LAT + 18 * CW)
        inside = (lat > CAN_LAT + 10 * CW) & (lat < CAN_LAT + 15 * CW)
        lon = np.asarray(lon, np.float64)
        at_sea_level = (lat > CAN_LAT + 20 * CW) & (lat < CAN_LAT + 25 * CW) & (lon > CAN_LON) & (lon < CAN_LON + CL)
        return np.where(polder, np.where(inside, -2.0, -1.5), np.where(at_sea_level, 0.1, 2.0))


class ShoreTest(unittest.TestCase):
    def test_level_no_higher_than_the_ground_round_it(self):
        # GitHub #8 / #53: a canal's water at street level flooded the streets (Petten, Maarssen)
        sc = seacarve.SeaCarver(CanalMapData(), None, dem=CanalDem())
        mid = (np.array([CAN_LAT + CW / 2]), np.array([CAN_LON + CL / 2]))
        self.assertAlmostEqual(float(sc.lake_at(*mid)[0]), 2.0 - seacarve.SHORE_DROP_M, places=4)

    def test_an_inland_lake_at_sea_level_is_not_the_sea(self):
        sc = seacarve.SeaCarver(CanalMapData(), None, dem=CanalDem())
        mid = (np.array([CAN_LAT + 22.5 * CW]), np.array([CAN_LON + CL / 2]))
        self.assertAlmostEqual(float(sc.lake_at(*mid)[0]), 0.1, places=4)
        self.assertFalse(bool(sc.sea_at(CanalDem(), *mid, 512.0)[0]))

    def test_a_lake_under_the_sea_stays_a_lake(self):
        sc = seacarve.SeaCarver(CanalMapData(), None, dem=CanalDem())
        mid = (np.array([CAN_LAT + 12.5 * CW]), np.array([CAN_LON + CL / 2]))
        self.assertAlmostEqual(float(sc.lake_at(*mid)[0]), -2.0, places=4)
        self.assertFalse(bool(sc.sea_at(CanalDem(), *mid, 512.0)[0]), "not the sea (a tile at 0 m over the polder)")


RIV_LAT, RIV_LON = 39.33, -76.62           # a 100 m wide, 1.2 km long river falling west to east, then a
W = 100 / 111320.0                          # tidal one at sea level south of it
L = 1200 / (111320.0 * math.cos(math.radians(39.33)))


class RiverMapData(FakeMapData):
    ocean = True        # the sea just south of the tidal river (False: an inland river at sea level)

    def cell(self, key, layers=None, kind="demand"):
        self.calls += 1
        rect = lambda la, lo: [(lo, la), (lo + L, la), (lo + L, la + W), (lo, la + W), (lo, la)]   # noqa: E731
        polys = [("river", rect(RIV_LAT, RIV_LON)), ("river", rect(RIV_LAT - 3 * W, RIV_LON))]
        if self.ocean:
            polys.append(("ocean", rect(RIV_LAT - 4 * W, RIV_LON)))
        return Cell(LakeWater(polys, ["r", "t", "o"][:len(polys)]))


class RiverDem:
    """The upper river's surface at 30 m falling 0.5 m per 100 m eastwards, banks 5 m higher; the tidal
    river at 0.1 m."""

    def sample(self, lat, lon, zoom, progress=None):
        lat, lon = np.asarray(lat, np.float64), np.asarray(lon, np.float64)
        fall = (lon - RIV_LON) / L * 6.0
        upper = (lat > RIV_LAT) & (lat < RIV_LAT + W)
        tidal = (lat > RIV_LAT - 3 * W) & (lat < RIV_LAT - 2 * W)
        return np.where(upper, 30.0 - fall, np.where(tidal, 0.1, 35.0 - fall))


class RiverTest(unittest.TestCase):
    def setUp(self):
        self.sc = seacarve.SeaCarver(RiverMapData(), None, dem=RiverDem())

    def test_level_follows_the_fall(self):
        la = np.full(5, RIV_LAT + W / 2)
        lo = RIV_LON + np.array([0.1, 0.3, 0.5, 0.7, 0.9]) * L
        d, lv = self.sc.water(la, lo)
        self.assertTrue(np.all(np.isfinite(lv)) and np.all(d > 0), "the bed carved below the river's level")
        np.testing.assert_allclose(lv, 30.0 - np.array([0.1, 0.3, 0.5, 0.7, 0.9]) * 6.0, atol=0.25)
        self.assertTrue(np.all(np.diff(lv) < 0), "falls downstream")
        self.assertTrue(np.all(np.isnan(self.sc.lake_at(la, lo))), "a river is not a lake (no flat tiles)")

    def test_river_edges_are_not_lakes(self):
        """Just past a river's edge (the depth is bilinear) no lookup reads a lake: tiles would sit there."""
        lo = RIV_LON + np.linspace(0.1, 0.9, 40) * L
        for off in (-2.0, -0.5, 0.5, 2.0):          # metres outside the north and south edges
            for la in (RIV_LAT + W + off / 111320.0, RIV_LAT - off / 111320.0):
                self.assertTrue(np.all(np.isnan(self.sc.lake_at(np.full(40, la), lo))), (off, la))

    def test_tidal_river_is_sea(self):
        p = (np.array([RIV_LAT - 2.5 * W]), np.array([RIV_LON + L / 2]))
        d, lv = self.sc.water(*p)
        self.assertGreater(float(d[0]), 0.0)
        self.assertEqual(float(lv[0]), seacarve.SEA_E)
        self.assertTrue(np.isnan(self.sc.lake_at(*p)[0]))

    def test_inland_river_at_sea_level_is_not_sea(self):
        # GitHub #8: the Vecht at Maarssen (~0 m, 50 km from the coast) was "tidal", the sea's tiles over the town
        md = RiverMapData()
        md.ocean = False
        sc = seacarve.SeaCarver(md, None, dem=RiverDem())
        p = (np.array([RIV_LAT - 2.5 * W]), np.array([RIV_LON + L / 2]))
        d, lv = sc.water(*p)
        self.assertGreater(float(d[0]), 0.0)
        self.assertNotEqual(float(lv[0]), seacarve.SEA_E)
        self.assertFalse(bool(sc.sea_at(RiverDem(), *p, 512.0)[0]))

    def test_no_tiles_for_rivers(self):
        import seatiles
        f = geodesy.EnuFrame(RIV_LAT + W / 2, RIV_LON + L / 2)
        dem = RiverDem()
        self.assertEqual(seatiles.plan_lakes(f, 0.0, 0.0, self.sc.lake_at, lambda la, lo: dem.sample(la, lo, 15)),
                         [], "rivers slope: River objects (riverlines.py), not flat tiles")


class SinkTest(unittest.TestCase):
    def test_dem_sea_sunk_land_kept(self):
        e = np.array([0.0, 0.25, -0.4, 0.5, 40.0, -3.0])
        out = seacarve.sink(e)
        np.testing.assert_array_equal(out[:3], [-seacarve.SINK_M] * 3)
        np.testing.assert_array_equal(out[3:], e[3:])

    def test_sea_dem(self):
        class Flat:
            def sample(self, lat, lon, zoom, progress=None):
                return np.zeros(np.shape(lat))
        sc = seacarve.SeaCarver(FakeMapData(), None)
        lat, lon = np.array([south(-50), south(50)]), np.full(2, LON0)
        np.testing.assert_allclose(seacarve.SeaDem(Flat(), sc).sample(lat, lon, 15), [0.0, -seacarve.DEPTH_CAP])
        np.testing.assert_allclose(seacarve.SeaDem(Flat()).sample(lat, lon, 15), [-seacarve.SINK_M] * 2)

    def test_land_cover_keeps_low_land(self):
        """(COVER_*) the band's low ground WorldCover calls land (trees, wetland, crops, towns) is not sunk; its water,
        bare ground (beaches, tidal flats) and no data (the open ocean) are, as before (Cape Canaveral, 2026-12-21)."""
        e = np.array([0.0, 0.1, -0.2, 0.2, 0.0, 0.0, 5.0])
        cls = np.array([10, 90, 40, 80, 60, 0, 10], np.uint8)
        lat = np.arange(len(e), dtype=np.float64)
        lon = np.zeros(len(e))
        asked = []

        def cover(la, lo):
            asked.append(len(la))
            return cls[np.asarray(la, np.int64)]
        out = seacarve.sink(e, lat, lon, cover)
        np.testing.assert_array_equal(out[:3], e[:3])                       # (land: kept)
        np.testing.assert_array_equal(out[3:6], [-seacarve.SINK_M] * 3)      # (water, bare, no data: the sea)
        self.assertEqual(out[6], 5.0)
        self.assertEqual(asked, [6])                                         # (only the band's points asked)
        np.testing.assert_array_equal(seacarve.sink(e), seacarve.sink(e, lat, lon, None))

        def broken(la, lo):
            raise OSError("WorldCover down")
        f0 = revisit.faults()
        np.testing.assert_array_equal(seacarve.sink(e, lat, lon, broken), seacarve.sink(e))     # (unknown: the band)
        self.assertGreater(revisit.faults(), f0)                             # (... and not kept)
        with mock.patch.object(seacarve, "COVER_ON", False):
            self.assertIsNone(seacarve.cover_of(types.SimpleNamespace(rasters=types.SimpleNamespace(
                worldcover_coarse=cover))))


class SeaAtTest(unittest.TestCase):
    def test_polygons_near_dem_band_far(self):
        class Dem:
            def sample(self, lat, lon, zoom, progress=None):
                return np.where(np.asarray(lon) > LON0, 0.1, 25.0)     # east: sea level, west: land
        lat = np.array([south(-500), south(-500), south(500)])
        lon = np.array([LON0 + 0.01, LON0 - 0.01, LON0 - 0.01])
        self.assertEqual(list(seacarve.SeaCarver(FakeMapData(), None).sea_at(Dem(), lat, lon, 4096.0)),
                         [True, False, False], "large, no cell held: the DEM band")
        sc = seacarve.SeaCarver(FakeMapData(), None)
        self.assertEqual(list(sc.sea_at(Dem(), lat, lon, 512.0)), [False, False, True], "small: the polygons")
        got = list(sc.sea_at(Dem(), lat, lon, 4096.0))
        self.assertFalse(got[0], "large, its cell held: the polygons' land, as the small tiles there, not the band's sea")
        self.assertFalse(got[1])
        # (the third: its held raster lacks the bathymetry by the sea, so not known without waiting: the DEM band)



class OldRasterTest(unittest.TestCase):
    """A raster kept by the code before rule K (seacarve/v20) is never read: a neighbour's water read failing in the
    pool left no fault then, so a v20 raster can be one built short that looks complete (it is built again)."""

    def test_a_v20_raster_is_not_loaded(self):
        import glob
        import shutil
        import revisit
        with tempfile.TemporaryDirectory() as d:
            lat, lon = np.array([south(100)]), np.array([LON0])
            seacarve.SeaCarver(BathyMapData(), d).depth(lat, lon)
            cur = os.path.join(d, "seacarve", f"v{seacarve.VERSION}")
            old = os.path.join(d, "seacarve", "v20")
            kept = glob.glob(os.path.join(cur, "**", "*.npz"), recursive=True)
            self.assertTrue(kept, "the raster was kept")
            for p in kept:              # (the same raster where the code before rule K kept it)
                q = os.path.join(old, os.path.relpath(p, cur))
                if q != p:
                    os.makedirs(os.path.dirname(q), exist_ok=True)
                    shutil.copyfile(p, q)
            if cur != old:
                shutil.rmtree(cur)
            md = FakeMapData(fail=True)     # (offline now: a raster read from the disk asks no map data)
            sc = seacarve.SeaCarver(md, d)
            with revisit.scope() as b:
                sc.depth(lat, lon)
            self.assertGreater(md.calls, 0, "the v20 raster was not read: the cell is built again")
            self.assertFalse(b.complete, "and that build, offline, is short")


class PlanAgainTest(unittest.TestCase):
    """earthd: the water planned again after SEA_CHECK_S only when the last plan lacked map data."""

    def conn(self):
        import types
        import earthd
        c = earthd.Connection.__new__(earthd.Connection)
        c.s = types.SimpleNamespace(anchors={1: types.SimpleNamespace(frame=None)}, sea=None, dem=None)
        c.sea_busy, c.started = False, []

        def spawn(coro):
            c.started.append(1)
            coro.close()
        c.spawn = spawn
        return c

    def test_complete_plan_kept(self):
        import time
        import earthd
        import seatiles
        sq = seatiles.square_of(10.0, 10.0)
        old = time.monotonic() - earthd.SEA_CHECK_S - 1
        c = self.conn()
        c.sea_checked = (1, sq, old, True)
        c.sea_tiles(1, 10.0, 10.0)
        self.assertEqual(c.started, [], "complete: not planned again")
        c.sea_checked = (1, sq, old, False)
        c.sea_tiles(1, 10.0, 10.0)
        self.assertEqual(c.started, [1], "incomplete: planned again")
        c = self.conn()
        c.sea_checked = (1, sq, time.monotonic(), True)
        c.sea_tiles(1, 10.0 + seatiles.PLAN_SQUARE, 10.0)
        self.assertEqual(c.started, [1], "another square: planned")


class LowRoadsPlannedTest(unittest.TestCase):
    """earthd: a water plan whose low roads (seatiles.low_points) near the player were graded on map cells not planned
    yet is not complete (planned again after SEA_CHECK_S): kept, a road dug since stayed under its tile till the player
    entered another PLAN_SQUARE."""

    def plan(self, planned):
        import asyncio
        import types
        from unittest import mock
        import drivefeat
        import earthd
        import riverlines
        import roads
        import seatiles
        frame = geodesy.EnuFrame(37.0, -76.3)
        line = np.c_[[-76.3, -76.2995], [37.0, 37.0]]           # a road at the player, ~45 m long, lon / lat
        roads_layer = type("Roads", (), {"__len__": lambda self: 1, "attrs": {"subtype": ["road"]}})()
        md = types.SimpleNamespace(has=lambda key, layer: True,
                                   cell=lambda key, layers=(): types.SimpleNamespace(layers={"roads": roads_layer}))
        nan = lambda la: np.full(np.shape(la), np.nan)             # noqa: E731
        sea = types.SimpleNamespace(md=md, warm_asked=0, outline_at=lambda la, lo: np.zeros(np.shape(la), bool),
                                    sea_at=lambda dem, la, lo, size, wait: np.zeros(np.shape(la), bool),
                                    water=lambda la, lo, wait=True: (np.zeros(np.shape(la)), nan(la),
                                                                    np.ones(np.shape(la), bool)),
                                    lake_at=lambda la, lo, wait=True: nan(la), warm=lambda keys: None)
        dem = types.SimpleNamespace(sample=lambda la, lo, z: np.full(np.shape(la), -3.0))     # low ground
        asked = []
        grader = types.SimpleNamespace(planned_at=lambda la, lo: asked.append(len(la)) or planned,
                                       apply=lambda la, lo, z, planned_only=False: np.asarray(z))
        got = []

        def plan_tiles(frame_, x, y, sea_at, ground_at=None, low_roads_xy=None):
            got.append(low_roads_xy())
            return []
        c = earthd.Connection.__new__(earthd.Connection)
        c.s = types.SimpleNamespace(anchors={1: types.SimpleNamespace(frame=frame)}, sea=sea, dem=dem,
                                    sea_pool=None, grader_for=lambda a: grader)
        c.sea_busy, c.sea_checked, c.sea_sent, c.send = False, None, None, lambda m: None
        tasks = []

        async def go():
            c.loop = asyncio.get_running_loop()
            c.spawn = lambda coro: tasks.append(asyncio.ensure_future(coro))
            c.sea_tiles(1, 0.0, 0.0)
            await asyncio.wait_for(tasks[0], 30.0)
        with mock.patch.object(seatiles, "plan", plan_tiles), \
                mock.patch.object(seatiles, "plan_lakes", lambda *a, **k: []), \
                mock.patch.object(riverlines, "plan", lambda *a, **k: []), \
                mock.patch.object(seacarve, "shore_plan", lambda *a, **k: []), \
                mock.patch.object(drivefeat, "UNPAVED", False), \
                mock.patch.object(roads, "ground_parts", lambda f, i: [line]), \
                mock.patch.object(roads, "tunnel_parts", lambda f, i: []):
            asyncio.run(go())
        self.assertTrue(got and len(got[0]) > 0, "the road is low")
        return c.sea_checked[3], asked

    def test_unplanned_low_roads_leave_the_plan_incomplete(self):
        complete, asked = self.plan(planned=False)
        self.assertFalse(complete, "graded on unplanned cells: planned again")
        self.assertTrue(asked, "the low points near the player asked about")
        self.assertTrue(self.plan(planned=True)[0], "every cell planned: complete")


class UndergroundLinesTest(unittest.TestCase):
    """The beds of rivers piped underground are not carved (riverlines.underground)."""

    def test_no_bed_along_a_piped_river(self):
        import riverlines
        carved = []

        class Lines:
            def __init__(self):
                self.ids = np.array(["open", "piped"])
                self.kind = np.full(2, 2, np.uint8)
                self.attrs = {"subtype": np.array(["river", "river"]), "class": np.array(["river", "river"]),
                              "is_intermittent": np.zeros(2, bool),
                              "tags": np.array(['{"waterway":"river"}', '{"waterway":"river","tunnel":"yes"}'],
                                               object)}

            def parts(self, i):
                return [[np.array([(RIV_LON, RIV_LAT + i * 0.001), (RIV_LON + L, RIV_LAT + i * 0.001)])]]

        sc = seacarve.SeaCarver(RiverMapData(), None, dem=RiverDem())
        sc._water = lambda key: Lines()
        sc._line_runs = lambda pts, n, px: carved.append(len(pts)) or []     # (one call a ring of a line kept)
        n = 8
        sc._carve_lines(0, 0, 0.0, 0.0, n, 1.0, np.zeros((n, n)), np.full((n, n), np.nan), np.zeros((n, n), bool))
        self.assertEqual(len(carved), 1, "the open river once (one cell's lines seen once), the piped one never")
        self.assertTrue(riverlines.underground(Lines(), 1))


class FarSeaTest(unittest.TestCase):
    """The far tiles' sea (sea_at above POLY_TILE_MAX): the polygons where their cells are held, the DEM band only
    elsewhere (the Chesapeake Bay Bridge-Tunnel's islands, 0 m in the DEM, looked flooded from afar)."""

    def test_far_tiles_take_the_held_polygons(self):
        import threading
        sc = seacarve.SeaCarver.__new__(seacarve.SeaCarver)
        sc._lock = threading.Lock()
        sc._mem, sc._land, sc._heights_short = {}, {}, set()
        lat = np.array([36.964, 40.0])           # an island the DEM has at 0 m; a point far off, no cell held
        lon = np.array([-76.1125, -70.0])
        asked = []

        def water(la, lo, wait=True, held_only=False):
            asked.append((wait, held_only))
            return (np.zeros(2), np.full(2, np.nan), np.array([True, False]))   # the island's cell: land
        sc.water = water
        dem = type("Dem", (), {"sample": lambda self, la, lo, z: np.zeros(np.shape(la))})()
        got = sc.sea_at(dem, lat, lon, 8192.0)
        self.assertEqual(asked, [(False, True)], "held cells only: nothing read or built")
        self.assertFalse(got[0], "the held polygons: land")
        self.assertTrue(got[1], "no cell held: the DEM band (0 m) is the sea")

    def test_held_only_reads_nothing(self):
        import threading
        sc = seacarve.SeaCarver.__new__(seacarve.SeaCarver)
        sc._lock = threading.Lock()
        sc._mem, sc._land, sc._heights_short = {}, {}, set()
        sc.warm = lambda keys: self.fail("built")
        sc.ready = lambda x, y: self.fail("asked the disk")
        d, lv, known = sc.water(np.array([36.96]), np.array([-76.11]), wait=False, held_only=True)
        self.assertFalse(known.any())


if __name__ == "__main__":
    unittest.main()


RES_LAT, RES_LON = 39.40, -76.62          # a reservoir 600 m square drawn down 1.2 m under its mapped level (ele)
RD = 600 / 111320.0
M_LAT = 1 / 111320.0
M_LON = 1 / (111320.0 * math.cos(math.radians(RES_LAT)))


class Feats:
    """mapgeom.Features-like for the reservoir's layers: (kind, polygon or line points, attrs) rows."""

    def __init__(self, rows, ids=None):
        self.rows = rows
        n = len(rows)
        self.kind = np.array([k for k, _, _ in rows], np.uint8)
        self.ids = np.array(ids if ids is not None else [f"f{i}" for i in range(n)])
        keys = sorted({k for _, _, a in rows for k in a})
        self.attrs = {k: np.array([a.get(k, "") for _, _, a in rows], object) for k in keys}
        self.attrs.setdefault("class", np.array([""] * n, object))
        self.attrs["is_intermittent"] = np.zeros(n, bool)

    def __len__(self):
        return len(self.rows)

    def parts(self, i):
        return [[np.asarray(self.rows[i][1], np.float64)]]


def _rect(la, lo, h, w):
    return [(lo, la), (lo + w, la), (lo + w, la + h), (lo, la + h), (lo, la)]


class ReservoirMapData(FakeMapData):
    """The reservoir (subtype reservoir, its ele tag), a road down to it through the drowned shore east of x = 400 m,
    a house in that shore at x = 200 m, a covered slip (a roof over a pier) and a bare roof in it on the south."""

    def __init__(self, ele='"ele":"101.2"', slips=True, arms=False):
        super().__init__()
        self.ele, self.slips, self.arms = ele, slips, arms

    def cell(self, key, layers=None, kind="demand"):
        self.calls += 1
        n = RES_LAT + RD
        out = {}
        tags = "{" + self.ele + ',"natural":"water"}' if self.ele else '{"natural":"water"}'
        rows = [(3, _rect(RES_LAT, RES_LON, RD, 600 * M_LON), {"subtype": "reservoir", "tags": tags})]
        ids = ["res"]
        if self.arms:                   # (ReservoirDem's arms: an untagged lake, the river on from it, one below the dam)
            band = lambda x0, x1, y0, y1: _rect(RES_LAT + y0 * M_LAT, RES_LON + x0 * M_LON, (y1 - y0) * M_LAT,  # noqa
                                                (x1 - x0) * M_LON)
            rows += [(3, band(600, 900, 250, 350), {"subtype": "lake", "tags": '{"natural":"water"}'}),
                     (3, band(900, 5600, 250, 350), {"subtype": "river", "tags": '{"water":"river"}'}),
                     (3, band(-2500, 0, 280, 320), {"subtype": "river", "tags": '{"water":"river"}'}),
                     (3, band(100, 200, 100, 200), {"subtype": "water", "tags": '{"natural":"water"}'}),   # (over it)
                     (3, band(450, 550, 640, 670), {"subtype": "pond", "tags": '{"natural":"water"}'})]    # (its shore)
            ids += ["arm", "riv", "tail", "over", "pond"]
        out["water"] = Feats(rows, ids)
        road_x = RES_LON + 400 * M_LON
        out["roads"] = Feats([(2, [(road_x, n + 100 * M_LAT), (road_x, n - 5 * M_LAT)], {"class": "service"})])
        out["buildings"] = Feats(
            [(3, _rect(n + 8 * M_LAT, RES_LON + 200 * M_LON, 10 * M_LAT, 10 * M_LON), {"class": "house"})]
            + ([(3, _rect(RES_LAT - 20 * M_LAT, RES_LON + 300 * M_LON, 24 * M_LAT, 12 * M_LON), {"class": "roof"}),
                (3, _rect(RES_LAT - 20 * M_LAT, RES_LON + 100 * M_LON, 24 * M_LAT, 12 * M_LON), {"class": "roof"})]
               if self.slips else []))
        out["infrastructure"] = Feats(
            [(2, [(RES_LON + 306 * M_LON, RES_LAT + 10 * M_LAT), (RES_LON + 306 * M_LON, RES_LAT - 15 * M_LAT)],
              {"class": "pier"})] if self.slips else [])
        return types.SimpleNamespace(layers={k: v for k, v in out.items() if layers is None or k in layers})


class ReservoirDem:
    """100 m over the reservoir (its water when the lidar flew); north of it a drowned shore at 100.8 m for 80 m, then
    105 m; west of it, past a dam 100 m long, a valley at 98 m; south 102.5 m (a bank, the slips over it); east 104 m.
    arms: east of it, y 250-350, its arm the lidar saw at 100.2 m to x = 4600 (4 km: past a cell, and its raster, from
    where it joins the reservoir), rising 3 m a km on from there (falling 1 m a km: fall, the lake drains through it)."""

    def __init__(self, arms=False, fall=False):
        self.arms, self.fall = arms, fall

    def sample(self, lat, lon, zoom, progress=None):
        lat, lon = np.asarray(lat, np.float64), np.asarray(lon, np.float64)
        y = (lat - RES_LAT) / M_LAT
        x = (lon - RES_LON) / M_LON
        e = np.full(lat.shape, 104.0)
        e[y < 0] = 102.5
        e[(y > 600) & (y <= 680) & (x > 0) & (x < 600)] = 100.8
        e[(y > 680)] = 105.0
        e[(x < 0) & (y > 250) & (y < 350)] = 98.0
        e[(x > 0) & (x < 600) & (y > 0) & (y < 600)] = 100.0
        if self.arms:
            a = (x >= 600) & (x <= 5600) & (y > 250) & (y < 350)
            e[a] = 100.2 + np.clip(x[a] - 4600.0, 0.0, None) * (-0.001 if self.fall else 0.003)
        return e


@unittest.skipUnless(hasattr(seacarve, "LAKE_ELE_ON"), "LAKE_ELE")
class ReservoirTest(unittest.TestCase):
    """A reservoir drawn down when its lidar flew stands at its mapped normal level (its ele tag) where the DEM bears it
    out, the shore that level drowns joined to it (never a road, a building, other water, down a dam's face or past
    GROW_MAX_M); its covered slips over water; a tag the DEM does not bear out changes nothing."""

    def carver(self, fall=False, **kw):
        with mock.patch("roads.tag_level_ranges", lambda f, i: []):
            sc = seacarve.SeaCarver(ReservoirMapData(**kw), None, dem=ReservoirDem(kw.get("arms", False), fall))
            sc.water(*self.pt(300, 300))        # (built now, under the patch)
        return sc

    @staticmethod
    def pt(x, y):
        return np.array([RES_LAT + y * M_LAT]), np.array([RES_LON + x * M_LON])

    def level(self, sc, x, y):
        return float(sc.lake_at(*self.pt(x, y))[0])

    def test_a_drawn_down_reservoir_stands_at_its_mapped_level(self):
        sc = self.carver()
        self.assertAlmostEqual(self.level(sc, 300, 300), 101.2, places=4)
        self.assertAlmostEqual(self.level(sc, 300, 620), 101.2, places=4, msg="its drowned shore: water")
        self.assertTrue(np.isnan(self.level(sc, 300, 660)), "no further than GROW_MAX_M")
        self.assertTrue(np.isnan(self.level(sc, 400, 615)), "never over a road")
        self.assertTrue(np.isnan(self.level(sc, 205, 613)), "never over a building")
        self.assertTrue(np.isnan(self.level(sc, -15, 300)), "not down past a dam")
        self.assertTrue(np.isnan(self.level(sc, -15, 200)), "nor over its crest")
        z = sc.carve(*self.pt(300, 620), np.array([100.8]))
        self.assertLess(float(z[0]), 101.2 - 0.3, "its floor under the water")

    def surface(self, sc, xs, y=300.0):
        xs = np.asarray(xs, np.float64)
        la, lo = self.pt(xs, np.full(xs.shape, float(y)))
        d, lv = sc.water(la.reshape(-1), lo.reshape(-1))
        return np.where(np.asarray(d) > 0, np.asarray(lv, np.float64), np.nan)

    def test_its_arms_rise_with_it_and_the_river_carries_on_from_them(self):
        sc = self.carver(arms=True, slips=False)
        self.assertAlmostEqual(self.level(sc, 300, 300), 101.2, places=4)
        xs = np.arange(620.0, 5560.0, 10.0)
        lv = self.surface(sc, xs)
        self.assertTrue(np.isfinite(lv).all(), "water all along its arm")
        arm = xs < 4600
        np.testing.assert_allclose(lv[arm], 101.2, atol=1e-4, err_msg="the arm the lidar saw drawn down: the lake's level")
        self.assertGreater(float(lv[-1]), 101.2 + 1.0, "upstream: the river's own level, over the lake's")
        steps = np.abs(np.diff(lv))
        self.assertLess(float(steps.max()), 0.25, "no step from the lake up its arm and the river")
        self.assertTrue((np.diff(lv) >= -1e-4).all(), "never lower than the water it flows into")
        below = self.surface(sc, np.array([-1500.0, -300.0]))
        self.assertTrue(np.isfinite(below).all())
        self.assertLess(float(below.max()), 99.0, "the river below its dam: a pool of its own")
        self.assertAlmostEqual(self.level(sc, 150, 150), 101.2, places=4, msg="an untagged outline drawn over it: its")
        self.assertAlmostEqual(self.level(sc, 500, 655), 101.2, places=4,
                               msg="a pond its drowned shore reaches: its water, at its level")
        # (the same from every cell: a point 3.4 km up its arm, its cell's raster not reaching the reservoir, asked of a
        # carver that built nothing else first)
        with mock.patch("roads.tag_level_ranges", lambda f, i: []):
            fresh = seacarve.SeaCarver(ReservoirMapData(arms=True, slips=False), None, dem=ReservoirDem(True))
            far_up = float(self.surface(fresh, np.array([4000.0]))[0])
        self.assertAlmostEqual(far_up, 101.2, places=4)
        rx, ry = seacarve._merc(*self.pt(4000.0, 300.0))
        res = seacarve._merc(*self.pt(600.0, 300.0))[0]
        self.assertGreater(float(rx[0]) // seacarve.CELL_PX - float(res[0]) // seacarve.CELL_PX, 1,
                           "(the fixture: its cell's raster does not reach the lake)")

    def test_the_lines_at_it_meet_it(self):
        # (_raise_lines: a creek rising from the lake's edge, one falling away from it, a tailwater far under it)
        n, px = 200, 2.0
        m = np.zeros((n, n), bool)
        m[:, :50] = True
        held = m.copy()
        level = np.full((n, n), np.nan, np.float32)
        level[m] = 101.2
        xs = np.arange(50, 150)
        level[60, 50:150] = 100.3 + (xs - 50) * 0.04          # rising: 100.3 at the edge, over 101.2 at 23 px
        level[120, 50:150] = 100.3 - (xs - 50) * 0.01         # falling away
        level[180, 50:150] = 90.0                              # below a dam
        seacarve.SeaCarver._raise_lines([(m, 101.2, 99.5)], level, held, px)
        for row in (60, 120):
            run = np.concatenate([[101.2], level[row, 50:150].astype(np.float64)])
            self.assertLessEqual(float(np.abs(np.diff(run)).max()), seacarve.LINE_RAMP * px + 0.05, row)
        self.assertTrue((np.diff(level[60, 50:150].astype(np.float64)) >= -1e-5).all(), "a creek: never down upstream")
        self.assertGreater(float(level[60, 149]), 103.0, "and its own level upstream")
        np.testing.assert_allclose(level[180, 50:150], 90.0)

    def test_a_river_draining_it_freely_is_left_at_its_own_level(self):
        # (no dam: the lake drains through it at its DEM's level, the evidence against its tag; that river is no arm, in
        # every cell alike, and keeps its own fall)
        sc = self.carver(arms=True, slips=False, fall=True)
        lv = self.surface(sc, np.arange(920.0, 5560.0, 10.0))
        self.assertTrue(np.isfinite(lv).all())
        self.assertLess(float(lv.max()), 101.2 - 0.5, "not raised")
        self.assertLess(float(np.abs(np.diff(lv)).max()), 0.25, "no step along it")

    def test_arms_of_a_lake_its_tag_does_not_raise_stay_too(self):
        # (its ele 0.4 m over its DEM: under ELE_UP_MIN_M, the lake stays at 100.0; its arm, 0.2 m under the tag, was
        # raised to it all the same)
        md = ReservoirMapData(ele='"ele":"100.4"', slips=False, arms=True)
        plain = md.cell

        def cell(key, layers=None, kind="demand"):      # (with the centres its level is taken round: _canon_p50)
            c = plain(key, layers, kind)
            w = c.layers["water"]
            box = [np.asarray(w.parts(i)[0][0]) for i in range(len(w))]
            w.attrs["cx"] = np.array([(b[:, 0].min() + b[:, 0].max()) / 2 for b in box])
            w.attrs["cy"] = np.array([(b[:, 1].min() + b[:, 1].max()) / 2 for b in box])
            return c
        md.cell = cell
        with mock.patch("roads.tag_level_ranges", lambda f, i: []):
            sc = seacarve.SeaCarver(md, None, dem=ReservoirDem(True))
            self.assertAlmostEqual(self.level(sc, 300, 300), 100.0, places=4)
            np.testing.assert_allclose(self.surface(sc, np.arange(620.0, 4500.0, 40.0)), 100.2, atol=0.051)

    def test_its_covered_slips_stand_over_water(self):
        sc = self.carver()
        self.assertAlmostEqual(self.level(sc, 306, -10), 101.2, places=4, msg="the roof over a pier")
        self.assertTrue(np.isnan(self.level(sc, 106, -10)), "a roof over no pier stays dry")

    def test_a_tag_the_dem_does_not_bear_out_changes_nothing(self):
        for ele, want in (('"ele":"332"', 100.0), ('"ele":"99"', 100.0), ('"ele":"105"', 100.0), (None, 100.0),
                          ('"ele":"330 ft"', 100.6)):
            with self.subTest(ele=ele):
                sc = self.carver(ele=ele, slips=False)
                self.assertAlmostEqual(self.level(sc, 300, 300), want, places=4)
                if want == 100.0:
                    self.assertTrue(np.isnan(self.level(sc, 300, 620)), "no drowned shore")

    def test_off(self):
        with mock.patch.object(seacarve, "LAKE_ELE_ON", False):
            sc = self.carver()
            self.assertAlmostEqual(self.level(sc, 300, 300), 100.0, places=4)
            self.assertTrue(np.isnan(self.level(sc, 306, -10)))


LONG_LAT, LONG_LON = 39.50, -76.70        # a lake 6 km long, its ele 101.2: its DEM 100.75, 100.5, 100.35 in its thirds
LONG_W = 6000 / (111320.0 * math.cos(math.radians(LONG_LAT)))
LONG_H = 300 / 111320.0


class LongLakeMapData(FakeMapData):
    def cell(self, key, layers=None, kind="demand"):
        self.calls += 1
        ring = _rect(LONG_LAT, LONG_LON, LONG_H, LONG_W)
        f = Feats([(3, ring, {"subtype": "lake", "tags": '{"ele":"101.2"}',
                              "cx": LONG_LON + LONG_W / 2, "cy": LONG_LAT + LONG_H / 2})], ["long"])
        f.attrs["cx"] = np.array([LONG_LON + LONG_W / 2])
        f.attrs["cy"] = np.array([LONG_LAT + LONG_H / 2])
        out = {"water": f, "roads": Feats([]), "buildings": Feats([]), "infrastructure": Feats([])}
        return types.SimpleNamespace(layers={k: v for k, v in out.items() if layers is None or k in layers})


class LongLakeDem:
    def sample(self, lat, lon, zoom, progress=None):
        lat, lon = np.asarray(lat, np.float64), np.asarray(lon, np.float64)
        inside = (lat > LONG_LAT) & (lat < LONG_LAT + LONG_H) & (lon > LONG_LON) & (lon < LONG_LON + LONG_W)
        e = np.full(lat.shape, 106.0)
        t = (lon[inside] - LONG_LON) / LONG_W
        e[inside] = np.where(t < 1 / 3, 100.75, np.where(t < 2 / 3, 100.5, 100.35))
        return e


@unittest.skipUnless(hasattr(seacarve, "LAKE_ELE_ON"), "LAKE_ELE")
class UnreadCellTest(unittest.TestCase):
    """A water cell round a tile that cannot be read makes the tile short (used, not kept, built again) only where the
    tile's own water leads to it: there a raised lake it is an arm of may lie. Any other changes nothing in the tile."""

    X, Y = 4600, 6300           # (the tile; water is given in its cells' fractions, x east, y south of its corner)

    def build(self, rows, unread):
        """((raster, complete, short), the process's faults said meanwhile) of the tile; rows [(x0, y0, x1, y1,
        subtype, tags)], clipped to each cell as the map's are; unread: the cells (dx, dy) that fail."""
        case = self

        class MD:
            release = "test"
            asked = set()

            def cell(self, key, layers=None, kind="demand"):
                x, y = (key.x, key.y) if hasattr(key, "x") else key[1:]
                dx, dy = x - case.X, y - case.Y
                self.asked.add((dx, dy))
                if (dx, dy) in unread:
                    revisit.fault()     # (MapData._cell_collect's)
                    raise OSError("offline")
                out, ids = [], []
                for n, (x0, y0, x1, y1, sub, tags) in enumerate(rows):
                    a, b, c, d = max(x0, dx), max(y0, dy), min(x1, dx + 1), min(y1, dy + 1)
                    if a >= c or b >= d:
                        continue
                    px = seacarve.CELL_PX
                    la, lo = seacarve._lonlat(np.array([a, c]) * px + case.X * px, np.array([b, d]) * px + case.Y * px)
                    out.append((3, _rect(la[1], lo[0], la[0] - la[1], lo[1] - lo[0]), {"subtype": sub, "tags": tags}))
                    ids.append(f"w{n}")
                got = {k: Feats(out, ids) if k == "water" else Feats([], []) for k in layers or ("water",)}
                for f in got.values():
                    f.attrs.setdefault("subtype", np.zeros(0, object))
                return types.SimpleNamespace(layers=got)

        def sample(la, lo, zoom, progress=None):        # (100 m on the water, 105 on land)
            mx, my = (np.asarray(v) / seacarve.CELL_PX - o for v, o in zip(seacarve._merc(la, lo), (case.X, case.Y)))
            wet = np.zeros(np.shape(mx), bool)
            for x0, y0, x1, y1, _s, _t in rows:
                wet |= (mx >= x0) & (mx <= x1) & (my >= y0) & (my <= y1)
            return np.where(wet, 100.0, 105.0)
        self.md = MD()
        self.md.asked = set()
        with mock.patch("roads.tag_level_ranges", lambda f, i: []):
            sc = seacarve.SeaCarver(self.md, None, dem=types.SimpleNamespace(sample=sample))
            o0 = revisit._orphans[0]
            return sc._load(self.X, self.Y), revisit._orphans[0] - o0

    POND = (0.4, 0.4, 0.6, 0.6, "pond", "{}")
    RIVER = (0.3, 0.48, 3.0, 0.52, "river", "{}")       # (east out of the tile, through (1, 0) and (2, 0))
    LAKE = (-1.5, 0.2, -1.2, 0.8, "reservoir", '{"ele":"101"}')

    def test_a_cell_its_water_does_not_reach_changes_nothing(self):
        for rows in ([self.POND], [self.POND, self.LAKE], [self.RIVER],
                     [self.POND, (1.2, 0.1, 2.5, 0.2, "river", "{}")]):     # (a river of the next cell's, not the tile's)
            for unread in ({(-2, 0)}, {(2, 2), (0, -2)}) + (({(2, 0)},) if self.RIVER not in rows else ()):
                with self.subTest(rows=rows, unread=unread):
                    (r, complete, short), orphans = self.build(rows, unread)
                    whole = self.build(rows, set())[0][0]
                    self.assertTrue(self.md.asked)
                    self.assertFalse(short)
                    self.assertTrue(complete)
                    self.assertEqual(orphans, 0, "nor is any other build running")
                    self.assertEqual(np.asarray(r[1]).tobytes(),
                                     np.asarray(whole[1]).tobytes())

    def test_a_cell_its_water_leads_to_makes_it_short(self):
        (_r, complete, short), _o = self.build([self.RIVER], {(2, 0)})
        self.assertTrue(short)
        self.assertFalse(complete)
        self.assertTrue(self.build([self.POND], {(1, 0)})[0][2], "a cell of its own raster: always")

    def test_a_neighbours_water_is_not_followed_from_here(self):
        # (a lake 1 m under its tag; the next cell's river, on it, runs out of reach to a cell that cannot be read: the
        # tile holds none of that river)
        lake = (1.2, 0.3, 1.4, 0.7, "reservoir", '{"ele":"101"}')
        river = (1.4, 0.48, 6.0, 0.52, "river", "{}")
        (_r, complete, short), _o = self.build([self.POND, lake, river], {(4, 0)})
        self.assertNotIn((4, 0), self.md.asked)
        self.assertTrue(complete and not short)
        (_r, complete, short), _o = self.build([(0.4, 0.48, 1.2, 0.52, "river", "{}"), lake, river], {(4, 0)})
        self.assertTrue(complete and not short, "its own river ends at the lake: the one beyond it is another body")
        (_r, complete, short), _o = self.build([lake, (0.4, 0.48, 1.2, 0.52, "river", "{}"),
                                                (0.4, 0.6, 6.0, 0.72, "river", "{}")], {(4, 0)})
        self.assertTrue(short, "its own water leads there")


@unittest.skipUnless(hasattr(seacarve, "LAKE_ELE_ON"), "LAKE_ELE")
class LongLakeTest(unittest.TestCase):
    """A lake many cells long is raised, or not, alike in every cell: its DEM level for LAKE_ELE is taken once, round the
    cell owning its centre (_canon_p50), not in each cell's raster (Lake Gaston stepped 0.6 m at a cell's edge where one
    raster's median passed ELE_UP_MIN_M and the next's did not, 2026-12-22)."""

    def test_one_level_from_end_to_end(self):
        mid = LONG_LAT + LONG_H / 2
        out = []
        for frac in (0.03, 0.97, 0.5):      # (each asked first of a carver of its own)
            with mock.patch("roads.tag_level_ranges", lambda f, i: []):
                sc = seacarve.SeaCarver(LongLakeMapData(), None, dem=LongLakeDem())
                out.append(float(sc.lake_at(np.array([mid]), np.array([LONG_LON + frac * LONG_W]))[0]))
        np.testing.assert_allclose(out, 101.2, atol=1e-4, err_msg="raised in every cell (its west end's own raster: 0.45 m "
                                                                   "under its ele, not; its centre's: raised)")
