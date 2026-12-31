"""Bug 125 (2026-12-26, Hampton Roads): what a car waits for is built first and unneeded work gives way (needfirst.py,
earthd.Server.block_need / process_need / give_way, blockworker.unwanted), the logged order replayed; and bug 134's
server half: the loading counts tell the truth (Connection.send_progress, roads.GeoTracker.near_tiles)."""
import asyncio
import concurrent.futures
import os
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import blockworker  # noqa: E402
import earthd  # noqa: E402
import geodesy  # noqa: E402
import needfirst as nf  # noqa: E402
import pools as poolsmod  # noqa: E402
import roads  # noqa: E402

A = 7                                                   # the logged anchor and its blocks
BEHIND, STALE, NEEDED = (-256.0, 512.0), (512.0, 512.0), (-128.0, -256.0)


class OneProcess:
    """RespawningPool's stand-in: one job at a time, in a thread."""

    def __init__(self, name, n, *a, **k):
        self._ex = concurrent.futures.ThreadPoolExecutor(1)
        self.cpu = None

    def submit(self, fn, *a, **k):
        return self._ex.submit(fn, *a, **k)

    def shutdown(self, wait=True, cancel_futures=False):
        self._ex.shutdown(wait=wait, cancel_futures=cancel_futures)


class Jobs:
    """build() jobs with a worker's arguments, each running until let go; order: as they started."""

    def __init__(self):
        self.order, self.go, self.lock = [], {}, threading.Lock()

        def build(aid, lat, lon, zoom, q, cx, cy, *_, **__):
            with self.lock:
                self.order.append((cx, cy))
                ev = self.go.setdefault((cx, cy), threading.Event())
            ev.wait(10)
            return cx, cy
        self.build = build

    def args(self, at):
        return (self.build, A, 37.0, -76.32, 14, 0.1, *at)

    def let(self, *ats):
        for at in ats:
            with self.lock:
                ev = self.go.setdefault(at, threading.Event())
            ev.set()

    def started(self, n):
        t0 = time.monotonic()
        while len(self.order) < n and time.monotonic() - t0 < 5:
            time.sleep(0.005)
        return list(self.order)


def blk(at):
    return types.SimpleNamespace(cx=at[0], cy=at[1]) if at else None


def car(block=(0.0, 0.0), pending=None, answered=False, predicted=None, wanted=(), held=False, asked_s=20.0, **kw):
    now = time.monotonic()
    return types.SimpleNamespace(**{**dict(
        active=A, focus=(334.0, -196.0), block=blk(block), pending_block=blk(pending), pending_answered=answered,
        pending_at=now - asked_s, predicted_block=blk(predicted), chain_wanted_at={b: now for b in wanted},
        hold_seen=now if held else -1e9, vel=(0.0, 0.0), roads=None), **kw})


def server(*cars, **kw):
    s = types.SimpleNamespace(**{**dict(connections=list(cars), abandoned=set(), hm={}, hm_inflight={}, hm_proc={},
                                        block_pools=[(None, None)]), **kw})
    s.block_need = lambda *k: earthd.Server.block_need(s, *k)
    s.process_need = lambda fn, a: earthd.Server.process_need(s, fn, a)
    return s


