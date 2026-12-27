"""A place planned without its lidar stays on those heights for the server run, in every process and by every way in:
I-64's road ended 1.6 m over its bridge where a block was made of one and a tile of the other (2026-12-27)."""
import os
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import blockworker  # noqa: E402
import earthd  # noqa: E402
import grading  # noqa: E402
import mapcells  # noqa: E402
import oneheight  # noqa: E402
import plancache  # noqa: E402
import revisit  # noqa: E402
import roadz  # noqa: E402
import xproc  # noqa: E402

CELL = mapcells.CellKey(14, 4718, 6376)
NEAR = mapcells.CellKey(14, 4719, 6375)


def plans(z):
    return [("f1", grading.Plan(np.array([[0.0, 0.0], [10.0, 0.0]]), np.full(2, float(z)), 3.0))]


class OneHeightTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.prov = roadz.RoadZ(os.path.join(self.dir, "roadz"), object())
        self.prov.enabled = self.prov.lidar = True
        for p in (mock.patch.dict(os.environ, {plancache.RUN_ENV: "run", xproc.RUN_ENV: "run"}),
                  mock.patch.object(roadz, "PROVIDER", self.prov)):
            p.start()
            self.addCleanup(p.stop)

    def cache(self, run="run"):
        """The run's plan cache as another process opens it."""
        pc = plancache.PlanCache(os.path.join(self.dir, "plans", run), "s")
        pc.persist = (self.dir, ("test", "s", None))
        return pc

    def z(self, run="run"):
        got = self.cache(run).load(CELL)
        return None if got is None else float(got[0][0][1].z[0])

    def late(self, z):
        """The late work's whole plans, from its own run."""
        with mock.patch.dict(os.environ, {plancache.RUN_ENV: "run-late"}):
            self.assertTrue(self.cache("run-late").store(CELL, plans(z), [], [], [], persist=True))

    def test_whole_plans_do_not_replace_the_ones_a_cell_was_shown_on(self):
        self.prov._decide(NEAR, None)                       # (a neighbour's lidar the run goes without)
        self.cache().store(CELL, plans(6.3), [], [], [], persist=False)
        self.late(4.7)
        self.assertEqual(self.z(), 6.3)
        with mock.patch.dict(os.environ, {plancache.RUN_ENV: "next", xproc.RUN_ENV: "next"}):
            self.prov._sdir = None
            self.assertEqual(self.z("next"), 4.7, "the next run has them")

    def test_plans_short_of_something_else_are_replaced_as_before(self):
        self.prov._decide(CELL, [])
        self.cache().store(CELL, plans(6.3), [], [], [], persist=False)
        self.late(4.7)
        self.assertEqual(self.z(), 4.7)

    def test_the_first_reader_says_which(self):
        self.late(4.7)
        self.assertEqual(self.z(), 4.7)
        self.prov._decide(NEAR, None)                       # (later: the cell's exact plans are in use already)
        self.assertEqual(self.z(), 4.7)
        self.assertFalse(oneheight.rough(self.dir, CELL))

    def test_whole_plans_that_come_while_the_cell_is_being_planned_are_not_read(self):
        self.prov._decide(CELL, None)
        self.late(4.7)
        self.assertIsNone(self.z())

    def test_a_process_does_not_go_over_to_the_lidar_by_itself(self):
        self.prov.lidar_sources = lambda k: ["lidar"]
        path = os.path.join(self.dir, "lidar")
        open(path, "w").close()
        self.prov._path = lambda *a, **k: path
        self.prov.lines = lambda *a, **k: types.SimpleNamespace(gaps=[])
        self.prov._off[("gapans", "lidar", str(CELL))] = None
        import deckseat
        with mock.patch.object(deckseat, "active", lambda: True):
            self.assertIsNone(self.prov.gap_answers([CELL])[CELL])
            with mock.patch.object(oneheight, "ON", False):
                self.assertEqual(self.prov.gap_answers([CELL])[CELL], [], "(what it did before)")

    def test_kept_tiles_are_not_read_where_the_cell_is_rough(self):
        gx, gy = CELL.x * 8 + 3, CELL.y * 8 + 3
        self.assertFalse(oneheight.tile_rough(self.dir, gx, gy))
        oneheight.settle(self.dir, CELL, True)
        self.assertTrue(oneheight.tile_rough(self.dir, gx, gy))
        self.assertFalse(oneheight.tile_rough(self.dir, gx + 8, gy))
        with mock.patch.dict(os.environ, {plancache.RUN_ENV: "run-late"}):
            self.assertFalse(oneheight.tile_rough(self.dir, gx, gy), "a late process is never held")

    def test_kept_facts_are_not_read_where_the_cell_is_rough(self):
        import roads
        feats = types.SimpleNamespace(_bnge_cell=("14/4718/6376", "roads", "{}"))       # (as mapdata names it)
        with mock.patch.object(revisit, "CACHE_DIR", self.dir), \
                mock.patch.object(revisit, "load", lambda *a: ({"facts.json": b"[1]"}, {})):
            self.assertEqual(roads._facts_load(feats, "ranges", None), [1])
            self.prov._decide(NEAR, None)
            self.assertEqual(roads._facts_load(feats, "ranges", None), [1], "a neighbour's lidar: not its facts'")
            self.prov._decide(CELL, None)
            self.assertIsNone(roads._facts_load(feats, "ranges", None))
            feats._bnge_cell = ("14/4719/6376", "roads", "{}")
            self.assertEqual(roads._facts_load(feats, "ranges", None), [1])
            oneheight.settle(self.dir, (14, 4719, 6376), True)
            self.assertIsNone(roads._facts_load(feats, "ranges", None))
            feats._bnge_cell = ("test", "roads", "{}")
            self.assertEqual(roads._facts_load(feats, "ranges", None), [1])

    def test_a_rough_tile_is_whole_after_a_few_builds(self):
        anchor = types.SimpleNamespace()
        for n in range(1, earthd.ROUGH_TRIES + 1):
            res = {"content": ("p", 1, {"complete": False}, []), "skin": ("p", {"complete": False}), "exact_short": True}
            earthd.Server.rough_done(None, anchor, (1, 2), res)
            whole = n >= earthd.ROUGH_TRIES
            self.assertEqual("exact_short" not in res, whole)
            self.assertEqual("complete" not in res["content"][2] and "complete" not in res["skin"][1], whole)


if __name__ == "__main__":
    unittest.main()
