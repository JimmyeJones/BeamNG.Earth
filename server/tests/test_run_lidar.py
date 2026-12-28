"""A server run's processes have one bridge at one height: what a process made of a lidar answer the others do not have
is the whole run's, or is made again. Two road tiles of one ramp at Baltimore's Fort McHenry Tunnel lay 5.15 m apart, one
on the lidar and one on the guess, though the run had decided for the lidar (2026-12-28, 341)."""
import os
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import geodesy  # noqa: E402
import mapcells  # noqa: E402
import plancache  # noqa: E402
import revisit  # noqa: E402
import roads  # noqa: E402
import roadshape  # noqa: E402
import roadz  # noqa: E402
import xproc  # noqa: E402
from test_chain_short import ENDS, _Store  # noqa: E402

LAT, LON = 39.2684, -76.5583
CELL = mapcells.cell_of(LAT, LON)
GAPS = [("w1", (0.0, 0.0), (0.001, 0.001))]


class RunLidarTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        for p in (mock.patch.dict(os.environ, {plancache.RUN_ENV: "run", xproc.RUN_ENV: "run"}),
                  mock.patch.object(roadz, "prefetched", lambda: False)):
            p.start()
            self.addCleanup(p.stop)

    def process(self, lines):
        """Another process of the run, its cells' lidar read as lines()."""
        prov = roadz.RoadZ(os.path.join(self.dir, "roadz"), object())
        prov.enabled = prov.lidar = True
        prov.lidar_sources = lambda key: ["lidar"]
        prov.lines = lambda src, key, cdn_only=False: lines()
        return prov

    @staticmethod
    def cell(short):
        got = roadz.Lines.build([], corrected=True)
        got.gaps, got.short = list(GAPS), short
        return got

    def test_the_run_goes_by_the_first_answer_made_on_a_short_fit(self):
        first = self.process(lambda: self.cell(True))
        with revisit.scope() as a:
            self.assertIsNone(first.gap_answers([CELL])[CELL])
        self.assertTrue(a.lidar, "made without its lidar: not kept for the next run")
        second = self.process(lambda: self.cell(False))
        self.assertIsNone(second.gap_answers([CELL])[CELL], "another process took the lidar for the same bridge")
        self.assertIsNone(first.gap_answers([CELL])[CELL])

    def test_an_answer_given_already_is_taken(self):
        self.process(lambda: self.cell(False)).gap_answers([CELL])
        self.assertEqual(self.process(lambda: self.cell(True)).gap_answers([CELL])[CELL], GAPS)

    def test_a_decision_that_cannot_be_kept_at_once_is_kept(self):
        prov, link, tries = self.process(lambda: self.cell(False)), os.link, []

        def busy(a, b):
            tries.append(1)
            if len(tries) == 1:
                raise PermissionError("in use")
            link(a, b)
        n = roadz.apart()
        with mock.patch.object(os, "link", busy):
            self.assertEqual(prov.gap_answers([CELL])[CELL], GAPS)
        self.assertEqual(prov._committed("lidar", CELL), GAPS)
        self.assertEqual(roadz.apart(), n)

    def test_a_cell_that_cannot_be_read_after_all_is_said(self):
        self.process(lambda: self.cell(False)).gap_answers([CELL])
        prov = self.process(lambda: None)
        prov.fetcher = object()
        n = roadz.apart()
        got = prov.observed(geodesy.EnuFrame(LAT, LON), np.array([[-20.0, 0.0], [20.0, 0.0]]), 4.0, 1)
        self.assertIsNone(got)
        self.assertEqual(roadz.apart(), n + 1)

    def chain(self, bad):
        """A store whose first bad solves are apart from the run's decision."""
        st = _Store()
        st.STRUCTURES = True

        def solve(comp, pool, ground, req_out=None):
            st.solves += 1
            if st.solves <= bad:
                roadz.RoadZ._apart("a test")
            return [np.full(2, float(st.solves <= bad)) for _ in comp]
        st._solve = solve
        return st

    def test_a_chain_solved_apart_is_solved_again(self):
        with mock.patch.multiple(roadshape, DECKS=False, SHEET=False, SKEW=False, PROFILE=False, PROFILE_BUILT=False,
                                 SURFACE_PROFILE=False), mock.patch.object(roads, "PROFILE_RETRY_S", 0.0):
            st = self.chain(1)
            with revisit.scope() as a:
                self.assertEqual(st._chain_of(("f", 0), ENDS)[2][0], 1.0)
            self.assertFalse(a.complete)
            with revisit.scope() as b:
                self.assertEqual(st._chain_of(("f", 0), ENDS)[2][0], 0.0, "the guess was kept for the session")
            self.assertTrue(b.complete)
            st._chain_of(("f", 0), ENDS)
            self.assertEqual(st.solves, 2)
            st = self.chain(99)
            for _ in range(20):
                st._chain_of(("f", 0), ENDS)
            self.assertEqual(st.solves, roads.APART_TRIES + 1, "and not for ever")


if __name__ == "__main__":
    unittest.main()