class PoolTest(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(poolsmod, "RespawningPool", OneProcess)
        p.start()
        self.addCleanup(p.stop)
        self.jobs = Jobs()

    def pool(self, s, name="block", n=1, **kw):
        p = nf.NeedSlotPool(name, n, s.process_need, **kw)
        self.addCleanup(p.shutdown, False, cancel_futures=True)
        self.addCleanup(self.jobs.let, BEHIND, STALE, NEEDED)
        return p

    def replay(self, pool):
        """23:29:39-23:30:03: the block behind the car runs, a replaced one waits, then the needed one is asked for."""
        for i, at in enumerate((BEHIND, STALE, NEEDED)):
            pool.submit(*self.jobs.args(at))
            if i == 0:
                self.jobs.started(1)
        self.jobs.let(BEHIND)
        return self.jobs.started(2)[:2]

    def test_the_needed_block_before_the_replaced_one(self):
        self.assertEqual(self.replay(self.pool(server(car(pending=NEEDED)))), [BEHIND, NEEDED])

    def test_as_it_was(self):
        """(the replay is the bug's: the pool as before builds the replaced block first)"""
        p = poolsmod.SlotPool(None, "block", 1)
        self.addCleanup(p.shutdown, False, cancel_futures=True)
        self.addCleanup(self.jobs.let, BEHIND, STALE, NEEDED)
        self.assertEqual(self.replay(p), [BEHIND, STALE])

    def test_a_waiting_job_can_be_dropped(self):
        p = self.pool(server(car(pending=NEEDED)))
        p.submit(*self.jobs.args(BEHIND))
        self.jobs.started(1)
        f = p.submit(*self.jobs.args(STALE))
        with self.assertRaises(poolsmod.Abandoned):
            poolsmod.result_running(f, None, abandon=lambda: True)
        self.assertTrue(f.cancelled(), "an executor's call queue counted it as running")

    def test_a_prefetch_asked_for_goes_to_the_idle_request_process(self):
        c = car(predicted=NEEDED, wanted=[BEHIND])
        s = server(c)
        ahead, req = self.pool(s, "ahead"), self.pool(s, "req")
        ahead.lend_to(req)
        req.lend_to(ahead)
        ahead.submit(*self.jobs.args(BEHIND))
        self.jobs.started(1)
        f = ahead.submit(*self.jobs.args(NEEDED))
        time.sleep(0.1)
        self.assertEqual(self.jobs.order, [BEHIND], "a guess waits for its own lane")
        c.pending_block = blk(NEEDED)
        s.block_pools, s.photo_pool = [(req, None), (ahead, None)], None
        earthd.Server.poke_need(s)
        self.assertEqual(self.jobs.started(2), [BEHIND, NEEDED])
        self.assertIs(ahead._slot_of(f), req.slots[0], "the process it runs in, for the hung-job check")
        self.jobs.let(NEEDED)
        self.assertEqual(f.result(5), NEEDED)

    def test_a_process_stays_free_of_trees(self):
        s = server()
        p = self.pool(s, "road tile", 2, low_max=lambda: 1)
        for at in (BEHIND, STALE):
            p.submit_low(*self.jobs.args(at))
        self.jobs.started(1)
        time.sleep(0.1)
        self.assertEqual(self.jobs.order, [BEHIND])
        p.submit(*self.jobs.args(NEEDED))
        self.assertEqual(self.jobs.started(2), [BEHIND, NEEDED])
        self.jobs.let(BEHIND)
        self.assertEqual(self.jobs.started(3), [BEHIND, NEEDED, STALE], "the trees go on after")

    def test_shutdown_runs_what_waits(self):
        p = nf.NeedSlotPool("block", 1, server().process_need, low_max=lambda: 0)
        self.jobs.let(BEHIND, STALE)
        a, b = p.submit(*self.jobs.args(BEHIND)), p.submit_low(*self.jobs.args(STALE))
        p.shutdown(wait=True)
        self.assertEqual((a.result(0), b.result(0)), (BEHIND, STALE))

    def test_threads_take_the_needed_block(self):
        s = server(car(pending=NEEDED))
        need = lambda *a: earthd.Server.thread_need(s, *a)      # noqa: E731
        p, order, go = nf.NeedThreads(1, need, "heightmap-req"), [], threading.Event()
        anchor = types.SimpleNamespace(id=A)

        def make(anchor, cx, cy, progress):
            order.append((cx, cy))
            go.wait(5)
        futs = [p.submit(make, anchor, *at, None) for at in (BEHIND, STALE, NEEDED)]
        go.set()
        concurrent.futures.wait(futs, 5)
        p.shutdown()
        self.assertEqual(order[-1], STALE)
        self.assertLess(order.index(NEEDED), order.index(STALE))


class NeedTest(unittest.TestCase):
    def test_block_need(self):
        s = server(car(pending=NEEDED, predicted=(256.0, 0.0), wanted=[(512.0, 0.0)]))
        need = lambda at: s.block_need(A, *at)          # noqa: E731
        self.assertEqual([need(b) for b in (NEEDED, (256.0, 0.0), (0.0, 0.0), (512.0, 0.0), BEHIND)],
                         [nf.HELD, nf.NEXT, nf.NEXT, nf.AHEAD, nf.UNWANTED])
        c = s.connections[0]
        c.chain_wanted_at[(512.0, 0.0)] -= 30.0
        self.assertEqual(need((512.0, 0.0)), nf.UNWANTED)
        c.hold_seen, c.hold_began = time.monotonic(), time.monotonic() - 29.0
        self.assertEqual(need((512.0, 0.0)), nf.AHEAD, "held for 29 s: it was heading there")
        self.assertEqual(s.block_need(8, 0.0, 0.0), nf.HELD, "a teleport's place, nobody there yet")
        s.abandoned.add(8)
        self.assertEqual(s.block_need(8, 0.0, 0.0), nf.UNWANTED)
        s.connections.append(car(pending=BEHIND))
        self.assertEqual(need(BEHIND), nf.HELD, "another player waits for it")

    def test_road_need(self):
        def roads_geo():
            pass
        now = time.monotonic()
        tr = types.SimpleNamespace(deck_first=[(1, 1)], rebuilding={(2, 2), (3, 3)},
                                   started={(2, 2): now, (3, 3): now - roads.REBUILD_WAIT_S - 1})
        s = server(car(roads=tr))
        need = [s.process_need(roads_geo, (A, 0, 0, 0, *k)) for k in ((1, 1), (9, 9), (2, 2), (3, 3))]
        self.assertEqual(need, [nf.HELD, nf.NEXT, nf.AHEAD, nf.NEXT], "bridge, missing, there already, there but late")
        tr.fitting = {(2, 2)}
        self.assertEqual(s.process_need(roads_geo, (A, 0, 0, 0, 2, 2)), nf.NEXT, "a bridge that follows its ground")

    def test_the_tiles_on_the_way_in_its_order_and_the_signs_after(self):
        """Bug 79: at 90 mph a tile the car reached waited behind signs and side roads."""
        import functools

        def roads_geo():
            pass

        def navgraph():
            pass

        def signs_tile():
            pass
        tr = types.SimpleNamespace(deck_first=[(1, 1)], rebuilding={(6, 6)}, started={(6, 6): time.monotonic()},
                                   way_order={(4, 4): 0, (5, 5): 1, (6, 6): 2, (1, 1): 3})
        s = server(car(roads=tr))
        geo = lambda k, fn=roads_geo: s.process_need(fn, (A, 0, 0, 0, *k))       # noqa: E731
        need = [geo((1, 1)), s.process_need(navgraph, (A,)), geo((4, 4)), geo((5, 5)), geo((9, 9)),
                s.process_need(signs_tile, (A, 0, 0, 0, 2, 3)), geo((6, 6))]
        self.assertEqual(need, sorted(need))
        self.assertEqual(len(set(need)), 7)
        self.assertEqual((need[0], need[4], need[6]), (nf.HELD, nf.NEXT, nf.AHEAD))
        with mock.patch.object(earthd, "SIGNS_WAIT_S", 0.0):
            self.assertLess(s.process_need(signs_tile, (A, 0, 0, 0, 2, 3)), need[2], "not for ever")
        # (as build_roads_geo wraps a bridge's edge or a rebuild: the bridge a car waits for was NEXT)
        for k, n in (((1, 1), nf.HELD), ((4, 4), need[2])):
            self.assertEqual(geo(k, blockworker.StillHere(functools.partial(roads_geo, edges=True))), n)

    def test_give_way(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("BNGE_GEO_TEST_TMP")) as d:
            c = car(pending=NEEDED, asked_s=0.1)
            s = server(c, out_dir=d, hm_inflight={(A, *BEHIND): 1, (A, *NEEDED): 1, (8, 0.0, 0.0): 1},
                       hm_proc={(A, *STALE): 1})
            self.assertEqual(earthd.Server.give_way(s), frozenset(), "just asked: nothing is stopped")
            c.hold_seen = time.monotonic()
            self.assertEqual(earthd.Server.give_way(s), {(A, *BEHIND), (A, *STALE)})
            self.assertTrue(blockworker.unwanted(d, A, BEHIND))
            self.assertFalse(blockworker.unwanted(d, A, NEEDED) or blockworker.unwanted(d, 8, (0.0, 0.0)))
            import xproc
            with self.assertRaises(poolsmod.Abandoned, msg="nor is its result used where a step took the exception"):
                with blockworker._abandon_check(d, A, BEHIND):
                    self.assertRaises(poolsmod.Abandoned, xproc.check_cancel)
            with blockworker._abandon_check(d, A, NEEDED):
                xproc.check_cancel()
            c.pending_answered = True
            time.sleep(0.02)
            self.assertEqual(earthd.Server.give_way(s), frozenset())
            self.assertFalse(blockworker.unwanted(d, A, BEHIND), "the car has its ground: nobody is stopped")

    def test_a_request_that_joined_a_given_up_build(self):
        s = server(car(pending=NEEDED))
        built = []

        def make(anchor, cx, cy, *_):
            built.append((cx, cy))
            if len(built) == 1:
                raise poolsmod.Abandoned()
            return "info"
        s.hm_pool = s.hm_req_pool = concurrent.futures.ThreadPoolExecutor(1)
        s.hm_removing, s.make_heightmap = {}, make
        s._hm_done = lambda key, f, t: s.hm_inflight.pop(key, None)
        s.terrain = lambda *a: earthd.Server.terrain(s, *a)
        anchor = types.SimpleNamespace(id=A)
        self.assertEqual(asyncio.run(s.terrain(anchor, *NEEDED)), "info")
        built.clear()
        with self.assertRaises(poolsmod.Abandoned):
            asyncio.run(s.terrain(anchor, *STALE))


class Loop:
    now_s = 1000.0

    def now(self):
        return self.now_s

    def __init__(self):
        self.jobs = {}

    def run_in_executor(self, pool, job, aid, gx, gy, content, skin, make):
        f = concurrent.futures.Future()
        self.jobs[(gx, gy)] = f
        return f


class TrackerTest(unittest.TestCase):
    """roads.GeoTracker with the real native scheduler: a car at rest (or driving) on its anchor."""

    def setUp(self):
        self.frame = geodesy.EnuFrame(39.2, -76.65)         # (I-695)
        self.loop, self.tr = Loop(), roads.GeoTracker()
        self.conn = types.SimpleNamespace(send=lambda m: None)
        self.addCleanup(self.tr.close)
        self.pose()
        self.first = list(self.loop.jobs)
        self.assertEqual(len(self.first), roads.BUILD_PER_POSE)

    def pose(self, dt=1.0, vel=(0.0, 0.0)):
        self.loop.now_s += dt
        self.tr.on_pose(self.conn, 1, 0.0, 0.0, self.loop, lambda *a: None, vel=vel, frame=self.frame)

    def land(self, *keys):
        """The mod has keys whole."""
        for k in keys:
            self.tr.sent.add(k)
            self.tr.skins.add(k)
            self.tr.building.discard(k)
            self.loop.jobs.pop(k, None)

    def short(self, *keys):
        """The mod has keys, built short: due again now (as _built leaves them)."""
        self.land(*keys)
        for k in keys:
            self.tr.redo.add(k)
            self.tr.skins.discard(k)
            self.tr.reskinning.add(k)
            self.tr.retry[k] = self.tr.short_due[k] = self.loop.now_s

    def test_the_held_bridge_starts_with_four_in_flight(self):
        bridge = next(k for k in sorted(self.tr.car) if k not in self.first)
        self.pose()
        self.assertNotIn(bridge, self.loop.jobs)
        self.tr.deck_first = [bridge]
        self.pose()
        self.assertIn(bridge, self.loop.jobs, "'4 in flight, 14 sent' for 90 s, 23:57:55")
        self.assertEqual(len(self.tr.building), roads.BUILD_PER_POSE + 1)
        self.tr.deck_first = [k for k in sorted(self.tr.car) if k not in self.loop.jobs][:5]
        self.pose()
        self.assertEqual(len(self.tr.building), roads.BUILD_PER_POSE + roads.DECK_EXTRA, "bounded")

    def test_a_tile_the_mod_has_not_goes_before_a_rebuild(self):
        self.short(*self.first)
        self.pose()
        self.assertFalse(set(self.first) & self.tr.building, "tiles missing: none made again")
        self.assertEqual(len(self.tr.building), roads.BUILD_PER_POSE)
        self.assertTrue(all(self.tr.retry.get(k, 0.0) <= self.loop.now_s for k in self.first), "their time kept")

    def test_a_rebuild_comes_within_a_bounded_time_while_driving_on(self):
        self.short(*self.first)
        seen, waited = set(), 0
        for _ in range(int(roads.REBUILD_WAIT_S) + 20):
            self.pose(vel=(25.0, 0.0))
            waited += 1
            again = set(self.first) & self.tr.building
            self.assertLessEqual(len(again), 1, "one at a time")
            self.assertEqual(len(self.tr.building - self.tr.rebuilding), roads.BUILD_PER_POSE,
                             "and it takes no slot of the missing tiles")
            for k in again:
                seen.add(k)
                self.tr.redo.discard(k)
                self.tr.reskinning.discard(k)
                self.tr.short_due.pop(k)
                self.land(k)
            if not seen:
                self.assertLess(waited, roads.REBUILD_WAIT_S + 3)
        self.assertEqual(seen, set(self.first), "each of them")

    def test_a_bridge_whose_whole_tile_is_ready_is_made_again_at_once(self):
        """Bug 168: the ground under it moves on to the new heights, the deck shown must follow."""
        self.short(*self.first)
        a, b, c, d = self.first
        for k in self.first:
            self.tr.info[k] = {"complete": False, "parts": {"deck": {}}}
            self.tr.short_due[k] = self.tr.retry[k] = self.loop.now_s + 500.0
        self.assertTrue(self.tr.end_short_wait(1, a))           # (the late work has it whole)
        self.tr.info[b]["parts"] = {"bld": {}}
        self.assertTrue(self.tr.end_short_wait(1, b))
        self.pose(vel=(25.0, 0.0))
        self.assertEqual(set(self.first) & self.tr.building, {a} if self.ahead(a) else set(),
                         "not the one without a deck, nor those still waiting")
        self.assertEqual(len(self.tr.building - self.tr.rebuilding), roads.BUILD_PER_POSE,
                         "beside the missing tiles' slots")

    def test_two_such_bridges_at_a_time_and_none_behind(self):
        keys = sorted(self.tr.car, key=self.tr.car_m.get)
        self.short(*keys[:12])
        for k in keys[:12]:
            self.tr.info[k] = {"complete": False, "parts": {"deck": {}}}
            self.tr.retry[k] = self.tr.short_due[k] = 0.0
        for _ in range(4):
            self.pose(vel=(25.0, 0.0))
        got = set(keys[:12]) & self.tr.building
        self.assertEqual(len(got), roads.FIT_AT_ONCE)
        self.assertTrue(all(self.ahead(k) for k in got))

    def ahead(self, k):
        import geotiles
        return max(q[0] for q in geotiles.quad(self.frame, *k)) >= 0.0

    def test_all_there_made_again_at_once(self):
        self.land(*self.tr.car)
        self.pose()
        self.assertFalse(self.tr.building)
        self.short(*self.first)
        self.pose(vel=(5.0, 0.0))
        self.land(*(self.tr.building - self.tr.rebuilding))
        self.assertEqual(len(self.tr.rebuilding), roads.REBUILD_DRIVING)
        self.pose()
        self.assertEqual(set(self.first), self.tr.rebuilding, "parked: all of them")

    def test_a_rebuild_in_flight_is_not_dropped_or_started_twice(self):
        self.land(*self.tr.car)
        self.short(self.first[0])
        self.pose()
        job = self.loop.jobs[self.first[0]]
        for _ in range(3):
            self.pose()
        self.assertIs(self.loop.jobs[self.first[0]], job)
        self.assertIn(self.first[0], self.tr.sent)

    def test_the_guards_tile_is_made_again_first(self):
        self.short(*self.first)
        self.tr.deck_first = [self.first[2]]
        self.pose()
        self.assertIn(self.first[2], self.tr.building)

    def test_near_tiles(self):
        near = sorted(self.tr.car, key=self.tr.car_m.get)[0]
        there, want, _ = self.tr.near_tiles(300.0)
        self.assertEqual(there, 0)
        self.assertGreater(want, 0)
        self.tr.retry[near] = 1e9               # (its build failed)
        self.assertEqual(self.tr.near_tiles(300.0), (0, want, 1))
        self.assertEqual(self.tr.progress()[0], 1, "(progress alone called it done)")
        self.land(*self.tr.car)
        self.assertEqual(self.tr.near_tiles(300.0), (want, want, 0))


class ProgressTest(unittest.TestCase):
    """Bug 134: what the mod's loading line is told."""

    def conn(self, **kw):
        c = types.SimpleNamespace(**{**vars(car()), **dict(
            sent=[], roads=types.SimpleNamespace(progress=lambda: (33, 33), near_tiles=lambda m: (6, 9, 3)),
            veg=None, desired={}, backlog=lambda: 0, refining=set(), status_sent=(0.0, 0), note_sent=None,
            s=types.SimpleNamespace(mapdata=object(), veg=None, near_visual="", hm_committed=[], net_note=lambda: None,
                                    status_interval=0)), **kw})
        c.send = c.sent.append
        for f in ("ground_progress", "near_roads", "send_progress"):
            setattr(c, f, getattr(earthd.Connection, f).__get__(c))
        return c

    def test_a_failed_tile_near_the_car_is_missing(self):
        c = self.conn()
        c.send_progress(A)
        self.assertEqual((c.sent[0]["roads"], c.sent[0]["near"]), ([30, 33], [6, 9]))

    def test_the_ground_ahead_is_missing_while_it_is_waited_for(self):
        self.assertEqual(self.conn(pending_block=blk(NEEDED)).ground_progress(A), (0, 1))
        self.assertEqual(self.conn(pending_block=blk(NEEDED), pending_answered=True).ground_progress(A), (1, 1))

    def test_counts_go_on_while_a_teleport_is_pending(self):
        c = self.conn(teleport_pending=True)
        earthd.Connection.refresh_status(c)
        self.assertEqual(len(c.sent), 1)
        c = self.conn(teleport_pending=False)
        earthd.Connection.refresh_status(c)
        self.assertEqual(c.sent, [], "else each pose sends them")


if __name__ == "__main__":
    unittest.main()
