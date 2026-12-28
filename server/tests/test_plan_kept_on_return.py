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

    def test_told_once_told_for_good(self):
        # (a step swallowed the job's end, then the place was wanted again: its plans lack what that step left out)
        def leave():
            self.write(blockworker.ABANDONED_FILE, [2])
            self.write("wanted_cells.json", {"3": [OTHER]})
            try:
                xproc.check_cancel()
            except pools.Abandoned:
                pass
            self.write("wanted_cells.json", {"3": [CELL]})
        with mock.patch.object(blockworker, "WANTED_GRACE_S", 0.0), self.assertRaises(pools.Abandoned):
            self.plan(leave)
        self.assertEqual(self.steps, ["begun"])


class Fut:
    def __init__(self, running=True):
        self.on = running

    def running(self):
        return self.on

    def done(self):
        return False

    def add_done_callback(self, fn):
        pass


class Pool:
    def __init__(self, workers):
        self.workers, self.cells = workers, []

    def submit(self, fn, *a):
        self.cells.append(tuple(a[3]) if fn is blockworker.plan_first else "stages")
        return Fut()


class NewPlaceFirst(unittest.TestCase):
    """Bug 344 (b4J, 2026-12-28): four cells of the place left ran on for up to 89 s, the new place's waited for their
    processes, and all four were thrown away; the car needed three of them a minute later."""
    ARBUTUS = [(14, 4703, 6245), (14, 4703, 6246), (14, 4704, 6245), (14, 4704, 6246)]
    NEXT = [(14, 4701, 6246), (14, 4702, 6246), (14, 4701, 6247), (14, 4702, 6247)]
    FAR = [(14, 9000, 6246), (14, 9001, 6246), (14, 9000, 6247), (14, 9001, 6247)]

    def go(self, *places, near=2, blocks=2, roads=4):
        req, pre, road = Pool(1), Pool(blocks), Pool(roads)
        wanted = []
        s = SimpleNamespace(grading=True, block_pools=[(req, None), (pre, None)], road_pool=road, out_dir="",
                            layout=SimpleNamespace(block=256))
        with mock.patch.dict(os.environ, {earthd.plancachemod.RUN_ENV: "t"}), \
                mock.patch.object(earthd, "server_threads", lambda: 16), \
                mock.patch.object(earthd, "sharing_machine", lambda: True), \
                mock.patch.object(earthd, "FIRST_HELPERS", 0), \
                mock.patch.object(earthd, "FIRST_NEAR", near), \
                mock.patch.object(earthd.Server, "want_cells", lambda _s, aid, keys: wanted.append(list(keys))):
            for aid, keys in enumerate(places, 1):
                pre.cells, road.cells = [], []
                with mock.patch.object(blockworker, "first_cells", lambda *a, keys=keys: keys):
                    earthd.Server.plan_first(s, SimpleNamespace(id=aid, lat=39.25, lon=-76.68), 0.0, 0.0)
        return pre.cells, road.cells, wanted[-1]

    def test_the_nearest_are_finished_as_far_as_processes_are_left(self):
        pre, road, wanted = self.go(self.ARBUTUS, self.NEXT)
        self.assertEqual(wanted[:4], self.NEXT)
        self.assertEqual(wanted[4:], [(14, 4703, 6245), (14, 4703, 6246)], "six processes, four of them the new place's")
        self.assertEqual((pre, road), ([], self.NEXT), "none behind a cell that is finished")

    def test_far_away_none_is(self):
        pre, road, wanted = self.go(self.ARBUTUS, self.FAR)
        self.assertEqual(wanted, self.FAR)
        self.assertEqual(pre + road, self.FAR)

    def test_no_process_to_spare(self):
        _pre, _road, wanted = self.go(self.ARBUTUS, self.NEXT, blocks=1, roads=3)
        self.assertEqual(wanted, self.NEXT)

    def test_a_cell_both_need_is_not_queued_behind_itself(self):
        both = [(14, 4703, 6245), (14, 4702, 6245), (14, 4703, 6244), (14, 4702, 6244)]
        pre, road, wanted = self.go(self.ARBUTUS, both, blocks=2, roads=3)
        self.assertEqual(sorted(pre + road), sorted(both[1:]))
        self.assertIn(both[0], wanted)

    def test_off(self):
        self.assertEqual(self.go(self.ARBUTUS, self.NEXT, near=0)[2], self.NEXT)


class Waits(unittest.TestCase):
    def test_a_wait_for_neighbour_roads_gives_up(self):
        import concurrent.futures
        import gradesep
        never = concurrent.futures.Future()
        xproc.set_cancel(lambda: True)
        self.addCleanup(xproc.set_cancel, None)
        with mock.patch.object(gradesep, "CANCEL_SLICE_S", 0.02), self.assertRaises(pools.Abandoned):
            gradesep._result(never)

    def test_the_reads_own_time_out_is_passed_on(self):
        import concurrent.futures
        import gradesep
        f = concurrent.futures.Future()
        f.set_exception(TimeoutError("the host"))
        with self.assertRaisesRegex(TimeoutError, "the host"):
            gradesep._result(f)


if __name__ == "__main__":
    unittest.main()
