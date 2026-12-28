"""budget.maybe_shed / pools._call: a worker over its memory ceiling (small machines) drops its registered caches
between jobs; under it, or with the ceiling off (a desktop), nothing happens."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import budget  # noqa: E402
import pools  # noqa: E402


def _keep_applied(test):
    """What budget.apply() sets, put back at the test's cleanup: the budget's own values and the cache sizes it writes
    into other modules. Left as a 32 GB desktop's (mapdata.MEM_MB 384, dem.MEM_TILES), they became the next module's
    defaults in the same process: test_budget's RAM-unknown case (apply leaves them as they were: 256) read 384."""
    import copy
    import dem
    import farfield
    import imagery
    import mapdata
    import roadwidth
    import seacarve
    names = ((budget, ("SHED_MB", "LOW_FREE_GB", "TREE_MB", "ROTATE_MB", "TIER", "LIMIT_MB")),
             (dem, ("MEM_TILES",)), (imagery, ("MEM_TILES",)), (mapdata, ("MEM_MB",)),
             (seacarve, ("MEM_CELLS",)), (roadwidth, ("WALL_CELLS",)), (farfield, ("K_TABLE", "TEX_DEFAULT")))
    saved = [(m, n, copy.deepcopy(getattr(m, n))) for m, ns in names for n in ns]

    def put_back():
        for m, n, v in saved:
            if isinstance(v, dict):         # (apply rewrites farfield's tables in place: the same objects put back)
                getattr(m, n).clear()
                getattr(m, n).update(v)
            else:
                setattr(m, n, v)
    test.addCleanup(put_back)


