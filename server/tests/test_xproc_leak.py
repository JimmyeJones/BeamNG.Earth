"""xproc: a claim whose taker is interrupted is given back, and one held for long says what its thread does (#174)."""
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import plancache  # noqa: E402
import xproc  # noqa: E402


class Stop(BaseException):
    pass


class LeakTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.lock = os.path.join(d.name, "a.lock")
        p = mock.patch.object(xproc, "_HEART", [os.getpid()])       # (no heartbeat thread beside the test's own calls)
        p.start()
        self.addCleanup(p.stop)

    def test_an_error_in_the_second_look_gives_the_claim_back(self):
        looks = []

        def ready():
            looks.append(1)
            if len(looks) == 2:         # (the look made holding the lock)
                self.assertTrue(os.path.exists(xproc.where(self.lock)))
                raise Stop()
        with self.assertRaises(Stop):
            xproc.once(self.lock, ready, 1.0)
        self.assertEqual(len(looks), 2)
        self.assertFalse(os.path.exists(xproc.where(self.lock)))
        self.assertNotIn(xproc.where(self.lock), xproc._HELD)
        self.assertNotIn(xproc.where(self.lock), xproc._TAKEN)
        self.assertEqual(xproc.once(self.lock, lambda: None, 1.0), (None, True))    # (free for the next one)
        xproc.release(self.lock)

    def test_an_error_after_a_plan_claim_gives_it_back(self):
        c = plancache.PlanCache.__new__(plancache.PlanCache)
        c._lock, c._persist, c._versions_of, c.stats = threading.Lock(), None, None, {"waited": 0}
        c.load = lambda key: None
        c._path = lambda key: self.lock[:-5]
        c._note_planning = mock.Mock(side_effect=Stop())
        with self.assertRaises(Stop):
            c.claim((14, 1, 2))
        self.assertFalse(os.path.exists(xproc.where(self.lock)))

    def test_a_long_hold_says_once_where_its_thread_is(self):
        self.assertTrue(xproc.take(self.lock))
        self.addCleanup(xproc.release, self.lock)
        p = xproc.where(self.lock)
        with self.assertNoLogs("earthd.xproc", "WARNING"):
            xproc._touch_held()
        xproc._TAKEN[p][1] -= xproc.HELD_LONG_S
        with self.assertLogs("earthd.xproc", "WARNING") as cm:
            xproc._touch_held()
            xproc._touch_held()
        self.assertEqual(len(cm.output), 1)
        self.assertIn("test_a_long_hold_says_once_where_its_thread_is", cm.output[0])
        self.assertTrue(os.path.exists(p))      # (still held: it only tells)

    def test_a_long_hold_of_a_thread_that_has_ended(self):
        t = threading.Thread(target=xproc.take, args=(self.lock,))
        t.start()
        t.join()
        self.addCleanup(xproc.release, self.lock)
        xproc._TAKEN[xproc.where(self.lock)][1] -= xproc.HELD_LONG_S
        with self.assertLogs("earthd.xproc", "WARNING") as cm:
            xproc._touch_held()
        self.assertIn("it has ended", cm.output[0])


class SwapTest(unittest.TestCase):
    """A new anchor puts another plan cache in the store while a cell is planned: the claim is given back all the same."""

    def planner(self, d):
        import grading
        pl = grading._Planner.__new__(grading._Planner)
        a, b = plancache.PlanCache(d, "s", versions={"v": 1}), plancache.PlanCache(d, "s", versions={"v": 2})
        pl.store = type("Store", (), {"shared": a, "delegate": None})()
        pl.lock = threading.RLock()
        for n in ("cells", "failed", "keeps", "covers", "opens", "dgcells", "stages"):
            setattr(pl, n, {})
        pl.short, pl.stage_short = set(), set()
        pl._dg_local = threading.local()
        pl._cell_deck_patches = lambda key: ()
        pl._stack_entry = lambda key, dg: None
        return pl, a, b

    def test_a_cells_plans(self):
        import mapcells
        with tempfile.TemporaryDirectory() as d:
            pl, a, b = self.planner(d)
            key, seen = mapcells.CellKey(14, 1, 2), []

            def make(k):
                seen.append(a.busy(k))
                pl.store.shared = b
                return [], [], [], [], None
            pl._make_cell = make
            pl._plan_cell(key)
            self.assertEqual(seen, [True])
            self.assertFalse(a.busy(key))
            self.assertFalse(b.has(key))
            self.assertTrue(a.has(key))     # (kept where the others wait for it)

    def test_a_road_stage(self):
        import mapcells
        with tempfile.TemporaryDirectory() as d:
            pl, a, b = self.planner(d)
            key = mapcells.CellKey(14, 1, 2)
            if plancache._stage_ef() is None:
                self.skipTest("no kernel")
            held = []

            def make(k):
                held.append(bool(a._stage_tokens))
                pl.store.shared = b
                return None, [], []
            pl._make_cell_roads = make
            pl._road_stage(key)
            self.assertEqual(held, [True])
            self.assertEqual(a._stage_tokens, {})


class FactsTest(unittest.TestCase):
    def test_an_error_past_the_making_gives_the_claim_back(self):
        import roads
        with tempfile.TemporaryDirectory() as d:
            lock = os.path.join(d, "f.json.lock")

            def made(feats, st, tried, load_only, held):
                self.assertTrue(xproc.take(lock))
                held.append(lock)
                raise Stop()
            with mock.patch.object(roads, "_cell_ranges_made", made), self.assertRaises(Stop):
                roads._cell_ranges_claimed(None, {}, None, False)
            self.assertFalse(os.path.exists(xproc.where(lock)))


if __name__ == "__main__":
    unittest.main()
