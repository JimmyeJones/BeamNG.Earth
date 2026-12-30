"""Bug 373 (2026-12-28): the lidar of the cells along the car's way, read in time to count. A cell this run plans without
its lidar had its road specs kept for the run with that fault (bug 344), and the lidar's own read took them: short, thrown
away and read again, 61 s to 242 s for a drive's first cells. And the reads went round the car, cells already decided
without theirs before the way's."""
import os
import sys
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import mapcells  # noqa: E402
import oneheight  # noqa: E402
import revisit  # noqa: E402
import roads  # noqa: E402
import roadz  # noqa: E402
import test_run_specs as rs  # noqa: E402
from test_admit import Base  # noqa: E402


def cell(x):
    return mapcells.CellKey(14, x, 0)


class OwnSpecs(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, {"BNGE_PLAN_RUN": rs.RUN})
        p.start()
        self.addCleanup(p.stop)

    def read(self, lay, own):
        with revisit.scope() as b, mock.patch.object(roadz, "reading_inputs", lambda: own):
            return list(roads._road_specs_kept(lay)), b

    def test_the_lidars_own_read_is_not_short_by_the_rule(self):
        ruled, b = self.read(rs.layer(), False)         # (a planning process on the rule: kept for the run)
        with roads._FACTS_LOCK:
            for k in [k for k in roads._FACTS_MEM if "specs" in k]:
                del roads._FACTS_MEM[k]                 # (another process)
        _s, b = self.read(rs.layer(False), False)
        self.assertTrue(b.lidar, "the fixture: a reader of the run's specs is short")
        for lay in (rs.layer(False), rs.layer()):
            got, b = self.read(lay, True)
            self.assertFalse(b.lidar or b.n)
            self.assertEqual(got, ruled)

    def test_said_only_while_the_inputs_are_made(self):
        rz = roadz.RoadZ.__new__(roadz.RoadZ)
        seen = []
        rz._bridges = lambda key: seen.append(roadz.reading_inputs()) or []
        rz._gap_candidates = lambda key: seen.append(roadz.reading_inputs()) or []
        rz.lidar_inputs(cell(1))
        self.assertEqual(seen + [roadz.reading_inputs()], [True, True, False])


class Order(unittest.TestCase):
    def setUp(self):
        self.rz = roadz.RoadZ.__new__(roadz.RoadZ)
        self.rz._lock = roadz.threading.Lock()
        self.st = self.rz._pf()
        self.st["where"] = lambda k: float(k.x)
        self.ruled = set()
        self.rz._committed = lambda src, k: None if k.x in self.ruled else ...
        # (their plans given out: before that a decided cell's heights are still taken, tests/test_late_heights.py)
        for p in (mock.patch.object(oneheight, "_run", lambda: "1_1"),
                  mock.patch.object(oneheight, "rough", lambda cache, k: k.x in self.ruled)):
            p.start()
            self.addCleanup(p.stop)

    def order(self, xs):
        for x in xs:
            self.st["queue"][cell(x)] = 0
        out = []
        while True:
            k = self.rz._pf_next(self.st)
            if k is None:
                return out
            out.append(k.x)

    def test_the_way_first_the_decided_last(self):
        self.st["way"] = frozenset({(14, 30, 0), (14, 40, 0), (14, 20, 0)})
        self.ruled = {20, 1}
        self.assertEqual(self.order([1, 2, 3, 20, 30, 40]), [30, 40, 2, 3, 20, 1])

    def test_no_run_nearest_first(self):
        self.ruled = {1}
        with mock.patch.object(oneheight, "_run", lambda: None):
            self.assertEqual(self.order([3, 1, 2]), [1, 2, 3])

    def test_far_is_dropped_on_the_way_too(self):
        self.st["way"] = frozenset({(14, 9000, 0)})
        self.assertEqual(self.order([9000, 5]), [5])

    def test_a_short_fit_is_read_again_soon_and_not_for_ever(self):
        k = cell(1)
        for n, after, want in ((1, 11.0, True), (1, 5.0, False), (roadz.PREFETCH_SHORT_TRIES, 11.0, True),
                               (roadz.PREFETCH_SHORT_TRIES + 1, 11.0, False), (0, 11.0, False), (0, 61.0, True)):
            self.st["queue"][k], self.st["shorts"][k] = 0, n
            self.st["failed"][k] = time.monotonic() - after
            self.assertEqual(self.rz._pf_next(self.st) is not None, want, (n, after))


class Said(unittest.TestCase):
    def test_each_cell_is_said_once_with_time_and_asker(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, {"BNGE_PLAN_RUN": f"1_{int(time.time()) - 7}"}):
            with self.assertLogs("earthd.oneheight", "INFO") as got:
                oneheight.settle(d, (14, 5, 6), True)
                oneheight.settle(d, (14, 5, 6), False)
                oneheight.settle(d, (14, 5, 7), False)
        self.assertEqual(len(got.output), 2)
        self.assertRegex(got.output[0], r"cell 14/5/6 settled ROUGH at [78]\.\d s, asked by test_lidar_early\.test_each")
        self.assertIn("settled with its lidar", got.output[1])


if __name__ == "__main__":
    unittest.main()
