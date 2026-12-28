"""Bug 344 (2026-12-28): a cell's road specs made on the lidar rule (its lidar did not come in time: the rule for the
whole run) are kept for the run, in this process and on disk, and every reader gets the lidar fault with them. Before,
every layer copy and every process made them again (88 % of a first drive's cells)."""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import revisit  # noqa: E402
import roads  # noqa: E402
import test_gradesep_kept as gk  # noqa: E402
from test_admit import Base  # noqa: E402

RUN = "344_344"


def layer(rule=True):
    lay = gk.far_layer(gk.FarMd(gk.east_layer(["nb_other", "ca1"], {1: [(0.6, 0.62, "bridge")]})))
    if rule:
        lay.__dict__["_lidar_rule"] = True
    return lay


class RunSpecs(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, {"BNGE_PLAN_RUN": RUN})
        p.start()
        self.addCleanup(p.stop)
        self.made = 0
        real = roads._road_specs

        def counted(*a, **k):
            self.made += 1
            revisit.fault(lidar=True)           # (as level_ranges says for a layer on the rule)
            return real(*a, **k)
        p = mock.patch.object(roads, "_road_specs", counted)
        p.start()
        self.addCleanup(p.stop)

    def read(self, lay):
        with revisit.scope() as b:
            return list(roads._road_specs_kept(lay)), b

    def forget(self):               # (another process: nothing in memory)
        with roads._FACTS_LOCK:
            roads._FACTS_MEM.clear()

    def test_another_copy_and_another_process(self):
        a, b = self.read(layer())
        self.assertTrue(b.lidar, "the fixture: made on the lidar rule")
        self.assertEqual(self.made, 1)
        for other_process in (False, True):
            if other_process:
                self.forget()
            again, b = self.read(layer())
            self.assertEqual(self.made, 1, "made again")
            self.assertEqual(again, a)
            self.assertTrue(b.lidar, "a reader of the kept ones must be short too")
            self.assertFalse(revisit.saveable(b))

    def test_off(self):
        with mock.patch.object(roads, "RUN_SPECS_ON", False):
            self.read(layer())
            self.read(layer())
        self.assertEqual(self.made, 2)

    def test_another_run_makes_its_own(self):
        self.read(layer())
        with mock.patch.dict(os.environ, {"BNGE_PLAN_RUN": RUN + "-late"}):
            self.read(layer())
        self.assertEqual(self.made, 2)

    def test_other_faults_are_not_kept(self):
        """Short of anything else (a failed download): made again by the next reader."""
        real = roads._road_specs

        def failed(*a, **k):
            revisit.fault(here=True)
            return real(*a, **k)
        with mock.patch.object(roads, "_road_specs", failed):
            self.read(layer())
        self.forget()
        self.assertEqual(self.made, 1)
        self.read(layer())
        self.assertEqual(self.made, 2)

    def test_marked_layer_is_not_shared(self):
        self.read(layer())
        lay = layer()
        roads._mark(lay.__dict__)
        self.read(lay)
        self.assertEqual(self.made, 2)


if __name__ == "__main__":
    unittest.main()
