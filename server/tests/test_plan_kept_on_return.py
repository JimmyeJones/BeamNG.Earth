"""A teleport to where the same map cells are needed (a second landing at one place, or beside it) keeps the plans being
made for the place left (bug 319: I-695 at Arbutus, 2026-12-28, two cells planned for minutes were begun again after the
player landed there a second time)."""
import json
import os
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import blockworker  # noqa: E402
import earthd  # noqa: E402
import pools  # noqa: E402
import xproc  # noqa: E402

CELL, OTHER = (14, 4702, 6247), (14, 4702, 6246)


class Kept(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = d.name
        blockworker._abandoned_seen.clear()
        self.steps = []

    def write(self, name, v):
        p = os.path.join(self.dir, name)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(v, f)
        t = time.time_ns() + len(self.steps) * 10 ** 7 + 1
        os.utime(p, ns=(t, t))

    def plan(self, during):
        """plan_first of anchor 2's CELL; during(): what happens while its plans are made."""
        def cell_plans(k):
            self.steps.append("begun")
            during()
            xproc.check_cancel()
            self.steps.append("made")
            return []
        g = SimpleNamespace(planned=lambda k: False, dem=None,
                            shared=SimpleNamespace(has=lambda k: False, busy=lambda k: False),
                            store=SimpleNamespace(planner_of_cell=lambda k: SimpleNamespace(_cell_plans=cell_plans)))
        with mock.patch.object(blockworker, "_s", SimpleNamespace(anchor=lambda *a: (g, None))):
            return blockworker.plan_first(2, 39.25, -76.68, CELL, self.dir)

    def test_given_up_when_nobody_needs_the_cell(self):
        def leave():
            self.write(blockworker.ABANDONED_FILE, [2])
            self.write("wanted_cells.json", {"3": [OTHER]})
        with mock.patch.object(blockworker, "WANTED_GRACE_S", 0.0, create=True), self.assertRaises(pools.Abandoned):
            self.plan(leave)
        self.assertEqual(self.steps, ["begun"])

    def test_kept_when_the_new_place_needs_it(self):
        def leave():
            self.write(blockworker.ABANDONED_FILE, [2])
            self.write("wanted_cells.json", {"2": [CELL], "3": [OTHER, CELL]})
        with mock.patch.object(blockworker, "WANTED_GRACE_S", 0.0, create=True):
            self.assertIs(self.plan(leave), True)
        self.assertEqual(self.steps, ["begun", "made"])

    def test_given_up_when_that_place_is_left_too(self):
        def leave():
            self.write(blockworker.ABANDONED_FILE, [2, 3])
            self.write("wanted_cells.json", {"3": [CELL]})
        with mock.patch.object(blockworker, "WANTED_GRACE_S", 0.0, create=True), self.assertRaises(pools.Abandoned):
            self.plan(leave)

    def test_a_moment_for_the_new_places_list(self):
        # (the place left is written down some ms before the new one's cells are)
        self.assertIs(self.plan(lambda: self.write(blockworker.ABANDONED_FILE, [2])), True)

    def test_the_server_writes_what_the_new_place_needs(self):
        sent = []
        pool = SimpleNamespace(workers=4, submit=lambda fn, *a: sent.append(
            (a, os.path.exists(os.path.join(self.dir, "wanted_cells.json")))) or mock.Mock())
        s = SimpleNamespace(grading=True, block_pools=[], road_pool=pool, layout=SimpleNamespace(block=256),
                            out_dir=self.dir)
        with mock.patch.dict(os.environ, {earthd.plancachemod.RUN_ENV: "t"}), \
                mock.patch.object(earthd, "server_threads", lambda: 16), \
                mock.patch.object(earthd, "sharing_machine", lambda: True), \
                mock.patch.object(earthd, "FIRST_HELPERS", 0):
            for aid in (2, 3):
                earthd.Server.plan_first(s, SimpleNamespace(id=aid, lat=39.25, lon=-76.68), -384.0, -256.0)
        self.assertTrue(sent and all(there for _a, there in sent), "written before the cells are handed out")
        key = sent[0][0][3]
        self.assertTrue(blockworker.cell_wanted(self.dir, 2, key))
        self.write(blockworker.ABANDONED_FILE, [3])
        self.assertFalse(blockworker.cell_wanted(self.dir, 2, key))


if __name__ == "__main__":
    unittest.main()
