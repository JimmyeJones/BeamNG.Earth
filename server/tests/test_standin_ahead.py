"""Server.standin_ahead: the stand-in photos of the blocks a moving car is about to need are made before their builds
start (100 mph, 2026-12-21: blocks came without a picture, their stand-ins started with their builds and were late)."""
import concurrent.futures
import os
import sys
import threading
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import earthd  # noqa: E402


def block(cx, cy=0.0):
    return types.SimpleNamespace(cx=cx, cy=cy)


class StandInAheadTest(unittest.TestCase):
    def setUp(self):
        pool = concurrent.futures.ThreadPoolExecutor(2)
        self.addCleanup(pool.shutdown)
        self.made, self.go = [], threading.Event()
        self.addCleanup(self.go.set)
        s = types.SimpleNamespace(fast=True, near_visual="detail", imagery=object(), speed=45.0, quick_futs={}, hm={},
                                  quick_early=pool)

        def stand_in(anchor, cx, cy):
            self.go.wait(20)
            self.made.append(cx)
        s._stand_in = stand_in
        s._standin_ahead = lambda *a: earthd.Server._standin_ahead(s, *a)
        self.s, self.anchor = s, types.SimpleNamespace(id=1)
        for name, v in (("is_abandoned", lambda s, aid: False), ("base_kept", lambda s, a, cx, cy: cx == 384.0)):
            old = getattr(earthd.Server, name)
            setattr(earthd.Server, name, v)
            self.addCleanup(setattr, earthd.Server, name, old)

    def pose(self, *blocks):
        earthd.Server.standin_ahead(self.s, self.anchor, list(blocks))

    def drain(self, *blocks, n=8):
        self.go.set()
        for _ in range(n):
            self.pose(*blocks)
            f = self.s.__dict__.get("ahead_fut")
            if f is not None:
                f.result(20)

    def test_the_next_blocks_in_order_one_at_a_time_once(self):
        bs = [block(128.0 * i) for i in range(1, 6)]
        self.pose(*bs)
        first = self.s.ahead_fut
        self.pose(*bs)
        self.assertIs(self.s.ahead_fut, first, "one at a time: the other thread is a block's being built")
        self.drain(*bs)
        self.assertEqual(self.made, [128.0, 256.0], "STANDIN_AHEAD of them, each once; the third's own photo is on disk")

    def test_not_a_block_built_or_with_one_started(self):
        self.s.hm[(1, 128.0, 0.0)] = {}
        self.s.quick_futs[(1, 256.0, 0.0)] = None
        self.drain(block(128.0), block(256.0))
        self.assertEqual(self.made, [])

    def test_only_while_moving(self):
        for v in (0.0, earthd.BOUND_STANDIN_V - 1, earthd.QUICK_SYNC_MAX_V):
            self.s.speed = v
            self.drain(block(128.0))
        self.assertEqual(self.made, [])

    def test_never_behind_the_photos_process(self):
        """The photos' process only while it is idle: a full photo in it takes far longer than a stand-in made here."""
        got = []
        s = types.SimpleNamespace(photo_pool=types.SimpleNamespace(inflight=0),
                                  _quick_elsewhere=lambda a, cx, cy, lane, pool: got.append(pool) or "q.jpg")
        self.assertEqual(earthd.Server._quick_aside(s, self.anchor, 0.0, 0.0), "q.jpg")
        s.photo_pool.inflight = 1
        self.assertIsNone(earthd.Server._quick_aside(s, self.anchor, 0.0, 0.0))
        self.assertEqual(got, [s.photo_pool])
        s.photo_pool = None                 # (a small machine: the prefetch lane's, as before)
        self.assertEqual(earthd.Server._quick_aside(s, self.anchor, 0.0, 0.0), "q.jpg")

    def test_another_place(self):
        self.drain(block(128.0))
        self.anchor = types.SimpleNamespace(id=2)
        self.drain(block(128.0))
        self.assertEqual(self.made, [128.0, 128.0])


if __name__ == "__main__":
    unittest.main()
