import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))     # (server/: mtrelease; the gate sets no PYTHONPATH)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import geo_test_cache
import mtrelease
import onwindows


class AdoptLegacyMapterhornTest(unittest.TestCase):
    def setUp(self):
        if mtrelease.pinned_release() != "0.0.13":
            self.skipTest("legacy layout is only adopted under the 0.0.13 pin")

    def put(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def test_merge_per_file(self):
        with tempfile.TemporaryDirectory() as t:
            dem = Path(t)
            mh = dem / "mapterhorn"
            rel = mh / mtrelease.release_dir("0.0.13")
            self.put(mh / "15/9409/1.webp", "legacy1")
            self.put(mh / "15/9409/2.webp", "legacy2")
            self.put(rel / "15/9410/3.webp", "other")
            self.put(rel / "15/9409/2.webp", "kept")
            self.put(mh / "9/1/1.webp", "absent-target")
            for _ in range(2):  # idempotent
                geo_test_cache._adopt_legacy_mapterhorn(dem)
                self.assertEqual((rel / "15/9409/1.webp").read_text(), "legacy1")
                self.assertEqual((rel / "15/9409/2.webp").read_text(), "kept")
                self.assertEqual((rel / "15/9410/3.webp").read_text(), "other")
                self.assertEqual((rel / "9/1/1.webp").read_text(), "absent-target")


HOLD = """import os, sys, geo_test_cache
geo_test_cache.FREE_GB = 0.0
with geo_test_cache.work_cache() as d:
    print(d, flush=True)
    if sys.stdin.read():
        os._exit(9)     # (as when it is killed: nothing of it cleans up)
"""


class CopiesTest(unittest.TestCase):
    """A stopped run's copy goes at the next run's start; a running one's, and what is not known to be a copy, stay
    (2026-12-23: eleven stopped runs' copies had filled 42 GB of a player's drive)."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.disk, source = Path(t.name) / "disk", Path(t.name) / "source"
        (source / "dem").mkdir(parents=True)
        (source / "dem" / "a.bin").write_bytes(b"x" * 1000)
        self.env = {"BNGE_GEO_TEST_TMP": str(self.disk), "BNGE_GEO_TEST_SOURCE": str(source)}
        for p in (mock.patch.dict(os.environ, self.env), mock.patch.object(geo_test_cache, "SOURCE", source),
                  mock.patch.object(geo_test_cache, "FREE_GB", 0.0)):
            p.start()
            self.addCleanup(p.stop)

    def run_holding(self):
        """(process, its copy): another run, in the middle of its work."""
        here = Path(__file__).resolve().parent
        p = subprocess.Popen([sys.executable, "-c", HOLD], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                             env=dict(os.environ, PYTHONPATH=os.pathsep.join((str(here), str(here.parent)))))
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait, onwindows.WAIT_S)
        self.addCleanup(p.stdin.close)
        return p, Path(p.stdout.readline().strip())

    def stop(self, p):
        p.stdin.write("stop")
        p.stdin.close()
        self.assertEqual(p.wait(onwindows.WAIT_S), 9)

    def test_a_copy_goes_with_its_run(self):
        with geo_test_cache.work_cache() as d:
            self.assertEqual((Path(d) / "dem" / "a.bin").stat().st_size, 1000)
        self.assertEqual(os.listdir(self.disk), [])

    def test_only_a_stopped_runs_copy_is_removed(self):
        for name in ("geotile-unknown", "tunnels"):        # (no owner file: a copy from before there was one; another's)
            (self.disk / name).mkdir(parents=True)
        dead, left = self.run_holding()
        live, kept = self.run_holding()
        self.assertTrue(left.is_dir() and kept.is_dir())
        self.stop(dead)
        self.assertTrue((left / "dem" / "a.bin").is_file(), "the fixture: a stopped run leaves its copy")
        with geo_test_cache.work_cache() as d:
            self.assertEqual({p.name for p in self.disk.iterdir()},
                             {"geotile-unknown", "tunnels", kept.name, Path(d).name})
            self.assertTrue((kept / "dem" / "a.bin").is_file())
        live.stdin.close()
        self.assertEqual(live.wait(onwindows.WAIT_S), 0)
        self.assertFalse(kept.exists())

    def test_a_copy_not_removed_whole_is_known_to_the_next_run(self):
        dead, left = self.run_holding()
        self.stop(dead)
        with mock.patch.object(geo_test_cache.shutil, "rmtree", side_effect=PermissionError("in use")), \
                mock.patch("sys.stderr"):
            self.assertEqual(geo_test_cache.remove_leftovers(self.disk), [])
        self.assertEqual(geo_test_cache.remove_leftovers(self.disk), [left.name])
        self.assertFalse(left.exists())

    def test_no_copy_that_would_fill_the_drive(self):
        usage = SimpleNamespace(free=20.0e9 + 999)
        with mock.patch.object(geo_test_cache, "FREE_GB", 20.0), \
                mock.patch.object(geo_test_cache.shutil, "disk_usage", lambda p: usage):
            with self.assertRaisesRegex(unittest.SkipTest, "less than 20 GB would stay"):
                with geo_test_cache.work_cache():
                    self.fail("copied")
            self.assertEqual(os.listdir(self.disk), [])
            usage.free += 1
            with geo_test_cache.work_cache() as d:
                self.assertTrue((Path(d) / "dem" / "a.bin").is_file())


if __name__ == "__main__":
    unittest.main()
