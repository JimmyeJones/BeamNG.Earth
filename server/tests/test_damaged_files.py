"""Cache files as a power loss or a full disk leaves them: empty, cut short, of their full size but all zeros, or with a
hole of zeros where the data never reached the disk. Each place that keeps a file must give what it gave before, by making
or fetching the file again, once: the visit after finds a whole file and asks nobody. (Read as they were, such files failed
every visit over them for good.) No network."""
import gzip
import io
import json
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import fast  # noqa: E402
import mapcells  # noqa: E402
import netfetch  # noqa: E402
import staging  # noqa: E402

LAT, LON = 52.0, 13.0


def damaged(body):
    """{what happened: the file's bytes after it}."""
    n = len(body)
    a, b = n // 3, max(n // 3 + 1, 2 * n // 3)
    return {"empty": b"", "cut short": body[:n // 2], "zeros": bytes(n), "a hole": body[:a] + bytes(b - a) + body[b:]}


def files_in(folder, *ends):
    """The files under folder whose path ends with one of ends, in a fixed order."""
    out = sorted(str(p) for p in Path(folder).rglob("*") if p.is_file())
    return [p for p in out if p.replace(os.sep, "/").endswith(ends)]


def plain(v):
    """v comparable with ==: arrays as (dtype, shape, bytes)."""
    if isinstance(v, np.ndarray):
        return ("array", v.dtype.str, v.shape, v.tolist() if v.dtype.hasobject else v.tobytes())
    if isinstance(v, dict):
        return {k: plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [plain(x) for x in v]
    return v


class Counted:
    """A function counting its calls."""

    def __init__(self, fn):
        self.fn, self.n = fn, 0

    def __call__(self, *a, **kw):
        self.n += 1
        return self.fn(*a, **kw)


class Fetcher:
    """netfetch's get answered by body(url); the requests counted."""

    def __init__(self, body):
        self.body, self.n = body, 0

    def get(self, url, kind="demand", **_kw):
        self.n += 1
        got = self.body(url)
        if got is None:
            raise netfetch.NotFound(url, url, netfetch.host_of(url), status=404)
        return netfetch.Response(200, got)


class Damaged(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)     # (Windows: a mapped file stays)
        self.addCleanup(t.cleanup)
        self.d = t.name

    def check(self, visit, made, files, skip=(), read=len):
        """visit() (a fresh process's: nothing in memory) gives the same over each damaged form of each of files() as
        over whole ones; made() (how often something was fetched or built) rises for it, and not for the visit after.
        skip: the forms the file's format cannot tell from a whole file. read(body): how many of its bytes are used at
        all (the damage falls in those)."""
        want = plain(visit())
        self.assertIsNotNone(want)
        n = made()
        self.assertEqual(plain(visit()), want)
        self.assertEqual(made(), n, "a whole file is read, nothing made")
        paths = files()
        self.assertTrue(paths, "no file kept")
        for path in paths:
            body = Path(path).read_bytes()
            used = read(body)
            for how, bad in damaged(body[:used]).items():
                if how in skip:
                    continue
                if how in ("zeros", "a hole"):
                    bad += bytes(len(body) - used) if how == "zeros" else body[used:]
                with self.subTest(file=os.path.basename(path), how=how):
                    Path(path).write_bytes(bad)
                    n = made()
                    self.assertEqual(plain(visit()), want)
                    self.assertGreater(made(), n, "made again")
                    n = made()
                    self.assertEqual(plain(visit()), want)
                    self.assertEqual(made(), n, "whole again: the next visit makes nothing")


class SharedReaderTest(Damaged):
    """staging.read_file and read_npz: None for a missing or damaged file, which is removed, and nothing else is."""

    def test_read_file(self):
        p = os.path.join(self.d, "a.json")
        self.assertIsNone(staging.read_file(p, json.loads))
        Path(p).write_bytes(b'{"a": 1}')
        self.assertEqual(staging.read_file(p, json.loads), {"a": 1})
        for how, bad in damaged(b'{"a": 1}').items():
            with self.subTest(how=how):
                Path(p).write_bytes(bad)
                self.assertIsNone(staging.read_file(p, json.loads))
                self.assertFalse(os.path.exists(p))

    def test_a_file_that_cannot_be_opened_is_kept(self):
        p = os.path.join(self.d, "a.json")
        Path(p).write_bytes(b"{}")
        with mock.patch("builtins.open", side_effect=PermissionError(13, "in use")):
            self.assertIsNone(staging.read_file(p, json.loads))
        self.assertTrue(os.path.exists(p), "in use by another program: not damaged")

    def test_a_new_file_written_meanwhile_is_kept(self):
        p = os.path.join(self.d, "a.json")
        Path(p).write_bytes(b"{")

        def parse(body):
            tmp = p + ".new"
            Path(tmp).write_bytes(b'{"new": true}')
            try:
                os.replace(tmp, p)              # (another process made it again while this one read the damaged one)
            except PermissionError:
                raise unittest.SkipTest("this system does not replace a file that is open") from None
            return json.loads(body)
        self.assertIsNone(staging.read_file(p, parse))
        self.assertEqual(staging.read_file(p, json.loads), {"new": True})

    def test_a_fault_of_the_code_is_raised(self):
        p = os.path.join(self.d, "a.json")
        Path(p).write_bytes(b"{}")
        with self.assertRaises(ZeroDivisionError):
            staging.read_file(p, lambda b: 1 // 0)
        self.assertTrue(os.path.exists(p))

    def test_whole(self):
        p = os.path.join(self.d, "t.dds")
        self.assertFalse(staging.whole(p))
        for body, want in ((b"", False), (bytes(5000), False), (b"DDS " + bytes(5000), True)):
            Path(p).write_bytes(body)
            self.assertIs(staging.whole(p), want)


class SnowFieldTest(Damaged):
    T0 = 1768910400
    DAY = __import__("datetime").date(2026, 1, 19)

    def setUp(self):
        super().setUp()
        import snowfield
        from PIL import Image
        if not fast.AVAILABLE or fast._ef.VERSION < snowfield.NATIVE:
            self.skipTest("an older native module")
        self.sf = snowfield
        self.samples = self.fetches = 0
        im = Image.new("P", (512, 512))
        im.putdata([(i // 512 + i) % 2 for i in range(512 * 512)])
        im.putpalette([0, 255, 0, 0, 191, 255] + [0] * (254 * 3))
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        self.png = buf.getvalue()
        self.cmap = (b'<ColorMaps><ColorMap><Entries><ColorMapEntry rgb="0,255,0" sourceValue="[0]"/>'
                     b'<ColorMapEntry rgb="0,191,255" sourceValue="[250]"/></Entries></ColorMap></ColorMaps>')
        self.ims = gzip.compress(np.random.default_rng(1).integers(0, 5, 4096, np.uint8).tobytes(), mtime=0)

    def field(self):
        def sample(la, lo, zoom):
            self.samples += 1
            la, lo = np.broadcast_arrays(np.asarray(la, float), np.asarray(lo, float))
            return (1500.0 + 300.0 * np.sin(la * 40) * np.cos(lo * 40)).astype(np.float32)

        def fetch(url):
            self.fetches += 1
            return self.cmap if url.endswith(".xml") else self.png if url.endswith(".png") else self.ims

        def reader(body, boxes):
            if not body:                # (earthfast's reader: ValueError; gzip.decompress: b"")
                raise ValueError("unexpected end of file")
            a = np.frombuffer(gzip.decompress(body), np.uint8)
            return [np.resize(a, (b[1] - b[0] + 1, b[3] - b[2] + 1)) for b in boxes]
        return self.sf.SnowField(SimpleNamespace(sample=sample), None, fetch, self.d, clock=lambda: self.T0,
                                 ims_reader=reader)

    def cell(self, far=False):
        c = self.sf._Cell(self.sf.cell_of(39.9, -105.1), (39.9, -105.1))
        c.far = far
        return c

    def test_ground(self):
        self.check(lambda: self.field()._ground(self.cell()), lambda: self.samples, lambda: files_in(self.d, ".npz"))

    def test_gibs_ground(self):
        self.check(lambda: self.field()._gibs_ground(self.cell()), lambda: self.samples,
                   lambda: files_in(self.d, ".npz"))

    def test_ims_day(self):
        self.check(lambda: self.field()._ims_day(self.DAY, (10, 40, 20, 60)), lambda: self.fetches,
                   lambda: files_in(self.d, ".gz"))

    def test_colour_map(self):
        self.check(lambda: self.field()._cmap(), lambda: self.fetches, lambda: files_in(self.d, ".xml"))

    def test_gibs_tile(self):
        self.check(lambda: self.field()._gibs_tile("VIIRS", self.DAY, 3, 4), lambda: self.fetches,
                   lambda: files_in(self.d, ".png"))


class ParksTest(Damaged):
    def test_protected_areas(self):
        try:
            import duckdb
        except ImportError:
            self.skipTest("DuckDB not installed")
        import osmparks
        import rangeread
        ring = np.array([[-105.5, 41.], [-105.4, 41.], [-105.4, 41.1], [-105.5, 41.1], [-105.5, 41.]])
        wkb = struct.pack("<BIII", 1, 3, 1, len(ring)) + ring.astype("<f8").tobytes()
        src = Path(self.d) / "parks.parquet"
        con = duckdb.connect()
        try:
            con.execute("""COPY (SELECT 'relation' AS type, 5::BIGINT AS id, ['Medicine Bow National Forest'] AS name,
              'United States Forest Service' AS operator, 'National Forest' AS protection_title, '' AS access,
              'protected_area' AS boundary, '' AS leisure,
              {'xmin':-105.5,'ymin':41.,'xmax':-105.4,'ymax':41.1} AS bbox,
              unhex(?) AS geometry) TO '""" + src.as_posix() + "' (FORMAT parquet)", [wkb.hex()])
        finally:
            con.close()
        remote = rangeread.MemoryRange(src.read_bytes())
        remote.cache_dir = self.d
        version = Counted(lambda kind: ("fixture", remote))
        key = mapcells.cell_of(41.05, -105.45)

        def visit():
            p = osmparks.Parks(SimpleNamespace(cache_dir=self.d, raw_dir=self.d, fetcher=None))
            p.version = version
            f = p.cell(key)
            return list(f.ids), f.lonlat, list(f.attrs["tags"])
        self.check(visit, lambda: version.n, lambda: files_in(os.path.join(self.d, "protected-areas-v1"), ".npz"))


class RoadHeightsTest(Damaged):
    def test_ept_json(self):
        import roadz
        body = json.dumps({"bounds": [0, 0, 0, 1, 1, 1], "points": 12345, "schema": ["X", "Y", "Z"]}).encode()
        fetch = Counted(lambda url: body)

        def visit():
            rz = roadz.RoadZ(self.d, None)
            rz._fetch = fetch
            return rz._ept_json("set/ept.json")
        self.check(visit, lambda: fetch.n, lambda: files_in(self.d, "ept.json"))

    def test_hong_kong_credit(self):
        """The look for cells near a place (each status message's credit line): a damaged one is as none there, and
        removed, so its cell is measured again."""
        import roadz
        key = mapcells.cell_of(22.38, 114.2)
        lat, lon = key.center()
        rz = roadz.RoadZ(self.d, None)
        path = rz._path("hk", key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        roadz.Lines.build([(np.array([[lon, lat], [lon + 1e-3, lat]]), [3.0, 4.0], 1, "", "")]).save(path)
        self.addCleanup(roadz._HK_LINES.clear)
        self.assertTrue(roadz.hk_credited_near(self.d, lat, lon, 2000.0))
        body = Path(path).read_bytes()
        for how, bad in damaged(body).items():
            if how == "a hole":         # (in another member than the one read here: Lines.load's to find)
                continue
            with self.subTest(how=how):
                Path(path).write_bytes(bad)
                roadz._HK_LINES.clear()
                self.assertFalse(roadz.hk_credited_near(self.d, lat, lon, 2000.0))
                self.assertFalse(os.path.exists(path), "removed")


def npz(**arrays):
    buf = io.BytesIO()
    np.savez_compressed(buf, **arrays)
    return buf.getvalue()


class ShardsTest(Damaged):
    """The project's own published shards kept on disk."""

    def test_german_roofs(self):
        import geodesy
        import lod2roofs
        n = 200
        rng = np.random.default_rng(3)
        body = npz(lat=np.round((LAT + rng.uniform(-1e-3, 1e-3, n)) * 1e6).astype(np.int32),
                   lon=np.round((LON + rng.uniform(-1e-3, 1e-3, n)) * 1e6).astype(np.int32),
                   code=np.full(n, 3100, np.int16), height=rng.integers(50, 200, n).astype(np.uint16),
                   roof=rng.integers(10, 40, n).astype(np.uint16))
        f = Fetcher(lambda url: None if url.endswith("manifest.json") else body)

        def visit():
            src = lod2roofs.Source(self.d, f)
            self.assertIsNotNone(src.tile(geodesy.EnuFrame(LAT, LON), -200, -200, 200, 200))
            return {k: v for k, v in src.shards.items() if v}
        # (an empty one says the site has none there: asked again after a week)
        self.check(visit, lambda: f.n, lambda: [p for p in files_in(self.d, ".npz") if os.path.getsize(p)], ("empty",))

    def test_dutch_buildings(self):
        import threedbag
        rows = [{"bag": str(i), "lat": 52.1 + i * 1e-5, "lon": 4.3, "height": 9.5} for i in range(60)]
        fetch = Counted(lambda self_, sq: rows)

        def visit():
            with mock.patch.object(threedbag.Source, "_fetch", lambda s, sq: fetch(s, sq)):
                return threedbag.Source(self.d, None).square((484, 1948))
        self.check(visit, lambda: fetch.n, lambda: files_in(self.d, ".json.gz"))

    def test_regional_cell(self):
        import regionaldata
        import test_regionaldata as tr
        rows = [[i, LON + i * 1e-4, LAT, "name %d" % i] for i in range(80)]
        body = gzip.compress(json.dumps(rows).encode(), mtime=0)
        f = Fetcher(lambda url: body if url.endswith("/things/5_6.json.gz") else
                    json.dumps({"built": "b1", "files": {}, "datasets": {"things": {"cells": [[5, 6]]}}}).encode() if url.endswith("manifest.json") else None)

        def visit():
            with tr.fetching(self.d, f):
                return regionaldata.cell("things", 5, 6)
        self.check(visit, lambda: f.n, lambda: files_in(self.d, "5_6.json.gz"))

    def test_rail_tags(self):
        import railtags
        shard = {"ways": {str(i): {"railway": "rail", "gauge": str(1000 + i)} for i in range(200)}, "nodes": []}
        body = gzip.compress(json.dumps(shard).encode(), mtime=0)
        f = Fetcher(lambda url: json.dumps({"built": "2026-10-30T03:00:00Z"}).encode()
                    if url.endswith("manifest.json") else body)
        ids = [str(i) for i in range(200)]

        def visit():
            for p in files_in(self.d, railtags.IDX_SUFFIX):     # (the decoded form beside it: read before it)
                os.remove(p)
            got = railtags.Shards(self.d, f, "rail").shard(68, 42)
            return [got["ways"].get(i) for i in ids]
        self.check(visit, lambda: f.n, lambda: files_in(self.d, "68_42.json.gz"))

    def test_decoders_say_unreadable(self):
        """Bytes of a shard with a hole in them (zlib.error or a wrong CRC) are "unreadable" to every decoder."""
        import dedom
        import germanroads
        import nycmassing
        import nyctanks
        a = np.random.default_rng(5).integers(0, 9, 4000)
        for m, keys in ((dedom, ("dlat", "dlon", "dom", "dgm")), (germanroads, ("dlat", "dlon", "off", "cls")),
                        (nycmassing, nycmassing.SHARD_KEYS), (nyctanks, nyctanks.SHARD_KEYS)):
            for how, bad in damaged(npz(**dict.fromkeys(keys, a))).items():
                with self.subTest(m=m.__name__, how=how):
                    self.assertFalse(m.decode(bad))


class ModelsTest(Damaged):
    def test_3dmr_model(self):
        import threedmr
        rest = np.random.default_rng(2).integers(1, 255, 4000, np.uint8).tobytes()
        glb = b"glTF" + struct.pack("<II", 2, 12 + len(rest)) + rest
        fetch = Counted(lambda *a, **kw: glb)
        with mock.patch.object(threedmr, "_fetch_retry", fetch):
            # (a hole in the middle: a GLB has no checksum, its reader leaves the model out)
            self.check(lambda: threedmr.fetch_model(7, self.d), lambda: fetch.n, lambda: files_in(self.d, "7.glb"),
                       ("a hole",))


class AerialCoverageTest(Damaged):
    def test_coverage(self):
        import aerialpacks
        if not fast.AVAILABLE or fast._ef.VERSION < aerialpacks.NATIVE:
            self.skipTest("an older native module")
        r = (18, 24)
        cells = {f"{(18 << 6) + i},{24 << 6}": {"g": 3, "p": f"{1 << i:016x}"} for i in range(20)}
        body = json.dumps({"format": 1, "region": list(r), "cells": cells}).encode()
        f = Fetcher(lambda url: body)

        def visit():
            c = aerialpacks.Coverage(f, "https://aerial.test/v1", self.d, "off")
            got = c._region(r, 20.0)
            self.assertIsNotNone(got)
            return [c.state(12, (18 << 6) + i, 24 << 6) for i in range(20)]
        # (an empty one says no photos there, for COV_TTL_S)
        self.check(visit, lambda: f.n, lambda: files_in(self.d, "24.json"), ("empty",))


class RadioTest(Damaged):
    def test_directory(self):
        import radio
        import test_radio as tr
        s = tr.server(self.d)
        req = next(iter(radio.plan(*tr.LL, (), "", tr.RB)))

        def visit():
            d = radio.Directory(s, mock.Mock(get=mock.Mock(return_value=[tr.RB])), fixture=False)
            return d.raw(req, lambda: None, validate=radio.ef.radio_parse_rb)
        self.check(visit, lambda: len(s.net.calls), lambda: files_in(self.d, ".raw"))


class RangeBlocksTest(Damaged):
    def test_block(self):
        import rangeread
        import test_rangeread as tr
        data = bytes(range(1, 65)) * 4
        f = tr.Fetcher(data)

        def visit():
            rangeread.clear_memory()
            return rangeread.RemoteFile("https://example.invalid/data", len(data), self.d, f, block=64).read(0, 256)
        self.addCleanup(rangeread.clear_memory)
        # (a hole within a block: the parquet reader's own checks, not this cache's)
        self.check(visit, lambda: len(f.calls), lambda: files_in(self.d, ".blk"), ("a hole",))


class TileArchivesTest(Damaged):
    """The PMTiles archives' heads and directories. (Their tiles: a tile's own decode; an empty tile file says that the
    archive has none there.)"""

    def test_overture(self):
        import pmtiles
        import test_pmtiles as tp
        fast.require(pmtiles.NATIVE, "pmtiles tests")
        f = tp.FakeFetcher({"transportation.pmtiles": tp.archive(tp.transportation(), leaf=True)})

        def visit():
            self.forget_tiles()
            feats, _ = pmtiles.Reader(self.d, f).query("roads", tp.CELL)
            return list(feats.ids), feats.lonlat
        self.check(visit, self.written(), self.directories, read=self.used)

    @staticmethod
    def used(body):
        """A head's bytes up to its root directory's end, or a directory's all."""
        if not body.startswith(b"PMTiles"):
            return len(body)
        h = fast._ef.pmt_header(body)
        return h["root_offset"] + h["root_length"]

    def written(self):
        """A counter of the heads and directories written (each fetched just before)."""
        import pmtiles
        real, n = pmtiles._write, [0]

        def write(path, b):
            n[0] += os.path.basename(path) == "head.bin" or os.path.basename(os.path.dirname(path)) == "leaf"
            return real(path, b)
        p = mock.patch.object(pmtiles, "_write", write)
        p.start()
        self.addCleanup(p.stop)
        return lambda: n[0]

    def forget_tiles(self):
        """The tiles on the disk gone, so each visit looks them up in the directories."""
        for p in files_in(self.d, ""):
            if p not in self.directories() and not p.endswith(".json"):
                os.remove(p)

    def directories(self):
        return [p for p in files_in(self.d, "") if os.path.basename(p) == "head.bin" or
                os.path.basename(os.path.dirname(p)) == "leaf"]

    def test_terrain(self):
        import dem as demmod
        import mtarchive
        import test_mtarchive as tm
        if not fast.AVAILABLE or fast._ef.VERSION < mtarchive.NATIVE:
            self.skipTest("an older native module")
        meta, segs = tm.load_fixture()
        tiles = {tuple(json.loads(k.replace("(", "[").replace(")", "]"))): tuple(v) for k, v in meta["tiles"].items()}
        items = [{"name": meta["name"], "md5sum": meta["md5sum"], "size": meta["size"], "min_zoom": 13,
                  "max_zoom": meta["max_zoom"]}]
        f = tm.ArchiveFetcher({meta["name"]: tm.Sparse(meta["size"], segs)}, items)

        def visit():
            d = demmod.Dem(self.d, fetcher=f, fetch_workers=2)
            try:
                got = d.archives.region(16, 18530, 24623).locate(list(tiles), "demand")
                self.assertEqual({k: tuple(v) for k, v in got.items()}, tiles)
                self.assertFalse(d.archives.region(16, 18530, 24623)._meta()["bad"], "no mirror is blamed")
            finally:
                d.pool.shutdown()
            return sorted((k, list(v)) for k, v in got.items())
        saved = demmod.MIRROR_MB
        demmod.MIRROR_MB = 0
        self.addCleanup(setattr, demmod, "MIRROR_MB", saved)
        self.check(visit, lambda: len(f.reads()), self.directories, read=self.used)

    def test_bnwt(self):
        import bnwt
        import test_bnwt as tb
        if not tb.HAVE:
            self.skipTest("an older native module")
        a = tb.Archives("setUp")
        a.setUp()
        self.addCleanup(a.tearDown)
        a.build("out")
        offline = netfetch.Fetcher(offline=True)
        key = mapcells.CellKey(14, tb.CX, tb.CY)
        base = os.path.join(a.tmp, "out")

        def visit():
            self.forget_tiles()
            f, _ = bnwt.Reader(os.path.join(self.d, "raw"), offline, base=base).query("water", key)
            return list(f.ids), f.lonlat
        self.check(visit, self.written(), self.directories, read=self.used)

        want = plain(visit())
        for p in files_in(self.d, "index.json"):
            body = Path(p).read_bytes()
            for how, bad in damaged(body).items():
                with self.subTest(file="index.json", how=how):
                    Path(p).write_bytes(bad)
                    self.assertEqual(plain(visit()), want)
                    self.assertEqual(Path(p).read_bytes(), body, "whole again")


class StaticMapsTest(Damaged):
    def test_map(self):
        import staticmaps
        src = os.path.join(self.d, "map.bin")
        Path(src).write_bytes(b"v1")
        cache = os.path.join(self.d, "cache")
        os.mkdir(cache)
        want = np.arange(1, 4001, dtype=np.uint16).reshape(40, 100)
        with mock.patch.object(staticmaps, "CACHE_DIR", cache):
            staticmaps.mapped(src, want.copy)
            p, = files_in(cache, ".npy")
            body = Path(p).read_bytes()
            for how in ("empty", "cut short", "zeros"):     # (a hole: the .npy has no checksum)
                with self.subTest(how=how):
                    Path(p).write_bytes(damaged(body)[how])
                    np.testing.assert_array_equal(staticmaps.mapped(src, want.copy), want)
                    np.testing.assert_array_equal(staticmaps.mapped(src, want.copy), want)
                    self.assertEqual(Path(p).read_bytes(), body, "written again")


class RevisitSidesTest(Damaged):
    def test_a_zeroed_texture_is_a_miss(self):
        import revisit
        import revisitpack
        self.addCleanup(revisitpack.reset)
        with mock.patch.object(revisit, "ON", True):
            tex = os.path.join(self.d, "t.dds")
            Path(tex).write_bytes(b"DDS " + bytes(range(1, 200)))
            cache = os.path.join(self.d, "cache")
            for i, how in enumerate(("empty", "zeros")):        # (cut short, a hole: the record has no sizes)
                k = f"ab{i:02d}"
                self.assertTrue(revisit.store(cache, "far", k, {"tex.dds": revisit.Side(tex)}, {}))
                self.assertIsNotNone(revisit.load(cache, "far", k))
                side = revisit._side(revisit._path(cache, "far", k), "tex.dds")
                body = Path(side).read_bytes()
                os.remove(side)                 # (linked to tex: its own file from here)
                Path(side).write_bytes(damaged(body)[how])
                with self.subTest(how=how):
                    self.assertIsNone(revisit.load(cache, "far", k), "built again, not a black texture")


class AirportsTest(Damaged):
    def test_csv(self):
        import airports
        import test_airports as ta
        t = ta.StoreTest("setUp")
        t.setUp()
        self.addCleanup(t.tearDown)

        def visit():
            for p in files_in(t.tmp.name, ".pickle", ".pkl"):       # (the parsed copy beside them, read before them)
                os.remove(p)
            return airports.Store(t.tmp.name, t.fetcher, wall=t.clock).load().snapshot
        self.check(visit, lambda: len(t.tr.calls), lambda: files_in(t.tmp.name, "airports.csv", "runways.csv"))


class BuildAirportsTest(Damaged):
    def test_airports_of_a_build(self):
        import cip
        import hashlib
        src = os.path.join(self.d, "src")
        os.mkdir(src)
        csv = {n: gzip.compress((n * 300).encode(), mtime=0) for n in ("airports.csv.gz", "runways.csv.gz")}
        for n, b in csv.items():
            Path(src, n).write_bytes(b)
        arch = SimpleNamespace(dir=os.path.join(self.d, "kept", "cells"), dir_url=src)
        r = cip.Reader.__new__(cip.Reader)
        r.manifest = lambda kind="demand": {"airports": {n: hashlib.sha256(b).hexdigest() for n, b in csv.items()}}
        r.archive = lambda *a: arch
        real = cip.pmtiles._write
        write = Counted(real)
        os.makedirs(arch.dir)
        with mock.patch.object(cip.pmtiles, "_write", write):
            self.check(r.airports, lambda: write.n, lambda: files_in(os.path.join(self.d, "kept"), ".csv.gz"))


class GravityTest(Damaged):
    def test_coefficients(self):
        import gravity
        small = 8
        arr = np.random.default_rng(4).normal(size=(4, gravity.tri_len(small)))
        p = os.path.join(self.d, "egm2008_rowmajor.npy")

        def convert(cache_dir, log=print, net=None):
            if not os.path.exists(p):
                made[0] += 1
                np.save(p, arr)
            return p
        made = [0]
        with mock.patch.object(gravity, "EGM2008_NMAX", small), mock.patch.object(gravity, "ensure_egm2008", convert):
            # (a hole: no checksum in the .npy; the field's own values are checked nowhere)
            self.check(lambda: np.array(gravity._coefficients(self.d, lambda s: None)), lambda: made[0], lambda: [p],
                       ("a hole",))


class ComputedTest(Damaged):
    """Region files computed here and kept: the readers beside test_colormatch's and test_deshadow's cases."""

    def test_colour_regions(self):
        import colormatch
        c = colormatch.ColorMatch(os.path.join(self.d, "c"), "s2", region_z=14)
        p, _none = c._paths((14, 123), "field")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        for how, bad in damaged(npz(a=np.random.default_rng(6).normal(size=4000))).items():
            with self.subTest(how=how):
                Path(p).write_bytes(bad)
                self.assertIsNone(c._load((14, 123), "field"))

    def test_bake_packs(self):
        import bakepack
        folder = os.path.join(self.d, bakepack.SUBDIR)
        os.makedirs(folder)
        index = json.dumps({"meta": {}, "items": {"k": [0, 4]}}).encode()
        body = bakepack.MAGIC + struct.pack("<Q", len(index)) + index + b"data"
        good, bad = (os.path.join(folder, n + bakepack.SUFFIX) for n in ("a", "b"))
        Path(good).write_bytes(body)
        forms = dict(damaged(body), header=bakepack.MAGIC + b"\x01", list=bakepack.MAGIC + struct.pack("<Q", 2) + b"[]")
        for how in forms:
            with self.subTest(how=how):
                Path(bad).write_bytes(forms[how])
                bakepack._seen.pop(self.d, None)
                self.assertEqual([p.path for p in bakepack.packs(self.d)], [good], "the other one still used")


if __name__ == "__main__":
    unittest.main()