class ShedTest(unittest.TestCase):
    def setUp(self):
        _keep_applied(self)
        self._old = (budget.SHED_MB, list(budget._shedders), budget.shed_count)
        budget._last_shed = None
        self.calls = []
        budget._shedders[:] = [lambda: self.calls.append(1)]

    def tearDown(self):
        budget.SHED_MB, budget._shedders[:], budget.shed_count = self._old[0], self._old[1], self._old[2]

    def test_a_process_that_plans_keeps_its_caches(self):
        """Bugs 354 and 360: a cell's plans took 162 s (651 s) in a process shed twice while its threads made them."""
        budget.SHED_MB, budget.LOW_FREE_GB, budget.TREE_MB = 1, 2.0, 0
        plans, now, free, req = [1], [1000.0], [9.0], [None]
        self.addCleanup(lambda: setattr(budget, "_busy", None))
        self.addCleanup(lambda: setattr(budget, "_held", None))
        self.addCleanup(lambda: setattr(budget, "_held_ask", None))
        budget.register_busy(lambda: plans[0] > 0)
        budget._held = budget._held_ask = None

        def asked(_mb):
            got, req[0] = req[0], None          # (said once, as shed_asked does)
            return got
        with mock.patch.object(budget, "free_gb", lambda: free[0]), mock.patch.object(budget, "shed_asked", asked), \
                mock.patch("time.monotonic", lambda: now[0]):
            self.assertFalse(budget.maybe_shed())
            now[0] += budget.PLAN_KEEP_S - 1
            self.assertFalse(budget.maybe_shed())
            now[0] += 2                             # (kept long enough)
            self.assertTrue(budget.maybe_shed())
            self.assertIsNone(budget._held)
            budget._last_shed = None
            free[0] = 1.0                           # (the PC itself short of memory)
            self.assertTrue(budget.maybe_shed())
            budget._last_shed, free[0], budget.SHED_MB = None, 9.0, 0
            req[0] = "the server over its memory limit"
            self.assertFalse(budget.maybe_shed())
            self.assertFalse(budget.maybe_shed())
            plans[0] = 0                            # (planned: the request still stands)
            with self.assertLogs("earthd.worker", "INFO") as logs:
                self.assertTrue(budget.maybe_shed())
            self.assertIn("kept its caches 0 s while it planned", logs.output[0])
        self.assertEqual(len(self.calls), 3)

    def test_the_others_shed_for_a_process_that_plans(self):
        """Bug 360: the server gets back under its limit through the processes that do not plan."""
        self.assertEqual(budget.others_share(1000, 5, 2000), 750.0)     # (4 others: what is left of 5 shares)
        self.assertEqual(budget.others_share(1000, 5, 9000), 0.0)
        now, asks = [1000.0], []
        self.addCleanup(lambda: setattr(budget, "_busy", None))
        self.addCleanup(lambda: setattr(budget, "_held", None))
        budget.register_busy(lambda: True)
        budget._held = None
        with mock.patch.object(budget, "free_gb", lambda: 9.0), mock.patch.object(budget, "shed_ask", asks.append), \
                mock.patch.object(budget, "tree_total", lambda: (6000.0, 5)), \
                mock.patch("time.monotonic", lambda: now[0]):
            self.assertTrue(budget._hold_shed(2000, 1000))
            now[0] += budget.HOLD_ASK_S - 1
            self.assertTrue(budget._hold_shed(2000, 750))
            self.assertEqual(asks, [750.0])
            now[0] += 2                     # (its own request is the last one now: the first share still counts)
            self.assertTrue(budget._hold_shed(2000, 750))
            self.assertEqual(asks, [750.0, 750.0])

    def test_low_memory_between_jobs_while_planning(self):
        """The PC short of memory: a process that plans past its job's end sheds at the idle look, no request needed."""
        free, busy, now = [9.0], [True], [1000.0]
        self.addCleanup(lambda: setattr(budget, "_busy", None))
        budget.register_busy(lambda: busy[0])
        with mock.patch.dict(os.environ, {budget.TREE_ENV: "x"}), mock.patch.object(budget, "_tree_attach", lambda: None), \
                mock.patch.object(budget, "free_gb", lambda: free[0]), mock.patch.object(budget, "LOW_FREE_GB", 3.2), \
                mock.patch.object(budget, "memory_mb", lambda *a, **k: 2000.0), \
                mock.patch.object(budget, "shed_asked", lambda mb: None), \
                mock.patch.object(budget, "_held", None), mock.patch.object(budget, "_held_ask", None), \
                mock.patch.object(budget, "_last_shed", None), mock.patch.object(budget, "_idle_answered", False), \
                mock.patch.object(budget, "low_free_sheds", 0), mock.patch("time.monotonic", lambda: now[0]):
            self.assertFalse(budget.asked_idle_shed())
            free[0], busy[0] = 3.1, False
            self.assertFalse(budget.asked_idle_shed())          # (idle: idle_shed_now and the watchdog's request)
            busy[0] = True
            self.assertTrue(budget.asked_idle_shed())
            now[0] += budget.SHED_MIN_S - 1
            self.assertFalse(budget.asked_idle_shed())
            now[0] += 2
            self.assertTrue(budget.asked_idle_shed())

    def test_far_over_the_limit_the_longest_held_sheds(self):
        """The memory the held processes keep has an end: 25 % over the limit for 60 s."""
        budget.TREE_MB = 1000
        now, total, longest = [1000.0], [1249.0], [True]
        self.addCleanup(lambda: setattr(budget, "_busy", None))
        self.addCleanup(lambda: setattr(budget, "_held", None))
        budget.register_busy(lambda: True)
        budget._held = None
        with mock.patch.object(budget, "free_gb", lambda: 9.0), mock.patch.object(budget, "shed_ask", lambda mb: True), \
                mock.patch.object(budget, "tree_total", lambda: (total[0], 3)), \
                mock.patch.object(budget, "_tree_limit", lambda t: 1000.0), \
                mock.patch.object(budget, "_hold_told", lambda s: longest[0]), \
                mock.patch("time.monotonic", lambda: now[0]):
            self.assertTrue(budget._hold_shed(700, None))
            now[0] += 100
            self.assertTrue(budget._hold_shed(700, None))       # (24.9 % over)
            total[0] = 1250.0
            self.assertTrue(budget._hold_shed(700, None))
            now[0] += 59
            self.assertTrue(budget._hold_shed(700, None))
            longest[0] = False
            now[0] += 5
            self.assertTrue(budget._hold_shed(700, None))       # (another one has held longer: its turn)
            longest[0] = True
            self.assertTrue(budget._hold_shed(700, None))       # (now this one: from here on)
            now[0] += 60
            self.assertFalse(budget._hold_shed(700, None))

    def test_which_process_has_held_longest(self):
        import types
        st = budget._tree_struct()
        shm = types.SimpleNamespace(buf=bytearray((2 * budget.TREE_SLOTS + budget.RETIRE_SLOTS + 2) * st.size))
        pid, slot, t = [11], [0], [5000.0]
        with mock.patch.dict(os.environ, {budget.TREE_ENV: "x"}), mock.patch.object(budget, "_tree_attach", lambda: shm), \
                mock.patch.object(budget.os, "getpid", lambda: pid[0]), mock.patch("time.time", lambda: t[0]):
            def told(p, k, s):
                pid[0] = p
                with mock.patch.object(budget, "_tree_slot", k):
                    return budget._hold_told(s)
            self.assertTrue(told(11, 0, 50.0))
            self.assertFalse(told(12, 1, 20.0))
            self.assertTrue(told(13, budget.TREE_SLOTS - 1, 80.0))
            self.assertFalse(told(11, 0, 50.0))
            told(13, budget.TREE_SLOTS - 1, None)
            self.assertTrue(told(11, 0, 50.0))
            t[0] += budget.HOLD_FRESH_S + 1         # (the others in a long job: they could not shed)
            self.assertTrue(told(12, 1, 51.0))

    def test_off(self):
        budget.SHED_MB = 0
        self.assertFalse(budget.maybe_shed())
        self.assertEqual(self.calls, [])

    def test_under(self):
        budget.SHED_MB = 10 ** 9
        self.assertFalse(budget.maybe_shed())
        self.assertEqual(self.calls, [])

    def test_over(self):
        budget.SHED_MB = 1
        with mock.patch.object(budget, "memory_mb", return_value=5000.0):
            self.assertTrue(budget.maybe_shed())
        self.assertEqual(self.calls, [1])

    def test_at_most_every_min_s(self):
        budget.SHED_MB = 1
        with mock.patch.object(budget, "memory_mb", return_value=5000.0):
            self.assertTrue(budget.maybe_shed())
            self.assertFalse(budget.maybe_shed())          # (SHED_MIN_S not over yet)
            budget._last_shed -= budget.SHED_MIN_S + 1
            self.assertTrue(budget.maybe_shed())
        self.assertEqual(self.calls, [1, 1])

    def test_failing_shedder_does_not_stop_others(self):
        budget.SHED_MB = 1
        budget._shedders[:] = [lambda: 1 / 0, lambda: self.calls.append(2)]
        with mock.patch.object(budget, "memory_mb", return_value=5000.0):
            budget.maybe_shed()
        self.assertEqual(self.calls, [2])

    def test_memory_mb(self):
        mb = budget.memory_mb()
        if sys.platform.startswith("linux") or sys.platform == "win32":
            # (Windows: private bytes; it returned None there until 2026-11-11, a ctypes argument overflow, and the
            # ceiling never ran on Windows)
            self.assertGreater(mb, 1.0)


    def test_resident_mb(self):
        """The memory log's "rss": this process's memory in RAM, on Windows too (its working set; it read 0 there)."""
        mb = budget.resident_mb()
        if sys.platform.startswith("linux") or sys.platform == "win32":
            self.assertGreater(mb, 1.0)
            keep = bytearray(64 * 2 ** 20)      # (zeroed: its pages are touched)
            self.assertGreater(budget.resident_mb(), mb + 32.0, "64 MB more in use")
            self.assertGreater(budget.memory_mb(), 64.0)
            del keep
        import blockworker
        self.assertEqual(blockworker._rss_mb() > 1.0, mb is not None)
    def test_call_runs_job_then_sheds(self):
        budget.SHED_MB = 1
        with mock.patch.object(budget, "memory_mb", return_value=5000.0):
            self.assertEqual(pools._call(lambda a, b=0: a + b, (2,), {"b": 3}), 5)
            budget._last_shed = None
            with self.assertRaises(ZeroDivisionError):        # (a failed job sheds too, and its error goes on)
                pools._call(lambda: 1 / 0, (), {})
        self.assertEqual(self.calls, [1, 1])

    def test_apply_sets_ceiling(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("BNGE_SHED_MB", None)
            os.environ.pop("BNGE_LOW_FREE_GB", None)
            with mock.patch.object(budget, "_malloc_small"):
                with mock.patch.object(budget, "total_gb", return_value=64.0):
                    budget.apply(is_small=False)
                    self.assertEqual(budget.SHED_MB, 3000, "a 64 GB desktop: the 24 GB cap's ceiling")
                    self.assertEqual(budget.LOW_FREE_GB, budget.LOW_FREE_MAX_GB)
                with mock.patch.object(budget, "total_gb", return_value=31.9):
                    budget.apply(is_small=False)
                    self.assertEqual(budget.SHED_MB, 3000, "a 32 GB desktop (GitHub #893, OOM after 90 miles)")
                    self.assertAlmostEqual(budget.LOW_FREE_GB, budget.LOW_FREE_FRAC * 31.9)

    def test_ceilings_by_ram(self):
        self.assertEqual(budget.shed_mb(True, 14.5), budget.SMALL_SHED_MB, "a Steam Deck")
        self.assertEqual(budget.shed_mb(True, 15.6), budget.SMALL_SHED_MB, "a 16 GB PC")
        self.assertEqual(budget.shed_mb(True, 7.8), budget.TINY_SHED_MB, "an 8 GB PC")
        self.assertEqual(budget.shed_mb(True, None), budget.SMALL_SHED_MB)
        # a desktop's by the RAM limit (Auto: 60 % of the RAM from 22 GB, at most 24 GB; budget.desktop_sizes)
        with mock.patch.dict(os.environ, {budget.SETTING_ENV: ""}):
            d24, d32, d48, d62 = (budget.shed_mb(False, gb) for gb in (24.0, 32.0, 48.0, 62.0))
            self.assertTrue(2000 <= d24 <= d32 <= d48 <= d62, (d24, d32, d48, d62))
            self.assertEqual(d32, 3000, "a 32 GB PC's Auto (17.9 GB): the full ceiling")
            self.assertEqual(d62, 3000, "the cap's")
            self.assertEqual(budget.rotate_mb(False, 62.0), 4000)
            self.assertEqual(budget.shed_mb(False, None), 0)
        with mock.patch.dict(os.environ, {budget.SETTING_ENV: "8"}):    # (the player's 8 GB on a 62 GB PC)
            self.assertLess(budget.shed_mb(False, 62.0), d24)
        self.assertEqual(budget.low_free_gb(8.0), budget.LOW_FREE_MIN_GB)
        self.assertEqual(budget.low_free_gb(128.0), budget.LOW_FREE_MAX_GB)
        self.assertEqual(budget.low_free_gb(None), budget.LOW_FREE_MIN_GB)

    def test_total_gb_override(self):
        with mock.patch.dict(os.environ, {"BNGE_TOTAL_GB": "16"}):
            self.assertEqual(budget.total_gb(), 16.0)


class LowFreeShedTest(unittest.TestCase):
    """budget.maybe_shed: the system's own free memory (every profile): a worker holding SHED_FLOOR_MB drops its caches
    while less than LOW_FREE_GB is free, before the system swaps the game's memory."""

    def setUp(self):
        self._old = (budget.SHED_MB, budget.LOW_FREE_GB, list(budget._shedders), budget.shed_count,
                     budget.low_free_sheds)
        budget._last_shed = None
        self.calls = []
        budget._shedders[:] = [lambda: self.calls.append(1)]
        budget.SHED_MB, budget.LOW_FREE_GB = 0, 2.0

    def tearDown(self):
        (budget.SHED_MB, budget.LOW_FREE_GB, budget._shedders[:], budget.shed_count,
         budget.low_free_sheds) = self._old

    def test_sheds_when_the_system_is_short(self):
        with mock.patch.object(budget, "memory_mb", return_value=900.0), \
                mock.patch.object(budget, "free_gb", return_value=1.2):
            self.assertTrue(budget.maybe_shed())
        self.assertEqual(self.calls, [1])
        self.assertEqual(budget.low_free_sheds, self._old[4] + 1)

    def test_not_with_memory_free(self):
        with mock.patch.object(budget, "memory_mb", return_value=900.0), \
                mock.patch.object(budget, "free_gb", return_value=5.0):
            self.assertFalse(budget.maybe_shed())
        self.assertEqual(self.calls, [])

    def test_not_a_small_worker(self):
        with mock.patch.object(budget, "memory_mb", return_value=budget.SHED_FLOOR_MB - 1.0), \
                mock.patch.object(budget, "free_gb", return_value=0.5):
            self.assertFalse(budget.maybe_shed())
        self.assertEqual(self.calls, [])

    def test_unknown_free_memory(self):
        with mock.patch.object(budget, "memory_mb", return_value=900.0), \
                mock.patch.object(budget, "free_gb", return_value=None):
            self.assertFalse(budget.maybe_shed())

    def test_off(self):
        budget.LOW_FREE_GB = 0.0
        with mock.patch.object(budget, "memory_mb", return_value=900.0), \
                mock.patch.object(budget, "free_gb", return_value=0.1):
            self.assertFalse(budget.maybe_shed())

    def test_at_most_every_min_s(self):
        with mock.patch.object(budget, "memory_mb", return_value=900.0), \
                mock.patch.object(budget, "free_gb", return_value=0.5):
            self.assertTrue(budget.maybe_shed())
            self.assertFalse(budget.maybe_shed())
        self.assertEqual(self.calls, [1])


class ClearMemoryTest(unittest.TestCase):
    def test_roadwidth_memo_capped(self):
        import roadwidth
        self.assertGreater(roadwidth.MEMO_MAX, 1000)

    def test_clearers_exist(self):
        import dem
        import mapdata
        import roads
        import roadwidth
        for obj, name in ((dem.Dem, "clear_memory"), (mapdata.MapData, "clear_memory"),
                          (roadwidth.RoadWidths, "clear_memory"), (roads, "clear_facts_memory")):
            self.assertTrue(callable(getattr(obj, name)), name)


if __name__ == "__main__":
    unittest.main()


class IdleShedTest(unittest.TestCase):
    """budget.idle_shed_now: a worker with no job for IDLE_SHED_S drops its caches once (GitHub #1026)."""

    def setUp(self):
        self._old = (list(budget._shedders), budget._last_job_end, budget._idle_shed, budget._idle_thread,
                     budget.IDLE_SHED_S)
        self.calls = []
        budget._shedders[:] = [lambda: self.calls.append(1)]
        budget._idle_thread = True          # (no watcher thread: the test asks itself)
        budget.IDLE_SHED_S = 300.0

    def tearDown(self):
        (budget._shedders[:], budget._last_job_end, budget._idle_shed, budget._idle_thread,
         budget.IDLE_SHED_S) = self._old

    def test_once_after_idle(self):
        budget.job_ended()
        t = budget._last_job_end
        self.assertFalse(budget.idle_shed_now(t + 10))
        self.assertTrue(budget.idle_shed_now(t + 301))
        self.assertFalse(budget.idle_shed_now(t + 900))         # (once until the next job)
        budget.job_ended()
        self.assertTrue(budget.idle_shed_now(budget._last_job_end + 301))
        self.assertEqual(self.calls, [1, 1])

    def test_never_during_a_job(self):
        budget.job_ended()
        t = budget._last_job_end
        with budget.job_lock():
            self.assertFalse(budget.idle_shed_now(t + 301))
        self.assertEqual(self.calls, [])

    def test_off(self):
        budget.IDLE_SHED_S = 0
        budget.job_ended()
        self.assertFalse(budget.idle_shed_now(budget._last_job_end + 10 ** 6))

    def test_a_job_through_the_pool_starts_the_clock(self):
        budget._last_job_end = None
        self.assertEqual(pools._call(lambda a: a + 1, (1,), {}), 2)
        self.assertIsNotNone(budget._last_job_end)


class TreeBudgetTest(unittest.TestCase):
    """budget's whole-server memory table: every process's memory in a shared slot; a worker over its share of
    TREE_MB drops its caches while the server is over it (a 32 GB PC's server: 19.5 GB in 21 processes after eight
    minutes of a fresh Los Angeles, each under its own caps; 2026-11-11)."""

    def setUp(self):
        _keep_applied(self)
        self._old = (budget.SHED_MB, budget.LOW_FREE_GB, budget.TREE_MB, list(budget._shedders),
                     budget.tree_sheds, budget._tree_slot)
        budget._last_shed = None
        self.calls = []
        budget._shedders[:] = [lambda: self.calls.append(1)]

    def tearDown(self):
        (budget.SHED_MB, budget.LOW_FREE_GB, budget.TREE_MB, budget._shedders[:], budget.tree_sheds,
         budget._tree_slot) = self._old
        budget.tree_close()
        os.environ.pop(budget.TREE_ENV, None)

    def test_off_unless_asked(self):
        with mock.patch.dict(os.environ, {}, clear=False), mock.patch.object(budget, "_malloc_small"), \
                mock.patch.object(budget, "total_gb", return_value=32.0):
            os.environ.pop("BNGE_TREE_MB", None)
            with mock.patch.object(budget, "TREE_ON", False), mock.patch.object(budget, "TREE_OFF", True):
                budget.apply(is_small=False)
                self.assertEqual(budget.TREE_MB, 0, "the third of the RAM out of reach in the drives: opt-in")
            with mock.patch.object(budget, "TREE_ON", True):
                budget.apply(is_small=False)
                self.assertEqual(budget.TREE_MB, 10560)

    def test_early_on_the_desktop_at_three_quarters_of_the_limit(self):
        """By default a desktop's server has a budget of TREE_EARLY_FRAC of its RAM limit: its workers over their
        share drop their caches only while the whole server is over it, before the watchdog's 90 % (I-81 at 200 km/h,
        12 GB, 3 runs each, 2026-12-21: peak 10.4 -> 9.4 GB, held 113 -> 64 s mean). Off with BNGE_TREE=off; not on
        the small tiers (not measured there); BNGE_TREE=on keeps its third of the RAM."""
        with mock.patch.object(budget, "_malloc_small"), mock.patch.object(budget, "total_gb", return_value=32.0), \
                mock.patch.object(budget, "limit_mb", return_value=12288.0), \
                mock.patch.object(budget, "TREE_ON", False):
            os.environ.pop("BNGE_TREE_MB", None)
            with mock.patch.object(budget, "TREE_OFF", False):
                budget.apply(is_small=False)
                self.assertEqual(budget.TREE_MB, 9216)
            with mock.patch.object(budget, "TREE_OFF", True):
                budget.apply(is_small=False)
                self.assertEqual(budget.TREE_MB, 0, "BNGE_TREE=off")
        self.assertEqual(budget.tree_early_mb(12288.0, "desktop"), 9216)
        self.assertEqual(budget.tree_early_mb(12288.0, "small"), 0)
        self.assertEqual(budget.tree_early_mb(0.0, "desktop"), 0, "no limit known: no budget")

    def test_budget_by_ram(self):
        self.assertEqual(budget.tree_mb(32.0), 10560)
        self.assertEqual(budget.tree_mb(6.0), budget.TREE_MIN_MB)
        self.assertEqual(budget.tree_mb(None), 0)

    def test_the_big_ones_first(self):
        self.assertFalse(budget.tree_should_shed(1500, 9000, 12, 10000), "under the budget")
        self.assertTrue(budget.tree_should_shed(1500, 12000, 12, 10000), "over it, and over an equal share")
        self.assertFalse(budget.tree_should_shed(700, 12000, 12, 10000), "under its share (833 MB)")
        self.assertFalse(budget.tree_should_shed(budget.SHED_FLOOR_MB - 1, 12000, 2, 2500), "too small to matter")
        self.assertFalse(budget.tree_should_shed(5000, 12000, 12, 0), "off")

    def test_slots_shared_and_summed(self):
        self.assertTrue(budget.tree_init())
        budget._tree_slot = None
        now = 1000.0
        for pid, mb in ((101, 900.0), (102, 1500.0), (103, 300.0)):
            budget._tree_slot = None
            with mock.patch.object(os, "getpid", return_value=pid):
                self.assertTrue(budget.tree_publish(mb, now=now))
        with mock.patch.object(os, "getpid", return_value=102):
            budget._tree_slot = None
            budget.tree_publish(1600.0, now=now + 1)       # (its own slot again, not a new one)
        self.assertEqual(budget.tree_total(now=now + 2), (2800.0, 3))
        self.assertEqual(budget.tree_total(now=now + budget.TREE_FRESH_S + 0.5), (1600.0, 1), "gone processes age out")
        budget._tree_slot = None
        with mock.patch.object(os, "getpid", return_value=104):     # (a stale slot taken over)
            self.assertTrue(budget.tree_publish(200.0, now=now + budget.TREE_FRESH_S + 1))
        self.assertEqual(budget.tree_total(now=now + budget.TREE_FRESH_S + 1)[1], 2)

    def test_the_table_is_what_was_measured(self):
        """tree_sync (memwatch, every check): a process gone counts no more at once, not TREE_FRESH_S later; one in a
        job longer than that still does, with its memory now."""
        self.assertTrue(budget.tree_init())
        now = 1000.0
        for pid, mb in ((101, 900.0), (102, 1500.0), (103, 300.0)):
            budget._tree_slot = None
            with mock.patch.object(os, "getpid", return_value=pid):
                self.assertTrue(budget.tree_publish(mb, now=now))
        budget.tree_sync({101: 1000.0, 103: 300.0, 104: 50.0}, now=now + 1)
        self.assertEqual(budget.tree_total(now=now + 1), (1300.0, 2), "102 ended; 104 has written nothing yet")
        later = now + budget.TREE_FRESH_S + 60
        budget.tree_sync({101: 2000.0, 103: 300.0}, now=later)
        self.assertEqual(budget.tree_total(now=later), (2300.0, 2), "no job of theirs ended meanwhile")

    def test_an_idle_process_answers_whatever_its_share(self):
        """A request for the processes over 2000 MB: an idle one at 800 MB drops its caches too, once until its next
        job; not one that just ended a job, nor one under SHED_FLOOR_MB, nor for a request long past."""
        import time
        budget.SHED_MB, budget.LOW_FREE_GB, budget.TREE_MB = 0, 0.0, 10000
        self.assertTrue(budget.tree_init())
        mem = [800.0]
        with mock.patch.object(budget, "memory_mb", side_effect=lambda *a, **k: mem[0]), \
                mock.patch.object(budget, "_asked_seen", 0), mock.patch.object(budget, "_idle_answered", False), \
                mock.patch.object(budget, "_last_job_end", time.monotonic()):
            self.assertTrue(budget.shed_ask(2000.0))
            self.assertFalse(budget.asked_idle_shed(), "a job ended just now")
            budget._last_job_end -= budget.IDLE_ASK_S + 1
            mem[0] = budget.SHED_FLOOR_MB - 1.0
            self.assertFalse(budget.asked_idle_shed(), "little to give")
            mem[0] = 800.0
            self.assertTrue(budget.asked_idle_shed())
            self.assertEqual(self.calls, [1])
            budget._last_shed = None
            budget.shed_ask(2000.0)
            self.assertFalse(budget.asked_idle_shed(), "nothing new kept since")
            budget._idle_answered = False
            with mock.patch.object(budget, "ASK_KEEP_S", -1.0):
                self.assertFalse(budget.asked_idle_shed(), "asked long ago")

    def test_no_table(self):
        os.environ.pop(budget.TREE_ENV, None)
        budget.tree_close()
        self.assertFalse(budget.tree_publish(100.0))
        self.assertEqual(budget.tree_total(), (0.0, 0))

    def test_maybe_shed_on_the_whole_server(self):
        budget.SHED_MB, budget.LOW_FREE_GB, budget.TREE_MB = 0, 0.0, 10000
        with mock.patch.object(budget, "memory_mb", return_value=1500.0), \
                mock.patch.object(budget, "tree_total", return_value=(12000.0, 12)):
            self.assertTrue(budget.maybe_shed())
        self.assertEqual(self.calls, [1])
        budget._last_shed = None
        with mock.patch.object(budget, "memory_mb", return_value=1500.0), \
                mock.patch.object(budget, "tree_total", return_value=(9000.0, 12)):
            self.assertFalse(budget.maybe_shed())

    def test_auto_grows_with_the_free_memory(self):
        """Bug 319 (I-95, Baltimore, 2026-12-28): a 64 GB PC dropped its caches at 18.4 GB with 12 GB free."""
        g = budget.auto_grown_mb
        with mock.patch.object(budget, "LOW_FREE_GB", 5.0), mock.patch.object(budget, "TIER", "desktop"):
            keep = 8.0 * 1e9 / 2 ** 20
            self.assertAlmostEqual(g(18432, 20000, 12000), 20000 + 12000 - keep)
            self.assertEqual(g(18432, 20000, 40000), 1.5 * 18432, "half more at most")
            self.assertEqual(g(18432, 19000, 6000), 18432, "the PC short: as before, never less")
            self.assertEqual(g(18432, 19000, None), 18432)
            self.assertEqual(g(18432, 19000, -1.0), 18432)
            with mock.patch.object(budget, "AUTO_GROW", False):
                self.assertEqual(g(18432, 20000, 40000), 18432)
            with mock.patch.object(budget, "TIER", "small"):
                self.assertEqual(g(5000, 5200, 40000), 5000)

    def test_maybe_shed_under_auto_with_memory_free(self):
        budget.SHED_MB, budget.LOW_FREE_GB, budget.TREE_MB = 0, 5.0, 18432
        env = {k: v for k, v in os.environ.items() if k not in ("BNGE_TREE_MB", budget.SETTING_ENV)}

        def shed(free, setting=None):
            budget._last_shed = None
            e = dict(env, **({budget.SETTING_ENV: setting} if setting else {}))
            with mock.patch.dict(os.environ, e, clear=True), mock.patch.object(budget, "TIER", "desktop"), \
                    mock.patch.object(budget, "memory_mb", return_value=1500.0), \
                    mock.patch.object(budget, "tree_total", return_value=(20000.0, 20)), \
                    mock.patch.object(budget, "free_gb", return_value=free):
                return budget.maybe_shed()
        self.assertFalse(shed(14.0), "12+ GB free: the caches stay")
        self.assertTrue(shed(7.0), "the PC short of memory: dropped as before")
        self.assertTrue(shed(14.0, setting="24"), "the player's own Max RAM is held")

    def test_the_servers_own_process_not_by_a_workers_ceiling(self):
        budget.SHED_MB, budget.LOW_FREE_GB, budget.TREE_MB = 1000, 0.0, 10000
        with mock.patch.object(budget, "memory_mb", return_value=2500.0), \
                mock.patch.object(budget, "tree_total", return_value=(9000.0, 12)), \
                mock.patch("gc.collect") as collect:
            self.assertFalse(budget.maybe_shed(ceiling=False, collect=False), "over SHED_MB, the server under budget")
            self.assertTrue(budget.maybe_shed(ceiling=True, collect=False))
            collect.assert_not_called()


class RotateByRamTest(unittest.TestCase):
    def test_desktops_rotate_too(self):
        self.assertEqual(budget.rotate_mb(True, 15.6), budget.SMALL_ROTATE_MB)
        self.assertEqual(budget.rotate_mb(False, 31.9), 4000, "a 32 GB desktop grows the same way, later")
        self.assertEqual(budget.rotate_mb(False, 48.0), 4000)
        self.assertEqual(budget.rotate_mb(False, 62.0), 4000, "the RAM limit's cap")
        self.assertEqual(budget.rotate_mb(False, None), 0)
        self.assertGreater(budget.rotate_mb(False, 31.9), budget.shed_mb(False, 31.9), "a shed first, rotation after")


class HeldMemoryTest(unittest.TestCase):
    def test_arrays_counted_once_for_the_first_holder(self):
        import numpy as np
        import blockworker
        a = np.zeros(3 * 2 ** 20, np.uint8)
        b = np.zeros(5 * 2 ** 20, np.uint8)
        got = blockworker.held_memory([("x", {"a": a, "view": a[10:]}), ("y", [a, {"b": b}]), ("z", [1, "s"])],
                                      min_mb=1.0)
        self.assertEqual(got, [(5.0, "y"), (3.0, "x")])
